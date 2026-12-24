"""The 15 simulated traps show saved data, so they cost almost nothing online."""
from dataclasses import replace
from datetime import timedelta

import pytest

import saved_traps
from app.config import Settings
from conftest import Server
from fake_trap import FakeTrap
from test_drain import STAFF, WITH_EGGS, send_photo
from test_interval import send
from test_live_twin import FIRST, PENANG
from test_many_traps import listed, state

PAST = [(27 + hour % 24 / 12, 25 + hour % 24 / 4, 80) for hour in range(2016)]
REAL_USE = replace(Settings("k"), demo_mode=False)


def load(server, now=None):
    saved_traps.save_all(server.storage, PENANG, PAST, FIRST, now or server.clock(), REAL_USE)


@pytest.fixture
def server(tmp_path, monkeypatch):
    picture = tmp_path / "stick.png"
    picture.write_bytes(WITH_EGGS)
    monkeypatch.setattr(saved_traps, "example_picture", lambda code: picture)
    server = Server(tmp_path / "data", Settings)
    load(server)
    return server


def test_each_trap_shows_its_own_situation(server):
    rows = listed(server)
    alert = {n: (row["alert"] or {}).get("kind") for n, row in rows.items()}
    decision = {n: (row["alert"] or {}).get("decision") for n, row in rows.items()}
    status = {n: row["status"] for n, row in rows.items() if n > 1}
    assert status == {2: "fine", 3: "fine", 4: "attention", 5: "attention", 6: "attention",
                      7: "attention", 8: "fine", 9: "fine", 10: "draining", 11: "attention",
                      12: "attention", 13: "draining", 14: "attention", 15: "offline", 16: "attention"}
    assert (alert[4], decision[4]) == ("near_hatching", None)
    assert (alert[6], decision[6]) == ("hatched", None)
    assert (alert[7], decision[7]) == ("near_hatching", "wait")
    assert alert[12] == "empty"
    for number, words in ((5, "dry"), (11, "Water temperature sensor fault"), (14, "flooded"),
                          (16, "by hand")):
        assert words in " ".join(rows[number]["attention"])
    assert "allowed by" in state(server, "fake-trap-10")["our_trap"]["drain_reason"]
    assert "safety limit" in state(server, "fake-trap-13")["our_trap"]["drain_reason"]
    changes = {rows[n]["adult_change_pct"] for n in range(2, 17)}
    assert len(changes) > 8  # different places, different weather


def test_trap_1_has_a_past_and_starts_fresh_today(server):
    ours = state(server, "trap-01")["our_trap"]
    today = server.clock().date().isoformat()
    assert (ours["phase"], ours["eggs"], ours["alert"], ours["photo"]) == ("NO_WATER", None, None, None)
    assert len(ours["days"]) >= 29 and all(day["day"] < today and day["example"] for day in ours["days"])
    assert {entry["who"] for entry in ours["decisions"]} == {"Teh", "Ben"}
    assert {entry["decision"] for entry in ours["decisions"]} == {"allow", "wait"}
    assert any("safety limit" in event["text"] for event in ours["events"])  # once nobody answered
    assert listed(server)[1]["status"] == "no_data"  # it has not reported yet


def test_loading_again_later_fills_the_gap_and_keeps_real_days(server):
    trap = FakeTrap("normal", "trap-01", 1)
    for _ in range(3):
        send(server, trap, 15)
    real = server.clock().date().isoformat()
    server.clock.advance(6 * 24 * 3600)  # switched off for 6 days
    load(server)
    days = state(server, "trap-01")["our_trap"]["days"]
    names = [day["day"] for day in days]
    assert names == sorted(set(names)) and len(names) == 30
    assert [day["day"] for day in days if not day.get("example")] == [real]
    assert names[-1] == (server.clock() - timedelta(days=1)).date().isoformat()  # no gap
    assert not any(entry["time"].startswith(real) for entry in state(server, "trap-01")["our_trap"]["decisions"])


def test_every_simulated_trap_has_a_complete_page(server):
    rows = listed(server)
    assert rows[1]["status"] == "no_data" and not rows[1]["saved"]
    for number in range(2, 17):
        assert rows[number]["saved"] and rows[number]["simulated"]
        page = state(server, f"fake-trap-{number:02d}")
        assert page["trap"] and page["population"] and page["demo_mode"] is False
        assert not any(s["differs_from_trap"] for s in page["trap"]["sensors"].values())
        assert page["trap"]["led"] == page["our_trap"]["led"]
        assert rows[number]["eggs"] == (3 if saved_traps.NOW[number].picture else None)
        days = [d["day"] for d in rows[number]["days"]]
        assert days == sorted(set(days)) and len(days) == 30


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
    assert set(reads) <= {"trap-01", "fake-trap-01", "fake-wokwi-01"}
    server.clock.advance(300)
    listed(server)
    assert "fake-trap-02" in reads


def test_buttons_and_photos_are_refused(server):
    device = "fake-trap-02"
    assert send_photo(server, device=device).status_code == 409
    for path in ("skip", "capture"):
        assert server.client.post(f"/api/v1/{path}", data={"device_id": device}, headers=STAFF).status_code == 409
    alert = listed(server)[4]["alert"]
    assert server.client.post(f"/api/v1/alerts/{alert['id']}/allow", headers=STAFF).status_code == 409


def test_a_trap_that_starts_to_report_becomes_live(server):
    listed(server)
    trap = FakeTrap("normal", "fake-trap-02", 1)
    send(server, trap, 5)
    row = listed(server)[2]
    assert (row["saved"], row["status"]) == (False, "fine")
    assert row["days"][:-1]  # its past days are kept


def test_the_replay_changes_from_day_to_day(server):
    rows = listed(server)
    seen = [{day["day"]: day["status"] for day in rows[n]["days"]} for n in range(1, 17)]
    days = sorted(seen[0])[1:]
    for day in days:  # never the whole map in one colour
        assert len({trap[day] for trap in seen}) > 1
    for trap in seen:
        assert {"fine", "attention"} <= set(trap.values())


def test_past_water_follows_the_air_slowly():
    from penang_history import water_from_air
    air = [25] * 12 + [31] * 12 + [25] * 12
    water = water_from_air(air)
    assert water[0] == 25 and water[23] == 28 and water[35] == 28
    assert len(water) == len(air) and max(water) < 31
