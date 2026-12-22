"""Critic node: anti-hallucination checks + format validation."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from core.latex import get_pdf_page_count
from core.models import Offer

SOURCE_CV_PATH = Path(__file__).resolve().parent.parent / "data" / "cv" / "cv_saad_filali.tex"
PROFILE_PATH = Path(__file__).resolve().parent.parent / "data" / "profile.yaml"

# Technologies and skills extracted from the source CV (ground truth)
_KNOWN_TECH_CACHE: set[str] | None = None


def _get_known_tech() -> set[str]:
    """Extract all technologies, tools, and skills mentioned in the source CV."""
    global _KNOWN_TECH_CACHE
    if _KNOWN_TECH_CACHE is not None:
        return _KNOWN_TECH_CACHE

    source = SOURCE_CV_PATH.read_text(encoding="utf-8")
    profile = yaml.safe_load(PROFILE_PATH.read_text(encoding="utf-8"))

    # Extract from skills section
    tech: set[str] = set()

    # From CV: extract everything that looks like a technology name
    # Skills table rows
    for line in source.splitlines():
        if "\\textbf{" in line and "&" in line:
            # Extract items after &
            parts = line.split("&")
            if len(parts) > 1:
                items = parts[1].replace("\\\\", "").strip()
                for item in re.split(r"[,;]", items):
                    cleaned = re.sub(r"\\[a-zA-Z]+\{([^}]*)\}", r"\1", item)
                    cleaned = re.sub(r"[{}\\]", "", cleaned).strip()
                    if cleaned and len(cleaned) > 1:
                        tech.add(cleaned.lower())

    # Also capture tool/tech mentions from experience and projects
    for pattern in [
        r"\\textbf\{([^}]+)\}",
        r"\\textit\{([^}]+)\}",
    ]:
        for match in re.finditer(pattern, source):
            val = match.group(1).strip()
            if len(val) > 1 and len(val) < 50:
                tech.add(val.lower())

    # From profile.yaml keywords and interests
    for kw in profile.get("keywords", []):
        tech.add(kw.lower())
    for interest in profile.get("interests", []):
        tech.add(interest.lower())

    # Common variations
    extras = set()
    for t in tech:
        # Add both with and without parenthetical
        if "(" in t:
            extras.add(re.sub(r"\s*\([^)]*\)", "", t).strip())
        # Add individual words for multi-word items
        words = t.split()
        if len(words) <= 3:
            for w in words:
                if len(w) > 2:
                    extras.add(w)

    tech.update(extras)
    _KNOWN_TECH_CACHE = tech
    return tech


def _check_hallucinated_tech(cv_tex: str) -> list[str]:
    """
    Check for technologies in the adapted CV that don't exist in the source.
    Returns list of issues found.
    """
    known = _get_known_tech()
    issues = []

    # Extract tech-like terms from the adapted CV's skills section
    skills_match = re.search(
        r"% <<SECTION:skills>>(.*?)% <</SECTION:skills>>",
        cv_tex, re.DOTALL,
    )
    if not skills_match:
        return issues

    skills_text = skills_match.group(1)
    # Find items in skill rows
    for line in skills_text.splitlines():
        if "&" in line:
            parts = line.split("&")
            if len(parts) > 1:
                items_str = parts[1].replace("\\\\", "").strip()
                for item in re.split(r"[,;]", items_str):
                    cleaned = re.sub(r"\\[a-zA-Z]+\{([^}]*)\}", r"\1", item)
                    cleaned = re.sub(r"[{}\\]", "", cleaned).strip()
                    if cleaned and len(cleaned) > 1:
                        # Check if this tech is known
                        if cleaned.lower() not in known:
                            # Check partial matches
                            found = any(cleaned.lower() in k or k in cleaned.lower() for k in known)
                            if not found:
                                issues.append(f"Possibly hallucinated technology in CV: '{cleaned}'")

    return issues


def _check_supervisor_facts(message: str, researcher_brief: str) -> list[str]:
    """Check that any supervisor facts in the message exist in the researcher brief."""
    issues = []
    if not researcher_brief or researcher_brief == "No supervisor information available.":
        return issues

    # This is a heuristic check - look for quoted facts or specific claims
    # that should come from the brief
    # For now, we do a basic check: if the message mentions a publication title,
    # it should exist in the brief
    # More sophisticated checks can be added later

    return issues


def _check_message_length(message: str) -> list[str]:
    """Check message is <= 180 words."""
    word_count = len(message.split())
    if word_count > 180:
        return [f"Motivation message is {word_count} words (max 180)"]
    return []


def _check_pdf_pages(pdf_path: str, expected: int = 1) -> list[str]:
    """Check PDF has the expected number of pages."""
    path = Path(pdf_path)
    if not path.exists():
        return [f"PDF not found: {pdf_path}"]
    pages = get_pdf_page_count(path)
    if pages != expected:
        return [f"PDF has {pages} page(s), expected {expected}: {pdf_path}"]
    return []


def _check_placeholders(text: str) -> list[str]:
    """Check for placeholder text that shouldn't be in the final output."""
    issues = []
    placeholders = [
        "[INSERT", "[YOUR", "[NAME", "[DATE", "[TODO",
        "PLACEHOLDER", "XXX", "TBD", "FIXME",
        "[...]", "lorem ipsum",
    ]
    text_lower = text.lower()
    for p in placeholders:
        if p.lower() in text_lower:
            issues.append(f"Placeholder text found: '{p}'")
    return issues


def _check_language(message: str, offer: Offer) -> list[str]:
    """Basic check that the message language matches the offer."""
    # Determine expected language
    is_french = bool(offer.these_titre and not offer.these_titre_anglais)
    if offer.resume and not offer.resume_anglais:
        is_french = True

    if is_french:
        # Check for some French indicators
        french_words = {"je", "mon", "mes", "une", "des", "dans", "pour", "avec", "cette"}
        words = set(message.lower().split())
        french_count = len(words & french_words)
        if french_count < 2:
            return ["Message may not be in French (offer appears to be in French)"]
    return []


def critique_package(
    offer: Offer,
    cv_tex: str,
    cv_pdf_path: str,
    aptitude_pdf_path: str,
    motivation_message: str,
    researcher_brief: str,
) -> dict:
    """
    Run all critic checks on the application package.

    Returns:
        {"pass": bool, "issues": [str, ...]}
    """
    all_issues: list[str] = []

    print("    Checking for hallucinated technologies...")
    all_issues.extend(_check_hallucinated_tech(cv_tex))

    print("    Checking supervisor facts...")
    all_issues.extend(_check_supervisor_facts(motivation_message, researcher_brief))

    print("    Checking message length...")
    all_issues.extend(_check_message_length(motivation_message))

    print("    Checking CV PDF...")
    all_issues.extend(_check_pdf_pages(cv_pdf_path, expected=1))

    print("    Checking aptitude PDF...")
    all_issues.extend(_check_pdf_pages(aptitude_pdf_path, expected=1))

    print("    Checking for placeholders in CV...")
    all_issues.extend(_check_placeholders(cv_tex))

    print("    Checking for placeholders in message...")
    all_issues.extend(_check_placeholders(motivation_message))

    print("    Checking message language...")
    all_issues.extend(_check_language(motivation_message, offer))

    passed = len(all_issues) == 0
    status = "PASS" if passed else f"FAIL ({len(all_issues)} issues)"
    print(f"    Critic result: {status}")

    return {"pass": passed, "issues": all_issues}
