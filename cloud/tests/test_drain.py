"""Photo -> egg timing -> alert -> Allow -> drain, with the fake trap.

Test speed: 1 real second is 1 twin hour, so one round of 5 seconds is 5 twin hours.
At the fake trap's 29 C the formulas give hatching after about 3.2 days, or 77 seconds.
"""
import numpy as np
import pytest

from app.egg_counter import to_png
from fake_trap import FakeTrap
from test_egg_counter import EGGS, drawn_photo

STAFF = {"X-Staff-Password": "test-staff", "X-Staff-Name": "Aina"}
WITH_EGGS = to_png(drawn_photo(EGGS))
NO_EGGS = to_png(drawn_photo())


def send_photo(server, picture=WITH_EGGS, headers=STAFF, device="fake-trap-01"):
    return server.client.post("/api/v1/photos", files={"image": ("p.png", picture)},
                              data={"device_id": device}, headers=headers)


def press(server, decision, alert_id=None, headers=STAFF):
    alert_id = alert_id or server.state()["our_trap"]["alert"]["id"]
    return server.client.post(f"/api/v1/alerts/{alert_id}/{decision}", headers=headers)


def ours(server):
    return server.state()["our_trap"]


@pytest.fixture
def trap(server):
    trap = FakeTrap("normal", seed=1)
    server.run(trap, 2)
    return trap


@pytest.fixture
def alerted(server, trap):
    send_photo(server)
    server.run(trap, 11)
    assert ours(server)["phase"] == "ALERTED"
    return trap


def test_photo_is_counted_and_every_step_can_be_opened(server, trap):
    photo = send_photo(server).json()
    assert photo["aedes_count"] == ours(server)["eggs"] == 3
    assert len(photo["steps"]) == 7
    for link in photo["steps"].values():
        assert server.client.get(link).content.startswith(b"\x89PNG")
    assert server.client.get(f"/api/v1/photos/{photo['id']}/..%5C..%5Covitrap").status_code == 404


def test_photo_without_a_stick_is_an_error_and_changes_nothing(server, trap):
    plain = to_png(np.full((800, 600, 3), 200, np.uint8))
    assert send_photo(server, plain).status_code == 422
    assert ours(server)["eggs"] is None


def test_full_loop(server, trap):
    assert trap.led == "green"
    send_photo(server)
    server.run(trap, 5)
    assert ours(server)["alert"] is None and trap.led == "green"

    server.run(trap, 6)
    server.clock.advance(3)  # waiting for the next reading is not missed time
    state = ours(server)
    assert state["missed_hours"] == 0
    assert (state["phase"], state["alert"]["kind"]) == ("ALERTED", "near_hatching")
    assert 0 < state["days_to_hatch"] <= 1
    assert trap.led == "red" and trap.drain_state == "closed"  # it waits for a person

    assert press(server, "allow").status_code == 200
    server.run(trap, 2)
    assert (trap.led, trap.drain_state) == ("blue", "draining")
    assert ours(server)["drain_reason"] == "allowed by Aina"
    assert ours(server)["decisions"][0]["time"]

    server.run(trap, 5)
    assert ours(server)["phase"] == "EMPTY" and ours(server)["days_to_hatch"] is None
    assert "Remove the stick" in ours(server)["alert"]["text"]
    assert trap.led == "red"

    before = ours(server)["serviced_at"]
    press(server, "allow")  # a clean stick is in
    assert ours(server)["serviced_at"] is None  # not finished until there is water
    server.run(trap, 4)
    state = ours(server)
    assert (state["phase"], state["eggs"], state["alert"]) == ("IDLE", None, None)
    assert state["days_to_safety_drain"] > 4  # the limit started again
    assert state["serviced_at"] > before and state["days_since_service"] < 1
    assert trap.led == "green"


def test_no_eggs_means_no_alert(server, trap):
    send_photo(server, NO_EGGS)
    server.run(trap, 18)
    assert ours(server)["phase"] == "IDLE"


def test_a_new_photo_without_eggs_closes_the_alert(server, alerted):
    send_photo(server, NO_EGGS)
    assert ours(server)["alert"] is None


def test_wait_reminds_after_hatching_and_never_moves_the_limit(server, alerted):
    limit = ours(server)["days_to_safety_drain"]
    first = ours(server)["alert"]["id"]
    press(server, "wait")
    assert ours(server)["days_to_safety_drain"] == limit
    server.run(alerted, 1)
    assert ours(server)["alert"]["id"] == first  # quiet for now
    server.run(alerted, 4)
    assert ours(server)["alert"]["kind"] == "hatched"
    press(server, "wait")
    server.run(alerted, 14)
    assert alerted.drain_state != "closed"
    assert ours(server)["drain_reason"].startswith("safety limit")


