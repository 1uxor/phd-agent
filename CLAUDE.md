# phd-agent

PhD Offer Matcher & CV Adapter for doctorat.gouv.fr.

## Commands

```bash
# Install dependencies
python -m uv sync

# Probe the API (fetch 1 page, print field list)
PYTHONPATH=. python -m uv run python -m core.cli probe

# Refresh offers (Scout + Filter)
PYTHONPATH=. python -m uv run python -m core.cli refresh

# Match offers (requires .env with MISTRAL_API_KEY)
PYTHONPATH=. python -m uv run python -m core.cli match

# Print LangGraph Mermaid diagram
PYTHONPATH=. python -m uv run python -m core.cli graph

# Run tests
python -m uv run pytest

# Lint
python -m uv run ruff check
```

## Project structure

```
phd-agent/
  app/              # Streamlit UI (Phase 4)
  agent/            # LangGraph graph + nodes
    graph.py        # 9-node StateGraph (refresh + application graphs)
    nodes.py        # Node functions for each pipeline step
    state.py        # PipelineState TypedDict
  core/             # API client, DB, models, filter, scout, matching
    api_client.py   # Rate-limited httpx client for doctorat.gouv.fr
    cli.py          # CLI entry point
    db.py           # SQLite setup
    filter.py       # Filter node (pure Python rules)
    html_clean.py   # Strip HTML from API text fields
    matching.py     # TF-IDF similarity + LLM judge
    models.py       # SQLModel models (Offer, AgentLog)
    scout.py        # Scout node (API fetch + upsert)
  data/cv/          # cv_saad_filali.tex (source), generated/ (adapted)
  data/profile.yaml # Interests, exclusions, form fields
  data/phd.db       # SQLite (auto-created)
  scripts/          # probe_api.py
  tests/            # pytest
```

## Pipeline (LangGraph)

```
Scout → Filter → Matcher → Researcher → Writer → Critic → Human → Submitter → Tracker
```

- Refresh mode: Scout → Filter → Matcher → END
- Application mode (per-offer): Researcher → Writer → Critic → Human → Submitter → Tracker

## Decisions

- Phase 1: Scout + Filter implemented as pure Python functions in core/
- API client: httpx with 1 req/s rate limit, local JSON cache
- Models: SQLModel (Pydantic + SQLAlchemy) for offers + agent_logs
- Filter rules: deadline, sujet_attribue, language level (CEFR), excluded funding
- HTML cleaning applied to text fields on ingest
- uv accessed via `python -m uv` (installed as pip package on this machine)
- Phase 2: TF-IDF similarity (scikit-learn) instead of mistral-embed (not available on ilaas.fr)
- LLM judge uses OpenAI-compatible SDK against llm.ilaas.fr (mistral-small-4-119b)
- LangGraph skeleton with all 9 nodes; refresh + application graphs defined
- RUF012 lint rule suppressed (mutable defaults in LangGraph state classes are standard)
