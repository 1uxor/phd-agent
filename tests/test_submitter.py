"""Tests for the submitter module (gate checks, no browser needed)."""

from __future__ import annotations

from core.models import Offer
from core.submitter import SubmitResult, _is_external_platform


def _make_offer(**kwargs) -> Offer:
    defaults = {
        "id": 999,
        "raw_json": "{}",
        "status": "approved",
        "candidature_en_ligne_possible": "oui",
    }
    defaults.update(kwargs)
    return Offer(**defaults)


def test_submit_result_dataclass():
    r = SubmitResult(status="dry_run_success", message="OK")
    assert r.status == "dry_run_success"
    assert r.screenshot_before == ""
    assert r.errors == []


def test_is_external_platform_adum():
    assert _is_external_platform("https://www.adum.fr/as/ed/voirproposition.pl?site=foo")
    assert _is_external_platform("https://adum.fr/something")


def test_is_external_platform_theses():
    assert _is_external_platform("https://theses.fr/something")


def test_is_external_platform_none():
    assert not _is_external_platform(None)
    assert not _is_external_platform("")


def test_is_external_platform_other():
    assert not _is_external_platform("https://example.com/apply")
    assert not _is_external_platform("https://doctorat.gouv.fr/contact")
