import argparse
import json
import os
import random
import sys
import threading
import time

import paho.mqtt.client as mqtt

from simulator.machines import Conveyor, Furnace, Machine
from simulator.process_machines import HydraulicPress, WaterPump

HELP = """Commands (type one and press Enter):
  estop conveyor | estop furnace   press or release the emergency stop
  jam                              a product gets stuck on the conveyor, again to free it
  hot                              zone 2 of the furnace gets too hot, again to fix it
  offline conveyor | offline furnace   the machine stops sending, again to bring it back
  sleep <machine> | wake <machine>     the same as the button on the dashboard
  busy | quiet | auto              how many products arrive
  scenarios                        turn random scenarios on or off
  status                           show what every machine is doing
  quit                             stop the simulator"""

# What happens by itself when scenarios are on: start command, end command, shortest and longest seconds, how often
SCENARIOS = [
    ("busy", "auto", 300, 1200, 4),
    ("quiet", "auto", 300, 1200, 4),
    ("jam", "jam", 30, 180, 2),
    ("hot", "hot", 120, 400, 2),
    ("sleep furnace", "wake furnace", 120, 600, 2),
    ("estop conveyor", "estop conveyor", 20, 120, 1),
    ("estop furnace", "estop furnace", 20, 120, 1),
    ("offline conveyor", "offline conveyor", 15, 90, 1),
    ("offline furnace", "offline furnace", 15, 90, 1),
]
SCENARIO_WAIT_S = (120, 600)
NEEDS_MACHINE = {"jam": "conveyor", "hot": "furnace"}


def password_for(machine_id: str) -> str:
    name = f"MQTT_PASSWORD_{machine_id.upper()}"
    password = os.environ.get(name)
    if not password:
        sys.exit(f"{name} is missing. Add it to your .env and load it with: set -a; source .env; set +a")
    return password


