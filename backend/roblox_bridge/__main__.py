"""Bridge between the Roblox Studio simulation and the Raspberry Pi.

Roblox Studio can only send HTTP requests, so it posts the status of every simulated machine
to this small server on the same laptop. The bridge then does exactly what an ESP32 does:
it logs in to Mosquitto on the Pi with the machine's own user, over TLS on port 8883,
publishes to factory/<machine_id>/status and passes the dashboard commands back to Roblox.

Run it from the backend folder:
    python -m roblox_bridge --host greenfactory --cafile C:/Users/<you>/gf-ca/ca.crt

Every simulated machine needs MQTT_PASSWORD_<MACHINE_ID> in backend/.env, for example
MQTT_PASSWORD_SIM_CONVEYOR_1=...
"""

import argparse
import json
import math
import os
import re
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from socket import AF_INET6

import paho.mqtt.client as mqtt

HTTP_PORT = 8770
MAX_BODY_BYTES = 64 * 1024
# Only machines with this prefix, so the simulation can never pretend to be the real ESP32s
MACHINE_ID = re.compile(r"^sim_[a-z0-9_]{1,28}$")
MACHINE_TYPES = {"conveyor", "furnace"}
REQUIRED_FIELDS = {
    "machine_id": str,
    "machine_type": str,
    "state": str,
    "power_w": (int, float),
    "voltage_v": (int, float),
    "current_a": (int, float),
    "power_factor": (int, float),
    "is_product_detected": bool,
    "is_estop_pressed": bool,
}
OPTIONAL_FIELDS = {
    "belt_speed_pct": int,
    "zone_temps_c": list,
    "setpoint_c": (int, float),
    "recipe": str,
}
# Roblox sends this header. A web page in a browser can't add it without the browser asking first,
# so a random website can't post fake machine data to this laptop.
BRIDGE_HEADER = "X-GreenFactory-Bridge"


