"""Photo -> egg timing -> alert -> Allow -> drain, with the fake trap.

Demo speed: 1 real second is 1 twin hour, so one round of 5 seconds is 5 twin hours.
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


def send_photo(server, picture=WITH_EGGS, headers=STAFF):
    return server.client.post("/api/v1/photos", files={"image": ("p.png", picture)}, headers=headers)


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

    press(server, "allow")  # a clean stick is in
    server.run(trap, 4)
    state = ours(server)
    assert (state["phase"], state["eggs"], state["alert"]) == ("IDLE", None, None)
    assert state["days_to_safety_drain"] > 4  # a new 5 days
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
    server.run(alerted, 10)
    assert alerted.drain_state != "closed"
    assert ours(server)["drain_reason"] == "5-day safety limit"


def test_drains_at_the_limit_without_photo_or_staff(server, trap):
    server.run(trap, 22)  # 120 seconds after the first reading
    assert trap.drain_state == "closed"
    server.run(trap, 3)
    assert trap.drain_state == "draining"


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
    server.run(trap, 25)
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
    server.run(trap, 18)
    assert trap.drain_state != "closed"


def test_trap_that_drained_itself_while_offline(server, trap):
    trap.drain_state, trap.level = "open", 80
    server.run(trap, 1)
    state = ours(server)
    assert (state["phase"], state["drain_reason"]) == ("EMPTY", "the trap's own safety limit")


def test_restart_keeps_the_alert(server, alerted, tmp_path):
    from app.storage.local import LocalStorage
    assert LocalStorage(tmp_path).load_trap()["alert"]["id"] == ours(server)["alert"]["id"]
