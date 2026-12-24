"""Settings, read from the environment or the .env file in the repository root."""
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
# Real use: water temperature changes slowly and the twin works in whole hours.
REAL_INTERVAL_S = 15 * 60
# The demo is real use, 60 times faster: 1 second is 1 minute. The trap measures once a second
# instead of once a minute. The water probe needs 0.75 s for each value, so faster is not possible.
DEMO_SPEED = 60
# While a trap drains, staff want to see the result soon, in the demo and in real use.
DRAIN_INTERVAL_S = 5


@dataclass(frozen=True)
class Settings:
    device_key: str
    staff_password: str = ""  # empty: nobody can use the staff routes
    storage: str = "local"
    data_dir: Path = REPO_ROOT / "data"
    gcp_project: str = ""   # only for STORAGE=gcp
    photo_bucket: str = ""  # only for STORAGE=gcp
    mqtt_host: str = ""     # empty: commands wait for the next reading
    mqtt_port: int = 1883   # 8883: encrypted, for our broker VM
    mqtt_user: str = ""     # empty: the broker needs no password
    mqtt_password: str = ""
    telegram_token: str = ""  # empty: no phone alerts
    public_url: str = ""    # online: Telegram calls this address. Empty: we ask Telegram for news
    telegram_chats: tuple[int, ...] = ()  # the chats that may press Allow and Wait
    demo_mode: bool = True
    # Placeholders until the real sensor is calibrated (IMPLEMENTATION.md, section 13).
    level_dry_below: int = 500
    level_flooded_above: int = 2800

    @property
    def interval_s(self):
        """Seconds between two readings. The trap gets this number with every answer."""
        return REAL_INTERVAL_S // DEMO_SPEED if self.demo_mode else REAL_INTERVAL_S

    @property
    def twin_hours_per_second(self):
        """How much twin time passes in 1 real second."""
        return (DEMO_SPEED if self.demo_mode else 1) / 3600


def load_settings() -> Settings:
    load_dotenv(REPO_ROOT / ".env")
    device_key = os.getenv("DEVICE_KEY", "")
    if not device_key:
        raise RuntimeError("DEVICE_KEY is not set. Copy .env.example to .env and fill it in.")
    return Settings(
        device_key=device_key,
        staff_password=os.getenv("STAFF_PASSWORD", ""),
        storage=os.getenv("STORAGE", "local"),
        data_dir=Path(os.getenv("DATA_DIR") or REPO_ROOT / "data"),
        gcp_project=os.getenv("GCP_PROJECT", ""),
        photo_bucket=os.getenv("PHOTO_BUCKET", ""),
        mqtt_host=os.getenv("MQTT_HOST", ""),
        mqtt_port=int(os.getenv("MQTT_PORT") or 1883),
        mqtt_user=os.getenv("MQTT_USER", ""),
        mqtt_password=os.getenv("MQTT_PASSWORD", ""),
        telegram_token=os.getenv("TELEGRAM_BOT_TOKEN", ""),
        public_url=os.getenv("PUBLIC_URL", "").rstrip("/"),
        telegram_chats=tuple(int(chat) for chat in os.getenv("TELEGRAM_CHATS", "").split(",")
                             if chat.strip()),
        demo_mode=os.getenv("DEMO_MODE", "true").lower() == "true",
        level_dry_below=int(os.getenv("LEVEL_DRY_BELOW", "500")),
        level_flooded_above=int(os.getenv("LEVEL_FLOODED_ABOVE", "2800")),
    )
