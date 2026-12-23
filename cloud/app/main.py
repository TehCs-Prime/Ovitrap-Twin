"""API routes. Run from the cloud folder: uvicorn app.main:app --reload"""
import hmac
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import Depends, FastAPI, Header, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse

from . import drain, live_twin
from .cleaning import clean_reading
from .config import Settings, load_settings
from .egg_counter import PhotoProblem, count_photo, read_photo, to_png
from .models import Reading, ReadingReply
from .state import build_state, is_online, seconds_since, twin_blockers
from .storage import get_storage

STATIC = Path(__file__).resolve().parent / "static"
MALAYSIA = timezone(timedelta(hours=8))


def malaysia_now():
    return datetime.now(MALAYSIA)


def create_app(settings: Settings, now=malaysia_now) -> FastAPI:
    app = FastAPI(title="Ovitrap Twin")
    storage = get_storage(settings)
    app.state.storage = storage
    changing = threading.Lock()  # a reading, a photo and a button must not overwrite each other

    def staff_only(x_staff_password: Annotated[str, Header()] = ""):
        right = settings.staff_password
        if not right or not hmac.compare_digest(x_staff_password.encode(), right.encode()):
            raise HTTPException(401, "Wrong or missing staff password")

    def hours_covered(previous, time):
        """Twin hours this reading stands for: the time since the last one, or 0 after a gap."""
        seconds = seconds_since(previous, time) if previous else 0
        return seconds * settings.twin_hours_per_second if is_online(seconds, settings) else 0

    def update_population(cleaned, hours):
        """If a sensor has a fault, that time is left out, not guessed."""
        record = storage.load_twin()
        if record and hours and not twin_blockers(True, cleaned):
            reading = [cleaned["sensors"][name]["value"]
                       for name in ("water_temp_c", "air_temp_c", "humidity_pct")]
            live_twin.add_reading(record, reading, hours)
            storage.save_twin(record)

    def update_trap(message, cleaned, hours, time):
        record = storage.load_trap() or drain.new_record()
        device = message["device_id"]
        for type, value in drain.on_reading(record, message, cleaned, time, hours,
                                            settings.twin_hours_per_second):
            storage.add_command(device, type, value)
        # Set the LED only if the trap shows, or is about to show, the wrong colour.
        waiting = [c["value"] for c in storage.pending_commands(device) if c["type"] == "SET_LED"]
        if drain.led(record) != (waiting or [message["led"]])[-1]:
            storage.add_command(device, "SET_LED", drain.led(record))
        storage.save_trap(record)

    @app.post("/api/v1/readings", response_model=ReadingReply, response_model_exclude_none=True)
    def receive_reading(reading: Reading, x_device_key: Annotated[str, Header()] = ""):
        if not hmac.compare_digest(x_device_key.encode(), settings.device_key.encode()):
            raise HTTPException(401, "Wrong or missing device key")

        message = reading.model_dump()
        cleaned = clean_reading(
            message["raw"],
            message["clean"],
            settings.level_dry_below,
            settings.level_flooded_above,
        )
        with changing:
            time = now()
            hours = hours_covered(storage.latest_reading(), time)
            if reading.last_command_id:
                storage.mark_commands_done(reading.device_id, reading.last_command_id)
            update_population(cleaned, hours)
            update_trap(message, cleaned, hours, time)
            storage.save_reading(time.isoformat(), message, cleaned)
        return {
            "ok": True,
            "server_time": now().isoformat(timespec="seconds"),
            "interval_s": settings.interval_s,
            "commands": storage.pending_commands(reading.device_id),
        }

    @app.post("/api/v1/photos", dependencies=[Depends(staff_only)])
    def receive_photo(image: UploadFile):
        try:
            eggs, steps = count_photo(read_photo(image.file.read()))
        except PhotoProblem as problem:
            raise HTTPException(422, str(problem))
        photo_id = uuid4().hex
        storage.save_photo(photo_id, {step: to_png(picture) for step, picture in steps.items()})
        photo = {"id": photo_id, "aedes_count": eggs,
                 "steps": {step: f"/api/v1/photos/{photo_id}/{step}" for step in steps}}
        with changing:
            record = storage.load_trap() or drain.new_record()
            drain.on_photo(record, photo, now())
            storage.save_trap(record)
        return photo

    @app.get("/api/v1/photos/{photo_id}/{step}")
    def get_photo_step(photo_id: str, step: str):
        picture = storage.photo_step(photo_id, step)
        if picture is None:
            raise HTTPException(404, "No such picture")
        return Response(picture, media_type="image/png")

    @app.post("/api/v1/alerts/{alert_id}/{decision}", dependencies=[Depends(staff_only)])
    def decide_alert(alert_id: str, decision: Literal["allow", "wait"],
                     x_staff_name: Annotated[str, Header(max_length=64)] = "staff"):
        with changing:
            record, latest = storage.load_trap(), storage.latest_reading()
            commands = record and drain.decide(record, alert_id, decision, x_staff_name, now())
            if commands is None:
                raise HTTPException(409, "This alert is no longer open")
            for type, value in commands:
                storage.add_command(latest["message"]["device_id"], type, value)
            storage.save_trap(record)
        return {"ok": True}

    @app.get("/")
    def dashboard():
        return FileResponse(STATIC / "dashboard.html")

    @app.get("/api/v1/state")
    def get_state():
        return build_state(storage.latest_reading(), storage.load_twin(), storage.load_trap(), now(),
                           settings)

    return app


app = create_app(load_settings())
