"""Decide whether a charge looks like ours, from the places near the phones that day."""

from abc import ABC, abstractmethod
from collections.abc import Sequence
from typing import NamedTuple

from app.models import BankTransaction, Decision
from app.reporting.nearby import NearbyPlace


class Verdict(NamedTuple):
    decision: Decision
    reason: str
    match: NearbyPlace | None = None  # the place that matched, if one did


def is_online(transaction: BankTransaction) -> bool:
    return transaction.payment_channel == "online"


class Rule(ABC):
    """One way to decide on a charge. `RULES` has them in order."""

    @abstractmethod
    def should_run(self, transaction: BankTransaction) -> bool:
        """Whether this rule applies to this kind of transaction."""

    @abstractmethod
    def decision(
        self, transaction: BankTransaction, nearby: Sequence[NearbyPlace]
    ) -> Verdict | None:
        """The verdict, or None to leave it to the next rule. `nearby` are the places
        near the phones on the transaction's authorized date, nearest first."""


class OnlineRule(Rule):
    """An online purchase is suspected."""

    def should_run(self, transaction):
        return is_online(transaction)

    def decision(self, transaction, nearby):
        return Verdict(Decision.SUSPECTED, "Online purchase")


class DefaultRule(Rule):
    """Anything that no other rule decided is suspected."""

    def should_run(self, transaction):
        return True

    def decision(self, transaction, nearby):
        return Verdict(Decision.SUSPECTED, "Not enough information to mark as OK")


# The first that gives a verdict decides.
RULES: tuple[Rule, ...] = (
    OnlineRule(), DefaultRule(),
)


def decide(transaction: BankTransaction, nearby: Sequence[NearbyPlace]) -> Verdict:
    """The verdict of the first rule that runs and gives one."""
    for rule in RULES:
        if rule.should_run(transaction):
            verdict = rule.decision(transaction, nearby)
            if verdict is not None:
                return verdict
    raise AssertionError("unreachable: DefaultRule always decides")
