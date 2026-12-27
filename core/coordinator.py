"""Coordinator agent: classifies user intent and routes to the right specialist."""

from __future__ import annotations

import json

from core.models import Offer
from core.writer import _get_client

_COORDINATOR_SYSTEM = """You are a coordinator for a PhD application assistant.
The user has already generated an application package (CV, motivation letter, aptitude document).
Now they want to modify part of it. Your job: understand what they want changed and route to the right specialist.

Available specialists:
- "cv_patches": Modifies CV sections (profile summary, experience bullets, project ordering, skills).
  Use when the user mentions CV, resume, skills, experience, projects, or profile section.
- "motivation_message": Rewrites or adjusts the motivation/cover letter (<=180 words).
  Use when the user mentions motivation, letter, message, cover letter, tone, or formality.
- "aptitude_doc": Rewrites the 1-page research aptitude document (context, experience, alignment).
  Use when the user mentions aptitude, research document, alignment, or research experience writeup.
- "researcher": Re-runs academic research on the supervisor (fetches new publications/facts from OpenAlex).
  Use when the user mentions research the supervisor, find publications, or update the brief.
- "full_regeneration": Rebuilds everything from scratch (researcher + all writer outputs).
  Use when the user says "redo everything", "start over", or wants all documents changed.

Return JSON with exactly these keys:
- "intent": one of "cv_patches", "motivation_message", "aptitude_doc", "researcher", "full_regeneration", or "unknown"
- "instruction": the specific instruction to pass to the specialist (rephrase the user's request as a clear directive)
- "reasoning": brief explanation of your routing decision (1 sentence)

If the request is ambiguous between two specialists, pick the most specific one.
If truly unclear, return intent "unknown" with reasoning explaining what you need clarified."""


def coordinate(user_message: str, offer: Offer, results: dict) -> dict:
    """Classify user intent and return routing decision.

    Returns:
        {"intent": str, "instruction": str, "reasoning": str}
    """
    client, model = _get_client()

    motivation_wc = len(results.get("motivation_message", "").split())
    cv_patches = results.get("cv_patches", [])
    has_aptitude = bool(results.get("aptitude_pdf_path"))
    brief_excerpt = (results.get("researcher_brief", "") or "")[:200]

    context = f"""Current application state for offer: {offer.these_titre_anglais or offer.these_titre}
Domain: {offer.domaine or 'N/A'}
Keywords: {offer.mots_cles_anglais or offer.mots_cles or 'N/A'}

Existing outputs:
- Motivation message: {motivation_wc} words
- CV patches on sections: {cv_patches}
- Aptitude document exists: {has_aptitude}
- Researcher brief excerpt: {brief_excerpt}...

User instruction: {user_message}"""

    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": _COORDINATOR_SYSTEM},
            {"role": "user", "content": context},
        ],
        response_format={"type": "json_object"},
        temperature=0.1,
    )

    return json.loads(resp.choices[0].message.content)
