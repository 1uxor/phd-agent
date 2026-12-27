"""Pydantic + SQLModel models for PhD offers and agent logs."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime

from pydantic import field_validator
from sqlmodel import Column, Field, SQLModel, Text


class Offer(SQLModel, table=True):
    """A PhD offer from doctorat.gouv.fr."""

    __tablename__ = "offers"
    __table_args__ = {"extend_existing": True}

    id: int = Field(primary_key=True)
    these_titre: str | None = Field(default=None, sa_column=Column(Text))
    these_titre_anglais: str | None = Field(default=None, sa_column=Column(Text))
    resume: str | None = Field(default=None, sa_column=Column(Text))
    resume_anglais: str | None = Field(default=None, sa_column=Column(Text))
    contexte: str | None = Field(default=None, sa_column=Column(Text))
    objectif: str | None = Field(default=None, sa_column=Column(Text))
    methode_de_travail: str | None = Field(default=None, sa_column=Column(Text))
    profil_recherche: str | None = Field(default=None, sa_column=Column(Text))
    profil_recherche_anglais: str | None = Field(default=None, sa_column=Column(Text))
    mots_cles: str | None = Field(default=None, sa_column=Column(Text))
    mots_cles_anglais: str | None = Field(default=None, sa_column=Column(Text))
    domaine: str | None = None
    domaine_scientifique: str | None = None
    specialite: str | None = Field(default=None, sa_column=Column(Text))
    thematique_recherche: str | None = Field(default=None, sa_column=Column(Text))
    date_limite_candidature: date | None = None
    date_debut_these: date | None = None
    date_mise_en_ligne: date | None = None
    date_maj: datetime | None = None
    financement_types: str | None = Field(default=None, sa_column=Column(Text))
    financement_origine: str | None = None
    financement_details: str | None = Field(default=None, sa_column=Column(Text))
    niveau_francais_requis: str | None = None
    niveau_anglais_requis: str | None = None
    etablissement_libelle: str | None = None
    etablissement_ville: str | None = None
    unite_recherche_libelle: str | None = None
    ecole_doctorale_libelle: str | None = None
    direction_these_nom: str | None = None
    direction_these_prenom: str | None = None
    direction_these_email: str | None = None
    direction_these_orcid: str | None = None
    codirection_these_nom: str | None = None
    codirection_these_prenom: str | None = None
    codirection_these_email: str | None = None
    codirection_these_orcid: str | None = None
    candidature_en_ligne_possible: str | None = None
    url_candidature: str | None = Field(default=None, sa_column=Column(Text))
    url_infos_complementaires: str | None = Field(default=None, sa_column=Column(Text))
    sujet_attribue: str | None = None
    source: str | None = None
    raw_json: str = Field(sa_column=Column(Text))

    # Pipeline status
    status: str = Field(default="new")
    exclusion_reason: str | None = Field(default=None, sa_column=Column(Text))
    match_score: float | None = None
    match_details: str | None = Field(default=None, sa_column=Column(Text))

    @field_validator("mots_cles", "mots_cles_anglais", "financement_types", mode="before")
    @classmethod
    def parse_json_strings(cls, v: object) -> str | None:
        """JSON-encoded fields: parse then re-serialize as clean text."""
        if v is None:
            return None
        if isinstance(v, dict):
            return ", ".join(str(x) for x in v.values())
        if isinstance(v, list):
            return ", ".join(str(x) for x in v)
        if isinstance(v, str):
            try:
                parsed = json.loads(v)
                if isinstance(parsed, list):
                    return ", ".join(str(x) for x in parsed)
                if isinstance(parsed, dict):
                    return ", ".join(str(x) for x in parsed.values())
            except (json.JSONDecodeError, TypeError):
                pass
        return str(v)


class AgentLog(SQLModel, table=True):
    """Logs for each agent node execution."""

    __tablename__ = "agent_logs"
    __table_args__ = {"extend_existing": True}

    id: int | None = Field(default=None, primary_key=True)
    run_id: str
    node: str
    offer_id: int | None = None
    status: str  # running, success, error
    message: str | None = Field(default=None, sa_column=Column(Text))
    duration_s: float | None = None
    tokens_used: int | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class StatusHistory(SQLModel, table=True):
    """Audit trail for every offer status transition."""

    __tablename__ = "status_history"
    __table_args__ = {"extend_existing": True}

    id: int | None = Field(default=None, primary_key=True)
    offer_id: int
    old_status: str
    new_status: str
    changed_by: str  # scout, filter, matcher, writer, critic, human, submitter, coordinator
    comment: str | None = Field(default=None, sa_column=Column(Text))
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


# Field mapping from API camelCase to our snake_case
API_FIELD_MAP: dict[str, str] = {
    "id": "id",
    "theseTitre": "these_titre",
    "theseTitreAnglais": "these_titre_anglais",
    "resume": "resume",
    "resumeAnglais": "resume_anglais",
    "contexte": "contexte",
    "objectif": "objectif",
    "methodeDeTravail": "methode_de_travail",
    "profilRecherche": "profil_recherche",
    "profilRechercheAnglais": "profil_recherche_anglais",
    "motsCles": "mots_cles",
    "motsClesAnglais": "mots_cles_anglais",
    "domaine": "domaine",
    "domaineScientifique": "domaine_scientifique",
    "specialite": "specialite",
    "thematiqueRecherche": "thematique_recherche",
    "dateLimiteCandidature": "date_limite_candidature",
    "dateDebutThese": "date_debut_these",
    "dateMiseEnLigne": "date_mise_en_ligne",
    "dateMaj": "date_maj",
    "financementTypes": "financement_types",
    "financementOrigine": "financement_origine",
    "financementDetails": "financement_details",
    "niveauFrancaisRequis": "niveau_francais_requis",
    "niveauAnglaisRequis": "niveau_anglais_requis",
    "etablissementLibelle": "etablissement_libelle",
    "etablissementVille": "etablissement_ville",
    "uniteRechercheLibelle": "unite_recherche_libelle",
    "ecoleDoctoraleLibelle": "ecole_doctorale_libelle",
    "directionTheseNom": "direction_these_nom",
    "directionThesePrenom": "direction_these_prenom",
    "directionTheseEmail": "direction_these_email",
    "directionTheseOrcid": "direction_these_orcid",
    "codirectionTheseNom": "codirection_these_nom",
    "codirectionThesePrenom": "codirection_these_prenom",
    "codirectionTheseEmail": "codirection_these_email",
    "codirectionTheseOrcid": "codirection_these_orcid",
    "candidatureEnLignePossible": "candidature_en_ligne_possible",
    "urlCandidature": "url_candidature",
    "urlInfosComplementaires": "url_infos_complementaires",
    "sujetAttribue": "sujet_attribue",
    "source": "source",
}


_DATE_FIELDS = {"date_limite_candidature", "date_debut_these", "date_mise_en_ligne"}
_DATETIME_FIELDS = {"date_maj"}


def _parse_date(val: object) -> date | None:
    if val is None:
        return None
    if isinstance(val, date):
        return val
    s = str(val).strip()
    # Handle "2027-01-24T23:59:59" -> date only
    if "T" in s:
        s = s.split("T")[0]
    try:
        return date.fromisoformat(s)
    except (ValueError, TypeError):
        return None


def _parse_datetime(val: object) -> datetime | None:
    if val is None:
        return None
    if isinstance(val, datetime):
        if val.tzinfo is None:
            return val.replace(tzinfo=UTC)
        return val
    try:
        dt = datetime.fromisoformat(str(val).strip())
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt
    except (ValueError, TypeError):
        return None


_JSON_FIELDS = {"mots_cles", "mots_cles_anglais", "financement_types"}


def _flatten_json_field(val: object) -> str | None:
    """Convert dicts, lists, or JSON strings to comma-separated text."""
    if val is None:
        return None
    if isinstance(val, dict):
        return ", ".join(str(x) for x in val.values())
    if isinstance(val, list):
        return ", ".join(str(x) for x in val)
    if isinstance(val, str):
        try:
            parsed = json.loads(val)
            if isinstance(parsed, list):
                return ", ".join(str(x) for x in parsed)
            if isinstance(parsed, dict):
                return ", ".join(str(x) for x in parsed.values())
        except (json.JSONDecodeError, TypeError):
            pass
    return str(val)


def parse_offer(raw: dict) -> dict:
    """Convert a raw API offer dict to our model fields."""
    data: dict = {}
    for api_key, model_key in API_FIELD_MAP.items():
        data[model_key] = raw.get(api_key)
    # Parse date fields
    for f in _DATE_FIELDS:
        data[f] = _parse_date(data.get(f))
    for f in _DATETIME_FIELDS:
        data[f] = _parse_datetime(data.get(f))
    # Flatten JSON fields to strings
    for f in _JSON_FIELDS:
        data[f] = _flatten_json_field(data.get(f))
    data["raw_json"] = json.dumps(raw, ensure_ascii=False, default=str)
    data["status"] = "new"
    return data
