"""Tests for API parsing and model validation."""

from __future__ import annotations

import json

from core.html_clean import clean_html
from core.models import Offer, parse_offer


def test_parse_offer_basic():
    raw = {
        "id": 123,
        "theseTitre": "Test PhD",
        "theseTitreAnglais": "Test PhD EN",
        "resume": "A <br> summary",
        "motsCles": '["NLP", "AI"]',
        "dateLimiteCandidature": "2027-06-01",
        "sujetAttribue": "non",
    }
    data = parse_offer(raw)
    assert data["id"] == 123
    assert data["these_titre"] == "Test PhD"
    assert data["status"] == "new"
    assert data["raw_json"] is not None
    assert json.loads(data["raw_json"])["id"] == 123


def test_parse_offer_mots_cles_json_string():
    raw = {"id": 1, "motsCles": '["machine learning", "NLP"]'}
    data = parse_offer(raw)
    # The validator parses JSON arrays into comma-separated strings
    offer = Offer(**data)
    assert "machine learning" in (offer.mots_cles or "")
    assert "NLP" in (offer.mots_cles or "")


def test_parse_offer_mots_cles_already_list():
    raw = {"id": 2, "motsCles": ["deep learning", "vision"]}
    data = parse_offer(raw)
    offer = Offer(**data)
    assert "deep learning" in (offer.mots_cles or "")


def test_clean_html_br_tags():
    assert clean_html("line1<br>line2") == "line1\nline2"
    assert clean_html("line1<br/>line2") == "line1\nline2"
    assert clean_html("line1<BR />line2") == "line1\nline2"


def test_clean_html_strips_tags():
    assert clean_html("<p>hello</p>") == "hello"
    assert clean_html("<b>bold</b> and <i>italic</i>") == "bold and italic"


def test_clean_html_entities():
    assert clean_html("a&amp;b") == "a&b"
    assert clean_html("a&nbsp;b") == "a b"


def test_clean_html_none():
    assert clean_html(None) is None
