"""Writer node: produce adapted CV, motivation message, and aptitude document."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import yaml
from dotenv import load_dotenv
from openai import OpenAI

from core.latex import compile_aptitude_doc, compile_offer_cv
from core.models import Offer

load_dotenv()

SOURCE_CV_PATH = Path(__file__).resolve().parent.parent / "data" / "cv" / "cv_saad_filali.tex"
PROFILE_PATH = Path(__file__).resolve().parent.parent / "data" / "profile.yaml"

# --- LaTeX escaping ---

_LATEX_SPECIAL = {
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}


def latex_escape(text: str) -> str:
    """Escape special LaTeX characters in plain text."""
    # Don't escape backslashes that are LaTeX commands
    for char, replacement in _LATEX_SPECIAL.items():
        text = text.replace(char, replacement)
    return text


# --- CV section extraction/patching ---


def extract_sections(tex_content: str) -> dict[str, str]:
    """Extract content between <<SECTION:name>> and <</SECTION:name>> markers."""
    pattern = r"% <<SECTION:(\w+)>>\n(.*?)% <</SECTION:\1>>"
    sections = {}
    for match in re.finditer(pattern, tex_content, re.DOTALL):
        sections[match.group(1)] = match.group(2)
    return sections


def patch_section(tex_content: str, section_name: str, new_content: str) -> str:
    """Replace content of a named section in the TeX file."""
    pattern = rf"(% <<SECTION:{section_name}>>)\n.*?(% <</SECTION:{section_name}>>)"

    def _replacer(match: re.Match) -> str:
        return f"{match.group(1)}\n{new_content}{match.group(2)}"

    return re.sub(pattern, _replacer, tex_content, flags=re.DOTALL)


def apply_cv_patches(tex_content: str, patches: dict[str, str]) -> str:
    """Apply all section patches to the CV."""
    for section_name, new_content in patches.items():
        tex_content = patch_section(tex_content, section_name, new_content)
    return tex_content


# --- LLM-based writing ---


def _get_client() -> tuple[OpenAI, str]:
    api_key = os.environ.get("MISTRAL_API_KEY", "")
    base_url = os.environ.get("MISTRAL_BASE_URL", "")
    if not api_key:
        raise RuntimeError("MISTRAL_API_KEY not set")
    if base_url:
        client = OpenAI(api_key=api_key, base_url=base_url)
    else:
        client = OpenAI(api_key=api_key)
    model = os.environ.get("WRITER_MODEL", "mistral-medium-latest")
    return client, model


_WRITER_SYSTEM = """You are an expert academic CV and application writer. You help PhD candidates adapt their application materials for specific PhD offers.