def load_env(path: Path) -> None:
    """Reads KEY=value lines from backend/.env (no extra package needed)."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def check_message(message) -> str | None:
    """Basic checks before anything leaves the laptop. FastAPI checks everything again on the Pi."""
    if not isinstance(message, dict):
        return "not an object"
    for field, kind in REQUIRED_FIELDS.items():
        value = message.get(field)
        if kind == (int, float):
            if not is_number(value):
                return f"{field} is missing or not a number"
        elif not isinstance(value, kind):
            return f"{field} is missing or has the wrong type"
    for field, kind in OPTIONAL_FIELDS.items():
        if field in message and message[field] is not None and not isinstance(message[field], kind):
            return f"{field} has the wrong type"
    if not MACHINE_ID.match(message["machine_id"]):
        return "machine_id must start with sim_"
    if message["machine_type"] not in MACHINE_TYPES:
        return "unknown machine_type"
    unknown = set(message) - set(REQUIRED_FIELDS) - set(OPTIONAL_FIELDS) - {"ts"}
    if unknown:
        return f"unknown fields: {', '.join(sorted(unknown))}"
    return None


class Machine:
    """One MQTT connection per simulated machine, with its own user, like a real ESP32."""

    def __init__(self, machine_id: str, password: str, args: argparse.Namespace):
        self.machine_id = machine_id
        self.connected = False
        self.commands: list[str] = []
        self.config: dict | None = None
        self.lock = threading.Lock()
        self.last_ts = ""

        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"roblox-{machine_id}")
        self.client.username_pw_set(machine_id, password)
        if args.cafile:
            self.client.tls_set(ca_certs=args.cafile)
        self.online_topic = f"factory/{machine_id}/online"
        self.client.will_set(self.online_topic, "offline", qos=1, retain=True)
        self.client.on_connect = self.on_connect
        self.client.on_disconnect = self.on_disconnect
        self.client.on_message = self.on_message
        self.client.on_connect_fail = self.on_connect_fail
        self.failed_once = False
        self.host, self.port = args.host, args.port
        self.client.reconnect_delay_set(1, 10)
        self.client.connect_async(args.host, args.port, keepalive=15)
        self.client.loop_start()

    def on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            print(f"{self.machine_id}: Mosquitto refused the connection ({reason_code}). Check the password in .env")
            return
        self.connected = True
        client.subscribe(f"factory/{self.machine_id}/command", qos=1)
        client.subscribe(f"factory/{self.machine_id}/config", qos=1)
        client.publish(self.online_topic, "online", qos=1, retain=True)
        print(f"{self.machine_id}: connected to Mosquitto")

    def on_connect_fail(self, client, userdata):
        if not self.failed_once:
            self.failed_once = True
            print(f"{self.machine_id}: can't reach the Pi on {self.host}:{self.port} yet, trying again (is Tailscale on?)")

    def on_disconnect(self, client, userdata, flags, reason_code, properties):
        if self.connected:
            print(f"{self.machine_id}: lost the connection ({reason_code}), trying again")
        self.connected = False

    def on_message(self, client, userdata, message):
        try:
            payload = json.loads(message.payload)
        except json.JSONDecodeError:
            print(f"{self.machine_id}: skipped a message that is not JSON on {message.topic}")
            return
        if not isinstance(payload, dict):
            return
        with self.lock:
            if message.topic.endswith("/command"):
                action = payload.get("action")
                if action in ("sleep", "wake"):
                    self.commands.append(action)
                    print(f"{self.machine_id}: command from the dashboard: {action}")
            elif message.topic.endswith("/config"):
                self.config = payload
                print(f"{self.machine_id}: new settings {payload}")

    def publish(self, message: dict) -> None:
        # The bridge sets the time, so every message has a correct and increasing UTC time
        ts = utc_now()
        if ts <= self.last_ts:
            return
        self.last_ts = ts
        message = {**message, "ts": ts}
        self.client.publish(f"factory/{self.machine_id}/status", json.dumps(message), qos=0)

    def take_updates(self) -> tuple[list[str], dict | None]:
        with self.lock:
            commands, self.commands = self.commands, []
            return commands, self.config

    def stop(self) -> None:
        try:
            self.client.publish(self.online_topic, "offline", qos=1, retain=True).wait_for_publish(2)
        except (RuntimeError, ValueError):
            pass
        self.client.loop_stop()
        self.client.disconnect()


class Bridge:
    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.machines: dict[str, Machine] = {}
        self.lock = threading.Lock()
        self.last_post = 0.0
        self.warned: set[str] = set()

    def machine(self, machine_id: str) -> Machine | None:
        with self.lock:
            if machine_id in self.machines:
                return self.machines[machine_id]
            password = os.environ.get(f"MQTT_PASSWORD_{machine_id.upper()}")
            if not password:
                if machine_id not in self.warned:
                    self.warned.add(machine_id)
                    print(f"{machine_id}: MQTT_PASSWORD_{machine_id.upper()} is missing in backend/.env, skipped")
                return None
            self.machines[machine_id] = Machine(machine_id, password, self.args)
            return self.machines[machine_id]

    def handle_status(self, body: dict) -> dict:
        messages = body.get("messages")
        if not isinstance(messages, list) or len(messages) > 20:
            raise ValueError("messages must be a list of at most 20 machines")
        self.last_post = time.monotonic()
        skipped = {}
        for message in messages:
            problem = check_message(message)
            if problem:
                skipped[str(message.get("machine_id") if isinstance(message, dict) else "?")] = problem
                continue
            machine = self.machine(message["machine_id"])
            if machine is None:
                skipped[message["machine_id"]] = "no password in .env"
                continue
            if machine.connected:
                machine.publish(message)

        reply = {"machines": {}, "skipped": skipped}
        with self.lock:
            machines = dict(self.machines)
        for machine_id, machine in machines.items():
            commands, config = machine.take_updates()
            reply["machines"][machine_id] = {
                "connected": machine.connected,
                "commands": commands,
                "config": config,
            }
        return reply

    def stop(self) -> None:
        for machine in self.machines.values():
            machine.stop()


def make_handler(bridge: Bridge):
    class Handler(BaseHTTPRequestHandler):
        server_version = "GreenFactoryBridge"

        def log_message(self, format, *args):
            pass

        def send_json(self, status: int, payload: dict) -> None:
            data = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def allowed(self) -> bool:
            # Browsers always send Origin on these requests, Roblox Studio never does
            if self.headers.get("Origin") is not None or self.headers.get(BRIDGE_HEADER) != "roblox":
                self.send_json(403, {"error": "only the Roblox simulation may use the bridge"})
                return False
            return True

        def do_GET(self):
            if not self.allowed():
                return
            if self.path != "/health":
                self.send_json(404, {"error": "not found"})
                return
            self.send_json(200, {"ok": True, "machines": {k: m.connected for k, m in bridge.machines.items()}})

        def do_POST(self):
            if not self.allowed():
                return
            if self.path != "/status":
                self.send_json(404, {"error": "not found"})
                return
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0 or length > MAX_BODY_BYTES:
                self.send_json(413, {"error": "body is empty or too big"})
                return
            try:
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("body must be a JSON object")
                reply = bridge.handle_status(body)
            except (json.JSONDecodeError, ValueError) as error:
                self.send_json(400, {"error": str(error)})
                return
            self.send_json(200, reply)

    return Handler


class IPv6Server(ThreadingHTTPServer):
    address_family = AF_INET6


def start_servers(bridge: Bridge, port: int) -> list[ThreadingHTTPServer]:
    """Listens on the laptop itself only (127.0.0.1 and ::1), never on the network."""
    handler = make_handler(bridge)
    servers: list[ThreadingHTTPServer] = [ThreadingHTTPServer(("127.0.0.1", port), handler)]
    try:
        servers.append(IPv6Server(("::1", port), handler))
    except OSError:
        pass
    for server in servers:
        threading.Thread(target=server.serve_forever, daemon=True).start()
    return servers


def main() -> None:
    load_env(Path(__file__).resolve().parent.parent / ".env")
    parser = argparse.ArgumentParser(description="Sends the Roblox simulation to Mosquitto on the Pi, like an ESP32")
    parser.add_argument("--host", default="greenfactory", help="the Pi, a name that is in the broker certificate")
    parser.add_argument("--port", type=int, default=8883)
    parser.add_argument("--cafile", help="CA certificate of the broker, turns on TLS (use with --port 8883)")
    parser.add_argument("--http-port", type=int, default=HTTP_PORT, help="port Roblox Studio posts to")
    args = parser.parse_args()
    if args.port == 8883 and not args.cafile:
        sys.exit("Port 8883 needs TLS: add --cafile with the path to ca.crt")

    bridge = Bridge(args)
    servers = start_servers(bridge, args.http_port)
    print(f"Bridge ready on http://localhost:{args.http_port}, sending to {args.host}:{args.port}")
    print("Start the simulation in Roblox Studio (Play). Press Ctrl+C to stop.")

    was_receiving = False
    try:
        while True:
            time.sleep(1)
            receiving = time.monotonic() - bridge.last_post < 5
            if receiving != was_receiving:
                print("Roblox is sending data" if receiving else "Roblox stopped sending, the machines will show offline")
                was_receiving = receiving
    except KeyboardInterrupt:
        pass
    finally:
        for server in servers:
            server.shutdown()
        bridge.stop()
        print("Bridge stopped")


if __name__ == "__main__":
    main()
