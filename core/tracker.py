"""Tracker: submission tracking, follow-ups, deadline alerts, daily summary."""

from __future__ import annotations

from datetime import date, timedelta

from sqlmodel import Session, select

from core.models import Offer

FOLLOW_UP_DAYS = 10
DEADLINE_ALERT_DAYS = 7

# Status progression for tracked offers
TRACKING_STATUSES = [
    "submitted",
    "needs_manual",
    "reply_received",
    "interview",
    "refused",
    "accepted",
]


def track_offer(offer: Offer) -> dict:
    """Record submission info and compute follow-up date for a submitted offer.

    Returns tracker_info dict for the pipeline state.
    """
    today = date.today()
    follow_up_date = today + timedelta(days=FOLLOW_UP_DAYS)

    return {
        "offer_id": offer.id,
        "title": offer.these_titre_anglais or offer.these_titre,
        "status": offer.status,
        "submission_date": today.isoformat(),
        "follow_up_date": follow_up_date.isoformat(),
        "follow_up_sent": False,
        "supervisor": f"{offer.direction_these_prenom or ''} {offer.direction_these_nom or ''}".strip(),
        "lab": offer.unite_recherche_libelle,
        "city": offer.etablissement_ville,
    }


def generate_follow_up_draft(offer: Offer) -> str:
    """Generate a polite follow-up message draft (user sends it manually)."""
    supervisor = f"{offer.direction_these_prenom or ''} {offer.direction_these_nom or ''}".strip()
    title = offer.these_titre_anglais or offer.these_titre or "votre offre de doctorat"

    return (
        f"Objet : Suivi de ma candidature - {title}\n\n"
        f"{'Cher' if (offer.direction_these_prenom or '').strip() else 'Madame, Monsieur'}"
        f"{(' ' + supervisor) if supervisor else ''},\n\n"
        f"Je me permets de revenir vers vous concernant ma candidature pour le sujet "
        f'"{title}" soumise il y a quelques jours.\n\n'
        f"Je reste très intéressé par ce projet et serais ravi d'échanger avec vous "
        f"sur mon profil et ma motivation.\n\n"
        f"Je me tiens à votre disposition pour tout complément d'information.\n\n"
        f"Cordialement,\n"
        f"Saad Filali"
    )


def get_deadline_alerts(session: Session) -> list[dict]:
    """Find offers with deadline < 7 days away that are still unapproved."""
    today = date.today()
    alert_cutoff = today + timedelta(days=DEADLINE_ALERT_DAYS)

    offers = session.exec(
        select(Offer).where(
            Offer.status.in_(["matched", "to_approve", "needs_manual"]),  # type: ignore[union-attr]
        )
    ).all()

    alerts = []
    for offer in offers:
        if offer.date_limite_candidature and offer.date_limite_candidature <= alert_cutoff:
            days_left = (offer.date_limite_candidature - today).days
            alerts.append({
                "offer_id": offer.id,
                "title": offer.these_titre_anglais or offer.these_titre,
                "deadline": offer.date_limite_candidature.isoformat(),
                "days_left": days_left,
                "status": offer.status,
                "urgent": days_left <= 3,
            })

    alerts.sort(key=lambda a: a["days_left"])
    return alerts


def get_follow_up_due(session: Session) -> list[dict]:
    """Find submitted offers that are due for follow-up (+10 days)."""
    today = date.today()

    offers = session.exec(
        select(Offer).where(
            Offer.status.in_(["submitted", "needs_manual"]),  # type: ignore[union-attr]
        )
    ).all()

    due = []
    for offer in offers:
        # Check agent_logs for submission date
        from core.models import AgentLog

        log = session.exec(
            select(AgentLog).where(
                AgentLog.offer_id == offer.id,
                AgentLog.node == "submitter",
                AgentLog.status == "success",
            ).order_by(AgentLog.created_at.desc())  # type: ignore[union-attr]
        ).first()

        if log and log.created_at:
            submission_date = log.created_at.date()
            follow_up_date = submission_date + timedelta(days=FOLLOW_UP_DAYS)
            if follow_up_date <= today:
                due.append({
                    "offer_id": offer.id,
                    "title": offer.these_titre_anglais or offer.these_titre,
                    "submitted": submission_date.isoformat(),
                    "follow_up_date": follow_up_date.isoformat(),
                    "days_overdue": (today - follow_up_date).days,
                    "supervisor": f"{offer.direction_these_prenom or ''} {offer.direction_these_nom or ''}".strip(),
                })

    due.sort(key=lambda d: d["days_overdue"], reverse=True)
    return due


def get_daily_summary(session: Session) -> dict:
    """Produce a daily summary of the pipeline state."""
    today = date.today()

    all_offers = session.exec(select(Offer)).all()

    # Count by status
    status_counts: dict[str, int] = {}
    for offer in all_offers:
        status_counts[offer.status] = status_counts.get(offer.status, 0) + 1

    # Deadline alerts
    alerts = get_deadline_alerts(session)

    # Follow-up due
    follow_ups = get_follow_up_due(session)

    # Today's submissions
    from core.models import AgentLog

    today_logs = session.exec(
        select(AgentLog).where(
            AgentLog.node == "submitter",
        )
    ).all()
    today_submissions = sum(
        1 for log in today_logs
        if log.created_at and log.created_at.date() == today and log.status == "success"
    )

    return {
        "date": today.isoformat(),
        "status_counts": status_counts,
        "total_offers": len(all_offers),
        "deadline_alerts": len(alerts),
        "alerts": alerts[:5],
        "follow_ups_due": len(follow_ups),
        "follow_ups": follow_ups[:5],
        "today_submissions": today_submissions,
    }


def update_offer_tracking_status(
    session: Session, offer_id: int, new_status: str
) -> bool:
    """Update an offer's tracking status (reply_received, interview, etc.)."""
    if new_status not in TRACKING_STATUSES:
        return False

    offer = session.get(Offer, offer_id)
    if not offer:
        return False

    offer.status = new_status
    session.commit()
    return True
