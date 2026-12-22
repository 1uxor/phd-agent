"""Researcher node: build supervisor & lab brief from public academic sources."""

from __future__ import annotations

import time
from typing import Any

import httpx

from core.models import Offer

USER_AGENT = "phd-agent/0.1 (academic research, polite bot; mailto:saadfilali410@gmail.com)"
_RATE_LIMIT = 1.0  # seconds between requests
_last_request = 0.0


def _rate_limited_get(url: str, params: dict | None = None, timeout: float = 15.0) -> dict | None:
    """Make a rate-limited GET request, return JSON or None on failure."""
    global _last_request
    elapsed = time.monotonic() - _last_request
    if elapsed < _RATE_LIMIT:
        time.sleep(_RATE_LIMIT - elapsed)
    _last_request = time.monotonic()

    try:
        resp = httpx.get(
            url, params=params, timeout=timeout,
            headers={"User-Agent": USER_AGENT},
        )
        if resp.status_code == 200:
            return resp.json()
    except (httpx.HTTPError, Exception):
        pass
    return None


# --- OpenAlex ---


def _search_openalex_by_orcid(orcid: str) -> list[dict]:
    """Search OpenAlex for an author by ORCID and return recent works."""
    # Clean ORCID format
    orcid = orcid.strip().replace("https://orcid.org/", "")
    # Format as ORCID URL for OpenAlex
    if not orcid.startswith("http"):
        # Add dashes if missing (some ORCIDs stored without)
        if "-" not in orcid and len(orcid) == 16:
            orcid = f"{orcid[:4]}-{orcid[4:8]}-{orcid[8:12]}-{orcid[12:16]}"

    data = _rate_limited_get(
        "https://api.openalex.org/authors",
        params={"filter": f"orcid:{orcid}", "mailto": "saadfilali410@gmail.com"},
    )
    if not data or not data.get("results"):
        return []

    author = data["results"][0]
    author_id = author.get("id", "")

    # Fetch recent works
    works_data = _rate_limited_get(
        "https://api.openalex.org/works",
        params={
            "filter": f"authorships.author.id:{author_id}",
            "sort": "publication_year:desc",
            "per_page": "10",
            "mailto": "saadfilali410@gmail.com",
        },
    )
    if not works_data:
        return []

    return _format_works(works_data.get("results", []))


def _search_openalex_by_name(name: str) -> list[dict]:
    """Search OpenAlex for an author by name and return recent works."""
    data = _rate_limited_get(
        "https://api.openalex.org/authors",
        params={"search": name, "mailto": "saadfilali410@gmail.com"},
    )
    if not data or not data.get("results"):
        return []

    # Take the first result (most relevant)
    author = data["results"][0]
    author_id = author.get("id", "")
    display_name = author.get("display_name", name)

    works_data = _rate_limited_get(
        "https://api.openalex.org/works",
        params={
            "filter": f"authorships.author.id:{author_id}",
            "sort": "publication_year:desc",
            "per_page": "10",
            "mailto": "saadfilali410@gmail.com",
        },
    )
    if not works_data:
        return []

    works = _format_works(works_data.get("results", []))
    for w in works:
        w["author_display_name"] = display_name
    return works


def _format_works(results: list[dict]) -> list[dict]:
    """Format OpenAlex works into clean dicts."""
    works = []
    for w in results:
        title = w.get("title", "")
        year = w.get("publication_year")
        doi = w.get("doi", "")
        abstract = ""
        if w.get("abstract_inverted_index"):
            # Reconstruct abstract from inverted index
            inv = w["abstract_inverted_index"]
            word_positions: list[tuple[int, str]] = []
            for word, positions in inv.items():
                for pos in positions:
                    word_positions.append((pos, word))
            word_positions.sort()
            abstract = " ".join(w for _, w in word_positions)[:500]

        if title:
            works.append({
                "title": title,
                "year": year,
                "doi": doi or "",
                "abstract": abstract,
                "source": "OpenAlex",
                "url": doi if doi else "",
            })
    return works


# --- theses.fr ---


