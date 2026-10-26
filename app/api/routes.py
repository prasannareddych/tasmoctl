import asyncio
import json
from collections.abc import AsyncGenerator
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
import httpx
import aiosqlite

from app.core.config import settings
from app.core.database import get_db, get_db_context
from app.models.schemas import (
    DeviceCreate,
    DeviceResponse,
    DeviceUpdate,
    EventLogResponse,
    ScheduleCreate,
    ScheduleResponse,
    ScheduleUpdate,
    ToggleResponse,
)
from app.services.tasmota import get_power_state, log_event, tasmota_command

router = APIRouter(prefix="/api", tags=["API"])


# ── Devices ───────────────────────────────────────────────────────────────────

@router.get("/devices", response_model=list[DeviceResponse], summary="List all devices")
async def list_devices(db: aiosqlite.Connection = Depends(get_db)):
    cursor = await db.execute("""
        SELECT d.*, COUNT(s.id) as schedule_count
        FROM devices d
        LEFT JOIN schedules s ON s.device_id = d.id
        GROUP BY d.id ORDER BY d.id
    """)
    rows = await cursor.fetchall()
    return [dict(r) for r in rows]


@router.post("/devices", response_model=DeviceResponse, status_code=status.HTTP_201_CREATED, summary="Add a new device")
async def add_device(payload: DeviceCreate, db: aiosqlite.Connection = Depends(get_db)):
    ip = payload.ip.strip()
    name = payload.name.strip()
    try:
        cursor = await db.execute(
            "INSERT INTO devices (name, ip, port) VALUES (?,?,?)",
            (name, ip, payload.port),
        )
        await db.commit()
        device_id = cursor.lastrowid
        fetch_cur = await db.execute("SELECT * FROM devices WHERE id=?", (device_id,))
        row = await fetch_cur.fetchone()
        res = dict(row)
        res["schedule_count"] = 0
        return res
    except aiosqlite.IntegrityError:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Device with this IP already exists")


@router.patch("/devices/{device_id}", response_model=DeviceResponse, summary="Update device details")
async def update_device(device_id: int, payload: DeviceUpdate, db: aiosqlite.Connection = Depends(get_db)):
    fields = []
    vals = []
    if payload.name is not None:
        fields.append("name=?")
        vals.append(payload.name.strip())
    if payload.ip is not None:
        fields.append("ip=?")
        vals.append(payload.ip.strip())
    if payload.port is not None:
        fields.append("port=?")
        vals.append(payload.port)

    if not fields:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nothing to update")

    vals.append(device_id)
    try:
        cur = await db.execute(f"UPDATE devices SET {', '.join(fields)} WHERE id=?", vals)
        if cur.rowcount == 0:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")
        await db.commit()
    except aiosqlite.IntegrityError:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="IP address conflicts with another device")

    fetch_cur = await db.execute("""
        SELECT d.*, COUNT(s.id) as schedule_count
        FROM devices d
        LEFT JOIN schedules s ON s.device_id = d.id
        WHERE d.id=?
        GROUP BY d.id
    """, (device_id,))
    row = await fetch_cur.fetchone()
    return dict(row)


@router.delete("/devices/{device_id}", summary="Delete a device and its schedules")
async def delete_device(device_id: int, db: aiosqlite.Connection = Depends(get_db)):
    cur = await db.execute("DELETE FROM devices WHERE id=?", (device_id,))
    if cur.rowcount == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")
    await db.commit()
    return {"deleted": device_id}


@router.post("/devices/{device_id}/toggle", response_model=ToggleResponse, summary="Toggle device relay")
async def toggle_device(device_id: int, db: aiosqlite.Connection = Depends(get_db)):
    cursor = await db.execute("SELECT * FROM devices WHERE id=?", (device_id,))
    row = await cursor.fetchone()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")

    device = dict(row)
    ip, port = device["ip"], device["port"]

    async with httpx.AsyncClient() as client:
        result = await tasmota_command(client, ip, port, "Power%202")

    if not result["ok"]:
        await log_event(db, ip, "TOGGLE", "FAILED", result.get("error", ""))
        return ToggleResponse(
            status="FAILED",
            device_id=device_id,
            ip=ip,
            error=result.get("error"),
        )

    state = result["data"].get("POWER", "").upper()
    await log_event(db, ip, f"TOGGLE→{state}", "OK")

    return ToggleResponse(
        status="OK",
        device_id=device_id,
        ip=ip,
        state=state,
    )


# ── Schedules ─────────────────────────────────────────────────────────────────

@router.get("/schedules", response_model=list[ScheduleResponse], summary="List all schedules across devices")
async def list_schedules(db: aiosqlite.Connection = Depends(get_db)):
    cursor = await db.execute("""
        SELECT s.*, d.ip, d.name as device_name
        FROM schedules s JOIN devices d ON d.id = s.device_id
        ORDER BY s.device_id, s.id
    """)
    rows = await cursor.fetchall()
    return [dict(r) for r in rows]


@router.get("/devices/{device_id}/schedules", response_model=list[ScheduleResponse], summary="List schedules for a specific device")
async def list_device_schedules(device_id: int, db: aiosqlite.Connection = Depends(get_db)):
    cursor = await db.execute("""
        SELECT s.*, d.ip, d.name as device_name
        FROM schedules s JOIN devices d ON d.id = s.device_id
        WHERE s.device_id=? ORDER BY s.id
    """, (device_id,))
    rows = await cursor.fetchall()
    return [dict(r) for r in rows]


