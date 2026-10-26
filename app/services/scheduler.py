import asyncio
import logging
from datetime import datetime, time
from typing import Any
import httpx

from app.core.config import settings
from app.core.database import get_db_context
from app.services.tasmota import (
    get_power_state,
    is_time_inside_window,
    log_event,
    set_power_state,
)

log = logging.getLogger("tasmoctl.scheduler")


class StateEnforcer:
    def __init__(self):
        self._task: asyncio.Task | None = None
        self._running = False
        self._client: httpx.AsyncClient | None = None
        # Tracks last known inside/outside status per schedule ID
        self._sched_state: dict[int, bool] = {}

    async def _apply_state(self, client: httpx.AsyncClient, ip: str, port: int, target_state: str, action_desc: str):
        if target_state == "NOTHING":
            log.debug("[%s] Action is NOTHING — skipping", ip)
            return

        current = await get_power_state(client, ip, port)
        async with get_db_context() as db:
            if current is None:
                log.warning("[%s] Unreachable during %s", ip, action_desc)
                await log_event(db, ip, action_desc, "UNREACHABLE")
                return

            if current == target_state:
                log.debug("[%s] Already %s — no command needed", ip, target_state)
                return

            log.info("[%s] Applying %s: target=%s (was %s)", ip, action_desc, target_state, current)
            ok = await set_power_state(client, ip, port, target_state)
            status = "OK" if ok else "FAILED"
            await log_event(db, ip, action_desc, status, f"was {current}")

    async def process_schedule(
        self,
        client: httpx.AsyncClient,
        device: dict[str, Any],
        sched: dict[str, Any],
        now: time,
    ):
        sched_id = sched["id"]
        ip, port = device["ip"], device["port"]
        mode = sched.get("mode", "set_and_forget")

        # Resolve start and end actions (with fallback to target_state for older records)
        start_act = sched.get("start_action") or sched.get("target_state") or "ON"
        end_act = sched.get("end_action") or ("OFF" if start_act == "ON" else "ON")

        inside_now = is_time_inside_window(sched["start_time"], sched["end_time"], now)
        was_inside = self._sched_state.get(sched_id)

        # ── Mode A: Set and Forget ──────────────────────────────────────────
        # Triggers state change ONLY at start and end transitions.
        # Inside the window or outside the window, does NOT enforce — allowing full manual user control.
        if mode == "set_and_forget":
            if was_inside is None:
                # Cold start: if currently inside window, apply start action once
                self._sched_state[sched_id] = inside_now
                if inside_now and start_act != "NOTHING":
                    await self._apply_state(client, ip, port, start_act, f"START→{start_act} (Set&Forget)")
                return

            if not was_inside and inside_now:
                # Transition: window just started!
                self._sched_state[sched_id] = True
                if start_act != "NOTHING":
                    await self._apply_state(client, ip, port, start_act, f"START→{start_act} (Set&Forget)")
            elif was_inside and not inside_now:
                # Transition: window just ended!
                self._sched_state[sched_id] = False
                if end_act != "NOTHING":
                    await self._apply_state(client, ip, port, end_act, f"END→{end_act} (Set&Forget)")

        # ── Mode B: Strict Enforce ──────────────────────────────────────────
        # Continuously re-checks and forces target state every sweep during the window.
        elif mode == "strict_enforce":
            self._sched_state[sched_id] = inside_now
            if inside_now:
                if start_act != "NOTHING":
                    await self._apply_state(client, ip, port, start_act, f"ENFORCE→{start_act}")
            elif was_inside:
                if end_act != "NOTHING":
                    await self._apply_state(client, ip, port, end_act, f"WINDOW_END→{end_act}")

    async def enforce_device(self, client: httpx.AsyncClient, device: dict[str, Any], schedules: list[dict[str, Any]], now: time):
        active_scheds = [s for s in schedules if s.get("enabled", 1)]
        if not active_scheds:
            return

        for sched in active_scheds:
            await self.process_schedule(client, device, sched, now)

    async def run_sweep(self):
        """Run a single check sweep across all registered devices."""
        now = datetime.now().time().replace(second=0, microsecond=0)
        async with get_db_context() as db:
            cursor = await db.execute("SELECT * FROM devices")
            devices = [dict(row) for row in await cursor.fetchall()]

            if not devices:
                return

            tasks = []
            for device in devices:
                sched_cur = await db.execute(
                    "SELECT * FROM schedules WHERE device_id=? ORDER BY id",
                    (device["id"],),
                )
                scheds = [dict(row) for row in await sched_cur.fetchall()]
                tasks.append(self.enforce_device(self._client, device, scheds, now))

            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)

    async def _loop(self):
        log.info("Scheduler loop active (mode support: set_and_forget & strict_enforce)")
        limits = httpx.Limits(max_connections=20, max_keepalive_connections=10)
        async with httpx.AsyncClient(limits=limits) as client:
            self._client = client
            while self._running:
                try:
                    await self.run_sweep()
                except asyncio.CancelledError:
                    break
                except Exception as exc:
                    log.exception("Error in scheduler loop: %s", exc)

                try:
                    await asyncio.sleep(settings.poll_interval)
                except asyncio.CancelledError:
                    break

    def start(self):
        if not self._running:
            self._running = True
            self._task = asyncio.create_task(self._loop())

    async def stop(self):
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass


enforcer = StateEnforcer()