CRITICAL RULES:
1. NEVER invent skills, tools, dates, results, publications, or numbers that don't exist in the source CV.
2. You may ONLY reorder, select, emphasize, and rephrase facts that already exist.
3. Every technology, skill, or claim in your output MUST come from the source CV.
4. LaTeX special characters (&, %, $, #, _) must be properly escaped.

Return ONLY valid JSON."""


def generate_cv_patches(
    offer: Offer,
    source_sections: dict[str, str],
    researcher_brief: str,
    critic_feedback: str = "",
) -> dict[str, str]:
    """
    Generate CV section patches tailored to a specific offer.
    Returns dict mapping section_name -> new LaTeX content.
    """
    client, model = _get_client()

    # Only send editable sections to the LLM — exclude header, education, certifications
    _EDITABLE = {"profile", "experience", "projects", "skills"}
    editable_sections = {k: v for k, v in source_sections.items() if k in _EDITABLE}

    sections_text = "\n\n".join(
        f"=== SECTION: {name} ===\n{content}" for name, content in editable_sections.items()
    )

    prompt = f"""Adapt this CV for the following PhD offer. Return a JSON object where keys are section names and values are the new LaTeX content for that section.

## PhD Offer
Title: {offer.these_titre or offer.these_titre_anglais}
Lab: {offer.unite_recherche_libelle or 'N/A'}
Domain: {offer.domaine or 'N/A'}
Required profile: {offer.profil_recherche or offer.profil_recherche_anglais or 'N/A'}
Keywords: {offer.mots_cles or offer.mots_cles_anglais or 'N/A'}

## Researcher Brief
{researcher_brief}

## Source CV Sections
{sections_text}

## Instructions
- Adapt ONLY these sections: "profile", "experience", "projects", "skills"
- Do NOT modify "header", "education", or "certifications"
- For "profile": rewrite to emphasize relevance to this offer (max 90 words), keep in English
- For "experience": reorder bullets to put most relevant first, may drop weakest bullet per entry to stay compact
- For "projects": reorder to put most relevant project first
- For "skills": reorder skill categories and items to put most relevant first
- Keep all LaTeX commands (\\entry, \\textbf, \\begin{{itemize}}, etc.) intact
- Ensure the CV stays on 1 page
- Language of the profile section: English (the CV is in English)
{f'- Previous critic feedback to address: {critic_feedback}' if critic_feedback else ''}

Return JSON: {{"profile": "...", "experience": "...", "projects": "...", "skills": "..."}}"""

    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": _WRITER_SYSTEM},
            {"role": "user", "content": prompt},
        ],
        response_format={"type": "json_object"},
        temperature=0.3,
    )

    raw = resp.choices[0].message.content
    patches = json.loads(raw)
    # Only allow editable sections — never let the LLM touch header/education/certifications
    return {k: v for k, v in patches.items() if k in _EDITABLE}


def generate_motivation_message(
    offer: Offer,
    researcher_brief: str,
    critic_feedback: str = "",
) -> str:
    """Generate a motivation message for the offer's contact form (<=180 words)."""
    client, model = _get_client()
    profile = yaml.safe_load(PROFILE_PATH.read_text(encoding="utf-8"))

    # Detect language
    lang = "French"
    if offer.these_titre_anglais and not offer.these_titre or offer.resume_anglais and not offer.resume:
        lang = "English"

    prompt = f"""Write a motivation message for a PhD application contact form.

## Candidate
Name: {profile.get('name', 'Saad Filali')}
Background: {profile.get('profile_summary', '')}

## PhD Offer
Title: {offer.these_titre or offer.these_titre_anglais}
Supervisor: {offer.direction_these_prenom or ''} {offer.direction_these_nom or ''}
Lab: {offer.unite_recherche_libelle or 'N/A'}

## Researcher Brief (use 1-2 facts from this)
{researcher_brief}

## Rules
- Language: {lang}
- Maximum 180 words (STRICT)
- Mention 1-2 specific facts from the Researcher Brief to show you've done your homework
- Be professional, concise, and show genuine interest
- Reference your relevant experience (LITIS internship on Norman language, RAG, LLMs)
- Do NOT invent any experience or skills
{f'- Previous critic feedback: {critic_feedback}' if critic_feedback else ''}

Return ONLY the message text, no JSON wrapper."""

    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": "You write professional, concise PhD application messages. Never invent facts."},
            {"role": "user", "content": prompt},
        ],
        temperature=0.4,
    )

    return resp.choices[0].message.content.strip()


_APTITUDE_TEMPLATE = r"""\documentclass[11pt,a4paper]{{article}}
\usepackage[T1]{{fontenc}}
\usepackage[utf8]{{inputenc}}
\usepackage{{lmodern}}
\usepackage[a4paper,top=2cm,bottom=2cm,left=2.5cm,right=2.5cm]{{geometry}}
\usepackage{{xcolor}}
\usepackage[hidelinks]{{hyperref}}
\definecolor{{accent}}{{HTML}}{{1F3A5F}}
\pagestyle{{empty}}

\begin{{document}}

\begin{{center}}
{{\Large\bfseries\color{{accent}} Research Aptitude Document}}\\[6pt]
{{\large Saad Filali}}\\[2pt]
\small \href{{mailto:saadfilali410@gmail.com}}{{saadfilali410@gmail.com}}
\end{{center}}
\vspace{{8pt}}

\section*{{Research Context}}
{context}

\section*{{Relevant Experience}}
{experience}

\section*{{Alignment with the Proposed Research}}
{alignment}

\end{{document}}
"""