def hours_until_drained(server, trap, scenario):
    """Twin hours from the first reading. The trap keeps this scenario from then on."""
    server.run(trap, 1)
    trap.scenario = scenario
    for rounds in range(1, 100):
        server.run(trap, 1)
        if trap.drain_state != "closed":
            return rounds * 5
    raise AssertionError("never drained")


@pytest.mark.parametrize("scenario, days", [("cool", 9.4), ("normal", 6.0), ("probe_unplugged", 5.3)])
def test_limit_follows_the_water_without_photo_or_staff(server, scenario, days):
    """1 day before the first pupa. A failed probe counts as the fastest growth, so it is early."""
    first = "normal" if scenario == "probe_unplugged" else scenario
    hours = hours_until_drained(server, FakeTrap(first, seed=1), scenario)
    assert hours / 24 == pytest.approx(days, abs=0.4)


def test_limit_counts_time_offline_as_the_fastest_growth(server, trap):
    server.clock.advance(5 * 24)  # 5 twin days of silence
    assert ours(server)["days_to_safety_drain"] < 1.2  # it keeps counting down on the page
    server.run(trap, 3)
    assert trap.drain_state != "closed"


def test_a_trap_filled_before_this_rule_still_drains(server, trap):
    record = server.storage.load_trap("fake-trap-01")
    for name in ("limit", "limit_until", "limit_guessed"):
        del record[name]
    server.storage.save_trap("fake-trap-01", record)
    assert ours(server)["days_to_safety_drain"] > 0
    server.run(trap, 30)
    assert trap.drain_state != "closed"


def test_only_staff_with_the_password_can_act(server, alerted):
    for headers in ({}, {"X-Staff-Password": "wrong"}):
        assert send_photo(server, headers=headers).status_code == 401
        assert press(server, "allow", headers=headers).status_code == 401
    assert ours(server)["phase"] == "ALERTED"


def test_an_old_or_unknown_alert_cannot_drain(server, alerted):
    old = ours(server)["alert"]["id"]
    assert press(server, "allow", "unknown").status_code == 409
    assert press(server, "allow").status_code == 200
    assert press(server, "allow", old).status_code == 409  # pressed twice: one drain only


def test_stuck_drain_is_reported(server):
    trap = FakeTrap("drain_stuck", seed=1)
    server.run(trap, 31)
    server.run(trap, 26)
    state = ours(server)
    assert state["phase"] == "FAILED" and trap.led == "red"
    assert "by hand" in state["attention"][0]


@pytest.mark.parametrize("scenario, words", [("dry", "dry"), ("flooded", "flooded"),
                                             ("probe_unplugged", "Water temperature sensor fault")])
def test_problems_turn_the_led_red(server, scenario, words):
    trap = FakeTrap(scenario, seed=1)
    server.run(trap, 2)
    assert trap.led == "red"
    assert words in " ".join(ours(server)["attention"])


def test_failed_probe_with_eggs_asks_staff_and_the_limit_still_drains(server, trap):
    send_photo(server)
    trap.scenario = "probe_unplugged"
    server.run(trap, 6)
    state = ours(server)
    assert any("Cannot time the eggs" in text for text in state["attention"])
    assert state["missed_hours"] == 30 and trap.led == "red"
    server.run(trap, 21)
    assert trap.drain_state != "closed"


def test_trap_that_drained_itself_while_offline(server, trap):
    trap.drain_state, trap.level = "open", 80
    server.run(trap, 1)
    state = ours(server)
    assert (state["phase"], state["drain_reason"]) == ("EMPTY", "the trap's own safety limit")


def test_restart_keeps_the_alert(server, alerted, tmp_path):
    from app.storage.local import LocalStorage
    assert LocalStorage(tmp_path).load_trap("fake-trap-01")["alert"]["id"] == ours(server)["alert"]["id"]


def ask_photo(server, headers=STAFF, device="fake-trap-01"):
    return server.client.post("/api/v1/capture", data={"device_id": device}, headers=headers)


def test_photo_request_waits_for_the_phone_and_ends_with_the_photo(server, trap):
    assert ours(server)["photo_request"] is None
    assert ask_photo(server).status_code == 200
    first = ours(server)["photo_request"]
    server.run(trap, 2)  # readings do not remove it
    assert first and ours(server)["photo_request"] == first
    send_photo(server)
    assert ours(server)["photo_request"] is None
    ask_photo(server)
    assert ours(server)["photo_request"] not in (None, first)


def test_an_old_photo_request_is_forgotten(server, trap):
    ask_photo(server)
    server.clock.advance(61)
    assert ours(server)["photo_request"] is None


def test_only_staff_can_ask_for_a_photo_of_a_known_trap(server, trap):
    assert ask_photo(server, headers={}).status_code == 401
    assert ask_photo(server, device="other-trap").status_code == 404
    assert ours(server)["photo_request"] is None
