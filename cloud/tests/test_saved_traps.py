"""The 15 simulated traps show saved data, so they cost almost nothing online."""
from dataclasses import replace

import pytest

import saved_traps
from app import live_twin
from app.config import Settings
from conftest import Server
from fake_trap import FakeTrap
from test_drain import STAFF, WITH_EGGS, send_photo
from test_interval import send
from test_live_twin import FIRST, PENANG
from test_many_traps import listed, state

PAST = [(28, 28, 80)] * 2016


@pytest.fixture
def server(tmp_path, monkeypatch):
    picture = tmp_path / "stick.png"
    picture.write_bytes(WITH_EGGS)
    monkeypatch.setattr(saved_traps, "example_pictures", lambda: [picture])
    server = Server(tmp_path / "data", Settings)
    twin = live_twin.start(PENANG, PENANG * 100, FIRST)
    for number in range(2, 17):
        server.storage.save_twin(f"fake-trap-{number:02d}", twin)
    saved_traps.save_all(server.storage, PAST, server.clock(), replace(Settings("k"), demo_mode=False))
    return server


def test_every_simulated_trap_has_a_complete_page(server):
    rows = listed(server)
    assert rows[1]["status"] == "no_data" and not rows[1]["saved"]
    for number in range(2, 17):
        assert rows[number]["saved"] and rows[number]["simulated"]
        page = state(server, f"fake-trap-{number:02d}")
        assert page["trap"] and page["population"] and page["demo_mode"] is False
        assert not any(s["differs_from_trap"] for s in page["trap"]["sensors"].values())
        assert page["trap"]["led"] == page["our_trap"]["led"]
        assert (rows[number]["eggs"] == 3) == (number in saved_traps.WITH_EGGS
                                              and page["our_trap"]["phase"] != "EMPTY")
        days = [d["day"] for d in rows[number]["days"]]
        assert days == sorted(set(days)) and len(days) == 30
    assert {rows[5]["status"], rows[15]["status"]} == {"attention", "offline"}
    assert len({row["status"] for row in rows.values()}) >= 4


def test_saved_data_does_not_move_or_go_offline(server):
    before = listed(server)
    server.clock.advance(3 * 24 * 3600)
    after = listed(server)
    assert {n: r for n, r in after.items()} == before


def test_saved_data_is_read_only_once_in_5_minutes(server, monkeypatch):
    listed(server)
    reads = []
    load = type(server.storage).load_trap
    monkeypatch.setattr(type(server.storage), "load_trap",
                        lambda self, device: reads.append(device) or load(self, device))
    for _ in range(10):
        server.clock.advance(5)
        listed(server)
    assert not [device for device in reads if device not in ("trap-01", "fake-trap-01", "fake-wokwi-01")]
    server.clock.advance(300)
    listed(server)
    assert "fake-trap-02" in reads


def test_buttons_and_photos_are_refused(server):
    device = "fake-trap-02"
    assert send_photo(server, device=device).status_code == 409
    for path in ("skip", "capture"):
        assert server.client.post(f"/api/v1/{path}", data={"device_id": device}, headers=STAFF).status_code == 409
    alert = next(r["alert"] for r in listed(server).values() if r["alert"])
    assert server.client.post(f"/api/v1/alerts/{alert['id']}/allow", headers=STAFF).status_code == 409


def test_a_trap_that_starts_to_report_becomes_live(server):
    listed(server)
    trap = FakeTrap("normal", "fake-trap-02", 1)
    send(server, trap, 5)
    row = listed(server)[2]
    assert (row["saved"], row["status"]) == (False, "fine")
    assert row["days"][:-1]  # its past days are kept


def test_made_up_days_fill_the_replay(server):
    histories = [saved_traps.made_up_days(PAST, n, server.clock())[0] for n in range(2, 17)]
    assert all(len(h) == 29 for h in histories)
    seen = {day["status"] for h in histories for day in h}
    assert seen == {"fine", "attention", "draining"}
    for same_day in zip(*histories):  # never the whole map in one colour
        assert len({day["status"] for day in same_day}) > 1