@router.post("/devices/{device_id}/schedules", response_model=ScheduleResponse, status_code=status.HTTP_201_CREATED, summary="Create schedule for a device")
async def create_schedule(device_id: int, payload: ScheduleCreate, db: aiosqlite.Connection = Depends(get_db)):
    dev_cur = await db.execute("SELECT * FROM devices WHERE id=?", (device_id,))
    dev_row = await dev_cur.fetchone()
    if not dev_row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")

    start_action = payload.start_action
    end_action = payload.end_action
    target_state = payload.target_state or start_action

    cur = await db.execute(
        """
        INSERT INTO schedules (device_id, label, start_time, end_time, start_action, end_action, target_state, mode, enabled)
        VALUES (?,?,?,?,?,?,?,?,?)
        """,
        (device_id, payload.label.strip(), payload.start_time, payload.end_time, start_action, end_action, target_state, payload.mode, payload.enabled),
    )
    await db.commit()
    sched_id = cur.lastrowid

    fetch_cur = await db.execute("""
        SELECT s.*, d.ip, d.name as device_name
        FROM schedules s JOIN devices d ON d.id = s.device_id
        WHERE s.id=?
    """, (sched_id,))
    row = await fetch_cur.fetchone()
    return dict(row)


@router.patch("/schedules/{schedule_id}", response_model=ScheduleResponse, summary="Update schedule details or enable/disable")
async def update_schedule(schedule_id: int, payload: ScheduleUpdate, db: aiosqlite.Connection = Depends(get_db)):
    fields = []
    vals = []
    if payload.label is not None:
        fields.append("label=?")
        vals.append(payload.label.strip())
    if payload.start_time is not None:
        fields.append("start_time=?")
        vals.append(payload.start_time)
    if payload.end_time is not None:
        fields.append("end_time=?")
        vals.append(payload.end_time)
    if payload.start_action is not None:
        fields.append("start_action=?")
        vals.append(payload.start_action)
    if payload.end_action is not None:
        fields.append("end_action=?")
        vals.append(payload.end_action)
    if payload.target_state is not None:
        fields.append("target_state=?")
        vals.append(payload.target_state)
    if payload.mode is not None:
        fields.append("mode=?")
        vals.append(payload.mode)
    if payload.enabled is not None:
        fields.append("enabled=?")
        vals.append(payload.enabled)

    if not fields:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nothing to update")

    vals.append(schedule_id)
    cur = await db.execute(f"UPDATE schedules SET {', '.join(fields)} WHERE id=?", vals)
    if cur.rowcount == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found")
    await db.commit()

    fetch_cur = await db.execute("""
        SELECT s.*, d.ip, d.name as device_name
        FROM schedules s JOIN devices d ON d.id = s.device_id
        WHERE s.id=?
    """, (schedule_id,))
    row = await fetch_cur.fetchone()
    return dict(row)


@router.delete("/schedules/{schedule_id}", summary="Delete schedule")
async def delete_schedule(schedule_id: int, db: aiosqlite.Connection = Depends(get_db)):
    cur = await db.execute("DELETE FROM schedules WHERE id=?", (schedule_id,))
    if cur.rowcount == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found")
    await db.commit()
    return {"deleted": schedule_id}


# ── Live status & SSE ─────────────────────────────────────────────────────────

async def fetch_live_status() -> list[dict]:
    async with get_db_context() as db:
        cur = await db.execute("""
            SELECT d.*, COUNT(s.id) as schedule_count
            FROM devices d
            LEFT JOIN schedules s ON s.device_id = d.id
            GROUP BY d.id ORDER BY d.id
        """)
        devices = [dict(r) for r in await cur.fetchall()]

    if not devices:
        return []

    async with httpx.AsyncClient() as client:
        async def probe(dev):
            state = await get_power_state(client, dev["ip"], dev["port"])
            return {**dev, "live_state": state}

        results = await asyncio.gather(*[probe(d) for d in devices], return_exceptions=True)
        return [r if isinstance(r, dict) else {**devices[i], "live_state": None, "error": str(r)} for i, r in enumerate(results)]


@router.get("/status", summary="Live status of all devices")
async def live_status():
    return await fetch_live_status()


@router.get("/stream", summary="Server-Sent Events (SSE) for live device updates")
async def live_stream() -> StreamingResponse:
    async def event_generator() -> AsyncGenerator[str, None]:
        while True:
            try:
                data = await fetch_live_status()
                yield f"data: {json.dumps(data)}\n\n"
            except Exception as e:
                yield f"event: error\ndata: {json.dumps({'error': str(e)})}\n\n"
            await asyncio.sleep(settings.sse_interval)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ── Event Logs & Health ───────────────────────────────────────────────────────

@router.get("/log", response_model=list[EventLogResponse], summary="Retrieve recent enforcement logs")
async def get_log(limit: int = Query(default=100, ge=1, le=500), db: aiosqlite.Connection = Depends(get_db)):
    cursor = await db.execute("SELECT * FROM event_log ORDER BY id DESC LIMIT ?", (limit,))
    rows = await cursor.fetchall()
    return [dict(r) for r in rows]


@router.get("/health", summary="Health check endpoint")
async def health():
    return {"status": "ok", "version": "0.2.0"}
