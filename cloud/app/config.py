"""Settings, read from the environment or the .env file in the repository root."""
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    device_key: str
    staff_password: str = ""  # empty: nobody can use the staff routes
    storage: str = "local"
    data_dir: Path = REPO_ROOT / "data"
    gcp_project: str = ""   # only for STORAGE=gcp
    photo_bucket: str = ""  # only for STORAGE=gcp
    demo_mode: bool = True
    interval_s: int = 5
    # Placeholders until the real sensor is calibrated (IMPLEMENTATION.md, section 13).
    level_dry_below: int = 500
    level_flooded_above: int = 2800

    @property
    def twin_hours_per_second(self):
        """Demo: 1 real second is 1 hour in the twin, because mosquitoes grow over days."""
        return 1 if self.demo_mode else 1 / 3600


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
        demo_mode=os.getenv("DEMO_MODE", "true").lower() == "true",
        level_dry_below=int(os.getenv("LEVEL_DRY_BELOW", "500")),
        level_flooded_above=int(os.getenv("LEVEL_FLOODED_ABOVE", "2800")),
    )
