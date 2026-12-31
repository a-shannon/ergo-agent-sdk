"""With a state file the limits survive a restart."""

import json
import subprocess
import sys
import threading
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
    one, two = limits(path), limits(path, rate_limit_per_hour=1)
    one.record_action(1.5)
    with pytest.raises(SafetyViolation, match="Rate limit"):
        two.validate_rate_limit()
    with pytest.raises(SafetyViolation, match="daily limit"):
        two.validate_send(1.6, ADDRESS)
    two.record_action(1.0)
    assert one.get_status()["daily_erg_spent"] == 2.5
    assert one.get_status()["actions_last_hour"] == 2


def test_a_payment_does_not_erase_the_one_of_another_program(tmp_path):
    path = tmp_path / "limits.json"
    one, two = limits(path), limits(path)
    recorded_at = one.record_action(1.5)
    two.record_action(1.0)
    assert limits(path).get_status()["daily_erg_spent"] == 2.5
    one.forget_action(recorded_at, 1.5)
    assert limits(path).get_status()["daily_erg_spent"] == 1.0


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


def test_a_folder_that_does_not_exist_is_said_at_the_start(tmp_path):
    with pytest.raises(SafetyViolation, match="limits.json"):
        limits(tmp_path / "missing" / "limits.json")


def test_a_file_that_can_not_be_written_stops_the_payment(tmp_path, monkeypatch):
    config = limits(tmp_path / "limits.json")
    monkeypatch.setattr("os.replace", lambda *_: (_ for _ in ()).throw(PermissionError("read only")))
    with pytest.raises(SafetyViolation, match="limits.json.*read only"):
        config.reserve(1.0, ADDRESS)


def test_the_check_and_the_record_are_one_step():
    config = SafetyConfig(max_erg_per_tx=2.0, max_erg_per_day=3.0, rate_limit_per_hour=2)
    config.reserve(2.0, ADDRESS)
    for amount, reason in [(1.1, "daily limit"), (2.1, "per-tx limit")]:
        with pytest.raises(SafetyViolation, match=reason):
            config.reserve(amount, ADDRESS)
    assert config.get_status()["actions_last_hour"] == 1
    config.reserve(1.0, ADDRESS)
    with pytest.raises(SafetyViolation, match="Rate limit"):
        config.reserve(0.0, ADDRESS)


def test_two_threads_can_not_pass_the_limits_together(monkeypatch):
    config, answers = SafetyConfig(max_erg_per_day=3.0), []
    record_action = config.record_action

    def pay():
        try:
            config.reserve(2.0, ADDRESS)
            answers.append("paid")
        except SafetyViolation:
            answers.append("refused")

    other = threading.Thread(target=pay)

    def record_while_the_other_one_tries(amount):
        config.record_action = record_action
        other.start()
        other.join(timeout=0.3)
        return record_action(amount)

    config.record_action = record_while_the_other_one_tries
    pay()
    other.join(timeout=10)
    assert answers == ["paid", "refused"]


OTHER_PROGRAM = f"""
import sys
from ergo_agent.tools import SafetyConfig, SafetyViolation
config = SafetyConfig(max_erg_per_day=3.0, state_file=sys.argv[1])
print("ready", flush=True)
sys.stdin.readline()
try:
    config.reserve(2.0, "{ADDRESS}")
    print("paid")
except SafetyViolation as e:
    print("refused", "daily limit" in str(e))
"""


def test_two_programs_can_not_pass_the_limits_together(tmp_path):
    path = tmp_path / "limits.json"
    config = limits(path)
    with subprocess.Popen([sys.executable, "-c", OTHER_PROGRAM, str(path)], text=True,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as other:
        assert other.stdout.readline() == "ready\n"
        with config._alone():
            other.stdin.write("\n")
            other.stdin.flush()
            with pytest.raises(subprocess.TimeoutExpired):
                other.wait(timeout=0.5)
            config.record_action(2.0)
        assert other.communicate(timeout=30)[0] == "refused True\n"


def test_taking_back_a_payment_which_is_gone_is_no_error(tmp_path):
    path = tmp_path / "limits.json"
    config = limits(path)
    recorded_at = config.record_action(1.0)
    path.write_text('{"actions": [], "spent": []}')
    config.forget_action(recorded_at, 1.0)
    assert config.get_status()["daily_erg_spent"] == 0


def test_without_a_file_nothing_is_written(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    SafetyConfig().record_action(1.0)
    assert list(tmp_path.iterdir()) == []


def test_hour_counter_is_right_without_a_new_payment():
    config = SafetyConfig()
    config._action_timestamps.append(time.time() - 3700)
    assert config.get_status()["actions_last_hour"] == 0
