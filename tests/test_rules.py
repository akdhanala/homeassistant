"""The rules that decide whether a charge looks like ours."""

import pytest

from app.models import BankTransaction, Decision, LocationHistory, Place
from app.reporting.nearby import NearbyPlace
from app.reporting.rules import (
    DefaultRule, LocationRule, MerchantNameRule, OnlineRule, Rule, WebsiteRule, decide,
)


# The same address, as the bank and as Overture give it.
ADDRESS = {"street": "1 Main St", "city": "Denver", "postcode": "80202"}
PLACE_ADDRESS = {"street": "1 Main St", "locality": "Denver", "postcode": "80202"}


def charge(channel="in store", name="POS 1", merchant=None, **values):
    return BankTransaction(payment_channel=channel, name=name, merchant_name=merchant, **values)


def nearby(**values):
    place = Place(**{"latitude": 0, "longitude": 0, "name": "Shop"} | values)
    return NearbyPlace(place, LocationHistory(), 10)


def is_ok(transaction, *places):
    return decide(transaction, places).decision == Decision.OK


def test_online_is_suspected_even_if_the_merchant_is_nearby():
    assert decide(charge("online", merchant="Target"), [nearby(name="Target")]) == (
        Decision.SUSPECTED, "Online purchase", None,
    )


@pytest.mark.parametrize("channel", ["in store", "other", None])
def test_other_channels_follow_the_rules(channel):
    assert is_ok(charge(channel, merchant="Target"), nearby(name="Target"))


def test_location_is_checked_before_the_merchant():
    places = [nearby(name="Target"), nearby(name="Mall", **PLACE_ADDRESS)]
    assert decide(charge(merchant="Target", **ADDRESS), places) == (
        Decision.OK, "Location matches Mall, near a phone that day", places[1],
    )


@pytest.mark.parametrize(
    "changes, expected",
    [
        ({}, True),
        ({"street": "1 MAIN ST.", "city": "MONTREAL", "postcode": "80202-9999"}, True),
        ({"street": "2 Main St"}, False),
        ({"street": "1 Main Ave"}, False),
        ({"street": "1 Main St Unit 2"}, False),
        ({"city": "Boulder"}, False),
        ({"postcode": "80203"}, False),
    ],
)
def test_location_needs_the_exact_address(changes, expected):
    place = nearby(street="1 Main St", locality="Montréal", postcode="80202-1234")
    assert is_ok(charge(**ADDRESS | {"city": "Montréal"} | changes), place) == expected


@pytest.mark.parametrize("missing", [None, ""])
@pytest.mark.parametrize(
    "ours, theirs", [("street", "street"), ("city", "locality"), ("postcode", "postcode")]
)
def test_location_needs_every_part_of_the_address(ours, theirs, missing):
    assert is_ok(charge(**ADDRESS), nearby(**PLACE_ADDRESS))
    assert not is_ok(charge(**ADDRESS | {ours: missing}), nearby(**PLACE_ADDRESS))
    assert not is_ok(charge(**ADDRESS), nearby(**PLACE_ADDRESS | {theirs: missing}))
    assert not is_ok(
        charge(**ADDRESS | {ours: missing}), nearby(**PLACE_ADDRESS | {theirs: missing})
    )


@pytest.mark.parametrize(
    "bank, place, expected",
    [
        ("234 MAIN ST.", "234 Main Street", True),
        ("12 N Oak Ave", "12 North Oak Avenue", True),
        ("12 Oak Av NE", "12 Oak Ave Northeast", True),
        ("234 Main St", "234 Main Ave", False),
        ("12 N Oak Ave", "12 South Oak Avenue", False),
        ("12 Oak Ave", "12 North Oak Avenue", False),
        ("234 Main St Unit 2", "234 Main Street", False),
    ],
)
def test_common_street_abbreviations_are_equal(bank, place, expected):
    for ours, theirs in ((bank, place), (place, bank)):
        transaction = charge(**ADDRESS | {"street": ours})
        assert is_ok(transaction, nearby(**PLACE_ADDRESS | {"street": theirs})) == expected


