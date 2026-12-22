"""Tests for filter rules."""

from __future__ import annotations

from datetime import date, timedelta

from core.filter import _apply_rules, _cefr_index
from core.models import Offer


def _make_offer(**kwargs) -> Offer:
    defaults = {
        "id": 1,
        "raw_json": "{}",
        "status": "new",
    }
    defaults.update(kwargs)
    return Offer(**defaults)


def test_cefr_ordering():
    assert _cefr_index("A1") < _cefr_index("B2")
    assert _cefr_index("B2") < _cefr_index("C1")
    assert _cefr_index("C2") > _cefr_index("B2")
    assert _cefr_index(None) == -1
    assert _cefr_index("unknown") == -1


def test_filter_deadline_passed():
    offer = _make_offer(date_limite_candidature=date.today() - timedelta(days=1))
    reason = _apply_rules(offer, date.today(), "B2", "B2", [])
    assert reason == "Deadline passed"


def test_filter_deadline_future():
    offer = _make_offer(date_limite_candidature=date.today() + timedelta(days=30))
    reason = _apply_rules(offer, date.today(), "B2", "B2", [])
    assert reason is None


def test_filter_sujet_attribue():
    offer = _make_offer(sujet_attribue="oui")
    reason = _apply_rules(offer, date.today(), "B2", "B2", [])
    assert reason == "Subject already attributed"


def test_filter_french_too_high():
    offer = _make_offer(niveau_francais_requis="C1")
    reason = _apply_rules(offer, date.today(), "B2", "B2", [])
    assert "Language required" in reason


def test_filter_english_ok():
    offer = _make_offer(niveau_anglais_requis="B1")
    reason = _apply_rules(offer, date.today(), "B2", "B2", [])
    assert reason is None


def test_filter_excluded_funding():
    offer = _make_offer(financement_origine="China Scholarship Council / CSC")
    reason = _apply_rules(offer, date.today(), "B2", "B2", ["China Scholarship Council / CSC"])
    assert "Excluded funding" in reason


def test_filter_eligible():
    offer = _make_offer(
        date_limite_candidature=date.today() + timedelta(days=60),
        sujet_attribue="non",
        niveau_francais_requis="B1",
        niveau_anglais_requis="B2",
    )
    reason = _apply_rules(offer, date.today(), "B2", "B2", [])
    assert reason is None
