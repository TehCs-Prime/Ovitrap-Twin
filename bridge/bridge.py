"""Carries messages between the traps (MQTT) and the server (HTTP). It changes nothing in them.

Trap -> ovitrap/<device id>/readings -> bridge -> POST /api/v1/readings
Trap <- ovitrap/<device id>/commands <- bridge <- the server's reply

It runs beside the broker on our VM (vm_setup.sh). For a test on the laptop: python bridge/bridge.py
Run only one at a time. The broker's address, port and login come from .env. Port 8883 is encrypted.
"""
import argparse
import json
import os
from pathlib import Path

import httpx
import paho.mqtt.client as mqtt
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
BROKER_CA = ROOT / "cloud" / "app" / "broker_ca.pem"  # public: it proves that this is our broker
READINGS = "ovitrap/+/readings"  # + means any trap


def forward(server, topic, payload):
    """Pass one reading to the server. Returns (topic, text) to publish, or None if refused."""
    device = topic.split("/")[1]
    try:
        message = json.loads(payload)
        if message["device_id"] != device:
            raise ValueError
    except (ValueError, KeyError, TypeError):
        print(f"{device}: message ignored, it is broken or names another trap")
        return None
    try:
        reply = server.post("/api/v1/readings", json=message)
    except httpx.HTTPError as error:
        # Not sent again: a newer reading comes soon, and the server repeats unfinished commands.
        print(f"{device}: cannot reach the server: {error}")
        return None
    if reply.status_code != 200:
        print(f"{device}: the server refused it: {reply.status_code} {reply.text}")
        return None
    return f"ovitrap/{device}/commands", reply.text


def main():
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000", help="the server")
    parser.add_argument("--mqtt", default=os.getenv("MQTT_HOST") or "127.0.0.1", help="the MQTT broker")
    args = parser.parse_args()

    # 15 s: the same wait as the trap used, because a sleeping cloud server is slow to start.
    server = httpx.Client(base_url=args.url, timeout=15,
                          headers={"X-Device-Key": os.getenv("DEVICE_KEY", "")})
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    if os.getenv("MQTT_USER"):
        client.username_pw_set(os.getenv("MQTT_USER"), os.getenv("MQTT_PASSWORD"))

    port = int(os.getenv("MQTT_PORT") or 1883)
    if port == 8883:
        client.tls_set(BROKER_CA)

    def on_connect(client, userdata, flags, reason, properties):
        print(f"Broker: {reason}")
        client.subscribe(READINGS, qos=1)  # here, so it also happens after a lost connection

    def on_message(client, userdata, message):
        answer = forward(server, message.topic, message.payload)
        if answer:
            client.publish(*answer, qos=1)
            print(f"{message.topic} -> server -> {answer[0]}")

    client.on_connect, client.on_message = on_connect, on_message
    print(f"Broker {args.mqtt}:{port}, server {args.url}")
    client.connect(args.mqtt, port)
    client.loop_forever()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Stopped.")
