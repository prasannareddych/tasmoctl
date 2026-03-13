# Tasmota Coordinator

A resilient, state-aware power scheduler for Tasmota devices on unreliable mains power.
Runs fully offline on any device especially a Raspberry Pi or an android device with Termux. 
No internet, no Home Assistant required.

## The Problem It Solves

Standard Tasmota timers fire once at a set time. If mains power is out at that moment,
the device reboots and misses the event entirely.

This tasmoctl coordinator takes a different approach: **continuous state enforcement**. Every 30 
seconds it asks "what state *should* this device be in right now?" and corrects any 
mismatch. A device that reboots mid-schedule will be corrected within 30 seconds.

---

## Architecture

```
┌─────────────────────────────────────────────┐
│              Raspberry Pi 3B                │
│                                             │
│   coordinator.py                            │
│   ├── aiohttp web server   (port 8080)      │
│   │   ├── REST API  /api/*                  │
│   │   └── Dashboard /  (dashboard.html)     │
│   │                                         │
│   ├── enforcement_loop()                    │
│   │   └── every 30s: query all devices,     │
│   │       compare to schedule, correct if   │
│   │       needed                            │
│   │                                         │
│   └── SQLite (schedules.db)                 │
│       ├── devices                           │
│       ├── schedules                         │
│       └── event_log                         │
└────────────────────┬────────────────────────┘
                     │ HTTP /cm?cmnd=Power
        ─────────────┼─────────────
        │            │            │
   ┌────┴───┐  ┌─────┴──┐  ┌─────┴──┐
   │Tasmota │  │Tasmota │  │Tasmota │
   │  SW 1  │  │  SW 2  │  │  SW 3  │
   └────────┘  └────────┘  └────────┘
```

---

## Quick Start

### 1. Copy files to your device
```bash
cd ~
git clone https://github.com/prasannareddych/tasmoctl.git
```

### 2. Run the installer
```bash
cd ~/tasmoctl
bash install.sh
```

### 3. Open the dashboard
Navigate to `http://<host-ip>:8080` from any browser on your local network.

---

## Manual Start (no systemd)
```bash
cd ~/tasmoctl
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python coordinator.py
```

---

## How Schedules Work

Each schedule defines:
- **Start Time** — when the window opens (HH:MM)
- **End Time** — when the window closes (HH:MM)  
- **Target State** — what the device should be (`ON` or `OFF`) inside the window

**Outside the window**, the device is set to the *opposite* state.

**Overnight windows** are fully supported. A window of `22:00 → 06:00` means:
- 22:00–midnight → Target state  
- midnight–06:00 → Target state  
- 06:00–22:00    → Opposite state

**Example**: Water pump that should run 06:00–08:00 and 18:00–20:00:
- Add Schedule 1: `06:00 → 08:00`, Target = ON
- Add Schedule 2: `18:00 → 20:00`, Target = ON

**Note**: When multiple schedules exist for a device, the first enabled schedule takes 
priority. Keep schedules non-overlapping for predictable behaviour.

---

## Enforcement Logic

```python
def desired_state_for_now(start, end, target):
    now = current_time()
    inside = time_is_within_window(now, start, end)
    return target if inside else opposite(target)

async def enforce_device(device, schedules):
    desired = desired_state_for_now(...)
    current = await query_tasmota(device.ip)
    if current != desired:
        await set_tasmota(device.ip, desired)
        log_event(device.ip, "corrected", ...)
```

This runs every **30 seconds** as an asyncio background task. All enforcement events 
are written to the SQLite event log, visible in the dashboard.

---

## REST API

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/devices` | List all devices |
| POST | `/api/devices` | Add device `{name, ip, port}` |
| PATCH | `/api/devices/:id` | Update device |
| DELETE | `/api/devices/:id` | Remove device + schedules |
| GET | `/api/devices/:id/schedules` | Schedules for one device |
| POST | `/api/devices/:id/schedules` | Add schedule |
| PATCH | `/api/schedules/:id` | Update schedule (toggle enabled etc.) |
| DELETE | `/api/schedules/:id` | Remove schedule |
| GET | `/api/status` | Live Tasmota state for all devices |
| GET | `/api/log?limit=100` | Recent enforcement events |

---

## Tuning

Edit these constants at the top of `coordinator.py`:

```python
POLL_INTERVAL = 30   # seconds between enforcement sweeps
TASMOTA_TIMEOUT = aiohttp.ClientTimeout(total=5)  # per-device timeout
```

---

## Troubleshooting

**Device shows as unreachable**
- Confirm Tasmota is on the same subnet as the Pi
- Check Tasmota's web UI is accessible manually
- Verify the port (default 80)

**Schedule not enforcing**
- Ensure the schedule's **Enabled** toggle is on
- Check the Event Log tab for enforcement attempts
- Verify start/end times are in HH:MM format

**tasmoctl not starting after reboot**
```bash
sudo systemctl status tasmoctl
journalctl -u tasmoctl -n 50
```
