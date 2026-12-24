"""16 traps on one server: what happens to one must never reach another."""
import pytest

from app import live_twin
from app.traps import DEVICES, KNOWN, PLACES
from fake_trap import FakeTrap
from test_drain import NO_EGGS, STAFF, press, send_photo
from test_live_twin import FIRST, PENANG
from test_readings import EXAMPLE


def run_together(server, traps, rounds):
    for _ in range(rounds):
        server.clock.advance(5)
        for trap in traps:
            trap.tick(5)
            if not trap.is_silent():
                reply = server.post(trap.build_message())
                trap.run_commands(reply.json()["commands"])


def state(server, device):
    return server.client.get("/api/v1/state", params={"device_id": device}).json()


def listed(server):
    return {t["number"]: t for t in server.client.get("/api/v1/traps").json()["traps"]}


@pytest.fixture
def two(server):
    two = [FakeTrap(device_id=f"fake-trap-0{n}", seed=n) for n in (2, 3)]
    run_together(server, two, 2)
    return two


def test_only_trap_1_can_be_real():
    assert [p.number for p in PLACES] == list(range(1, 17)) and len({p[3:] for p in PLACES}) == 16
    assert [d for d in KNOWN if not d.startswith("fake-")] == ["trap-01"]
    assert len(KNOWN) == sum(len(devices) for devices in DEVICES.values())  # no name used twice


def test_eggs_alert_and_allow_stay_with_their_own_trap(server, two):
    first, second = two
    send_photo(server, device=first.device_id)
    send_photo(server, NO_EGGS, device=second.device_id)
    run_together(server, two, 11)
    a, b = state(server, first.device_id)["our_trap"], state(server, second.device_id)["our_trap"]
    assert (a["eggs"], a["phase"]) == (3, "ALERTED")
    assert (b["eggs"], b["phase"]) == (0, "IDLE")

    assert press(server, "allow", a["alert"]["id"]).status_code == 200
    run_together(server, two, 2)
    assert (first.drain_state, second.drain_state) == ("draining", "closed")
    assert (first.led, second.led) == ("blue", "green")


def test_two_open_alerts_each_drain_their_own_trap(server, two):
    for trap in two:
        send_photo(server, device=trap.device_id)
    run_together(server, two, 11)
    press(server, "allow", state(server, two[1].device_id)["our_trap"]["alert"]["id"])
    run_together(server, two, 1)
    assert [t.drain_state for t in two] == ["closed", "draining"]


def test_each_trap_moves_its_own_population(server):
    for device in ("fake-trap-02", "fake-trap-03"):
        server.storage.save_twin(device, live_twin.start(PENANG, PENANG * 100, FIRST))
    warm, dry = FakeTrap("normal", "fake-trap-02", 1), FakeTrap("dry", "fake-trap-03", 1)
    run_together(server, [warm, dry], 5)
    assert state(server, "fake-trap-02")["population"]["trap_hours"] == 20
    assert state(server, "fake-trap-03")["population"]["trap_hours"] == 0


def test_list_of_traps(server):
    traps = [FakeTrap(s, f"fake-trap-{n:02d}", n)
             for n, s in ((2, "normal"), (5, "dry"), (15, "offline"))]
    run_together(server, traps, 8)
    rows = listed(server)
    assert len(rows) == 16
    assert {n: rows[n]["status"] for n in (1, 2, 5, 15)} == {
        1: "no_data", 2: "fine", 5: "attention", 15: "offline"}
    assert (rows[1]["simulated"], rows[2]["simulated"]) == (False, True)
    assert rows[5]["area"] == "Taman Brown"
    assert [e["text"] for e in rows[5]["events"]] == ["The trap is dry"]  # noted once, not 8 times


def test_stand_in_for_trap_1_is_labelled_and_never_mixed_with_the_real_one(server):
    run_together(server, [FakeTrap(seed=1)], 2)
    assert listed(server)[1]["simulated"] is True
    server.clock.advance(5)
    server.post(EXAMPLE)  # now the real board reports
    row = listed(server)[1]
    assert (row["device_id"], row["simulated"]) == ("trap-01", False)
    assert server.state()["trap"]["seq"] == EXAMPLE["seq"]
    assert state(server, "fake-trap-01")["trap"]["seq"] == 2


def test_unknown_trap_is_refused(server):
    assert server.post(EXAMPLE | {"device_id": "trap-99"}).status_code == 404
    assert send_photo(server, device="trap-99").status_code == 404
    assert server.client.get("/api/v1/state?device_id=trap-99").status_code == 404
    no_trap = server.client.post("/api/v1/photos", files={"image": ("p.png", NO_EGGS)}, headers=STAFF)
    assert no_trap.status_code == 422  # never guess which trap a photo belongs to


def test_events_tell_the_story_and_stay_short(server, two):
    send_photo(server, device="fake-trap-02")
    run_together(server, two, 11)
    press(server, "allow", state(server, "fake-trap-02")["our_trap"]["alert"]["id"])
    run_together(server, two, 6)
    press(server, "allow", state(server, "fake-trap-02")["our_trap"]["alert"]["id"])
    events = state(server, "fake-trap-02")["our_trap"]["events"]
    assert [e["kind"] for e in events] == ["near_hatching", "decision", "drain", "empty", "decision"]
    from app import drain
    record = drain.new_record()
    for _ in range(50):
        drain._note(record, "attention", "x", server.clock())
    assert len(record["events"]) == drain.KEEP_EVENTS


def test_replay_keeps_one_line_per_day_and_leaves_gaps(server):
    trap = FakeTrap("normal", "fake-trap-02", 1)
    run_together(server, [trap], 3)
    server.clock.advance(2 * 24 * 3600)  # a day without any reading
    run_together(server, [trap], 2)
    days = listed(server)[2]["days"]
    assert [d["day"] for d in days] == ["2026-12-28", "2026-12-30"]
    assert days[0] == {"day": "2026-12-28", "status": "fine", "eggs": None}


def test_a_new_stick_keeps_the_past_days(server, two):
    before = listed(server)[2]["days"]
    from app import drain
    record = server.storage.load_trap("fake-trap-02")
    drain._raise_alert(record, "empty", "x", server.clock())
    drain.decide(record, record["alert"]["id"], "allow", "Aina", server.clock())
    assert record["days"] == before != []
