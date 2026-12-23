"""One storage interface. Nothing outside this folder knows which version is in use."""
from typing import Protocol


class Storage(Protocol):
    def save_reading(self, received_at: str, message: dict, cleaned: dict) -> None: ...

    def latest_reading(self) -> dict | None:
        """{"received_at", "message", "cleaned"} of the newest reading, or None."""

    def add_command(self, device_id: str, type: str, value: str | None = None) -> str:
        """Queue a command for the trap and return its ID."""

    def mark_commands_done(self, device_id: str, last_command_id: str) -> None:
        """Mark this command, and those queued before it for this trap, as done."""

    def pending_commands(self, device_id: str) -> list[dict]:
        """Commands not done yet, oldest first."""


def get_storage(settings) -> Storage:
    if settings.storage == "local":
        from .local import LocalStorage

        return LocalStorage(settings.data_dir)
    raise RuntimeError(f"STORAGE={settings.storage} is not available yet. Use STORAGE=local.")
