"""Tests for the tracker module."""

from __future__ import annotations

from datetime import date, timedelta

from core.models import Offer
from core.tracker import (
    TRACKING_STATUSES,
    generate_follow_up_draft,
    track_offer,
)


def _make_offer(**kwargs) -> Offer:
    defaults = {
        "id": 1,
        "raw_json": "{}",
        "status": "submitted",
        "these_titre": "Test PhD",
        "these_titre_anglais": "Test PhD EN",
        "direction_these_prenom": "Jean",
        "direction_these_nom": "Dupont",
        "unite_recherche_libelle": "LITIS",
        "etablissement_ville": "Rouen",
    }
    defaults.update(kwargs)
    return Offer(**defaults)


def test_track_offer_basic():
    offer = _make_offer()
    info = track_offer(offer)
    assert info["offer_id"] == 1
    assert info["title"] == "Test PhD EN"
    assert info["supervisor"] == "Jean Dupont"
    assert info["follow_up_date"] is not None
    assert info["follow_up_sent"] is False


def test_track_offer_follow_up_date():
    offer = _make_offer()
    info = track_offer(offer)
    today = date.today()
    expected = (today + timedelta(days=10)).isoformat()
    assert info["follow_up_date"] == expected


def test_generate_follow_up_draft():
    offer = _make_offer()
    draft = generate_follow_up_draft(offer)
    assert "Jean Dupont" in draft
    assert "Test PhD EN" in draft
    assert "Saad Filali" in draft
    assert len(draft) > 50


def test_generate_follow_up_draft_no_supervisor():
    offer = _make_offer(direction_these_prenom=None, direction_these_nom=None)
    draft = generate_follow_up_draft(offer)
    assert "Madame, Monsieur" in draft


def test_tracking_statuses():
    assert "submitted" in TRACKING_STATUSES
    assert "accepted" in TRACKING_STATUSES
    assert "interview" in TRACKING_STATUSES
    assert "refused" in TRACKING_STATUSES