def _search_theses_fr(name: str) -> list[dict]:
    """Search theses.fr for theses supervised by a person."""
    data = _rate_limited_get(
        "https://theses.fr/api/v1/theses/recherche",
        params={
            "q": f'directeur:"{name}"',
            "nombre": "10",
            "tri": "dateDesc",
        },
    )
    if not data or "theses" not in data:
        return []

    theses = []
    for t in data["theses"]:
        titre = t.get("titrePrincipal", "")
        status = t.get("status", "")
        date_soutenance = t.get("dateSoutenance", "")
        nnt = t.get("nnt", "")
        url = f"https://theses.fr/{nnt}" if nnt else ""

        if titre:
            theses.append({
                "title": titre,
                "status": status,
                "date": date_soutenance,
                "url": url,
                "source": "theses.fr",
            })
    return theses


# --- Main researcher function ---


def research_supervisor(offer: Offer) -> dict[str, Any]:
    """
    Build a brief about the supervisor and lab from public sources.

    Returns:
        {
            "supervisor_name": str,
            "facts": [{"text": str, "source": str, "url": str}, ...],
            "publications": [{"title": str, "year": int, ...}, ...],
            "theses": [{"title": str, "status": str, ...}, ...],
            "brief": str,  # 3-5 sourced facts summary
        }
    """
    supervisor_name = ""
    if offer.direction_these_prenom and offer.direction_these_nom:
        supervisor_name = f"{offer.direction_these_prenom} {offer.direction_these_nom}"
    elif offer.direction_these_nom:
        supervisor_name = offer.direction_these_nom

    if not supervisor_name:
        return {
            "supervisor_name": "Unknown",
            "facts": [],
            "publications": [],
            "theses": [],
            "brief": "No supervisor information available.",
        }

    print(f"    Researching supervisor: {supervisor_name}")

    # 1. OpenAlex publications
    publications = []
    if offer.direction_these_orcid:
        print(f"    OpenAlex (ORCID: {offer.direction_these_orcid})...")
        publications = _search_openalex_by_orcid(offer.direction_these_orcid)
    if not publications:
        print("    OpenAlex (name search)...")
        publications = _search_openalex_by_name(supervisor_name)

    # 2. theses.fr
    print("    theses.fr...")
    theses = _search_theses_fr(supervisor_name)

    # 3. Build facts
    facts: list[dict[str, str]] = []

    if publications:
        recent = publications[:3]
        for pub in recent:
            year_str = f" ({pub['year']})" if pub.get("year") else ""
            facts.append({
                "text": f"Recent publication: \"{pub['title']}\"{year_str}",
                "source": "OpenAlex",
                "url": pub.get("url", ""),
            })

        # Research themes from publication titles/abstracts
        all_titles = " ".join(p["title"] for p in publications[:5])
        facts.append({
            "text": f"Active research areas based on recent publications in: {all_titles[:200]}",
            "source": "OpenAlex",
            "url": "",
        })

    if theses:
        active = [t for t in theses if t.get("status") in ("enCours", "en cours")]
        completed = [t for t in theses if t.get("status") in ("soutenue",)]

        if active:
            facts.append({
                "text": f"Currently supervising {len(active)} ongoing thesis(es), including: \"{active[0]['title'][:150]}\"",
                "source": "theses.fr",
                "url": active[0].get("url", ""),
            })
        if completed:
            facts.append({
                "text": f"Has supervised {len(completed)} completed thesis(es)",
                "source": "theses.fr",
                "url": completed[0].get("url", "") if completed else "",
            })

    # Lab info
    if offer.unite_recherche_libelle:
        facts.append({
            "text": f"Lab: {offer.unite_recherche_libelle}",
            "source": "doctorat.gouv.fr",
            "url": offer.url_infos_complementaires or "",
        })

    # Build brief text
    brief_parts = [f"Supervisor: {supervisor_name}"]
    for i, fact in enumerate(facts[:5], 1):
        source_note = f" [Source: {fact['source']}]"
        url_note = f" ({fact['url']})" if fact["url"] else ""
        brief_parts.append(f"{i}. {fact['text']}{source_note}{url_note}")

    brief = "\n".join(brief_parts)

    print(f"    Found {len(publications)} publications, {len(theses)} theses, {len(facts)} facts")

    return {
        "supervisor_name": supervisor_name,
        "facts": facts,
        "publications": publications[:5],
        "theses": theses[:5],
        "brief": brief,
    }
