from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
import aiosqlite

from app.core.config import settings


async def init_db(db_path: str | None = None) -> None:
    path = db_path or settings.db_path
    
    # Ensure directory exists if DB path is in a nested dir
    dir_path = Path(path).parent
    if dir_path and str(dir_path) != ".":
        dir_path.mkdir(parents=True, exist_ok=True)

    async with aiosqlite.connect(path) as db:
        await db.execute("PRAGMA journal_mode=WAL;")
        await db.execute("PRAGMA foreign_keys=ON;")
        await db.executescript("""
            CREATE TABLE IF NOT EXISTS devices (
                id      INTEGER PRIMARY KEY AUTOINCREMENT,
                name    TEXT    NOT NULL DEFAULT '',
                ip      TEXT    NOT NULL UNIQUE,
                port    INTEGER NOT NULL DEFAULT 80
            );

            CREATE TABLE IF NOT EXISTS schedules (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id    INTEGER NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
                label        TEXT    NOT NULL DEFAULT '',
                start_time   TEXT    NOT NULL,   -- 'HH:MM'
                end_time     TEXT    NOT NULL,   -- 'HH:MM'
                start_action TEXT    NOT NULL DEFAULT 'ON',   -- 'ON' | 'OFF' | 'NOTHING'
                end_action   TEXT    NOT NULL DEFAULT 'OFF',  -- 'ON' | 'OFF' | 'NOTHING'
                target_state TEXT    NOT NULL DEFAULT 'ON',   -- Backwards-compat
                mode         TEXT    NOT NULL DEFAULT 'set_and_forget', -- 'set_and_forget' | 'strict_enforce'
                enabled      INTEGER NOT NULL DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS event_log (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                ts          TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
                device_ip   TEXT    NOT NULL,
                action      TEXT    NOT NULL,
                result      TEXT    NOT NULL,
                detail      TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_schedules_device_id ON schedules(device_id);
            CREATE INDEX IF NOT EXISTS idx_event_log_device_ip ON event_log(device_ip);
        """)

        # Migration: ensure mode, start_action, end_action columns exist
        table_info = await db.execute("PRAGMA table_info(schedules)")
        columns = [row[1] for row in await table_info.fetchall()]
        if "mode" not in columns:
            await db.execute("ALTER TABLE schedules ADD COLUMN mode TEXT NOT NULL DEFAULT 'set_and_forget'")
        if "start_action" not in columns:
            await db.execute("ALTER TABLE schedules ADD COLUMN start_action TEXT NOT NULL DEFAULT 'ON'")
        if "end_action" not in columns:
            await db.execute("ALTER TABLE schedules ADD COLUMN end_action TEXT NOT NULL DEFAULT 'OFF'")

        await db.commit()


@asynccontextmanager
async def get_db_context(db_path: str | None = None) -> AsyncGenerator[aiosqlite.Connection, None]:
    path = db_path or settings.db_path
    conn = await aiosqlite.connect(path)
    conn.row_factory = aiosqlite.Row
    await conn.execute("PRAGMA foreign_keys=ON;")
    try:
        yield conn
    finally:
        await conn.close()


async def get_db() -> AsyncGenerator[aiosqlite.Connection, None]:
    async with get_db_context() as conn:
        yield conn
