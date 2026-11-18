# Green Factory backend

The part of Green Factory that runs on the Raspberry Pi. The ESP32s on the conveyor belt and the furnace send their status every second over MQTT. Mosquitto passes the messages to FastAPI, which checks them, calculates energy, cost, CO₂ and waste, saves everything in SQLite and streams it live to the dashboard.

```
ESP32s ──MQTT──▶ Mosquitto ──▶ FastAPI ──▶ SQLite
                     ▲            │
                     └─commands───┤
                                  └──SSE──▶ dashboard
```

## What you need

- Python 3.10 or newer
- Mosquitto 2 (`brew install mosquitto` on a Mac, `sudo apt install mosquitto mosquitto-clients` on the Pi)
- SQLite (already on a Mac and on Raspberry Pi OS)

## Set up on your own computer

Run every command from the backend folder (Challenge3/backend).

**1. Get the code and the Python packages**

```bash
git clone https://github.com/Fylypspt/Challenge3.git
cd Challenge3/backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

**2. Make the Mosquitto users.** One for FastAPI and one per machine. A machine's username must be its `machine_id`, because the ACL uses it. Use `-c` only for the first user, it overwrites the file.

```bash
mosquitto_passwd -c mosquitto/passwd fastapi
mosquitto_passwd mosquitto/passwd conveyor_1
mosquitto_passwd mosquitto/passwd furnace_1
chmod 600 mosquitto/passwd mosquitto/acl
```

**3. Make your `.env`**

```bash
cp .env.example .env
```

Fill in the password of the `fastapi` user and a long random `JWT_SECRET` (the file says how).

**4. Start Mosquitto** (keep this terminal open)

```bash
mosquitto -c mosquitto/mosquitto.conf -v
```

**5. Start FastAPI** (in a second terminal)

```bash
source .venv/bin/activate
set -a; source .env; set +a
fastapi dev main.py
```

**6. Make your first user**

```bash
python create_user.py
```

Then open http://localhost:8000/static/live-test.html and log in. All endpoints can be tried at http://localhost:8000/docs.

## Test data without the ESP32s

The simulator pretends to be `conveyor_1` and `furnace_1`. It logs in to Mosquitto with their own usernames and sends the same status message as the real machines every second, so FastAPI and the dashboard can't tell the difference. It also follows sleep and wake commands and the settings FastAPI sends.

**1. Give the simulated machines a password.** Put the passwords you used in step 2 in your `.env`:

```text
MQTT_PASSWORD_CONVEYOR_1=...
MQTT_PASSWORD_FURNACE_1=...
```

**2. Start it** (in a third terminal, while Mosquitto and FastAPI run)

```bash
source .venv/bin/activate
set -a; source .env; set +a
python -m simulator
```

Products arrive in busy stretches with quiet gaps in between, so the conveyor goes `active`, `idle` and `eco_sleep` by itself, and the furnace goes between `baking` and `hot_idle`. Type a command and press Enter to test the alerts and states:

| Command | What happens |
|---|---|
| `estop conveyor`, `estop furnace` | Press or release the emergency stop |
| `jam` | A product gets stuck on the conveyor (jam alert after 10 s), again to free it |
| `hot` | Zone 2 of the furnace goes 15 °C over the setpoint, again to fix it |
| `offline conveyor`, `offline furnace` | The machine stops sending, again to bring it back |
| `sleep <machine>`, `wake <machine>` | Like the dashboard button, but without the audit log |
| `busy`, `quiet`, `auto` | More products, fewer products, or the normal mix |
| `status`, `help`, `quit` | Show the states, show the commands, stop |

Stop the simulator when the real ESP32s are connected, they use the same usernames.

## The MQTT contract with the ESP32s

| Topic | Who sends | Who reads | QoS | Retained | Payload |
|---|---|---|---|---|---|
| `factory/<machine_id>/status` | ESP32, every second | FastAPI | 0 | no | The status message below |
| `factory/<machine_id>/online` | ESP32: `online` when it connects, `offline` as its last will | FastAPI | 1 | yes | `online` or `offline` |
| `factory/<machine_id>/command` | FastAPI | ESP32 | 1 | no | `{"action": "sleep"}` or `{"action": "wake"}` |
| `factory/<machine_id>/config` | FastAPI | ESP32 | 1 | yes | The machine's settings, see below |

**Status message.** Times in UTC. Wrong messages are skipped, and the FastAPI log says which field is wrong.

```json
{
  "machine_id": "conveyor_1",
  "machine_type": "conveyor",
  "ts": "2026-11-09T10:15:03Z",
  "state": "idle",
  "power_w": 18.4,
  "voltage_v": 12.1,
  "current_a": 1.52,
  "power_factor": 1.0,
  "is_product_detected": false,
  "is_estop_pressed": false,
  "belt_speed_pct": 60
}
```

The furnace sends `zone_temps_c`, `setpoint_c` and `recipe` instead of `belt_speed_pct`.

**States.** Waste is counted in `idle` and `hot_idle`. After a sleep command FastAPI waits up to 5 seconds for `eco_sleep` (conveyor) or `standby` (furnace), otherwise the audit log says "Not confirmed after 5 s". The temperature alert is only checked in `baking` and `hot_idle`.

**Config message (proposal, agree with the ESP32 team).** Sent when a manager changes a setting, and when FastAPI starts.

```json
{"idle_after_s": 10, "sleep_after_s": 30, "max_starts_per_hour": 6, "jam_after_s": 10}
```

For the furnace: `standby_after_s`, `standby_temp_c` and `temp_alarm_margin_c`. The defaults for `max_starts_per_hour`, `standby_after_s` and `standby_temp_c` are example values, they are in `core/config.py`.

## Endpoints

Everything except `/health` and `/login` needs a login. All of them are described and can be tried at `/docs`.

| Endpoint | Who | What |
|---|---|---|
| `POST /login`, `POST /logout`, `GET /me` | everyone | Log in with a cookie, log out, who am I |
| `GET /stream` | logged in | Live data (SSE). Normal events are statuses, events called `alert` are alerts |
| `GET /machines` | logged in | All machines with their latest status |
| `GET /machines/{id}/today` | logged in | Detail page: energy, cost, CO₂, waste, saved energy, time per state, products, starts, zone temperatures |
| `GET /machines/{id}/recent?minutes=10` | logged in | Power of the last minutes for the live chart |
| `POST /machines/{id}/command` | operator, manager | `{"action": "sleep"}` or `"wake"` |
| `GET /machines/{id}/settings` | logged in | Timers and limits of one machine |
| `PUT /machines/{id}/settings` | manager | Change them, also sent to the machine |
| `GET /today` | logged in | Today's totals per machine |
| `GET /history?start=2026-11-01&end=2026-11-16&group=day` | logged in | Per hour, day or month. Optional `machine_id` |
| `GET /history.csv?...` | logged in | The same as a CSV file |
| `GET /savings` | logged in | Expected savings per year |
| `GET /settings`, `PUT /settings` | logged in, manager | Electricity price and CO₂ factor |
| `GET /alerts?open_only=true` | logged in | Alerts: emergency stop, temperature, offline, jam |
| `GET /audit-log` | manager | Who pressed or changed what, and when |

## Project structure

```
backend/
├── main.py            starts FastAPI and the background tasks
├── create_user.py     makes a dashboard user
├── schema.sql         all database tables
├── core/              the logic
│   ├── config.py          all fixed numbers and defaults
│   ├── models.py          what a correct status message looks like
│   ├── mqtt_listener.py   receives messages from Mosquitto
│   ├── energy.py          energy per message
│   ├── database.py        SQLite connection, readings, users, audit log
│   ├── reports.py         today, history, detail data, savings
│   ├── live.py            latest status per machine, offline detection
│   ├── broadcast.py       sends updates to every open dashboard
│   ├── alerts.py          opens and solves alerts
│   ├── settings.py        settings saved by a manager
│   ├── machine_config.py  sends settings to the machines
│   ├── auth.py            log in, cookie, roles
│   ├── commands.py        sleep and wake checks and confirmation
│   └── cleanup.py         nightly cleanup of old per second data
├── routes/            the endpoints the dashboard calls
├── simulator/         fake conveyor and furnace for testing without ESP32s
├── static/            temporary test page
├── mosquitto/         broker config and ACL (passwd is not in Git)
└── deploy/            files for the Raspberry Pi
```

## On the Raspberry Pi

Not tested yet. The files are in `deploy/`: `mosquitto-pi.conf` for Mosquitto and `greenfactory.service` to start FastAPI at boot. Each file says how to install it. Make new passwords on the Pi, don't copy the ones from your laptop.
