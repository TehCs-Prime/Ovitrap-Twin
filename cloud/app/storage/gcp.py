"""Google Cloud storage: Firestore for records and readings, a Cloud Storage bucket for photos.

Each record is kept as one JSON text, exactly as in the laptop storage.
Run only one server at a time (--max-instances 1): the commands list is read, then written back.
"""
import json

from google.api_core.exceptions import NotFound
from google.cloud import firestore, storage


class GcpStorage:
    def __init__(self, project, bucket, database=None, files=None):
        database = database or firestore.Client(project=project)
        self.records = database.collection("records")
        self.database = database
        self.bucket = (files or storage.Client(project=project)).bucket(bucket)

    def _save_record(self, name, record):
        self.records.document(name).set({"json": json.dumps(record)})

    def _load_record(self, name):
        found = self.records.document(name).get()
        return json.loads(found.to_dict()["json"]) if found.exists else None

    def _readings(self, device_id):
        return self.database.collection(f"readings-{device_id}")

    def save_reading(self, received_at, message, cleaned):
        self._readings(message["device_id"]).add(
            {"received_at": received_at, "message": json.dumps(message),
             "cleaned": json.dumps(cleaned)})

    def latest_reading(self, device_id):
        newest = self._readings(device_id).order_by(
            "received_at", direction="DESCENDING").limit(1)
        for found in newest.stream():
            row = found.to_dict()
            return {"received_at": row["received_at"], "message": json.loads(row["message"]),
                    "cleaned": json.loads(row["cleaned"])}
        return None

    def _commands(self):
        return self._load_record("commands") or {"last": 0, "waiting": []}

    def add_command(self, device_id, type, value=None):
        commands = self._commands()
        commands["last"] += 1
        name = f"cmd-{commands['last']:04d}"
        commands["waiting"].append(
            {"number": commands["last"], "id": name, "device_id": device_id, "type": type,
             "value": value})
        self._save_record("commands", commands)
        return name

    def mark_commands_done(self, device_id, last_command_id):
        commands = self._commands()
        done = [c["number"] for c in commands["waiting"]
                if c["device_id"] == device_id and c["id"] == last_command_id]
        # Not in the list: already marked as done, or an ID we never sent to this trap.
        if done:
            commands["waiting"] = [c for c in commands["waiting"]
                                   if c["device_id"] != device_id or c["number"] > done[0]]
            self._save_record("commands", commands)

    def pending_commands(self, device_id):
        return [{"id": c["id"], "type": c["type"], "value": c["value"]}
                for c in self._commands()["waiting"] if c["device_id"] == device_id]

    def save_twin(self, device_id, record):
        self._save_record(f"twin-{device_id}", record)

    def load_twin(self, device_id):
        return self._load_record(f"twin-{device_id}")

    def save_trap(self, device_id, record):
        self._save_record(f"trap-{device_id}", record)

    def load_trap(self, device_id):
        return self._load_record(f"trap-{device_id}")

    def save_photo(self, photo_id, steps):
        for step, picture in steps.items():
            self.bucket.blob(f"photos/{photo_id}/{step}.png").upload_from_string(
                picture, content_type="image/png")

    def photo_step(self, photo_id, step):
        if not (photo_id + step).replace("_", "").isalnum():
            return None
        try:
            return self.bucket.blob(f"photos/{photo_id}/{step}.png").download_as_bytes()
        except NotFound:
            return None