def test_abbreviations_are_equal_only_in_streets():
    assert not is_ok(charge(merchant="Main Street Cafe"), nearby(name="Main St Cafe"))
    transaction = charge(**ADDRESS | {"city": "North Bend"})
    assert not is_ok(transaction, nearby(**PLACE_ADDRESS | {"locality": "N Bend"}))


@pytest.mark.parametrize(
    "places",
    [
        [],
        [nearby(name="Target", websites=["target.com"])],
        [nearby(name="Target", websites=["target.com"], **PLACE_ADDRESS | {"street": "2 Main St"})],
    ],
)
def test_a_full_address_that_matches_nothing_is_suspected(places):
    transaction = charge(merchant="Target", website="target.com", **ADDRESS)
    assert decide(transaction, places) == (
        Decision.SUSPECTED, "Location matches no place near a phone that day", None,
    )


@pytest.mark.parametrize("part", ADDRESS)
@pytest.mark.parametrize("missing", [None, "", "-"])
def test_a_partial_address_is_left_to_the_other_rules(part, missing):
    transaction = charge(merchant="Target", **ADDRESS | {part: missing})
    assert not LocationRule().should_run(transaction)
    places = [nearby(name="Mall", **PLACE_ADDRESS), nearby(name="Target")]
    assert decide(transaction, places) == (
        Decision.OK, "Merchant name matches Target, near a phone that day", places[1],
    )


@pytest.mark.parametrize(
    "bank, place, expected",
    [
        ("Target", "Target", True),
        ("TARGET STORE 123", "Target", True),
        ("Target", "Target Optical", True),
        ("WENDYS", "Wendy’s", True),
        ("Cafe Rene", "Café René", True),
        ("H&M", "H & M", True),
        # Part of a word, too few letters, or other words between.
        ("Targeted Ads", "Target", False),
        ("BP Gas 12", "BP", False),
        ("Whole Pet Foods", "Whole Foods", False),
        ("***", "---", False),
    ],
)
def test_names(bank, place, expected):
    assert is_ok(charge(merchant=bank), nearby(name=place)) == expected
    assert is_ok(charge(name=bank), nearby(name=None, brand=place)) == expected


@pytest.mark.parametrize(
    "merchant, expected", [("Walmart", False), (None, True), ("", True), ("***", True)]
)
def test_bank_text_is_used_only_without_a_merchant_name(merchant, expected):
    transaction = charge(name="WALMART DENVER CO", merchant=merchant)
    assert is_ok(transaction, nearby(name="Denver")) == expected
    assert is_ok(transaction, nearby(name="Walmart"))


def test_a_chain_with_several_places_is_ok_at_the_nearest():
    places = [nearby(name="Target"), nearby(name="Target")]
    verdict = decide(charge(merchant="Target"), places)
    assert verdict.decision == Decision.OK
    assert verdict.match is places[0]


@pytest.mark.parametrize(
    "bank, place, expected",
    [
        ("target.com", "https://www.Target.com/store/1", True),
        ("target.com", "https://nottarget.com", False),
        ("facebook.com", "https://www.facebook.com/shop", False),
        ("http://[bad", "http://[bad", False),
        (None, "https://target.com", False),
    ],
)
def test_websites(bank, place, expected):
    assert is_ok(charge(website=bank), nearby(websites=["https://a.example", place])) == expected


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
    for rule in (LocationRule(), MerchantNameRule(), WebsiteRule()):
        assert rule.should_run(charge(channel, **ADDRESS)) != online
    assert not LocationRule().should_run(charge(channel))
    assert DefaultRule().should_run(charge(channel))


def test_the_first_rule_that_matches_any_place_decides():
    website = nearby(websites=["target.com"])
    name = nearby(name="Target")
    location = nearby(**PLACE_ADDRESS)
    for places, address, label in (
        ([website, name, location], ADDRESS, "Location"),
        ([website, name], {}, "Merchant name"),
        ([website], {}, "Website"),
    ):
        verdict = decide(charge(merchant="Target", website="target.com", **address), places)
        assert verdict.reason.startswith(f"{label} matches")
        assert verdict.match is places[-1]
