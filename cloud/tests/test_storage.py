"""Both storages must behave the same. Google's services are replaced by small stand-ins here, so
the real ones are only checked after going online."""
import pytest
from google.api_core.exceptions import NotFound

from app.storage.gcp import GcpStorage
from app.storage.local import LocalStorage


class Found:
    def __init__(self, data):
        self.exists, self.data = data is not None, data

    def to_dict(self):
        return self.data


class Collection:
    def __init__(self):
        self.rows = {}

    def document(self, name):
        rows = self.rows

        class Document:
            def set(self, data):
                rows[name] = data

            def get(self):
                return Found(rows.get(name))
        return Document()

    def add(self, data):
        self.rows[len(self.rows)] = data

    def order_by(self, field, direction):
        assert direction == "DESCENDING"
        ordered = sorted(self.rows.values(), key=lambda row: row[field], reverse=True)

        class Query:
            def limit(self, count):
                self.count = count
                return self

            def stream(self):
                return iter([Found(row) for row in ordered[:self.count]])
        return Query()


class Database:
    def __init__(self):
        self.collections = {}

    def collection(self, name):
        return self.collections.setdefault(name, Collection())


class Files:
    def __init__(self):
        self.data = {}

    def bucket(self, name):
        return self

    def blob(self, path):
        data = self.data

        class Blob:
            def upload_from_string(self, content, content_type):
                data[path] = content

            def download_as_bytes(self):
                if path not in data:
                    raise NotFound(path)
                return data[path]
        return Blob()


@pytest.fixture(params=["local", "gcp"])
def storage(request, tmp_path):
    if request.param == "local":
        return LocalStorage(tmp_path)
    return GcpStorage("project", "bucket", database=Database(), files=Files())


def test_newest_reading(storage):
    assert storage.latest_reading("a") is None
    for second, device in enumerate("aab", start=1):
        storage.save_reading(f"2026-12-28T10:00:0{second}+08:00",
                             {"device_id": device, "seq": second}, {"x": None})
    assert storage.latest_reading("a") == {"received_at": "2026-12-28T10:00:02+08:00",
                                           "message": {"device_id": "a", "seq": 2},
                                           "cleaned": {"x": None}}
    assert storage.latest_reading("b")["message"]["seq"] == 3


def test_commands(storage):
    first = storage.add_command("a", "SET_LED", "red")
    other = storage.add_command("b", "DRAIN")
    second = storage.add_command("a", "DRAIN")
    assert storage.pending_commands("a") == [
        {"id": first, "type": "SET_LED", "value": "red"}, {"id": second, "type": "DRAIN", "value": None}]
    for unknown in ("cmd-9999", other):
        storage.mark_commands_done("a", unknown)
    assert len(storage.pending_commands("a")) == 2
    storage.mark_commands_done("a", first)
    storage.mark_commands_done("a", first)
    assert [c["id"] for c in storage.pending_commands("a")] == [second]
    storage.mark_commands_done("a", second)
    assert storage.pending_commands("a") == [] and len(storage.pending_commands("b")) == 1
    assert storage.add_command("a", "DRAIN") not in (first, second, other)


def test_records(storage):
    for save, load in ((storage.save_twin, storage.load_twin), (storage.save_trap, storage.load_trap)):
        assert load("a") is None
        save("a", {"history": [{"egg": 1.5}], "nothing": None})
        assert load("a") == {"history": [{"egg": 1.5}], "nothing": None}
        assert load("b") is None
    storage.save_trap("a", None)
    assert storage.load_trap("a") is None and storage.load_twin("a")


def test_photos(storage):
    storage.save_photo("abc1", {"dark_spots": b"picture"})
    assert storage.photo_step("abc1", "dark_spots") == b"picture"
    assert storage.photo_step("abc1", "missing") is None
    assert storage.photo_step("..", "ovitrap") is None
