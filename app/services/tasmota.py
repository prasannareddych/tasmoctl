from datetime import datetime, time
import logging
from typing import Any
import httpx
import aiosqlite

from app.core.config import settings

log = logging.getLogger("tasmoctl.tasmota")


async def tasmota_command(client: httpx.AsyncClient, ip: str, port: int, cmd: str) -> dict[str, Any]:
    url = f"http://{ip}:{port}/cm?cmnd={cmd}"
    try:
        resp = await client.get(url, timeout=settings.tasmota_timeout)
        if resp.status_code == 200:
            return {"ok": True, "data": resp.json()}
        return {"ok": False, "error": f"HTTP {resp.status_code}"}
    except httpx.TimeoutException:
        return {"ok": False, "error": "timeout"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


async def get_power_state(client: httpx.AsyncClient, ip: str, port: int) -> str | None:
    """Returns 'ON', 'OFF', or None if unreachable."""
    result = await tasmota_command(client, ip, port, "Power")
    if result["ok"]:
        return result["data"].get("POWER", "").upper() or None
    return None


async def set_power_state(client: httpx.AsyncClient, ip: str, port: int, state: str) -> bool:
    result = await tasmota_command(client, ip, port, f"Power%20{state}")
    return result["ok"]


def is_time_inside_window(start: str, end: str, current_time: time | None = None) -> bool:
    """
    Checks if current_time falls within [start, end).
    Correctly handles overnight windows that span midnight (e.g., 22:00 -> 06:00).
    """
    now = current_time or datetime.now().time().replace(second=0, microsecond=0)
    t_start = time.fromisoformat(start)
    t_end = time.fromisoformat(end)

    if t_start <= t_end:
        return t_start <= now < t_end
    else:
        # Overnight window (wraps midnight)
        return now >= t_start or now < t_end


def compute_desired_state(schedules: list[dict[str, Any]], current_time: time | None = None) -> str | None:
    """
    Computes what state the device should be in right now.
    
    Rule:
    - If current time is INSIDE an active schedule window [start, end):
      Returns the schedule's target_state (e.g. 'ON').
    - If current time is OUTSIDE all active schedule windows:
      Returns None. The scheduler does NOT interfere, respecting manual user overrides.
    """
    now = current_time or datetime.now().time().replace(second=0, microsecond=0)

    for sched in schedules:
        if not sched.get("enabled", 1):
            continue
        if is_time_inside_window(sched["start_time"], sched["end_time"], now):
            return sched.get("target_state", "ON")

    return None


async def log_event(db: aiosqlite.Connection, device_ip: str, action: str, result: str, detail: str = ""):
    await db.execute(
        "INSERT INTO event_log (device_ip, action, result, detail) VALUES (?,?,?,?)",
        (device_ip, action, result, detail),
    )
    # Keep log bounded — trim to last 500 rows per device
    await db.execute("""
        DELETE FROM event_log WHERE id IN (
            SELECT id FROM event_log WHERE device_ip=?
            ORDER BY id DESC LIMIT -1 OFFSET 500
        )
    """, (device_ip,))
    await db.commit()
