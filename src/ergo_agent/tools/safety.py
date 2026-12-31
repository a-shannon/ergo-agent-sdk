"""
Safety layer for AI agent actions on Ergo.

Protects against runaway agents, misconfigured bots, and accidental fund drainage.
All ErgoToolkit actions pass through SafetyConfig validation before execution.
"""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field

from ergo_agent.core.address import is_p2pk_address

# Retain old protocol names as allowlist selectors for existing configurations.
# The wallet selector keeps the default limited to P2PK receivers.
_PROTOCOL_NAMES = frozenset({"wallet", "spectrum", "sigmausd", "rosen"})


class SafetyViolation(Exception):
    """Raised when an agent action violates the configured safety rules."""
    pass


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
    """
    max_erg_per_tx: float = 10.0
    max_erg_per_day: float = 50.0
    allowed_contracts: list[str] = field(default_factory=lambda: ["wallet"])
    rate_limit_per_hour: int = 20
    dry_run: bool = False

    # Internal tracking (not user-facing)
    _action_timestamps: deque = field(default_factory=deque, repr=False)
    _daily_spend_log: list[tuple[float, float]] = field(default_factory=list, repr=False)  # (timestamp, erg)

    def __post_init__(self) -> None:
        self._validate_allowed_contracts()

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
        now = time.time()
        cutoff = now - 3600  # 1 hour ago

        # Remove old timestamps
        while self._action_timestamps and self._action_timestamps[0] < cutoff:
            self._action_timestamps.popleft()

        if len(self._action_timestamps) >= self.rate_limit_per_hour:
            raise SafetyViolation(
                f"Rate limit exceeded: {self.rate_limit_per_hour} actions/hour."
            )

    def record_action(self, erg_spent: float = 0.0) -> float:
        """Record an action for rate limiting and daily spend tracking. Returns its timestamp."""
        now = time.time()
        self._action_timestamps.append(now)
        if erg_spent > 0:
            self._daily_spend_log.append((now, erg_spent))
        return now

    def forget_action(self, recorded_at: float, erg_spent: float = 0.0) -> None:
        """Take back a recorded action which the node refused."""
        self._action_timestamps.remove(recorded_at)
        if erg_spent > 0:
            self._daily_spend_log.remove((recorded_at, erg_spent))

    def get_status(self) -> dict[str, float | int | bool]:
        """Return current safety status for agent awareness."""
        return {
            "daily_erg_spent": self._get_daily_total(),
            "daily_erg_remaining": max(0.0, self.max_erg_per_day - self._get_daily_total()),
            "actions_last_hour": len(self._action_timestamps),
            "actions_remaining_this_hour": max(0, self.rate_limit_per_hour - len(self._action_timestamps)),
            "dry_run": self.dry_run,
        }

    def _get_daily_total(self) -> float:
        """Sum ERG spent in the last 24 hours, pruning old entries."""
        cutoff = time.time() - 86400
        # Prune entries older than 24h to prevent unbounded growth
        self._daily_spend_log = [(ts, erg) for ts, erg in self._daily_spend_log if ts > cutoff]
        return sum(erg for _, erg in self._daily_spend_log)
