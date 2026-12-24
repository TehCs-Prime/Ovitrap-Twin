"""A pretend ESP32. It sends the same messages as the real trap.

Example: python fake_trap/fake_trap.py --scenario normal --mqtt 127.0.0.1
"""
import argparse
import json
import math
import os
import queue
import random
import time
from pathlib import Path
from statistics import median

import httpx
import paho.mqtt.client as mqtt
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]

# scenario: (water temperature in C, water level sensor value)
SCENARIOS = {
    "normal": (29.0, 1800),
    "hot": (38.0, 1800),
    "cool": (24.0, 1800),
    "dry": (29.0, 80),
    "flooded": (29.0, 3400),
    "probe_unplugged": (29.0, 1800),
    "offline": (29.0, 1800),      # sends 3 readings, then goes silent
    "drain_stuck": (29.0, 1800),  # the tube lowers but no water leaves
}
AIR_TEMP_C = 30.0
EMPTY_LEVEL = 80
DRAIN_SECONDS = 20
OFFLINE_AFTER = 3
VALID = {  # the same limits as the firmware will use
    "water_temp_c": lambda v: 0 <= v <= 60 and v != 85,
    "air_temp_c": lambda v: 0 <= v <= 50,
    "humidity_pct": lambda v: 0 <= v <= 100,
    "water_level_adc": lambda v: 0 <= v <= 4095,
}


def clean(name, samples):
    good = [v for v in samples if v is not None and VALID[name](v)]
    return round(median(good), 2) if len(good) >= 2 else None


