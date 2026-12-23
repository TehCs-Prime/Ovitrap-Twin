"""Message formats between the trap and the cloud (IMPLEMENTATION.md, section 4)."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

# A sample is a normal number, or null when the sensor gave nothing.
Number = Annotated[float, Field(allow_inf_nan=False)]
Samples = Annotated[list[Number | None], Field(max_length=50)]


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")  # an unknown or misspelt field is an error


class RawSamples(Message):
    water_temp_c: Samples
    air_temp_c: Samples
    humidity_pct: Samples
    water_level_adc: Samples


class CleanValues(Message):
    water_temp_c: Number | None
    air_temp_c: Number | None
    humidity_pct: Number | None
    water_level_adc: Number | None


class Reading(Message):
    device_id: Annotated[str, Field(min_length=1, max_length=64)]
    seq: Annotated[int, Field(ge=0)]
    uptime_ms: Annotated[int, Field(ge=0)]
    raw: RawSamples
    clean: CleanValues
    drain_state: Literal["closed", "draining", "open"]
    led: Literal["off", "red", "blue", "green"]
    last_command_id: str | None  # null until the trap has done its first command


class Command(Message):
    id: str
    type: Literal["SET_LED", "DRAIN", "CLOSE_DRAIN"]
    value: Literal["off", "red", "blue", "green"] | None = None  # only for SET_LED


class ReadingReply(Message):
    ok: bool
    server_time: str
    interval_s: int
    commands: list[Command]
