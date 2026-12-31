"""
Safety layer for AI agent actions on Ergo.

Protects against runaway agents, misconfigured bots, and accidental fund drainage.
All ErgoToolkit actions pass through SafetyConfig validation before execution.
"""

from __future__ import annotations

import json
import math
import os
import threading
import time
from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import IO

from ergo_agent.core.address import is_p2pk_address

if os.name == "nt":
    import msvcrt

    def _lock_file(file: IO[bytes], unlock: bool = False) -> None:
        file.seek(0)
        msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK if unlock else msvcrt.LK_LOCK, 1)
else:
    import fcntl

    def _lock_file(file: IO[bytes], unlock: bool = False) -> None:
        fcntl.flock(file, fcntl.LOCK_UN if unlock else fcntl.LOCK_EX)

_threads = threading.RLock()

# Retain old protocol names as allowlist selectors for existing configurations.
# The wallet selector keeps the default limited to P2PK receivers.
_PROTOCOL_NAMES = frozenset({"wallet", "spectrum", "sigmausd", "rosen"})


class SafetyViolation(Exception):
    """Raised when an agent action violates the configured safety rules."""
    pass


def _reject_constant(value: str) -> object:
    raise ValueError(f"Non-finite JSON constant: {value}")


def _parse_finite_number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"Expected number, got {type(value).__name__}")
    try:
        result = float(value)
    except OverflowError as e:
        raise ValueError(f"Number out of float range: {value!r}") from e
    if not math.isfinite(result):
        raise ValueError(f"Expected finite number, got {value!r}")
    return result


