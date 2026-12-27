# phd-agent

PhD Offer Matcher & CV Adapter for doctorat.gouv.fr.

## Pipeline Architecture

![Pipeline Architecture](docs/pipeline.png)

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

# Daily tracker summary (deadline alerts, follow-ups)
PYTHONPATH=. python -m uv run python -m core.cli tracker

# Generate follow-up draft for a specific offer
PYTHONPATH=. python -m uv run python -m core.cli tracker followup <offer_id>

# Submit an approved offer (dry-run by default)
PYTHONPATH=. python -m uv run python -m core.cli submit <offer_id>

# Print LangGraph Mermaid diagram
PYTHONPATH=. python -m uv run python -m core.cli graph

# Launch Streamlit UI
PYTHONPATH=. python -m uv run streamlit run app/main.py

# Run tests
python -m uv run pytest

# Lint
python -m uv run ruff check
```

## Project structure

```
phd-agent/
  app/              # Streamlit UI (Phase 4)
    main.py         # Entry point (st.navigation)
    helpers.py      # DB queries, file helpers, status updates
    components/     # Reusable UI components (pdf_viewer)
    pages/          # dashboard, offer_detail, agent_logs, tracker
  agent/            # LangGraph graph + nodes
    graph.py        # 9-node StateGraph (refresh + application graphs)
    nodes.py        # Node functions for each pipeline step
    state.py        # PipelineState TypedDict
  core/             # API client, DB, models, filter, scout, matching
    api_client.py   # Rate-limited httpx client for doctorat.gouv.fr
    cli.py          # CLI entry point
    submitter.py    # Playwright form submission (dry-run default)
    db.py           # SQLite setup
    filter.py       # Filter node (pure Python rules)
    html_clean.py   # Strip HTML from API text fields
    matching.py     # TF-IDF similarity + LLM judge
    models.py       # SQLModel models (Offer, AgentLog)
    scout.py        # Scout node (API fetch + upsert)
    tracker.py      # Submission tracking, follow-ups, deadline alerts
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
- Phase 4: Streamlit UI with Kanban board, offer detail/approval page, agent logs viewer
- Approval flow uses direct SQLite updates (not LangGraph interrupt) since Streamlit is stateless
- Approval audit trail saved as `data/cv/generated/{offer_id}/approval.json`
- Phase 5: Playwright submitter with dry-run mode (SUBMIT_DRY_RUN=true default)
- Offer page URL: `https://app.doctorat.gouv.fr/#/proposition/{offer_id}` (SPA hash routing)
- External-only offers (no online form) saved to `data/applications/{offer_id}/` as `needs_manual`
- Daily submission cap enforced from profile.yaml `max_submissions_per_day`
- CAPTCHA/login detection stops and returns `needs_manual`
- ADUM (adum.fr) and theses.fr detected as external platforms → needs_manual
- Phase 6: Tracker module with deadline alerts (7-day window), follow-up reminders (+10 days)
- Daily summary: status counts, today's submissions, deadline alerts, overdue follow-ups
- Follow-up draft generator produces polite French email template
- Tracker Streamlit page with metrics, alerts, follow-up drafts, manual status updates
