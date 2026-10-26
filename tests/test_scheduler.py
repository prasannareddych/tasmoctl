from datetime import time
import pytest
from app.services.scheduler import StateEnforcer


@pytest.mark.asyncio
async def test_start_action_end_action_set_and_forget():
    enforcer = StateEnforcer()
    actions = []

    async def mock_apply(client, ip, port, target_state, action_desc):
        actions.append((target_state, action_desc))

    enforcer._apply_state = mock_apply

    device = {"id": 1, "ip": "10.0.0.1", "port": 80}
    sched = {
        "id": 15,
        "start_time": "18:00",
        "end_time": "22:00",
        "start_action": "ON",
        "end_action": "OFF",
        "mode": "set_and_forget",
        "enabled": 1,
    }

    # 1. Before 18:00 (17:59) -> outside
    await enforcer.process_schedule(None, device, sched, time(17, 59))
    assert actions == []
    assert enforcer._sched_state[15] is False

    # 2. At 18:00 -> triggers start_action (ON)
    await enforcer.process_schedule(None, device, sched, time(18, 0))
    assert len(actions) == 1
    assert actions[-1] == ("ON", "START→ON (Set&Forget)")

    # 3. Inside window (20:00) -> does not trigger again
    await enforcer.process_schedule(None, device, sched, time(20, 0))
    assert len(actions) == 1

    # 4. At 22:00 -> triggers end_action (OFF)
    await enforcer.process_schedule(None, device, sched, time(22, 0))
    assert len(actions) == 2
    assert actions[-1] == ("OFF", "END→OFF (Set&Forget)")


@pytest.mark.asyncio
async def test_end_action_nothing():
    enforcer = StateEnforcer()
    actions = []

    async def mock_apply(client, ip, port, target_state, action_desc):
        actions.append((target_state, action_desc))

    enforcer._apply_state = mock_apply

    device = {"id": 1, "ip": "10.0.0.1", "port": 80}
    # User wants it to turn ON at 07:00, but NEVER turn it off automatically (NOTHING)
    sched = {
        "id": 20,
        "start_time": "07:00",
        "end_time": "08:00",
        "start_action": "ON",
        "end_action": "NOTHING",
        "mode": "set_and_forget",
        "enabled": 1,
    }

    await enforcer.process_schedule(None, device, sched, time(6, 59))
    assert actions == []

    await enforcer.process_schedule(None, device, sched, time(7, 0))
    assert len(actions) == 1
    assert actions[-1] == ("ON", "START→ON (Set&Forget)")

    # At 08:00, end_action is NOTHING, so no action sent
    await enforcer.process_schedule(None, device, sched, time(8, 0))
    assert len(actions) == 1
