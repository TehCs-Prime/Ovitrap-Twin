"""Alerts on staff phones through a Telegram bot, with Allow and Wait buttons.

Only the chats in TELEGRAM_CHATS get alerts and may press the buttons. Anyone else who writes to
the bot is only told their chat ID, so that it can be added.
"""
import hashlib
import logging
import threading

import httpx

from . import traps

log = logging.getLogger("uvicorn.error")
logging.getLogger("httpx").setLevel(logging.WARNING)  # its normal log would show the bot token

# Only trap 1, the real one: in the demo the 15 simulated traps would send an alert every few
# seconds. Theirs are on the dashboard.
DEVICES = traps.DEVICES[1]
WAIT_FOR_NEWS = 25  # seconds Telegram holds our question open. It answers at once if there is news
SEND_WITHIN = 5     # design choice: seconds to wait for Telegram, so a trap's answer is not held up
RETRY_AFTER = 5     # design choice: seconds to pause when Telegram cannot be reached


NEWS = ["message", "callback_query"]  # what we want to hear about


def buttons(alert_id, *decisions):
    return {"inline_keyboard": [[{"text": decision.capitalize(),
                                  "callback_data": f"{decision}:{alert_id}"}
                                 for decision in decisions]]}


class Telegram:
    def __init__(self, token, chats, decide, transport=None):
        """decide(alert_id, decision, who) does the same as the dashboard buttons.
        It returns False if the alert is no longer open."""
        self.chats, self.decide = chats, decide
        self.http = httpx.Client(base_url=f"https://api.telegram.org/bot{token}/",
                                 timeout=SEND_WITHIN, transport=transport)
        # Telegram shows this with every call, so nobody else can press our buttons.
        self.secret = hashlib.sha256(f"webhook:{token}".encode()).hexdigest()
        self.stopped = threading.Event()

    def call(self, method, wait=SEND_WITHIN, **details):
        """Returns Telegram's answer, or None. Never logs the address: it contains the token."""
        try:
            answer = self.http.post(method, json=details, timeout=wait).json()
        except (httpx.HTTPError, ValueError) as error:
            log.warning("Telegram %s failed: %s", method, type(error).__name__)
            return None
        if not answer.get("ok"):
            log.warning("Telegram %s refused: %s", method, answer.get("description"))
            return None
        return answer["result"]

    def announce(self, device, events, alert):
        """Send new events of a trap. The one that asks for a decision gets the buttons."""
        if device not in DEVICES:
            return
        place = traps.PLACES[0]
        title = f"Trap {place.number}, {place.area}"
        if traps.is_simulated(device):
            title += " (simulated)"
        for event in events:
            if event["kind"] == "decision":
                continue  # the result of the decision is sent instead
            details = {"text": f"{title}\n{event['text']}"}
            if alert and event["kind"] == alert["kind"]:
                details["reply_markup"] = buttons(alert["id"], "allow", "wait")
            for chat in self.chats:
                self.call("sendMessage", chat_id=chat, **details)

    def handle(self, update):
        """One thing that happened in Telegram: a message to the bot, or a button."""
        if "callback_query" in update:
            self.on_button(update["callback_query"])
        elif "message" in update:
            chat = update["message"]["chat"]["id"]
            text = ("This chat gets the trap alerts." if chat in self.chats else
                    f"This chat is not approved. Its ID is {chat}. "
                    "To approve it, add the ID to TELEGRAM_CHATS.")
            self.call("sendMessage", chat_id=chat, text=text)

    def on_button(self, press):
        message = press.get("message") or {}
        chat = message.get("chat", {}).get("id")
        decision, _, alert_id = press.get("data", "").partition(":")
        if chat not in self.chats or decision not in ("allow", "wait"):
            self.call("answerCallbackQuery", callback_query_id=press["id"], text="Not approved")
            return
        who = press["from"]["first_name"][:64]  # as long as a name on the dashboard may be
        done = self.decide(alert_id, decision, who)
        result = (f"{who} pressed {decision.capitalize()}" if done
                  else "This alert is no longer open")
        self.call("answerCallbackQuery", callback_query_id=press["id"], text=result)
        details = {}
        if done and decision == "wait":
            details["reply_markup"] = buttons(alert_id, "allow")  # they may still change their mind
        self.call("editMessageText", chat_id=chat, message_id=message["message_id"],
                  text=f"{message.get('text', '')}\n\n{result}", **details)

    def listen(self):
        """Ask Telegram for news until the server stops. Runs in its own thread."""
        after = 0
        while not self.stopped.is_set():
            updates = self.call("getUpdates", wait=WAIT_FOR_NEWS + 10, offset=after, timeout=WAIT_FOR_NEWS,
                                allowed_updates=NEWS)
            if updates is None:
                self.stopped.wait(RETRY_AFTER)
                continue
            for update in updates:
                after = update["update_id"] + 1
                self.receive(update)

    def receive(self, update):
        try:
            self.handle(update)
        except Exception:  # one strange message must not stop the alerts
            log.exception("Could not handle a Telegram message")

    def start(self, public_url=""):
        """Online, ask Telegram to call us, because Cloud Run sleeps. On the laptop, ask for news."""
        if public_url:
            self.call("setWebhook", url=f"{public_url}/api/v1/telegram", secret_token=self.secret,
                      allowed_updates=NEWS)
            return
        threading.Thread(target=self.listen, daemon=True, name="telegram").start()

    def stop(self):
        self.stopped.set()
