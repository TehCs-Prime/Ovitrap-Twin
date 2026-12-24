"""Telegram alerts, with a stand-in for Telegram."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.telegram import Telegram
from conftest import Server, TestSpeed
from fake_trap import FakeTrap
from test_drain import press, send_photo

STAFF_CHAT, STRANGER = 111, 999


@pytest.fixture
def server(tmp_path):
    server = Server(tmp_path)
    server.app = create_app(TestSpeed(device_key="test-key", staff_password="test-staff",
                                     data_dir=tmp_path, telegram_token="secret-token",
                                     telegram_chats=(STAFF_CHAT,)), now=server.clock)
    server.storage = server.app.state.storage
    server.client = TestClient(server.app)  # without "with", so nothing listens to the internet
    server.calls = []

    def telegram(request):
        server.calls.append((request.url.path.split("/")[-1], json.loads(request.content)))
        return httpx.Response(200, json={"ok": True, "result": True})
    server.bot = server.app.state.telegram
    server.bot.http = httpx.Client(base_url="http://telegram/", transport=httpx.MockTransport(telegram))
    return server


def sent(server, method="sendMessage"):
    return [details for name, details in server.calls if name == method]


def tap(server, message, decision, chat=STAFF_CHAT, name="Aina"):
    """Press a button under a message, as Telegram reports it."""
    data = next(b["callback_data"] for b in message["reply_markup"]["inline_keyboard"][0]
                if b["callback_data"].startswith(decision))
    server.bot.handle({"update_id": 1, "callback_query": {
        "id": "7", "from": {"first_name": name}, "data": data,
        "message": {"message_id": 5, "chat": {"id": chat}, "text": message["text"]}}})


def alerted(server, device="fake-trap-01"):
    trap = FakeTrap("normal", seed=1)
    trap.device_id = device
    server.run(trap, 2)
    send_photo(server, device=device)
    server.run(trap, 11)
    return trap


def test_one_alert_with_two_buttons(server):
    alerted(server)
    message, = sent(server)
    assert message["chat_id"] == STAFF_CHAT
    assert message["text"] == ("Trap 1, USM (simulated)\n"
                               "Eggs in the trap are near hatching. Drain it?")
    row, = message["reply_markup"]["inline_keyboard"]
    assert [button["text"] for button in row] == ["Allow", "Wait"]
    assert all(len(button["callback_data"]) <= 64 for button in row)  # Telegram's limit


def test_allow_on_the_phone_drains_the_trap_until_the_clean_stick(server):
    trap = alerted(server)
    tap(server, sent(server)[0], "allow")
    assert server.state()["our_trap"]["decisions"][-1]["who"] == "Aina"
    edited, = sent(server, "editMessageText")
    assert edited["text"].endswith("Aina pressed Allow") and "reply_markup" not in edited
    server.run(trap, 1)
    assert trap.drain_state != "closed"
    server.run(trap, 10)
    assert "trap is empty" in sent(server)[-1]["text"]
    tap(server, sent(server)[-1], "allow")
    server.run(trap, 1)
    assert trap.drain_state == "closed"


def test_wait_keeps_the_alert_open_and_leaves_allow(server):
    alerted(server)
    tap(server, sent(server)[0], "wait")
    assert server.state()["our_trap"]["phase"] == "ALERTED"
    edited, = sent(server, "editMessageText")
    assert [b["text"] for b in edited["reply_markup"]["inline_keyboard"][0]] == ["Allow"]
    tap(server, edited, "allow")
    assert server.state()["our_trap"]["phase"] == "ALLOWED"


def test_a_stranger_cannot_press_and_only_learns_the_chat_id(server):
    alerted(server)
    tap(server, sent(server)[0], "allow", chat=STRANGER)
    assert server.state()["our_trap"]["phase"] == "ALERTED"
    assert server.state()["our_trap"]["decisions"] == []
    assert not sent(server, "editMessageText")
    server.bot.handle({"update_id": 2, "message": {"chat": {"id": STRANGER}, "text": "hi"}})
    assert sent(server)[-1]["chat_id"] == STRANGER and "999" in sent(server)[-1]["text"]


def test_old_button_after_a_decision_on_the_dashboard(server):
    alerted(server)
    first = sent(server)[0]
    assert press(server, "allow").status_code == 200
    assert "Drain command: allowed by" in sent(server)[-1]["text"]
    tap(server, first, "allow")
    assert sent(server, "answerCallbackQuery")[-1]["text"] == "This alert is no longer open"
    assert len(server.state()["our_trap"]["decisions"]) == 1


def test_simulated_neighbours_do_not_send_messages(server):
    alerted(server, "fake-trap-02")
    assert server.client.get("/api/v1/state?device_id=fake-trap-02").json()["our_trap"]["alert"]
    assert sent(server) == []


@pytest.mark.parametrize("answer", [
    httpx.Response(401, json={"ok": False, "description": "Unauthorized"}),
    httpx.Response(502, text="<html>"), httpx.ConnectError("no internet to /botsecret-token/")])
def test_telegram_down_breaks_nothing_and_never_logs_the_token(server, caplog, answer):
    def telegram(request):
        if isinstance(answer, Exception):
            raise answer
        return answer
    bot = Telegram("secret-token", (STAFF_CHAT,), None, httpx.MockTransport(telegram))
    server.bot.http = bot.http
    alerted(server)
    assert server.state()["our_trap"]["alert"]
    assert "Telegram sendMessage" in caplog.text and "secret-token" not in caplog.text


def test_online_telegram_calls_the_server(server):
    server.bot.start("https://trap.example")
    (method, details), = server.calls
    assert (method, details["url"]) == ("setWebhook", "https://trap.example/api/v1/telegram")
    assert "secret-token" not in details["secret_token"]  # the bot token itself is not sent along
    alerted(server)
    button = sent(server)[0]["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
    update = {"update_id": 1, "callback_query": {
        "id": "7", "from": {"first_name": "Aina"}, "data": button,
        "message": {"message_id": 5, "chat": {"id": STAFF_CHAT}, "text": "Drain it?"}}}

    def call(secret):
        return server.client.post("/api/v1/telegram", json=update,
                                  headers={"X-Telegram-Bot-Api-Secret-Token": secret}).status_code
    assert call("") == call("wrong") == 401
    assert server.state()["our_trap"]["phase"] == "ALERTED"
    assert call(details["secret_token"]) == 200
    assert server.state()["our_trap"]["phase"] == "ALLOWED"
    assert call(details["secret_token"]) == 200  # Telegram may repeat itself: nothing happens twice
    assert len(server.state()["our_trap"]["decisions"]) == 1


def test_without_a_bot_the_telegram_route_is_closed(tmp_path):
    assert Server(tmp_path).client.post("/api/v1/telegram", json={}).status_code == 401


def test_listening_survives_a_strange_message(server):
    asked = []

    def telegram(request):
        body = json.loads(request.content)
        if request.url.path.endswith("getUpdates"):
            asked.append(body["offset"])
            if len(asked) == 2:
                bot.stop()
                return httpx.Response(200, json={"ok": True, "result": []})
            return httpx.Response(200, json={"ok": True, "result": [
                {"update_id": 40, "message": {}},
                {"update_id": 41, "message": {"chat": {"id": STAFF_CHAT}}}]})
        server.calls.append(("sendMessage", body))
        return httpx.Response(200, json={"ok": True, "result": True})
    bot = Telegram("t", (STAFF_CHAT,), None, httpx.MockTransport(telegram))
    bot.listen()
    assert asked == [0, 42]
    assert sent(server)[0]["text"] == "This chat gets the trap alerts."
