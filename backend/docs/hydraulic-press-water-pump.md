# Hydraulic press and water pump extensions

This extension adds two independent machine types to Green Factory. It uses the existing MQTT status contract and the same authenticated per-device topic pattern as the conveyor and furnace.

## Safety boundary

The kit is **read-only monitoring and advisory software**. It must not be wired into a press safety circuit, drive a pump contactor, operate valves, bypass a relief valve, or replace a machine's own protection. Keep the original PLC, emergency-stop circuit, relief valve, overload protection and dry-run protection in service.

- A qualified press technician must fit pressure/temperature/level sensors at approved points.
- The press `is_estop_pressed` field must come from an isolated spare contact/optocoupler. Never bridge or switch the safety circuit.
- Press `sleep` is refused while the reported state is `pressing`. `allow_sleep` defaults to `0`; enable only after the OT team verifies the exact wiring and confirms that wake only restores the hydraulic power unit and cannot initiate a stroke.
- Pump `allow_sleep` also defaults to `0`. Before enabling it, OT staff must document every downstream dependency (for example cooling or boiler feed) and confirm that stopping the pump cannot interrupt another process.
- All thresholds below are placeholders. Confirm them against the exact machine nameplate, datasheet, fluid, pump curve and site risk assessment before enabling alerts or sleep.

## 1. Hydraulic press

Machine type: `hydraulic_press`; example ID: `hydraulic_press_1`.

### Readings

| MQTT field | Unit | Source | Validation in backend |
|---|---:|---|---:|
| `pressure_bar` | bar | Pressure transmitter at an approved existing test/gauge point | 0–400 |
| `oil_temp_c` | °C | PT100/RTD in a thermowell or approved tank-wall probe | 0–120 |
| `oil_level_pct` | % | Continuous tank level probe or level switches | 0–100 |
| `power_w`, `voltage_v`, `current_a` | W, V, A | Existing non-invasive electrical measurement | max 15,000 W; 360–440 V |
| `is_product_detected` | boolean | Isolated proximity/limit-switch signal; true for one stroke event | Existing field; counts strokes |
| `is_estop_pressed` | boolean | Isolated spare safety-relay contact only | Existing field |

Use an external ADC for 4–20 mA loops. Report the **maximum pressure sampled during each second**, not a single instantaneous sample, so a short pressure peak is less likely to be missed.

### Example status payload

```json
{
  "machine_id": "hydraulic_press_1",
  "machine_type": "hydraulic_press",
  "ts": "2026-12-04T10:15:03Z",
  "state": "pressing",
  "power_w": 9000,
  "voltage_v": 400,
  "current_a": 14.43,
  "power_factor": 0.9,
  "is_product_detected": true,
  "is_estop_pressed": false,
  "pressure_bar": 260,
  "oil_temp_c": 48.5,
  "oil_level_pct": 92
}
```

The state must be `pressing`, `idle` or `eco_sleep`. The three process fields are required whenever the press is awake. Alerts are raised for pressure above `pressure_alarm_bar`, oil temperature above `oil_temp_alarm_c`, and oil level below `oil_level_min_pct`.

Default software settings: `idle_after_s=30`, `sleep_after_s=300`, `max_starts_per_hour=10`, `allow_sleep=0`, `pressure_alarm_bar=350`, `oil_temp_alarm_c=70`, `oil_level_min_pct=20`. The 70 °C oil-temperature alarm comes from the research document; the pressure and oil-level thresholds are implementation placeholders and must be replaced with press-specific values.

## 2. Water pump

Machine type: `water_pump`; example ID: `water_pump_1`.

### Readings

| MQTT field | Unit | Source | Validation in backend |
|---|---:|---|---:|
| `flow_l_min` | L/min | Clamp-on ultrasonic meter or inline electromagnetic meter | 0–1000; required while awake |
| `pressure_bar` | bar | Discharge pressure transmitter at an existing gauge port | 0–16; required while awake |
| `vibration_mm_s` | mm/s | RMS velocity vibration transmitter on bearing housing (optional) | 0–50 |
| `power_w`, `voltage_v`, `current_a` | W, V, A | Existing non-invasive electrical measurement | max 5,500 W; 360–440 V |

A clamp-on flow meter avoids cutting the pipe, but follow its installation manual and straight-run requirements. A 4–20 mA vibration transmitter keeps the kit simpler than a raw accelerometer. Use an external ADC for analogue loops. Source-tank level is a useful independent dry-run signal but is **not implemented** in this extension.