class FakeTrap:
    def __init__(self, scenario="normal", device_id="fake-trap-01", seed=None):
        self.scenario = scenario
        self.device_id = device_id
        self.random = random.Random(seed)
        self.water_temp, self.level = SCENARIOS[scenario]
        self.full_level = self.level
        self.air_temp, self.humidity = AIR_TEMP_C, 75
        self.uptime_s = 0.0
        self.interval_s = 5  # the server's answer changes it
        self.seq = 0
        self.led = "off"
        self.drain_state = "closed"
        self.done_ids = set()
        self.last_command_id = None

    def is_silent(self):
        return self.scenario == "offline" and self.seq >= OFFLINE_AFTER

    def tick(self, seconds):
        """Let time pass. While draining, the water level falls."""
        self.uptime_s += seconds
        if self.drain_state == "draining" and self.scenario != "drain_stuck":
            fall = (self.full_level - EMPTY_LEVEL) * seconds / DRAIN_SECONDS
            self.level = max(EMPTY_LEVEL, self.level - fall)
            if self.level <= EMPTY_LEVEL:
                self.drain_state = "open"

    def run_commands(self, commands):
        """Do each command once, in order."""
        for command in commands:
            if command["id"] in self.done_ids:
                continue
            if command["type"] == "SET_LED":
                self.led = command["value"]
            elif command["type"] == "DRAIN" and self.drain_state == "closed":
                self.drain_state = "draining"
            elif command["type"] == "CLOSE_DRAIN":
                self.drain_state = "closed"
                self.level = self.full_level  # as if staff added water
            self.done_ids.add(command["id"])
            self.last_command_id = command["id"]

    def _samples(self, centre, spread, count, digits):
        return [round(centre + self.random.uniform(-spread, spread), digits) for _ in range(count)]

    def read_sensors(self):
        in_water = self.level > 500
        temp = self.water_temp if in_water else self.air_temp
        # The same as the real trap: every measurement since the last message is sent.
        slow = self.interval_s > 60 and self.drain_state != "draining"
        every = 60 if slow else 1
        many = max(3, min(self.interval_s // every, 50))
        few = many if slow else max(3, many // 2)  # the DHT11 needs 2 seconds for each value
        water = [round(temp + 0.5 * math.sin((self.uptime_s - every * ago) / 60)  # small change
                       + self.random.uniform(-0.1, 0.1), 1) for ago in reversed(range(many))]
        raw = {
            "water_temp_c": water,
            "air_temp_c": self._samples(self.air_temp, 0.5, few, 0),
            "humidity_pct": self._samples(self.humidity, 1, few, 0),
            "water_level_adc": [int(v) for v in self._samples(self.level, 15, 5, 0)],
        }
        if self.scenario == "probe_unplugged":
            raw["water_temp_c"] = [-127.0] * many
        elif self.seq % 5 == 0:
            raw["water_temp_c"][2] = -127.0  # one bad sample now and then, as in real life
        return raw

    def build_message(self):
        self.seq += 1
        raw = self.read_sensors()
        return {
            "device_id": self.device_id,
            "seq": self.seq,
            "uptime_ms": int(self.uptime_s * 1000),
            "raw": raw,
            "clean": {name: clean(name, samples) for name, samples in raw.items()},
            "drain_state": self.drain_state,
            "led": self.led,
            "last_command_id": self.last_command_id,
        }


def http_link(url, trap):
    """Send straight to the server. Returns a function: message -> list of replies."""
    client = httpx.Client(base_url=url, timeout=10,
                          headers={"X-Device-Key": os.getenv("DEVICE_KEY", "")})

    def exchange(message, wait):
        end = time.monotonic() + wait
        try:
            reply = client.post("/api/v1/readings", json=message)
            reply.raise_for_status()
            yield reply.json()
        except httpx.HTTPStatusError as error:
            print(f"#{trap.seq} refused: {error.response.status_code} {error.response.text}")
        except httpx.HTTPError as error:
            print(f"#{trap.seq} cannot reach the server: {error}")
        time.sleep(max(0, end - time.monotonic()))
    return exchange


def mqtt_link(host, trap):
    """Send through the MQTT broker, like the real trap. Replies can come at any time."""
    replies = queue.Queue()
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    if os.getenv("MQTT_USER"):
        client.username_pw_set(os.getenv("MQTT_USER"), os.getenv("MQTT_PASSWORD"))
    port = int(os.getenv("MQTT_PORT") or 1883)
    if port == 8883:
        client.tls_set(ROOT / "cloud" / "app" / "broker_ca.pem")  # encrypted, only with our broker
    client.on_connect = lambda c, *_: c.subscribe(f"ovitrap/{trap.device_id}/commands", qos=1)
    client.on_message = lambda c, _, message: replies.put(json.loads(message.payload))
    client.connect(host, port)
    client.loop_start()

    def exchange(message, wait):
        end = time.monotonic() + wait
        client.publish(f"ovitrap/{trap.device_id}/readings", json.dumps(message), qos=1)
        while (left := end - time.monotonic()) > 0:
            try:
                yield replies.get(timeout=left)
            except queue.Empty:
                return
    return exchange


def main():
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=SCENARIOS, default="normal")
    parser.add_argument("--device-id", default="fake-trap-01")
    parser.add_argument("--mqtt", metavar="BROKER", nargs="?", const=os.getenv("MQTT_HOST") or "127.0.0.1",
                        help="send through an MQTT broker. Without an address: MQTT_HOST in .env")
    parser.add_argument("--url", default="http://127.0.0.1:8000", help="without --mqtt")
    parser.add_argument("--count", type=int, default=0, help="stop after this many readings (0 = never)")
    args = parser.parse_args()

    trap = FakeTrap(args.scenario, args.device_id)
    exchange = mqtt_link(args.mqtt, trap) if args.mqtt else http_link(args.url, trap)
    last = time.monotonic()
    print(f"Fake trap, scenario: {args.scenario}. Press Ctrl+C to stop.")

    while not args.count or trap.seq < args.count:
        now = time.monotonic()
        trap.tick(now - last)
        last = now
        if trap.is_silent():
            print("Offline: sending nothing")
            if args.count:
                break
            time.sleep(trap.interval_s)
            continue
        message = trap.build_message()
        print(f"#{trap.seq} {message['clean']}")
        for reply in exchange(message, trap.interval_s):
            trap.interval_s = reply["interval_s"]
            trap.run_commands(reply["commands"])
            print(f"  reply: drain={trap.drain_state} led={trap.led}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Stopped.")
