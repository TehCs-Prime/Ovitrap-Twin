"""The MQTT path, without a broker: the bridge passes messages on and changes nothing."""
import json

import httpx
import pytest

from app import main
from app.config import Settings
from bridge import forward
from conftest import Server, TestSpeed
from fake_trap import FakeTrap
from test_drain import press, send_photo


@pytest.fixture
def server(tmp_path, monkeypatch):
    """A server with a broker address. What it would push is collected in server.pushed."""
    server = Server(tmp_path)
    settings = TestSpeed(device_key="test-key", staff_password="test-staff", data_dir=tmp_path,
                         mqtt_host="broker")
    server.app = main.create_app(settings, now=server.clock)
    server.storage = server.app.state.storage
    server.client = main_client(server.app)
    server.pushed = []
    monkeypatch.setattr(main, "push", lambda *args: server.pushed.append(args))
    return server


def main_client(app):
    from fastapi.testclient import TestClient
    return TestClient(app, headers={"X-Device-Key": "test-key"})


def send(server, trap):
    server.clock.advance(5)
    trap.tick(5)
    return forward(server.client, f"ovitrap/{trap.device_id}/readings",
                   json.dumps(trap.build_message()))


def test_reading_reaches_the_server_and_the_reply_goes_to_that_trap(server):
    trap = FakeTrap(seed=1)
    topic, reply = send(server, trap)
    assert topic == "ovitrap/fake-trap-01/commands"
    trap.run_commands(json.loads(reply)["commands"])
    assert trap.led == "green"
    assert server.state()["trap"]["seq"] == 1


@pytest.mark.parametrize("payload", [b"not json", b"[]", b"{}", b'{"device_id": "other-trap"}'])
def test_broken_message_or_another_traps_name_is_ignored(server, payload):
    assert forward(server.client, "ovitrap/fake-trap-01/readings", payload) is None
    assert server.storage.latest_reading("fake-trap-01") is None


def test_refused_or_unreachable_server_does_not_stop_the_bridge(server):
    assert forward(server.client, "ovitrap/a/readings", b'{"device_id": "a"}') is None

    class Down:
        def post(self, *args, **kwargs):
            raise httpx.ConnectError("down")
    assert forward(Down(), "ovitrap/a/readings", b'{"device_id": "a"}') is None


def test_allow_is_pushed_at_once_and_done_only_once(server):
    trap = FakeTrap(seed=1)
    for _ in range(2):
        send(server, trap)
    send_photo(server)
    for _ in range(11):
        trap.run_commands(json.loads(send(server, trap)[1])["commands"])
    assert press(server, "wait").status_code == 200 and server.pushed == []
    assert press(server, "allow").status_code == 200
    (settings, device, reply), = server.pushed
    assert (settings.mqtt_host, device) == ("broker", "fake-trap-01")
    commands = reply.model_dump()["commands"]
    assert commands[-1]["type"] == "DRAIN"
    trap.run_commands(commands)
    assert trap.drain_state == "draining"  # before any new reading
    drain_id = trap.last_command_id
    trap.run_commands(commands)            # the same commands again change nothing
    assert trap.last_command_id == drain_id
    send(server, trap)
    assert drain_id not in [c["id"] for c in server.storage.pending_commands(trap.device_id)]


@pytest.mark.parametrize("port, encrypted", [(8883, True), (1883, False)])
def test_port_8883_is_encrypted_and_checks_the_broker(monkeypatch, port, encrypted):
    from app import push
    from app.models import ReadingReply
    sent = {}
    monkeypatch.setattr(push.publish, "single", lambda *args, **more: sent.update(more))
    push.push(Settings("k", mqtt_host="b", mqtt_port=port), "a",
              ReadingReply(ok=True, server_time="", interval_s=5, commands=[]))
    assert sent["port"] == port and bool(sent["tls"]) == encrypted
    if encrypted:
        assert sent["tls"]["ca_certs"].endswith(".pem") and "insecure" not in sent["tls"]


def test_a_broker_that_is_down_does_not_break_allow():
    from app.models import ReadingReply
    from app.push import push
    push(Settings("k", mqtt_host="127.0.0.1:not-an-address"), "a", ReadingReply(ok=True, server_time="", interval_s=5, commands=[]))
