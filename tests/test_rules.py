"""The rules that decide whether a charge looks like ours."""

import pytest

from app.models import BankTransaction, Decision, LocationHistory, Place
from app.reporting.nearby import NearbyPlace
from app.reporting.rules import DefaultRule, OnlineRule, Rule, decide


def charge(channel="in store", name="POS 1", merchant=None, **values):
    return BankTransaction(payment_channel=channel, name=name, merchant_name=merchant, **values)


def nearby(**values):
    place = Place(**{"latitude": 0, "longitude": 0, "name": "Shop"} | values)
    return NearbyPlace(place, LocationHistory(), 10)


def test_online_is_suspected_even_if_the_merchant_is_nearby():
    assert decide(charge("online", merchant="Target"), [nearby(name="Target")]) == (
        Decision.SUSPECTED, "Online purchase", None,
    )


def test_default_is_suspected():
    bare = BankTransaction(name="")
    expected = (Decision.SUSPECTED, "Not enough information to mark as OK", None)
    assert decide(bare, [nearby(name=None)]) == expected
    assert decide(charge(merchant="Target"), []) == expected


@pytest.mark.parametrize("missing", ["should_run", "decision"])
def test_a_rule_needs_both_methods(missing):
    methods = {"should_run": lambda *_: True, "decision": lambda *_: None}
    type("Complete", (Rule,), methods)()
    del methods[missing]
    with pytest.raises(TypeError, match=missing):
        type("Incomplete", (Rule,), methods)()


@pytest.mark.parametrize("channel", ["online", "in store", "other", None])
def test_rules_that_run_for_each_channel(channel):
    online = channel == "online"
    assert OnlineRule().should_run(charge(channel)) == online
    assert DefaultRule().should_run(charge(channel))
