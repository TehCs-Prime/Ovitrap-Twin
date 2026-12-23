"""API routes. Run from the cloud folder: uvicorn app.main:app --reload"""
import hmac
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import FastAPI, Header, HTTPException

from .cleaning import clean_reading
from .config import Settings, load_settings
from .models import Reading, ReadingReply
from .state import build_state
from .storage import get_storage

MALAYSIA = timezone(timedelta(hours=8))


def malaysia_now():
    return datetime.now(MALAYSIA)


def create_app(settings: Settings, now=malaysia_now) -> FastAPI:
    app = FastAPI(title="Ovitrap Twin")
    storage = get_storage(settings)
    app.state.storage = storage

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
        received_at = now().isoformat()
        storage.save_reading(received_at, message, cleaned)

        if reading.last_command_id:
            storage.mark_commands_done(reading.device_id, reading.last_command_id)
        return {
            "ok": True,
            "server_time": now().isoformat(timespec="seconds"),
            "interval_s": settings.interval_s,
            "commands": storage.pending_commands(reading.device_id),
        }

    @app.get("/api/v1/state")
    def get_state():
        return build_state(storage.latest_reading(), now(), settings)

    return app


app = create_app(load_settings())