def connect(machine: Machine, host: str, port: int, cafile: str | None = None) -> mqtt.Client:
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"simulator-{machine.machine_id}")
    client.username_pw_set(machine.machine_id, password_for(machine.machine_id))
    if cafile:
        client.tls_set(ca_certs=cafile)
    online_topic = f"factory/{machine.machine_id}/online"
    # Mosquitto sends this for us when the connection drops without saying goodbye, like a real ESP32
    client.will_set(online_topic, "offline", qos=1, retain=True)

    def on_connect(client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            print(f"{machine.machine_id}: Mosquitto refused the connection ({reason_code}). Check the password in .env")
            return
        client.subscribe(f"factory/{machine.machine_id}/command", qos=1)
        client.subscribe(f"factory/{machine.machine_id}/config", qos=1)
        client.publish(online_topic, "online", qos=1, retain=True)
        print(f"{machine.machine_id}: connected")

    def on_message(client, userdata, message):
        try:
            payload = json.loads(message.payload)
        except json.JSONDecodeError:
            print(f"{machine.machine_id}: skipped a message that is not JSON on {message.topic}")
            return
        if message.topic.endswith("/command"):
            action = payload.get("action")
            machine.handle_command(action)
            print(f"{machine.machine_id}: got command {action}")
        elif message.topic.endswith("/config"):
            machine.apply_config(payload)
            print(f"{machine.machine_id}: got settings {payload}")

    client.on_connect = on_connect
    client.on_message = on_message
    try:
        client.connect(host, port)
    except OSError as error:
        sys.exit(f"Can't reach Mosquitto on {host}:{port} ({error}). Is it running?")
    client.loop_start()
    return client


def toggle_offline(machine: Machine, client: mqtt.Client) -> None:
    machine.is_offline = not machine.is_offline
    topic = f"factory/{machine.machine_id}/online"
    client.publish(topic, "offline" if machine.is_offline else "online", qos=1, retain=True)
    print(f"{machine.machine_id}: {'offline' if machine.is_offline else 'back online'}")


def handle_input(line: str, machines: dict[str, Machine], clients: dict[str, mqtt.Client]) -> bool:
    words = line.strip().lower().split()
    if not words:
        return True
    command, target = words[0], (words[1] if len(words) > 1 else "")
    by_type = {machine.machine_type: machine for machine in machines.values()}
    machine = by_type.get(target) or machines.get(target)
    conveyor = by_type.get("conveyor")
    furnace = by_type.get("furnace")

    if command == "quit":
        return False
    if command == "help":
        print(HELP)
    elif command == "status":
        for each in machines.values():
            extra = " (emergency stop)" if each.is_estop_pressed else ""
            extra += " (offline)" if each.is_offline else ""
            print(f"  {each.machine_id}: {each.state}{extra}")
    elif command == "estop" and machine:
        machine.is_estop_pressed = not machine.is_estop_pressed
        print(f"{machine.machine_id}: emergency stop {'pressed' if machine.is_estop_pressed else 'released'}")
    elif command == "jam" and conveyor:
        conveyor.is_jammed = not conveyor.is_jammed
        if conveyor.is_jammed:
            conveyor.state = "active"
        conveyor.last_product_at = time.monotonic()
        print(f"{conveyor.machine_id}: {'product stuck' if conveyor.is_jammed else 'product freed'}")
    elif command == "hot" and furnace:
        furnace.too_hot_zone = None if furnace.too_hot_zone is not None else 1
        print(f"{furnace.machine_id}: zone 2 {'is getting too hot' if furnace.too_hot_zone is not None else 'is back to normal'}")
    elif command == "offline" and machine:
        toggle_offline(machine, clients[machine.machine_id])
    elif command in ("sleep", "wake") and machine:
        machine.handle_command(command)
        print(f"{machine.machine_id}: {machine.state}")
    elif command == "scenarios":
        if scenarios_on.is_set():
            scenarios_on.clear()
        else:
            scenarios_on.set()
        print(f"Random scenarios are {'on' if scenarios_on.is_set() else 'off'}")
    elif command in ("busy", "quiet", "auto"):
        for each in machines.values():
            each.traffic = command
        print(f"Traffic is now {command}")
    else:
        print("Unknown command. Type help to see them all.")
    return True


scenarios_on = threading.Event()


def run_scenarios(machines: dict[str, Machine], clients: dict[str, mqtt.Client], stop: threading.Event) -> None:
    """Every few minutes something happens, one thing at a time, so the dashboard sees all its states."""
    rng = random.Random()
    machine_types = {machine.machine_type for machine in machines.values()}
    possible = [
        scenario for scenario in SCENARIOS
        if (NEEDS_MACHINE.get(scenario[0]) or scenario[0].split()[-1]) in machine_types | {"busy", "quiet"}
    ]
    while not stop.wait(rng.uniform(*SCENARIO_WAIT_S)):
        if not scenarios_on.is_set():
            continue
        start, end, shortest_s, longest_s, _ = rng.choices(possible, weights=[scenario[4] for scenario in possible])[0]
        duration_s = rng.uniform(shortest_s, longest_s)
        print(f"Scenario: {start} for {duration_s:.0f} s")
        handle_input(start, machines, clients)
        if stop.wait(duration_s):
            break
        print(f"Scenario over: {end}")
        handle_input(end, machines, clients)


def read_keyboard(machines: dict[str, Machine], clients: dict[str, mqtt.Client], stop: threading.Event) -> None:
    for line in sys.stdin:
        if not handle_input(line, machines, clients):
            break
    stop.set()


def main() -> None:
    parser = argparse.ArgumentParser(description="Pretends to be the ESP32s of the conveyor belt and the furnace")
    parser.add_argument("--host", default="localhost")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--cafile", help="CA certificate of the broker, turns on TLS (use with --port 8883)")
    parser.add_argument("--conveyor", default="conveyor_1", help="machine_id of the conveyor, empty to leave it out")
    parser.add_argument("--furnace", default="furnace_1", help="machine_id of the furnace, empty to leave it out")
    parser.add_argument("--hydraulic-press", default="", help="optional hydraulic press machine_id")
    parser.add_argument("--water-pump", default="", help="optional water pump machine_id")
    parser.add_argument("--scenarios", action="store_true", help="start with random scenarios on")
    args = parser.parse_args()
    if args.scenarios:
        scenarios_on.set()

    machines: dict[str, Machine] = {}
    if args.conveyor:
        machines[args.conveyor] = Conveyor(args.conveyor)
    if args.furnace:
        machines[args.furnace] = Furnace(args.furnace)
    if args.hydraulic_press:
        machines[args.hydraulic_press] = HydraulicPress(args.hydraulic_press)
    if args.water_pump:
        machines[args.water_pump] = WaterPump(args.water_pump)
    if not machines:
        sys.exit("Nothing to simulate")

    clients = {machine_id: connect(machine, args.host, args.port, args.cafile) for machine_id, machine in machines.items()}
    print(HELP)

    stop = threading.Event()
    threading.Thread(target=read_keyboard, args=(machines, clients, stop), daemon=True).start()
    threading.Thread(target=run_scenarios, args=(machines, clients, stop), daemon=True).start()
    if scenarios_on.is_set():
        print("Random scenarios are on")

    try:
        while not stop.is_set():
            for machine_id, machine in machines.items():
                message = machine.tick()
                if not machine.is_offline:
                    clients[machine_id].publish(f"factory/{machine_id}/status", json.dumps(message))
            stop.wait(1)
    except KeyboardInterrupt:
        pass
    finally:
        for machine_id, client in clients.items():
            try:
                client.publish(f"factory/{machine_id}/online", "offline", qos=1, retain=True).wait_for_publish(2)
            except (RuntimeError, ValueError):
                pass
            client.loop_stop()
            client.disconnect()
        print("Simulator stopped")


if __name__ == "__main__":
    main()
