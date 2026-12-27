"""Matcher node: TF-IDF similarity + LLM judge for offer ranking."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel, Field
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sqlmodel import Session, select

from core.models import Offer

load_dotenv()

PROFILE_PATH = Path(__file__).resolve().parent.parent / "data" / "profile.yaml"


# --- Pydantic model for LLM judge output ---


class MatchJudgment(BaseModel):
    """Structured output from the LLM judge."""

    score: int = Field(ge=0, le=100)
    matching_points: list[str]
    gaps: list[str]
    must_have_missing: list[str]
    one_line_pitch: str


# --- Text building helpers ---


def _build_offer_text(offer: Offer) -> str:
    """Build the text representation of an offer for similarity."""
    parts = []
    if offer.these_titre:
        parts.append(offer.these_titre)
    if offer.these_titre_anglais:
        parts.append(offer.these_titre_anglais)
    if offer.resume:
        parts.append(offer.resume)
    if offer.resume_anglais:
        parts.append(offer.resume_anglais)
    if offer.mots_cles:
        parts.append(offer.mots_cles)
    if offer.mots_cles_anglais:
        parts.append(offer.mots_cles_anglais)
    if offer.profil_recherche:
        parts.append(offer.profil_recherche)
    if offer.profil_recherche_anglais:
        parts.append(offer.profil_recherche_anglais)
    if offer.thematique_recherche:
        parts.append(offer.thematique_recherche)
    if offer.domaine:
        parts.append(offer.domaine)
    return "\n".join(parts)


def _build_profile_text() -> str:
    """Build profile text from profile.yaml."""
    profile = yaml.safe_load(PROFILE_PATH.read_text(encoding="utf-8"))
    parts = []
    if profile.get("profile_summary"):
        parts.append(profile["profile_summary"])
    if profile.get("interests"):
        parts.append("Research interests: " + ", ".join(profile["interests"]))
    if profile.get("keywords"):
        parts.append("Keywords: " + ", ".join(profile["keywords"]))
    return "\n".join(parts)


# --- TF-IDF similarity ranking ---


def compute_tfidf_similarity(
    offers: list[Offer],
    profile_text: str,
) -> list[tuple[Offer, float]]:
    """
    Compute TF-IDF cosine similarity between profile and offers.
    Returns offers sorted by similarity score (descending).
    """
    offer_texts = [_build_offer_text(o) for o in offers]
    all_texts = [profile_text] + offer_texts

    vectorizer = TfidfVectorizer(
        max_features=5000,
        stop_words="english",
        ngram_range=(1, 2),
        sublinear_tf=True,
    )
    tfidf_matrix = vectorizer.fit_transform(all_texts)

    # Similarity of each offer against the profile (index 0)
    sims = cosine_similarity(tfidf_matrix[0:1], tfidf_matrix[1:]).flatten()

    results = list(zip(offers, sims.tolist()))
    results.sort(key=lambda x: x[1], reverse=True)
    return results


# --- LLM Judge (OpenAI-compatible API) ---


_JUDGE_SYSTEM = """You are a PhD offer matcher. Given a candidate's profile and a PhD offer, evaluate how well they match.

Return ONLY valid JSON with this exact structure:
{
  "score": <0-100>,
  "matching_points": ["point1", "point2", ...],
  "gaps": ["gap1", "gap2", ...],
  "must_have_missing": ["requirement1", ...],
  "one_line_pitch": "A one-line pitch for why this candidate fits this offer"
}

Scoring guide:
- 90-100: Excellent match, candidate has almost all required skills and research experience
- 70-89: Good match, candidate has relevant background with some gaps
- 50-69: Moderate match, some relevant experience but significant gaps
- 0-49: Poor match, candidate's profile doesn't align with the offer

Be strict: if the offer requires specific domain expertise (physics, biology, chemistry, etc.) that the candidate lacks, score low regardless of AI skills.
But be generous when the offer is about applying AI/ML/NLP/data science to any domain, as the candidate can learn domain specifics."""


def _get_llm_client() -> tuple[OpenAI, str]:
    """Get the OpenAI-compatible client and model name."""
    api_key = os.environ.get("MISTRAL_API_KEY", "")
    base_url = os.environ.get("MISTRAL_BASE_URL", "")

    if not api_key:
        raise RuntimeError("MISTRAL_API_KEY not set. Add it to .env")

    if base_url:
        client = OpenAI(api_key=api_key, base_url=base_url)
        model = os.environ.get("JUDGE_MODEL", "mistral-small-4-119b")
    else:
        client = OpenAI(api_key=api_key)
        model = os.environ.get("JUDGE_MODEL", "mistral-small-latest")

    return client, model


def judge_offer(
    client: OpenAI,
    model: str,
    offer: Offer,
    profile_text: str,
) -> MatchJudgment:
    """Use LLM to judge match quality between profile and offer."""
    offer_text = _build_offer_text(offer)

    user_msg = f"""## Candidate Profile
{profile_text}

