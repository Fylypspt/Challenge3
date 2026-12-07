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

Then start the dashboard (see `dashboard/README.md`) and log in. To try all endpoints at http://localhost:8000/docs, start FastAPI with `SHOW_API_DOCS=1 fastapi dev main.py`. On the Raspberry Pi the docs stay off.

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

Products arrive in steady stretches with a short or a long pause in between, so the conveyor goes `active`, `idle` and `eco_sleep` by itself and the AI sleep advice shows up now and then during the long pauses, and the furnace goes between `baking` and `hot_idle`. Type a command and press Enter to test the alerts and states:

| Command | What happens |
|---|---|
| `estop conveyor`, `estop furnace` | Press or release the emergency stop |
| `jam` | A product gets stuck on the conveyor (jam alert after 10 s), again to free it |
| `hot` | Zone 2 of the furnace goes 15 °C over the setpoint, again to fix it |
| `offline conveyor`, `offline furnace` | The machine stops sending, again to bring it back |
| `sleep <machine>`, `wake <machine>` | Like the dashboard button, but without the audit log |
| `busy`, `quiet`, `auto` | More products, fewer products, or the normal mix |
| `scenarios` | Turn random scenarios on or off |
| `status`, `help`, `quit` | Show the states, show the commands, stop |

**Random scenarios.** Start with `python -m simulator --scenarios` (or type `scenarios`) and every 2 to 10 minutes something happens by itself: busy or quiet traffic, a jam, a hot furnace zone, the furnace put to standby, an emergency stop or a machine going offline. One thing at a time, and it ends by itself. Handy to leave running for hours.

Stop the simulator when the real ESP32s are connected, they use the same usernames.

## Months of history

The live simulator only makes data from now on. To fill the history page, the KPIs and the storage test, `simulator/history.py` writes months of made up data straight into the database. Stop FastAPI first.

```bash
python -m simulator.history --days 90
```

- Every day gets a scenario: normal, busy, quiet, one shift, saturday or closed (Sundays are always closed).
- Random incidents with alerts: jams, emergency stops, a furnace zone that gets too hot, a machine offline, a power cut.
- The first 21 days run without eco sleep (`--baseline-days`), like the factory before Green Factory, so the history shows the waste go down.
- The last 7 days are one row per second, older days one row per minute per state, the same as real data after the nightly cleanup.
- `--list` prints every day with its scenario and incidents. `--seed` gives the same history every time.
- It stops when there is already data in that period. `--replace` removes it after making a backup next to the database.

## Clean data

`core/models.py` checks every status message before it is saved, with the limits from `core/config.py`. A message is skipped when:

- a field is missing, has the wrong type, or is not a real number (NaN, infinity)
- `machine_id` has odd characters or doesn't match the topic
- `state` is not a state of that machine type
- the time is more than 60 s in the future or more than 1 hour old
- power is negative or more than the machine can use (200 W conveyor, 5000 W furnace)
- voltage is more than 10% away from 12 V (conveyor) or 400 V (furnace)
- a zone temperature is outside 0 to 500 °C, or the setpoint outside 0 to 400 °C
- the machine already sent a message with the same time or a later one (repeated or out of order)

`GET /data-quality` shows how many messages were saved and skipped since FastAPI started, and why.

Run the tests from the backend folder:

```bash
python -m unittest discover tests -v
```

## Storage

How much the Raspberry Pi can store and how it was measured: [docs/storage-measurement.md](docs/storage-measurement.md). Measure it again with:

```bash
python -m tools.measure_storage
```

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

Everything except `/health` and `/login` needs a login. With `SHOW_API_DOCS=1` they are all described and can be tried at `/docs`.

`/health` answers 503 when something is wrong: no connection to Mosquitto, or an error in the MQTT listener with no message saved since (for example a locked database or a full SD card). `problems` says what. The listener keeps running after such an error.

Sleep is refused when the belt already used up its starts for the hour.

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
| `GET /data-quality` | logged in | Saved and skipped status messages, and why |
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
│   ├── data_quality.py    counts saved and skipped messages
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
│   └── history.py         months of made up history
├── tests/             checks for the clean data rules
├── tools/             measure_storage.py
├── docs/              storage-measurement.md
├── mosquitto/         broker config and ACL (passwd is not in Git)
└── deploy/            files for the Raspberry Pi
```

## On the Raspberry Pi

Tested on a Raspberry Pi 4 (8 GB) with Raspberry Pi OS Lite 64-bit (Debian 13). Mosquitto and FastAPI start by themselves at boot, and FastAPI also serves the built dashboard on port 8000.

**1. Prepare the SD card.** In Raspberry Pi Imager pick Raspberry Pi OS Lite (64-bit). In the settings set the hostname (`greenfactory`), a username and password, the Wi-Fi, country `NL`, time zone `Europe/Amsterdam`, and turn on SSH.

**2. Copy the code.** Build the dashboard on your laptop and copy both folders, without `.venv`, `node_modules`, `.env` and the database:

```bash
cd dashboard && npm run build && cd ..
tar --exclude=.venv --exclude=node_modules --exclude=.env --exclude='*.db*' --exclude=mosquitto/passwd -czf - backend dashboard | ssh hugo@greenfactory.local 'mkdir -p ~/Challenge3 && tar -xzf - -C ~/Challenge3'
```

**3. Run the setup script on the Raspberry Pi.** It installs Mosquitto and the Python packages, makes new passwords in `.env` (not the ones from your laptop), sets up Mosquitto and starts FastAPI as a service:

```bash
sudo bash ~/Challenge3/backend/deploy/setup-pi.sh
```

The database starts empty. Make a login with `python create_user.py` (in the backend folder, with `.venv` active), or copy a database from your laptop while FastAPI is stopped (`sudo systemctl stop greenfactory`).

**Update it later.** Build the dashboard (`npm run build` in `dashboard`) and run `deploy/update_pi.py` on your laptop. It makes a backup of the database and the old code in `~/gf-backups` on the Pi, copies the new code, installs the Python packages, adds the Mosquitto users of the Roblox simulation and restarts FastAPI. sudo asks for the password of the Pi user.

**4. Reach it from anywhere (optional).** `deploy/setup-tailscale.sh` installs Tailscale and prints a login link. After that the dashboard is at `http://greenfactory:8000` for every device in your Tailscale network. The ESP32s can't use Tailscale; they connect to the Raspberry Pi over the local Wi-Fi on port 8883 with TLS. Port 1883 only listens on the Pi itself, for FastAPI.

**Time.** The Raspberry Pi 4 has no clock battery and sets its time from the internet at boot. The setup script installs chrony, so the Pi is also the time server for the ESP32s (`deploy/chrony-greenfactory.conf`). The ESP32s ask the Pi for the time (`configTime(0, 0, "10.42.0.1")`), so the Pi and the ESP32s always agree and the messages are accepted, also without internet. After a power cut without internet the Pi starts from the last time it saved, so the times in the database can be off until the internet is back. A clock module (RTC) with a battery fixes that.