### Example status payload

```json
{
  "machine_id": "water_pump_1",
  "machine_type": "water_pump",
  "ts": "2026-12-04T10:15:03Z",
  "state": "running",
  "power_w": 3200,
  "voltage_v": 400,
  "current_a": 5.13,
  "power_factor": 0.9,
  "is_product_detected": false,
  "is_estop_pressed": false,
  "flow_l_min": 55,
  "pressure_bar": 6,
  "vibration_mm_s": 2.1
}
```

The state must be `running`, `idle` or `eco_sleep`. Flow and pressure are required while awake. Vibration is optional; missing vibration is shown as unavailable, not interpreted as healthy. Alerts cover sustained low flow (dry-run indicator), discharge pressure above the configured maximum (blocked-discharge indicator) or below its configured minimum (open-discharge indicator), and vibration above its threshold.

Default software settings: `idle_after_s=30`, `sleep_after_s=300`, `max_starts_per_hour=10`, `allow_sleep=0`, `min_flow_l_min=20`, `min_pressure_bar=0.5`, `max_pressure_bar=10`, `vibration_alarm_mm_s=4.5`, `dry_run_after_s=10`. These match the research paper's proposed placeholders where specified; `min_pressure_bar=0.5` is an additional implementation placeholder for low-discharge-pressure detection. Validate all values against the actual pump datasheet and installation. The 4.5 mm/s vibration threshold is not universal and may not apply to a small pump outside the cited ISO machine group.

## 3. Backend, database and dashboard integration

The extension changes these existing files:

- `core/models.py`: accepts the new machine types, validates machine states and process readings, rejects missing required values and invalid pump pressure.
- `core/config.py`: adds per-type state, electrical limits and default settings.
- `core/alerts.py`: adds process alerts and the pump low-flow delay.
- `core/database.py` and `schema.sql`: store process telemetry and migrate existing SQLite databases.
- `core/commands.py`: blocks sleep by default; checks press state and per-hour starts.
- `routes/machines.py`: validates manager setting changes.
- `dashboard/src/lib/pages/MachinePage.svelte`: displays the new live readings.
- `dashboard/src/lib/data/machines.js` and `MachineCard.svelte`: state labels and card icons.
- `simulator/process_machines.py`: two test simulators.

Process telemetry is stored in the per-second `readings` table. The existing seven-day cleanup still aggregates energy/state only; long-term oil/pressure/flow/vibration trends are not retained in the minute table. Energy-per-stroke is not calculated separately yet, and energy per cubic metre is not implemented.

## 4. Device and broker setup

Create a unique Mosquitto account for each device (the username must match its `machine_id`):

```bash
mosquitto_passwd mosquitto/passwd hydraulic_press_1
mosquitto_passwd mosquitto/passwd water_pump_1
chmod 600 mosquitto/passwd mosquitto/acl
```

Add the matching simulator credentials to your local `.env` when using the simulator:

```text
MQTT_PASSWORD_HYDRAULIC_PRESS_1=...
MQTT_PASSWORD_WATER_PUMP_1=...
```

The existing ACL uses `%u` in the device topic pattern, so each account can publish only to its own status/online topics and read its own command/config topics. FastAPI retains its existing read-all / publish-command-and-config permissions.

To simulate the new devices alongside the existing ones:

```bash
python -m simulator --hydraulic-press hydraulic_press_1 --water-pump water_pump_1
```

You can omit either option. The simulator is not a substitute for testing on real industrial equipment.

## 5. Enabling sleep safely

Sleep is intentionally disabled for both new machine types by default. After OT approval, a manager can enable it through the authenticated settings endpoint:

```http
PUT /machines/hydraulic_press_1/settings
Content-Type: application/json

{"allow_sleep": 1}
```

or:

```http
PUT /machines/water_pump_1/settings
Content-Type: application/json

{"allow_sleep": 1}
```

The change is audit-logged and published as retained machine configuration. Restrict access to wake/command endpoints at the OT firewall, VPN or trusted reverse proxy. Do not use an unverified `request.client.host` or arbitrary `X-Forwarded-For` value as the network security boundary; behind a reverse proxy, the application may see the proxy address instead of the original client. Do not enable sleep merely to test the dashboard. For a real press, verify that the sleep/wake circuit cannot initiate a stroke. For a real pump, verify process dependencies and valve/source conditions first.
