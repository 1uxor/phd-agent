"""Scout node: fetches all offers from the API and upserts into SQLite."""

from __future__ import annotations

from datetime import datetime

from sqlmodel import Session

from core.api_client import DoctoratClient
from core.html_clean import clean_html
from core.models import Offer, parse_offer

# Text fields to clean HTML from
_TEXT_FIELDS = [
    "resume", "resume_anglais", "contexte", "objectif",
    "methode_de_travail", "profil_recherche", "profil_recherche_anglais",
    "specialite", "thematique_recherche", "financement_details",
]


def _clean_offer_fields(data: dict) -> dict:
    """Clean HTML from text fields."""
    for field in _TEXT_FIELDS:
        if data.get(field):
            data[field] = clean_html(data[field])
    return data


def scout(session: Session) -> dict:
    """
    Fetch all offers and upsert into the database.
    Returns stats: {total_fetched, new, updated, unchanged}.
    """
    client = DoctoratClient(use_cache=False)
    stats = {"total_fetched": 0, "new": 0, "updated": 0, "unchanged": 0}

    try:
        raw_offers = client.fetch_all_offers()
        stats["total_fetched"] = len(raw_offers)

        for raw in raw_offers:
            offer_id = raw.get("id")
            if offer_id is None:
                continue

            data = parse_offer(raw)
            data = _clean_offer_fields(data)

            existing = session.get(Offer, offer_id)

            if existing is None:
                offer = Offer(**data)
                session.add(offer)
                stats["new"] += 1
            else:
                # Check if updated via dateMaj
                new_date_maj = data.get("date_maj")
                if new_date_maj and existing.date_maj:
                    if isinstance(new_date_maj, str):
                        try:
                            new_date_maj = datetime.fromisoformat(new_date_maj)
                        except (ValueError, TypeError):
                            new_date_maj = None

                    if new_date_maj and new_date_maj > existing.date_maj:
                        for key, value in data.items():
                            if key != "status":  # preserve pipeline status
                                setattr(existing, key, value)
                        stats["updated"] += 1
                    else:
                        stats["unchanged"] += 1
                else:
                    stats["unchanged"] += 1

        session.commit()
    finally:
        client.close()

    return stats
