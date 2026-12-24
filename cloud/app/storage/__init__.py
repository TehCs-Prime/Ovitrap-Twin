"""One storage interface. Every trap has its own readings and records. Nothing outside this folder knows which version is in use."""
from typing import Protocol


class Storage(Protocol):
    def save_reading(self, received_at: str, message: dict, cleaned: dict) -> None: ...

    def latest_reading(self, device_id: str) -> dict | None:
        """{"received_at", "message", "cleaned"} of its newest reading, or None."""

    def add_command(self, device_id: str, type: str, value: str | None = None) -> str:
        """Queue a command for the trap and return its ID."""

    def mark_commands_done(self, device_id: str, last_command_id: str) -> None:
        """Mark this command, and those queued before it for this trap, as done."""

    def pending_commands(self, device_id: str) -> list[dict]:
        """Commands not done yet, oldest first."""

    def save_twin(self, device_id: str, record: dict) -> None:
        """Replace the population twin of this trap."""

    def load_twin(self, device_id: str) -> dict | None:
        """The saved population twin, or None if past weather was never loaded."""

    def save_trap(self, device_id: str, record: dict | None) -> None:
        """Replace the saved record of this trap. None starts again from nothing."""

    def load_trap(self, device_id: str) -> dict | None:
        """The saved record of this trap, or None."""

    def save_photo(self, photo_id: str, steps: dict[str, bytes]) -> None:
        """Keep the PNG picture of each processing step."""

    def photo_step(self, photo_id: str, step: str) -> bytes | None:
        """One PNG picture, or None if there is no such picture."""


def get_storage(settings) -> Storage:
    if settings.storage == "local":
        from .local import LocalStorage

        return LocalStorage(settings.data_dir)
    if settings.storage == "gcp":
        if not (settings.gcp_project and settings.photo_bucket):
            raise RuntimeError("STORAGE=gcp also needs GCP_PROJECT and PHOTO_BUCKET.")
        from .gcp import GcpStorage

        return GcpStorage(settings.gcp_project, settings.photo_bucket)
    raise RuntimeError(f"Unknown STORAGE={settings.storage}. Use local or gcp.")
