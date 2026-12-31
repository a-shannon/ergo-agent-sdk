"""With a state file the limits survive a restart."""

import json
import time

import pytest

from ergo_agent.tools import SafetyConfig, SafetyViolation

ADDRESS = "9iPgSVU3yrRnTxtJC6hYA7bS5mMqZtjeJHrT3fNdLV7JZVpY5By"


def limits(path, **changes):
    return SafetyConfig(**{"max_erg_per_tx": 2.0, "max_erg_per_day": 3.0, "state_file": str(path), **changes})


def test_day_and_hour_limits_survive_a_restart(tmp_path):
    path = tmp_path / "limits.json"
    limits(path).record_action(1.5)
    after = limits(path, rate_limit_per_hour=1)
    assert after.get_status()["daily_erg_spent"] == 1.5
    with pytest.raises(SafetyViolation, match="daily limit"):
        after.validate_send(1.6, ADDRESS)
    with pytest.raises(SafetyViolation, match="Rate limit"):
        after.validate_rate_limit()


def test_a_refused_payment_is_taken_back_in_the_file(tmp_path):
    path = tmp_path / "limits.json"
    first = limits(path)
    first.forget_action(first.record_action(1.5), 1.5)
    assert limits(path).get_status()["daily_erg_spent"] == 0
    assert limits(path).get_status()["actions_last_hour"] == 0


def test_two_programs_with_one_file_see_each_other(tmp_path):
    path = tmp_path / "limits.json"
    one, two = limits(path), limits(path)
    one.record_action(1.5)
    with pytest.raises(SafetyViolation, match="daily limit"):
        two.validate_send(1.6, ADDRESS)
    two.record_action(1.0)
    assert one.get_status()["daily_erg_spent"] == 2.5
    assert one.get_status()["actions_last_hour"] == 2


def test_a_payment_does_not_erase_the_one_of_another_program(tmp_path):
    path = tmp_path / "limits.json"
    one, two = limits(path), limits(path)
    one.record_action(1.5)
    two.record_action(1.0)
    assert limits(path).get_status()["daily_erg_spent"] == 2.5


def test_old_entries_stop_counting(tmp_path):
    path = tmp_path / "limits.json"
    now = time.time()
    path.write_text(json.dumps({"actions": [now - 3700, now - 60], "spent": [[now - 86500, 2.0], [now - 60, 1.0]]}))
    status = limits(path).get_status()
    assert status["daily_erg_spent"] == 1.0
    assert status["actions_last_hour"] == 1


@pytest.mark.parametrize("content", ["", "{", "[]", '{"actions": []}', '{"actions": [], "spent": [1]}',
                                     '{"actions": ["x"], "spent": []}', '{"actions": [], "spent": [[1, null]]}'])
def test_a_damaged_file_stops_payments(tmp_path, content):
    path = tmp_path / "limits.json"
    path.write_text(content)
    with pytest.raises(SafetyViolation, match="limits.json"):
        limits(path)
    assert path.read_text() == content


def test_a_file_that_can_not_be_written_stops_the_payment(tmp_path):
    config = limits(tmp_path / "missing" / "limits.json")
    with pytest.raises(SafetyViolation, match="limits.json"):
        config.record_action(1.0)


def test_without_a_file_nothing_is_written(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    SafetyConfig().record_action(1.0)
    assert list(tmp_path.iterdir()) == []


def test_hour_counter_is_right_without_a_new_payment():
    config = SafetyConfig()
    config._action_timestamps.append(time.time() - 3700)
    assert config.get_status()["actions_last_hour"] == 0
