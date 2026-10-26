"""
Tasmota Power Coordinator
Resilient state-aware scheduler for Tasmota devices on unreliable mains power.
Runs entirely offline — no internet, no Home Assistant needed.
"""

import asyncio
import json
import logging
import os
import sqlite3
from contextlib import asynccontextmanager
from datetime import datetime, time
from pathlib import Path

import aiohttp

# ── Logging ──────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("tasmoctl")

DB_PATH = os.environ.get("DB_PATH","/data/schedules.db")

# ── Database ─────────────────────────────────────────────────────────────────

def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_db() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS devices (
                id      INTEGER PRIMARY KEY AUTOINCREMENT,
                name    TEXT    NOT NULL DEFAULT '',
                ip      TEXT    NOT NULL UNIQUE,
                port    INTEGER NOT NULL DEFAULT 80
            );

            CREATE TABLE IF NOT EXISTS schedules (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id   INTEGER NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
                label       TEXT    NOT NULL DEFAULT '',
                start_time  TEXT    NOT NULL,   -- "HH:MM"
                end_time    TEXT    NOT NULL,   -- "HH:MM"
                target_state TEXT   NOT NULL DEFAULT 'ON',  -- "ON" | "OFF"
                enabled     INTEGER NOT NULL DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS event_log (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                ts          TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
                device_ip   TEXT    NOT NULL,
                action      TEXT    NOT NULL,
                result      TEXT    NOT NULL,
                detail      TEXT
            );
        """)
    log.info("Database initialised at %s", DB_PATH)


# ── Tasmota HTTP helper ───────────────────────────────────────────────────────

TASMOTA_TIMEOUT = aiohttp.ClientTimeout(total=5)


async def tasmota_command(session: aiohttp.ClientSession, ip: str, port: int, cmd: str) -> dict:
    url = f"http://{ip}:{port}/cm?cmnd={cmd}"
    try:
        async with session.get(url, timeout=TASMOTA_TIMEOUT) as resp:
            data = await resp.json(content_type=None)
            return {"ok": True, "data": data}
    except asyncio.TimeoutError:
        return {"ok": False, "error": "timeout"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


async def get_power_state(session, ip, port) -> str | None:
    """Returns 'ON', 'OFF', or None if unreachable."""
    result = await tasmota_command(session, ip, port, "Power")
    if result["ok"]:
        return result["data"].get("POWER", "").upper() or None
    return None


async def set_power_state(session, ip, port, state: str) -> bool:
    result = await tasmota_command(session, ip, port, f"Power%20{state}")
    return result["ok"]


# ── Schedule evaluation ───────────────────────────────────────────────────────

def desired_state_for_now(start: str, end: str, target: str) -> str:
    """
    Given a window [start, end) and a target state, return what state
    the device SHOULD be in right now.

    If current time is inside the window  → target
    If current time is outside the window → opposite of target
    Handles overnight windows (e.g. 22:00 → 06:00).
    """
    now = datetime.now().time().replace(second=0, microsecond=0)
    t_start = time.fromisoformat(start)
    t_end   = time.fromisoformat(end)
    opposite = "OFF" if target == "ON" else "ON"

    if t_start <= t_end:
        inside = t_start <= now < t_end
    else:
        # Overnight: start > end means it wraps midnight
        inside = now >= t_start or now < t_end

    return target if inside else opposite


def log_event(device_ip: str, action: str, result: str, detail: str = ""):
    with get_db() as conn:
        conn.execute(
            "INSERT INTO event_log (device_ip, action, result, detail) VALUES (?,?,?,?)",
            (device_ip, action, result, detail),
        )
    # Keep log bounded — trim to last 500 rows per device
    with get_db() as conn:
        conn.execute("""
            DELETE FROM event_log WHERE id IN (
                SELECT id FROM event_log WHERE device_ip=?
                ORDER BY id DESC LIMIT -1 OFFSET 500
            )
        """, (device_ip,))


# ── Enforcement loop ──────────────────────────────────────────────────────────

POLL_INTERVAL = 30   # seconds between full enforcement sweeps


async def enforce_device(session: aiohttp.ClientSession, device: sqlite3.Row, schedules: list):
    ip, port = device["ip"], device["port"]

    # Find the desired state (last enabled schedule wins)
    desired = None
    for sched in schedules:
        if not sched["enabled"]:
            continue
        desired = desired_state_for_now(sched["start_time"], sched["end_time"], sched["target_state"])
        # Multiple schedules: we use the first enabled one as the priority schedule
        break

    if desired is None:
        return  # No active schedule — leave device alone

    current = await get_power_state(session, ip, port)

    if current is None:
        log.warning("[%s] Unreachable — skipping enforcement", ip)
        log_event(ip, f"CHECK→{desired}", "UNREACHABLE")
        return

    if current == desired:
        log.debug("[%s] Already %s — no action needed", ip, desired)
        return

    # State mismatch — correct it
    log.info("[%s] State mismatch: current=%s desired=%s — sending %s", ip, current, desired, desired)
    ok = await set_power_state(session, ip, port, desired)
    status = "OK" if ok else "FAILED"
    log_event(ip, f"SET→{desired}", status, f"was {current}")
    log.info("[%s] Set %s: %s", ip, desired, status)


async def enforcement_loop():
    log.info("Enforcement loop started (poll every %ds)", POLL_INTERVAL)
    connector = aiohttp.TCPConnector(limit=20)
    async with aiohttp.ClientSession(connector=connector) as session:
        while True:
            try:
                db = get_db()
                devices = db.execute("SELECT * FROM devices").fetchall()

                tasks = []
                for device in devices:
                    scheds = db.execute(
                        "SELECT * FROM schedules WHERE device_id=? ORDER BY id",
                        (device["id"],)
                    ).fetchall()
                    tasks.append(enforce_device(session, device, scheds))
                db.close()

                if tasks:
                    await asyncio.gather(*tasks, return_exceptions=True)
                else:
                    log.debug("No devices configured yet.")

            except Exception as exc:
                log.exception("Error in enforcement loop: %s", exc)

            await asyncio.sleep(POLL_INTERVAL)


# ── REST API (aiohttp web) ────────────────────────────────────────────────────

from aiohttp import web

routes = web.RouteTableDef()


def row_to_dict(row: sqlite3.Row) -> dict:
    return dict(row)


# --- Devices ---

@routes.get("/api/devices")
async def list_devices(req):
    db = get_db()
    rows = db.execute("""
        SELECT d.*, COUNT(s.id) as schedule_count
        FROM devices d
        LEFT JOIN schedules s ON s.device_id = d.id
        GROUP BY d.id ORDER BY d.id
    """).fetchall()
    db.close()
    return web.json_response([row_to_dict(r) for r in rows])


@routes.post("/api/devices")
async def add_device(req):
    body = await req.json()
    ip   = body.get("ip", "").strip()
    name = body.get("name", "").strip()
    port = int(body.get("port", 80))
    if not ip:
        return web.json_response({"error": "ip required"}, status=400)
    try:
        with get_db() as conn:
            cur = conn.execute(
                "INSERT INTO devices (name, ip, port) VALUES (?,?,?)", (name, ip, port)
            )
            device_id = cur.lastrowid
        db = get_db()
        row = db.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone()
        db.close()
        return web.json_response(row_to_dict(row), status=201)
    except sqlite3.IntegrityError:
        return web.json_response({"error": "IP already exists"}, status=409)


@routes.delete("/api/devices/{id}")
async def delete_device(req):
    dev_id = int(req.match_info["id"])
    with get_db() as conn:
        conn.execute("DELETE FROM devices WHERE id=?", (dev_id,))
    return web.json_response({"deleted": dev_id})


@routes.patch("/api/devices/{id}")
async def update_device(req):
    dev_id = int(req.match_info["id"])
    body = await req.json()
    fields, vals = [], []
    for f in ("name", "ip", "port"):
        if f in body:
            fields.append(f"{f}=?")
            vals.append(body[f])
    if not fields:
        return web.json_response({"error": "nothing to update"}, status=400)
    vals.append(dev_id)
    with get_db() as conn:
        conn.execute(f"UPDATE devices SET {', '.join(fields)} WHERE id=?", vals)
    db = get_db()
    row = db.execute("SELECT * FROM devices WHERE id=?", (dev_id,)).fetchone()
    db.close()
    return web.json_response(row_to_dict(row))

@routes.post("/api/devices/{id}/toggle")
async def toggle_device(req):
    dev_id = int(req.match_info["id"])

    db = get_db()
    device = db.execute("SELECT * FROM devices WHERE id=?", (dev_id,)).fetchone()
    db.close()

    if not device:
        return web.json_response({"error": "device not found"}, status=404)

    ip, port = device["ip"], device["port"]

    async with aiohttp.ClientSession() as session:
        result = await tasmota_command(session, ip, port, "Power%202")

        if not result["ok"]:
            log_event(ip, "TOGGLE", "FAILED", result.get("error", ""))
            return web.json_response({
                "status": "FAILED",
                "error": result.get("error")
            }, status=500)

        # Extract clean state
        state = result["data"].get("POWER", "").upper()

    log_event(ip, f"TOGGLE→{state}", "OK")

    return web.json_response({
        "status": "OK",
        "device_id": dev_id,
        "ip": ip,
        "state": state
    })


# --- Schedules ---

@routes.get("/api/schedules")
async def list_schedules(req):
    db = get_db()
    rows = db.execute("""
        SELECT s.*, d.ip, d.name as device_name
        FROM schedules s JOIN devices d ON d.id = s.device_id
        ORDER BY s.device_id, s.id
    """).fetchall()
    db.close()
    return web.json_response([row_to_dict(r) for r in rows])


@routes.get("/api/devices/{id}/schedules")
async def device_schedules(req):
    dev_id = int(req.match_info["id"])
    db = get_db()
    rows = db.execute("SELECT * FROM schedules WHERE device_id=? ORDER BY id", (dev_id,)).fetchall()
    db.close()
    return web.json_response([row_to_dict(r) for r in rows])


@routes.post("/api/devices/{id}/schedules")
async def add_schedule(req):
    dev_id = int(req.match_info["id"])
    body   = await req.json()
    label  = body.get("label", "")
    start  = body.get("start_time", "")
    end    = body.get("end_time", "")
    target = body.get("target_state", "ON").upper()
    enabled = int(body.get("enabled", 1))

    if not start or not end:
        return web.json_response({"error": "start_time and end_time required"}, status=400)

    # Validate times
    try:
        time.fromisoformat(start)
        time.fromisoformat(end)
    except ValueError:
        return web.json_response({"error": "Invalid time format — use HH:MM"}, status=400)

    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO schedules (device_id, label, start_time, end_time, target_state, enabled) VALUES (?,?,?,?,?,?)",
            (dev_id, label, start, end, target, enabled)
        )
        sched_id = cur.lastrowid
    db = get_db()
    row = db.execute("SELECT * FROM schedules WHERE id=?", (sched_id,)).fetchone()
    db.close()
    return web.json_response(row_to_dict(row), status=201)


@routes.patch("/api/schedules/{id}")
async def update_schedule(req):
    sched_id = int(req.match_info["id"])
    body = await req.json()
    fields, vals = [], []
    for f in ("label", "start_time", "end_time", "target_state", "enabled"):
        if f in body:
            fields.append(f"{f}=?")
            vals.append(body[f])
    if not fields:
        return web.json_response({"error": "nothing to update"}, status=400)
    vals.append(sched_id)
    with get_db() as conn:
        conn.execute(f"UPDATE schedules SET {', '.join(fields)} WHERE id=?", vals)
    db = get_db()
    row = db.execute("SELECT * FROM schedules WHERE id=?", (sched_id,)).fetchone()
    db.close()
    return web.json_response(row_to_dict(row))


@routes.delete("/api/schedules/{id}")
async def delete_schedule(req):
    sched_id = int(req.match_info["id"])
    with get_db() as conn:
        conn.execute("DELETE FROM schedules WHERE id=?", (sched_id,))
    return web.json_response({"deleted": sched_id})


# --- Status / Live ping ---

@routes.get("/api/status")
async def live_status(req):
    """Returns current state of all devices by querying Tasmota directly."""
    db = get_db()
    devices = db.execute("SELECT * FROM devices").fetchall()
    db.close()

    async def probe(dev):
        async with aiohttp.ClientSession() as session:
            state = await get_power_state(session, dev["ip"], dev["port"])
        return {**row_to_dict(dev), "live_state": state}

    results = await asyncio.gather(*[probe(d) for d in devices], return_exceptions=True)
    clean = [r if isinstance(r, dict) else {"error": str(r)} for r in results]
    return web.json_response(clean)


@routes.get("/api/log")
async def get_log(req):
    limit = int(req.query.get("limit", 100))
    db = get_db()
    rows = db.execute(
        "SELECT * FROM event_log ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()
    db.close()
    return web.json_response([row_to_dict(r) for r in rows])


# --- Serve frontend ---

@routes.get("/")
async def index(req):
    html_path = Path(__file__).parent / "dashboard.html"
    return web.FileResponse(html_path)


# ── App entrypoint ────────────────────────────────────────────────────────────

async def main():
    init_db()

    app = web.Application()
    app.add_routes(routes)

    # Start enforcement loop as background task
    loop = asyncio.get_event_loop()
    loop.create_task(enforcement_loop())

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", 8080)
    await site.start()

    log.info("=" * 60)
    log.info("  tasmoctl running at http://0.0.0.0:8080")
    log.info("=" * 60)

    await asyncio.Event().wait()  # run forever


if __name__ == "__main__":
    asyncio.run(main())