@dataclass
class SafetyConfig:
    """
    Configuration for agent spending limits and operational boundaries.

    Args:
        max_erg_per_tx:       Hard cap on ERG per single transaction
        max_erg_per_day:      Rolling 24h cap on total ERG spent
        allowed_contracts:    Allowed selectors and exact receiver addresses.
                              Selector-only lists allow valid P2PK wallet addresses.
                              Listing an address restricts wallet sends to listed addresses.
                              An empty list leaves destinations unrestricted.
        rate_limit_per_hour:  Max number of state-changing actions per hour
        dry_run:              If True, build transactions but never submit them
        state_file:           Keep the day and hour counters in this file. Without it
                              they start at zero when the program restarts.
    """
    max_erg_per_tx: float = 10.0
    max_erg_per_day: float = 50.0
    allowed_contracts: list[str] = field(default_factory=lambda: ["wallet"])
    rate_limit_per_hour: int = 20
    dry_run: bool = False
    state_file: str | None = None

    # Internal tracking (not user-facing)
    _action_timestamps: deque = field(default_factory=deque, repr=False)
    _daily_spend_log: list[tuple[float, float]] = field(default_factory=list, repr=False)  # (timestamp, erg)
    _has_file: bool = field(default=False, init=False, repr=False, compare=False)
    _loaded_in_lock: bool = field(default=False, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        self._validate_allowed_contracts()
        with self._alone():
            self._load()

    @contextmanager
    def _alone(self) -> Iterator[None]:
        """Keep other threads, and other programs with the same file, away from the counters."""
        with _threads:
            if not self.state_file or self._has_file:
                yield
                return
            try:
                with open(f"{self.state_file}.lock", "ab") as file:
                    _lock_file(file)
                    self._has_file = True
                    self._loaded_in_lock = False
                    try:
                        yield
                    finally:
                        self._loaded_in_lock = False
                        self._has_file = False
                        _lock_file(file, unlock=True)
            except OSError as e:
                raise SafetyViolation(f"The limits in {self.state_file} can not be used: {e}") from e

    def _load(self) -> None:
        """Read the counters, also those of other programs with the same file, and drop old entries."""
        if self.state_file and not self._loaded_in_lock:
            if os.path.exists(self.state_file):
                try:
                    with open(self.state_file, encoding="utf-8") as f:
                        state = json.load(f, parse_constant=_reject_constant)
                    if not isinstance(state, dict):
                        raise TypeError("State must be a JSON object")
                    raw_actions = state["actions"]
                    raw_spent = state["spent"]
                    if not isinstance(raw_actions, list) or not isinstance(raw_spent, list):
                        raise TypeError("State actions and spent must be lists")
                    actions = [_parse_finite_number(ts) for ts in raw_actions]
                    spent: list[tuple[float, float]] = []
                    for entry in raw_spent:
                        if not isinstance(entry, (list, tuple)) or len(entry) != 2:
                            raise TypeError("Spent entries must be [timestamp, amount] pairs")
                        ts = _parse_finite_number(entry[0])
                        erg = _parse_finite_number(entry[1])
                        if erg < 0:
                            raise ValueError("Spent amount cannot be negative")
                        spent.append((ts, erg))
                    self._action_timestamps = deque(actions)
                    self._daily_spend_log = spent
                except (ValueError, TypeError, KeyError) as e:
                    raise SafetyViolation(
                        f"The limits in {self.state_file} can not be read ({type(e).__name__}). "
                        "Repair the file, or delete it if nothing was paid in the last 24 hours."
                    ) from e
            if self._has_file:
                self._loaded_in_lock = True
        now = time.time()
        self._action_timestamps = deque(ts for ts in self._action_timestamps if ts >= now - 3600)
        self._daily_spend_log = [(ts, erg) for ts, erg in self._daily_spend_log if ts > now - 86400]

    def _save_state(self, actions: list[float], spent: list[tuple[float, float]]) -> None:
        """Replace the file in one step, so that a crash can not leave half of it."""
        if not self.state_file:
            return
        state = {"actions": actions, "spent": spent}
        temporary = f"{self.state_file}.{os.getpid()}.{threading.get_ident()}.tmp"
        try:
            with open(temporary, "w", encoding="utf-8") as f:
                json.dump(state, f, allow_nan=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temporary, self.state_file)
        except BaseException:
            try:
                os.unlink(temporary)
            except OSError:
                pass
            raise

    def _validate_allowed_contracts(self) -> None:
        if self.allowed_contracts is None:
            raise SafetyViolation(
                "allowed_contracts cannot be None; pass [] explicitly to allow any destination."
            )
        if not isinstance(self.allowed_contracts, list) or not all(
            isinstance(item, str) for item in self.allowed_contracts
        ):
            raise SafetyViolation("allowed_contracts must be a list of strings.")

    def validate_send(self, amount_erg: float, destination: str) -> None:
        """
        Validate a send action. Raises SafetyViolation if any limit is exceeded.

        Args:
            amount_erg: amount to send in ERG
            destination: target address or protocol name
        """
        self._validate_allowed_contracts()
        try:
            amount_erg = _parse_finite_number(amount_erg)
        except (TypeError, ValueError) as e:
            raise SafetyViolation(f"Transaction amount must be a finite non-negative number: {e}") from e
        if amount_erg < 0:
            raise SafetyViolation(f"Transaction amount {amount_erg:.4f} ERG cannot be negative.")
        # Per-transaction cap
        if amount_erg > self.max_erg_per_tx:
            raise SafetyViolation(
                f"Transaction amount {amount_erg:.4f} ERG exceeds per-tx limit "
                f"of {self.max_erg_per_tx:.4f} ERG."
            )

        # Daily rolling cap
        daily_total = self._get_daily_total()
        if daily_total + amount_erg > self.max_erg_per_day:
            raise SafetyViolation(
                f"Transaction would exceed daily limit: "
                f"{daily_total:.4f} + {amount_erg:.4f} > {self.max_erg_per_day:.4f} ERG."
            )

        # Receiver and protocol allowlist
        if self.allowed_contracts:
            allowed = self.allowed_contracts
            protocols = {item.casefold() for item in allowed} & _PROTOCOL_NAMES
            only_protocols = all(item.casefold() in _PROTOCOL_NAMES for item in allowed)
            is_allowed = (
                destination in allowed
                or destination.casefold() in protocols
                or (
                    only_protocols
                    and destination.startswith(("9", "3"))
                    and is_p2pk_address(destination)
                )
            )
            if not is_allowed:
                raise SafetyViolation(
                    f"Destination '{destination}' is not in the allowed contracts list: {allowed}"
                )

    def validate_rate_limit(self) -> None:
        """Check that the agent hasn't exceeded the hourly action rate."""
        with self._alone():
            self._load()
            actions = len(self._action_timestamps)
        if actions >= self.rate_limit_per_hour:
            raise SafetyViolation(
                f"Rate limit exceeded: {self.rate_limit_per_hour} actions/hour."
            )

    def reserve(self, amount_erg: float, destination: str) -> float:
        """Check the limits and record the action in one step. Returns its timestamp."""
        with self._alone():
            self.validate_rate_limit()
            self.validate_send(amount_erg, destination)
            return self.record_action(amount_erg)

    def record_action(self, erg_spent: float = 0.0) -> float:
        """Record an action for rate limiting and daily spend tracking. Returns its timestamp."""
        try:
            erg_spent = _parse_finite_number(erg_spent)
        except (TypeError, ValueError) as e:
            raise SafetyViolation(f"erg_spent must be a finite non-negative number: {e}") from e
        if erg_spent < 0:
            raise SafetyViolation(f"erg_spent {erg_spent:.4f} ERG cannot be negative.")
        with self._alone():
            self._load()
            now = time.time()
            actions = [*self._action_timestamps, now]
            spent = [*self._daily_spend_log, (now, erg_spent)] if erg_spent > 0 else list(self._daily_spend_log)
            self._save_state(actions, spent)
            self._action_timestamps = deque(actions)
            self._daily_spend_log = spent
            return now

    def forget_action(self, recorded_at: float, erg_spent: float = 0.0) -> None:
        """Take back a recorded action which the node refused."""
        with self._alone():
            self._load()
            actions = list(self._action_timestamps)
            spent = list(self._daily_spend_log)
            if recorded_at in actions:
                actions.remove(recorded_at)
            if (recorded_at, erg_spent) in spent:
                spent.remove((recorded_at, erg_spent))
            self._save_state(actions, spent)
            self._action_timestamps = deque(actions)
            self._daily_spend_log = spent

    def get_status(self) -> dict[str, float | int | bool]:
        """Return current safety status for agent awareness."""
        with self._alone():
            spent, actions = self._get_daily_total(), len(self._action_timestamps)
        return {
            "daily_erg_spent": round(spent, 9),
            "daily_erg_remaining": round(max(0.0, self.max_erg_per_day - spent), 9),
            "actions_last_hour": actions,
            "actions_remaining_this_hour": max(0, self.rate_limit_per_hour - actions),
            "dry_run": self.dry_run,
        }

    def _get_daily_total(self) -> float:
        """Sum ERG spent in the last 24 hours."""
        with self._alone():
            self._load()
            return sum(erg for _, erg in self._daily_spend_log)
