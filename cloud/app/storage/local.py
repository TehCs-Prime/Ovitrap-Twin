"""Laptop storage: one SQLite file in the data folder."""
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

TABLES = """
CREATE TABLE IF NOT EXISTS readings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    received_at TEXT NOT NULL,
    message TEXT NOT NULL,   -- exactly what the trap sent, including raw samples
    cleaned TEXT NOT NULL    -- what the server worked out
);
CREATE INDEX IF NOT EXISTS readings_by_trap ON readings (json_extract(message, '$.device_id'), id);
CREATE TABLE IF NOT EXISTS commands (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT NOT NULL,
    type TEXT NOT NULL,
    value TEXT,
    done INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS records (
    name TEXT PRIMARY KEY,   -- 'twin-<device id>' or 'trap-<device id>', each as it is now
    record TEXT NOT NULL
);
"""


def command_name(number):
    return f"cmd-{number:04d}"


class LocalStorage:
    def __init__(self, data_dir):
        folder = Path(data_dir)
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / "ovitrap.db"
        self.photos = folder / "photos"
        with self._open() as db:
            db.executescript(TABLES)

    @contextmanager
    def _open(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        try:
            with db:  # commit, or undo everything if there was an error
                yield db
        finally:
            db.close()

    def save_reading(self, received_at, message, cleaned):
        with self._open() as db:
            db.execute(
                "INSERT INTO readings (received_at, message, cleaned) VALUES (?, ?, ?)",
                (received_at, json.dumps(message), json.dumps(cleaned)),
            )

    def latest_reading(self, device_id):
        with self._open() as db:
            row = db.execute(
                "SELECT * FROM readings WHERE json_extract(message, '$.device_id') = ? "
                "ORDER BY id DESC LIMIT 1", (device_id,)).fetchone()
        if row is None:
            return None
        return {
            "received_at": row["received_at"],
            "message": json.loads(row["message"]),
            "cleaned": json.loads(row["cleaned"]),
        }

    def _save_record(self, name, record):
        with self._open() as db:
            db.execute("INSERT OR REPLACE INTO records (name, record) VALUES (?, ?)",
                       (name, json.dumps(record)))

    def _load_record(self, name):
        with self._open() as db:
            row = db.execute("SELECT record FROM records WHERE name = ?", (name,)).fetchone()
        return json.loads(row["record"]) if row else None

    def save_twin(self, device_id, record):
        self._save_record(f"twin-{device_id}", record)

    def load_twin(self, device_id):
        return self._load_record(f"twin-{device_id}")

    def save_trap(self, device_id, record):
        self._save_record(f"trap-{device_id}", record)

    def load_trap(self, device_id):
        return self._load_record(f"trap-{device_id}")

    def save_photo(self, photo_id, steps):
        folder = self.photos / photo_id
        folder.mkdir(parents=True, exist_ok=True)
        for step, picture in steps.items():
            (folder / f"{step}.png").write_bytes(picture)

    def photo_step(self, photo_id, step):
        # Letters, digits and _ only, so a request can never reach another folder.
        if not (photo_id + step).replace("_", "").isalnum():
            return None
        file = self.photos / photo_id / f"{step}.png"
        return file.read_bytes() if file.is_file() else None

    def add_command(self, device_id, type, value=None):
        with self._open() as db:
            cursor = db.execute(
                "INSERT INTO commands (device_id, type, value) VALUES (?, ?, ?)",
                (device_id, type, value),
            )
            return command_name(cursor.lastrowid)

    def mark_commands_done(self, device_id, last_command_id):
        with self._open() as db:
            rows = db.execute("SELECT id FROM commands WHERE device_id = ?", (device_id,))
            numbers = {command_name(row["id"]): row["id"] for row in rows}
            # Ignore an ID we never sent, for example after the data folder was cleared.
            if last_command_id in numbers:
                db.execute(
                    "UPDATE commands SET done = 1 WHERE device_id = ? AND id <= ?",
                    (device_id, numbers[last_command_id]),
                )

    def pending_commands(self, device_id):
        with self._open() as db:
            rows = db.execute(
                "SELECT * FROM commands WHERE device_id = ? AND done = 0 ORDER BY id",
                (device_id,),
            ).fetchall()
        return [
            {"id": command_name(row["id"]), "type": row["type"], "value": row["value"]}
            for row in rows
        ]
