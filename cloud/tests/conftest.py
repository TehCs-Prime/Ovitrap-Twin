import os
import tempfile
from datetime import datetime, timedelta

# Set before app.main is imported, so tests never touch the real key or data folder.
os.environ["DEVICE_KEY"] = "test-key"
os.environ["STORAGE"] = "local"
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="ovitrap-test-")

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import MALAYSIA, create_app


class Clock:
    def __init__(self):
        self.time = datetime(2026, 12, 28, 10, 0, 0, tzinfo=MALAYSIA)

    def __call__(self):
        return self.time

    def advance(self, seconds):
        self.time += timedelta(seconds=seconds)


class TestSpeed(Settings):
    """1 second is 1 hour and a reading every 5 seconds, so that most tests stay short.

    The real demo speed has its own tests in test_interval.py and test_skip.py.
    """
    __test__ = False  # not a test, for pytest
    interval_s = 5
    twin_hours_per_second = 1


class Server:
    """The app with its own empty data folder and a clock the test controls."""

    def __init__(self, folder, speed=TestSpeed, **settings):
        self.clock = Clock()
        self.app = create_app(speed(device_key="test-key", staff_password="test-staff", data_dir=folder, **settings), now=self.clock)
        self.storage = self.app.state.storage
        self.client = TestClient(self.app)

    def post(self, message, key="test-key"):
        return self.client.post("/api/v1/readings", json=message, headers={"X-Device-Key": key})

    def state(self):
        return self.client.get("/api/v1/state").json()

    def run(self, trap, rounds):
        """Let the fake trap talk to the server, one reading every 5 seconds."""
        for _ in range(rounds):
            self.clock.advance(5)
            trap.tick(5)
            if not trap.is_silent():
                reply = self.post(trap.build_message())
                assert reply.status_code == 200, reply.text
                trap.run_commands(reply.json()["commands"])


@pytest.fixture
def server(tmp_path):
    return Server(tmp_path)