def generate_aptitude_doc(
    offer: Offer,
    researcher_brief: str,
    critic_feedback: str = "",
) -> str:
    """Generate a 1-page research aptitude LaTeX document."""
    client, model = _get_client()
    source_cv = SOURCE_CV_PATH.read_text(encoding="utf-8")

    prompt = f"""Write 3 short sections for a research aptitude document (1 page total, LaTeX).

## Candidate CV (source of truth)
{source_cv}

## PhD Offer
Title: {offer.these_titre or offer.these_titre_anglais}
Lab: {offer.unite_recherche_libelle or 'N/A'}
Domain: {offer.domaine or 'N/A'}
Objectives: {offer.objectif or 'N/A'}
Methods: {offer.methode_de_travail or 'N/A'}

## Researcher Brief
{researcher_brief}

## Instructions
Return JSON with exactly 3 keys:
- "context": 2-3 sentences about the research topic and why it matters (max 80 words)
- "experience": describe the candidate's REAL research experience at LITIS (INSA Rouen) on Norman language LLM adaptation, plus any other relevant experience from the CV. Focus on what connects to the offer. (max 120 words)
- "alignment": explain how the candidate's skills and interests align with the specific PhD (max 100 words). Reference 1 fact from the researcher brief.

RULES:
- ONLY use facts from the CV above. NEVER invent.
- Keep language professional and academic
- Language: English
- Total must fit on 1 page
{f'- Previous critic feedback: {critic_feedback}' if critic_feedback else ''}"""

    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": _WRITER_SYSTEM},
            {"role": "user", "content": prompt},
        ],
        response_format={"type": "json_object"},
        temperature=0.3,
    )

    sections = json.loads(resp.choices[0].message.content)

    # Build the LaTeX document
    tex = _APTITUDE_TEMPLATE.format(
        context=latex_escape(sections.get("context", "")),
        experience=latex_escape(sections.get("experience", "")),
        alignment=latex_escape(sections.get("alignment", "")),
    )
    return tex


# --- Full writer pipeline ---


def write_application_package(
    offer: Offer,
    researcher_brief: str,
    critic_feedback: str = "",
) -> dict:
    """
    Generate the complete application package for an offer.

    Returns:
        {
            "cv_patches": dict[str, str],
            "cv_tex": str,
            "cv_pdf_path": str,
            "motivation_message": str,
            "aptitude_tex": str,
            "aptitude_pdf_path": str,
        }
    """
    source_cv = SOURCE_CV_PATH.read_text(encoding="utf-8")
    source_sections = extract_sections(source_cv)

    print("    Generating CV patches...")
    cv_patches = generate_cv_patches(offer, source_sections, researcher_brief, critic_feedback)

    # Apply patches
    adapted_cv = apply_cv_patches(source_cv, cv_patches)

    print("    Compiling adapted CV...")
    cv_pdf_path = compile_offer_cv(offer.id, adapted_cv)

    print("    Generating motivation message...")
    message = generate_motivation_message(offer, researcher_brief, critic_feedback)

    print("    Generating aptitude document...")
    aptitude_tex = generate_aptitude_doc(offer, researcher_brief, critic_feedback)

    print("    Compiling aptitude document...")
    aptitude_pdf_path = compile_aptitude_doc(offer.id, aptitude_tex)

    return {
        "cv_patches": cv_patches,
        "cv_tex": adapted_cv,
        "cv_pdf_path": str(cv_pdf_path),
        "motivation_message": message,
        "aptitude_tex": aptitude_tex,
        "aptitude_pdf_path": str(aptitude_pdf_path),
    }
