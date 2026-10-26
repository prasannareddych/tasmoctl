import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import settings
from app.core.database import init_db
from app.main import app


@pytest.fixture
async def client(tmp_path):
    test_db = str(tmp_path / "test_schedules.db")
    settings.db_path = test_db
    await init_db(test_db)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


@pytest.mark.asyncio
async def test_health(client):
    res = await client.get("/api/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "version": "0.2.0"}


@pytest.mark.asyncio
async def test_device_and_schedule_crud(client):
    # 1. Add device
    dev_res = await client.post("/api/devices", json={"name": "Test Lamp", "ip": "192.168.1.50", "port": 80})
    assert dev_res.status_code == 201
    device = dev_res.json()
    assert device["ip"] == "192.168.1.50"
    dev_id = device["id"]

    # Duplicate IP should fail
    dup_res = await client.post("/api/devices", json={"name": "Duplicate", "ip": "192.168.1.50"})
    assert dup_res.status_code == 409

    # 2. List devices
    list_res = await client.get("/api/devices")
    assert list_res.status_code == 200
    devices = list_res.json()
    assert len(devices) == 1

    # 3. Add schedule for device
    sched_res = await client.post(
        f"/api/devices/{dev_id}/schedules",
        json={
            "label": "Evening Rule",
            "start_time": "18:00",
            "end_time": "22:00",
            "target_state": "ON",
            "enabled": 1,
        },
    )
    assert sched_res.status_code == 201
    sched = sched_res.json()
    assert sched["label"] == "Evening Rule"
    sched_id = sched["id"]

    # 4. Update schedule
    update_sched = await client.patch(f"/api/schedules/{sched_id}", json={"enabled": 0})
    assert update_sched.status_code == 200
    assert update_sched.json()["enabled"] == 0

    # 5. List schedules
    all_scheds = await client.get("/api/schedules")
    assert all_scheds.status_code == 200
    assert len(all_scheds.json()) == 1

    # 6. Delete schedule
    del_sched = await client.delete(f"/api/schedules/{sched_id}")
    assert del_sched.status_code == 200

    # 7. Delete device
    del_dev = await client.delete(f"/api/devices/{dev_id}")
    assert del_dev.status_code == 200