## PhD Offer
Title: {offer.these_titre or offer.these_titre_anglais}
Lab: {offer.unite_recherche_libelle or 'N/A'}
Institution: {offer.etablissement_libelle or 'N/A'}
Domain: {offer.domaine or 'N/A'}
Speciality: {offer.specialite or 'N/A'}

{offer_text}

## Context (if available)
{offer.contexte or 'N/A'}

## Objectives
{offer.objectif or 'N/A'}

## Working methods
{offer.methode_de_travail or 'N/A'}
"""

    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": _JUDGE_SYSTEM},
            {"role": "user", "content": user_msg},
        ],
        response_format={"type": "json_object"},
        temperature=0.1,
    )

    raw_json = resp.choices[0].message.content
    data = json.loads(raw_json)
    return MatchJudgment(**data)


# --- Main matcher function ---


def match_offers(
    session: Session,
    top_n_tfidf: int = 30,
    score_threshold: int = 70,
) -> dict[str, Any]:
    """
    Run the full matching pipeline on eligible offers.
    1. TF-IDF similarity ranking (fast, no API needed)
    2. LLM judge on top N
    3. Update offer statuses

    Returns stats and top matches.
    """
    profile = yaml.safe_load(PROFILE_PATH.read_text(encoding="utf-8"))
    score_threshold = profile.get("match_score_threshold", score_threshold)
    profile_text = _build_profile_text()

    client, model = _get_llm_client()
    print(f"  Using model: {model}")

    # Get eligible offers
    statement = select(Offer).where(Offer.status == "eligible")
    offers = list(session.exec(statement).all())

    if not offers:
        return {"total_eligible": 0, "ranked": 0, "matched": 0, "low_match": 0, "top_matches": []}

    print(f"\n  Computing TF-IDF similarity for {len(offers)} eligible offers...")
    ranked = compute_tfidf_similarity(offers, profile_text)

    # Take top N for LLM judging
    top_offers = ranked[:top_n_tfidf]
    print(f"  Top {len(top_offers)} by TF-IDF similarity (range: {top_offers[0][1]:.3f} - {top_offers[-1][1]:.3f})")
    print(f"  Running LLM judge on top {len(top_offers)}...\n")

    matched_count = 0
    low_match_count = 0
    top_matches: list[dict] = []

    for i, (offer, tfidf_sim) in enumerate(top_offers):
        try:
            judgment = judge_offer(client, model, offer, profile_text)
            title = (offer.these_titre_anglais or offer.these_titre or "N/A")[:80]
            print(f"    [{i + 1}/{len(top_offers)}] Score: {judgment.score:>3} | {title}")

            offer.match_score = judgment.score
            offer.match_details = json.dumps(
                {
                    "tfidf_similarity": round(tfidf_sim, 4),
                    "matching_points": judgment.matching_points,
                    "gaps": judgment.gaps,
                    "must_have_missing": judgment.must_have_missing,
                    "one_line_pitch": judgment.one_line_pitch,
                },
                ensure_ascii=False,
            )

            from core.status import transition_status

            if judgment.score >= score_threshold:
                transition_status(session, offer.id, "matched", "matcher", f"score={judgment.score}")
                matched_count += 1
            else:
                transition_status(session, offer.id, "low_match", "matcher", f"score={judgment.score}")
                low_match_count += 1

            top_matches.append({
                "offer_id": offer.id,
                "title": offer.these_titre_anglais or offer.these_titre,
                "lab": offer.unite_recherche_libelle,
                "city": offer.etablissement_ville,
                "score": judgment.score,
                "tfidf_similarity": round(tfidf_sim, 4),
                "pitch": judgment.one_line_pitch,
                "matching_points": judgment.matching_points,
                "gaps": judgment.gaps,
            })
        except Exception as e:
            print(f"    [{i + 1}/{len(top_offers)}] ERROR: {e}")
            continue

    # Mark remaining eligible offers not in top N as low_match
    top_ids = {o.id for o, _ in top_offers}
    for offer, _ in ranked:
        if offer.id not in top_ids and offer.status == "eligible":
            from core.status import transition_status

            transition_status(session, offer.id, "low_match", "matcher", "below top-N cutoff")
            low_match_count += 1

    session.commit()

    top_matches.sort(key=lambda x: x["score"], reverse=True)
    return {
        "total_eligible": len(offers),
        "ranked": len(ranked),
        "judged": len(top_offers),
        "matched": matched_count,
        "low_match": low_match_count,
        "top_matches": top_matches,
    }
