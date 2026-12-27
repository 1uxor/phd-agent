"""Centralized status transition with audit trail."""

from __future__ import annotations

from sqlmodel import Session

from core.models import Offer, StatusHistory


def transition_status(
    session: Session,
    offer_id: int,
    new_status: str,
    changed_by: str,
    comment: str | None = None,
) -> None:
    """Change an offer's status and log the transition.

    Does NOT commit — the caller is responsible for committing the session.
    Skips if the offer's current status already equals new_status.
    """
    offer = session.get(Offer, offer_id)
    if offer is None:
        return

    if offer.status == new_status:
        return

    history = StatusHistory(
        offer_id=offer_id,
        old_status=offer.status,
        new_status=new_status,
        changed_by=changed_by,
        comment=comment,
    )
    offer.status = new_status
    session.add(history)
    session.add(offer)
