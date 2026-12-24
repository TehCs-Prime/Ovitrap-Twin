"""API routes. Run from the cloud folder: uvicorn app.main:app --reload"""
import hmac
import threading
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import Depends, FastAPI, Form, Header, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import drain, live_twin, traps
from .cleaning import clean_reading
from .config import DRAIN_INTERVAL_S, Settings, load_settings
from .egg_counter import PhotoProblem, count_photo, read_photo, to_png
from .models import Reading, ReadingReply
from .push import push
from .state import build_state, is_online, seconds_since, summary, twin_blockers
from .storage import get_storage
from .telegram import Telegram

STATIC = Path(__file__).resolve().parent / "static"
MALAYSIA = timezone(timedelta(hours=8))
# Simulated traps show saved data. Reading it again only this often saves the free limit online.
SAVED_FOR_S = 300


def malaysia_now():
    return datetime.now(MALAYSIA)


def create_app(settings: Settings, now=malaysia_now) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app):
        if telegram:
            telegram.start(settings.public_url)
        yield
        if telegram:
            telegram.stop()

    app = FastAPI(title="Ovitrap Twin", lifespan=lifespan)
    storage = get_storage(settings)
    app.state.storage = storage
    saved_states = {}  # device: (when we read it, its state)
    changing = threading.Lock()  # a reading, a photo and a button must not overwrite each other

    def staff_only(x_staff_password: Annotated[str, Header()] = ""):
        right = settings.staff_password
        if not right or not hmac.compare_digest(x_staff_password.encode(), right.encode()):
            raise HTTPException(401, "Wrong or missing staff password")

    def hours_covered(previous, time):
        """Twin hours this reading stands for: the time since the last one, or 0 after a gap."""
        seconds = seconds_since(previous, time) if previous else 0
        return seconds * settings.twin_hours_per_second if is_online(seconds, settings) else 0

    def known_trap(device):
        if device not in traps.KNOWN:
            raise HTTPException(404, f"Unknown trap: {device}")

    def full_state(device, latest):
        record = storage.load_trap(device)
        saved = bool(record and record.get("saved_at"))
        # Saved data stays as it was when it was made, and that was in normal time.
        time = datetime.fromisoformat(record["saved_at"]) if saved else now()
        speed = replace(settings, demo_mode=False) if saved else settings
        return build_state(device, latest, storage.load_twin(device), record, time, speed) | {
            "saved": saved}

    def trap_state(device):
        kept_at, state = saved_states.get(device, (None, None))
        if state is None or (now() - kept_at).total_seconds() > SAVED_FOR_S:
            state = full_state(device, storage.latest_reading(device))
            if state["saved"]:
                saved_states[device] = now(), state
        return state

    def live_trap(device):
        """The record of a trap that reports. Buttons and photos are not for saved data."""
        known_trap(device)
        record = storage.load_trap(device) or drain.new_record()
        if record.get("saved_at"):
            raise HTTPException(409, "This simulated trap shows saved data, so it cannot be changed")
        return record

    def update_population(device, cleaned, hours):
        """If a sensor has a fault, that time is left out, not guessed."""
        record = storage.load_twin(device)
        if record and hours and not twin_blockers(True, cleaned):
            reading = [cleaned["sensors"][name]["value"]
                       for name in ("water_temp_c", "air_temp_c", "humidity_pct")]
            live_twin.add_reading(record, reading, hours)
            storage.save_twin(device, record)

    def save_trap(device, record, news):
        """Save, and add what is new to the list for the phones."""
        before = (storage.load_trap(device) or {}).get("events", [])
        storage.save_trap(device, record)
        new = [event for event in record["events"] if event not in before]
        if telegram and new:
            news.append((device, new, record["alert"]))

    def tell_phones(news):
        """After saving, but before our answer: Cloud Run slows the server down once it answered."""
        for item in news:
            telegram.announce(*item)

    def set_led(device, record, shown):
        """Only if the trap shows, or is about to show, the wrong colour."""
        waiting = [c["value"] for c in storage.pending_commands(device) if c["type"] == "SET_LED"]
        if drain.led(record) != (waiting or [shown])[-1]:
            storage.add_command(device, "SET_LED", drain.led(record))

    def update_trap(message, cleaned, hours, time, news):
        device = message["device_id"]
        record = storage.load_trap(device) or drain.new_record()
        if record.get("saved_at"):  # it reports now, so it starts again as a live trap
            record = drain.new_record() | {"days": record["days"]}
            saved_states.pop(device, None)
        for type, value in drain.on_reading(record, message, cleaned, time, hours,
                                            settings.twin_hours_per_second):
            storage.add_command(device, type, value)
        set_led(device, record, message["led"])
        save_trap(device, record, news)

    def reply_for(device):
        phase = (storage.load_trap(device) or {}).get("phase")
        interval = DRAIN_INTERVAL_S if phase in ("ALLOWED", "DRAINING") else settings.interval_s
        return ReadingReply(ok=True, server_time=now().isoformat(timespec="seconds"),
                            interval_s=interval,
                            commands=storage.pending_commands(device))

    def decide(alert_id, decision, who):
        """Allow or Wait, from the dashboard or from Telegram. False: that alert is closed."""
        news = []
        with changing:
            # The alert decides which trap acts, so a button can never drain another trap.
            for device in sorted(traps.KNOWN):
                record = storage.load_trap(device)
                if (record and record["alert"] and record["alert"]["id"] == alert_id
                        and not record.get("saved_at")):
                    break
            else:
                return False
            commands = drain.decide(record, alert_id, decision, who, now())
            for type, value in commands:
                storage.add_command(device, type, value)
            save_trap(device, record, news)
        if commands and settings.mqtt_host:
            # Before the answer to staff: Cloud Run slows the server down once it has answered.
            push(settings, device, reply_for(device))
        tell_phones(news)
        return True

    telegram = (Telegram(settings.telegram_token, settings.telegram_chats, decide)
                if settings.telegram_token else None)
    app.state.telegram = telegram

    @app.post("/api/v1/readings", response_model=ReadingReply, response_model_exclude_none=True)
    def receive_reading(reading: Reading,
                        x_device_key: Annotated[str, Header()] = ""):
        if not hmac.compare_digest(x_device_key.encode(), settings.device_key.encode()):
            raise HTTPException(401, "Wrong or missing device key")

        known_trap(reading.device_id)
        message = reading.model_dump()
        cleaned = clean_reading(
            message["raw"],
            message["clean"],
            settings.level_dry_below,
            settings.level_flooded_above,
        )
        news = []
        with changing:
            time = now()
            hours = hours_covered(storage.latest_reading(reading.device_id), time)
            if reading.last_command_id:
                storage.mark_commands_done(reading.device_id, reading.last_command_id)
            update_population(reading.device_id, cleaned, hours)
            update_trap(message, cleaned, hours, time, news)
            storage.save_reading(time.isoformat(), message, cleaned)
        tell_phones(news)
        return reply_for(reading.device_id)

    @app.post("/api/v1/photos", dependencies=[Depends(staff_only)])
    def receive_photo(image: UploadFile, device_id: Annotated[str, Form()],
                      scanned: Annotated[bool, Form()] = False):
        live_trap(device_id)
        try:
            eggs, steps = count_photo(read_photo(image.file.read()), scanned)
        except PhotoProblem as problem:
            raise HTTPException(422, str(problem))
        photo_id = uuid4().hex
        storage.save_photo(photo_id, {step: to_png(picture) for step, picture in steps.items()})
        photo = {"id": photo_id, "aedes_count": eggs,
                 "steps": {step: f"/api/v1/photos/{photo_id}/{step}" for step in steps}}
        news = []
        with changing:
            record = live_trap(device_id)
            drain.on_photo(record, photo, now())
            save_trap(device_id, record, news)
        tell_phones(news)
        return photo

    @app.post("/api/v1/capture", dependencies=[Depends(staff_only)])
    def ask_for_photo(device_id: Annotated[str, Form()]):
        """Ask the camera page to take a photo of this trap's stick."""
        with changing:
            record = live_trap(device_id)
            drain.ask_photo(record, now())
            storage.save_trap(device_id, record)
        return {"ok": True}

    @app.post("/api/v1/skip", dependencies=[Depends(staff_only)])
    def skip_time(device_id: Annotated[str, Form()],
                  x_staff_name: Annotated[str, Header(max_length=64)] = "staff"):
        """Demo only: jump to the next event, so nobody waits an hour for the eggs to grow."""
        if not settings.demo_mode:
            raise HTTPException(409, "Skip works only in the demo")
        news = []
        with changing:
            record, latest, time = live_trap(device_id), storage.latest_reading(device_id), now()
            if latest is None or record["phase"] not in ("IDLE", "ALERTED"):
                raise HTTPException(409, "Nothing to skip to. The trap needs water first")
            if record["phase"] == "IDLE" and not record["eggs"]["count"]:
                raise HTTPException(409, "Nothing to skip to. Add a photo with eggs first")
            reasons = twin_blockers(is_online(seconds_since(latest, time), settings),
                                    latest["cleaned"])
            if reasons:
                raise HTTPException(409, f"Cannot skip: {', '.join(reasons)}")
            water = latest["cleaned"]["sensors"]["water_temp_c"]["value"]
            skipped = drain.skip(record, water, x_staff_name, time, settings.twin_hours_per_second)
            if skipped is None:
                raise HTTPException(409, "At this water temperature the eggs hardly grow")
            hours, commands = skipped
            update_population(device_id, latest["cleaned"], hours)
            for type, value in commands:
                storage.add_command(device_id, type, value)
            set_led(device_id, record, latest["message"]["led"])
            save_trap(device_id, record, news)
        if settings.mqtt_host:
            push(settings, device_id, reply_for(device_id))
        tell_phones(news)
        return {"ok": True, "skipped_hours": hours}

    @app.get("/api/v1/photos/{photo_id}/{step}")
    def get_photo_step(photo_id: str, step: str):
        picture = storage.photo_step(photo_id, step)
        if picture is None:
            raise HTTPException(404, "No such picture")
        return Response(picture, media_type="image/png")

    @app.post("/api/v1/alerts/{alert_id}/{decision}", dependencies=[Depends(staff_only)])
    def decide_alert(alert_id: str, decision: Literal["allow", "wait"],
                     x_staff_name: Annotated[str, Header(max_length=64)] = "staff"):
        if not decide(alert_id, decision, x_staff_name):
            raise HTTPException(409, "This alert is no longer open")
        return {"ok": True}

    @app.post("/api/v1/telegram", include_in_schema=False)
    def telegram_calls(update: dict,
                       x_telegram_bot_api_secret_token: Annotated[str, Header()] = ""):
        """Online, Telegram brings every message and button press here."""
        if not telegram or not hmac.compare_digest(x_telegram_bot_api_secret_token.encode(),
                                                   telegram.secret.encode()):
            raise HTTPException(401, "Only Telegram may call this")
        telegram.receive(update)
        return {"ok": True}

    # The built pages. Their source is in dashboard/.
    app.mount("/assets", StaticFiles(directory=STATIC / "assets"))

    @app.get("/")
    def dashboard():
        return FileResponse(STATIC / "index.html")

    def state_of_place(number):
        if len(traps.DEVICES[number]) == 1:
            return trap_state(traps.DEVICES[number][0])
        return full_state(*traps.newest(number, storage.latest_reading))

    @app.get("/api/v1/state")
    def get_state(device_id: str | None = None):
        """Everything about one trap. Without a device ID: trap 1."""
        if device_id is None:
            return full_state(*traps.newest(1, storage.latest_reading))
        known_trap(device_id)
        return trap_state(device_id)

    @app.get("/api/v1/traps")
    def get_traps():
        """One line for each of the 16 traps, for the map and the trap list."""
        return {"server_time": now().isoformat(timespec="seconds"),
                "demo_mode": settings.demo_mode,
                "traps": [summary(place, state_of_place(place.number)) for place in traps.PLACES]}

    return app


app = create_app(load_settings())
