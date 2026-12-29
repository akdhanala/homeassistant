"""Report on credit card charges: whether each looks like ours, and why."""

import logging

from app import db
from app.reporting.nearby import locations_by_date, pois_by_date
from app.reporting.rules import decide
from app.repositories.credit_card_reports import CreditCardReportRepository
from app.repositories.places import PlaceRepository


log = logging.getLogger(__name__)


def report_all() -> None:
    """Save a report for every transaction that has none yet, if it was synced before
    the last successful places refresh. The places near later ones may not be loaded,
    so those wait for a later run."""
    with db.new_session() as session, session.begin():
        places = PlaceRepository(session)
        places.lock_links()
        refreshed_at = places.last_refresh()
        if refreshed_at is None:
            log.warning("No reports: no places refresh has succeeded yet")
            return
        reports = CreditCardReportRepository(session)
        transactions = reports.unreported_transactions(refreshed_at)
        locations = locations_by_date(session, transactions)
        pois = pois_by_date(session, locations)
        rows = []
        for t in transactions:
            decision, reason, match = decide(t, pois.get(t.authorized_date, []))
            rows.append({
                "transaction_id": t.transaction_id,
                "location_id": match.fix.id if match else None,
                "place_id": match.place.id if match else None,
                "decision": decision,
                "reason": reason,
            })
        reports.add_many(rows)
    log.info("Reported on %d transactions", len(rows))
