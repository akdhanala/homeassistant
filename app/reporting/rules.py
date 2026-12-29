"""Decide whether a charge looks like ours, from the places near the phones that day."""

import re
import unicodedata
from abc import ABC, abstractmethod
from collections.abc import Callable, Sequence
from typing import NamedTuple
from urllib.parse import urlsplit

from app.models import BankTransaction, Decision, Place
from app.reporting.nearby import NearbyPlace


# The US Postal Service's abbreviations of common words in streets.
STREET_ABBREVIATIONS = {
    "alley": "aly", "avenue": "ave", "av": "ave", "boulevard": "blvd", "circle": "cir",
    "court": "ct", "drive": "dr", "expressway": "expy", "freeway": "fwy", "highway": "hwy",
    "lane": "ln", "parkway": "pkwy", "place": "pl", "plaza": "plz", "road": "rd",
    "square": "sq", "street": "st", "terrace": "ter", "trail": "trl", "turnpike": "tpke",
    "north": "n", "south": "s", "east": "e", "west": "w",
    "northeast": "ne", "northwest": "nw", "southeast": "se", "southwest": "sw",
}
# The fewest letters that count as a match when they're only part of a name.
MIN_PARTIAL_LETTERS = 4
# Sites that many businesses use as their own.
SHARED_HOSTS = {"facebook.com", "m.facebook.com", "instagram.com", "linktr.ee", "yelp.com"}


class Verdict(NamedTuple):
    decision: Decision
    reason: str
    match: NearbyPlace | None = None  # the place that matched, if one did


def is_online(transaction: BankTransaction) -> bool:
    """Rules about places skip these: where the phones were says little about them."""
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


class LocationRule(Rule):
    """A charge with a nearby place's exact address is ok, and one with any other full
    address is suspected. Without a full address, it's left to the other rules."""

    def should_run(self, transaction):
        return not is_online(transaction) and charge_address(transaction) is not None

    def decision(self, transaction, nearby):
        return ok_if_any(
            nearby, "Location", lambda place: same_location(transaction, place)
        ) or Verdict(Decision.SUSPECTED, "Location matches no place near a phone that day")


class MerchantNameRule(Rule):
    """A charge from a merchant with a nearby place's name is ok."""

    def should_run(self, transaction):
        return not is_online(transaction)

    def decision(self, transaction, nearby):
        return ok_if_any(nearby, "Merchant name", lambda place: same_name(transaction, place))


class WebsiteRule(Rule):
    """A charge from a merchant with a nearby place's website is ok."""

    def should_run(self, transaction):
        return not is_online(transaction)

    def decision(self, transaction, nearby):
        return ok_if_any(nearby, "Website", lambda place: same_website(transaction, place))


class DefaultRule(Rule):
    """Anything that no other rule decided is suspected."""

    def should_run(self, transaction):
        return True

    def decision(self, transaction, nearby):
        return Verdict(Decision.SUSPECTED, "Not enough information to mark as OK")


# The first that gives a verdict decides.
RULES: tuple[Rule, ...] = (
    OnlineRule(), LocationRule(), MerchantNameRule(), WebsiteRule(), DefaultRule(),
)


def decide(transaction: BankTransaction, nearby: Sequence[NearbyPlace]) -> Verdict:
    """The verdict of the first rule that runs and gives one."""
    for rule in RULES:
        if rule.should_run(transaction):
            verdict = rule.decision(transaction, nearby)
            if verdict is not None:
                return verdict
    raise AssertionError("unreachable: DefaultRule always decides")


def ok_if_any(
    nearby: Sequence[NearbyPlace], label: str, matches: Callable[[Place], bool]
) -> Verdict | None:
    """An ok verdict for the first place that matches, or None. `label` says what
    matched, to start the reason with."""
    for match in nearby:
        if matches(match.place):
            name = match.place.name or match.place.brand or "an unnamed place"
            return Verdict(Decision.OK, f"{label} matches {name}, near a phone that day", match)
    return None


def full_address(
    street: str | None, city: str | None, postcode: str | None
) -> tuple[list[str], list[str], str] | None:
    """An address to compare with others, or None if any part is missing."""
    street_words = [STREET_ABBREVIATIONS.get(word, word) for word in words(street)]
    address = street_words, words(city), _postcode(postcode)
    return address if all(address) else None


def charge_address(transaction: BankTransaction) -> tuple[list[str], list[str], str] | None:
    """Where the bank says the charge was made, if it gives the full address."""
    return full_address(transaction.street, transaction.city, transaction.postcode)


def same_location(transaction: BankTransaction, place: Place) -> bool:
    """Whether the bank gives the charge this place's exact address: the same street,
    city and postcode, with none missing. Common street abbreviations count as equal."""
    address = charge_address(transaction)
    return address is not None and address == full_address(
        place.street, place.locality, place.postcode
    )


def same_name(transaction: BankTransaction, place: Place) -> bool:
    """Whether the merchant's name matches the place's name or brand.

    The bank's own text for the charge can also have a city or other words that
    match an unrelated place, so it's used only if there's no merchant name.
    """
    ours = words(transaction.merchant_name) or words(transaction.name)
    return any(_names_match(ours, words(theirs)) for theirs in (place.brand, place.name))


def same_website(transaction: BankTransaction, place: Place) -> bool:
    """Whether the merchant's website has the same host as one of the place's."""
    host = _host(transaction.website)
    return host is not None and host in map(_host, place.websites or [])


def words(text: str | None) -> list[str]:
    """The words in a text, without case, accents or punctuation."""
    decomposed = unicodedata.normalize("NFKD", text or "").casefold()
    plain = "".join(c for c in decomposed if not unicodedata.combining(c))
    # An apostrophe doesn't split a word: "Wendy's" is often "WENDYS" at the bank.
    return re.findall(r"[^\W_]+", re.sub("['’‘]", "", plain))


def _names_match(a: list[str], b: list[str]) -> bool:
    """Whether they're equal, or one is a run of whole words in the other."""
    if not a or not b:
        return False
    if a == b:
        return True
    short, long = sorted((" ".join(a), " ".join(b)), key=len)
    letters = sum(c.isalpha() for c in short)
    return letters >= MIN_PARTIAL_LETTERS and f" {short} " in f" {long} "


def _postcode(postcode: str | None) -> str:
    """Without spaces, or the last four digits of a US ZIP+4."""
    return (postcode or "").split("-")[0].replace(" ", "").casefold()


def _host(url: str | None) -> str | None:
    """The host of a URL, which may lack a scheme, unless businesses share it."""
    if not url:
        return None
    try:
        host = urlsplit(url if "//" in url else f"//{url}").hostname
    except ValueError:
        return None
    host = (host or "").removeprefix("www.")
    return host if host and host not in SHARED_HOSTS else None
