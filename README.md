# phd-agent

A local app that finds funded PhD offers on [doctorat.gouv.fr](https://doctorat.gouv.fr) matching your profile, researches the supervisor, writes a tailored application package (adapted LaTeX CV, aptitude document, motivation message), has it checked by a critic, waits for your approval, submits it, and tracks everything -- all visible live in a web UI.

## Pipeline

![Pipeline Architecture](docs/pipeline.png)

```
Scout --> Filter --> Matcher --> Researcher --> Writer --> Critic --> YOU approve --> Submitter --> Tracker
```

| Node | What it does | LLM? |
|------|-------------|------|
| **Scout** | Fetches all offers from the doctorat.gouv.fr API, upserts into SQLite | No |
| **Filter** | Drops passed deadlines, attributed subjects, language level too high, excluded funding | No |
| **Matcher** | TF-IDF similarity ranking + LLM judge (score 0-100, matching points, gaps, pitch) | Yes |
| **Researcher** | Builds a supervisor & lab brief from OpenAlex, theses.fr, and lab pages | No |
| **Writer** | Produces an adapted CV (JSON patch per section), motivation message, aptitude doc | Yes |
| **Critic** | Anti-hallucination check + format validation; loops back to Writer up to 2x | Yes |
| **You approve** | Human-in-the-loop: review inline PDFs, edit message, approve/reject/regenerate | -- |
| **Submitter** | Fills the doctorat.gouv.fr form via Playwright (dry-run by default) | No |
| **Tracker** | Records submissions, computes follow-up dates, deadline alerts, daily summary | No |

## Setup

```bash
# 1. Clone and enter the project
cd phd-agent

# 2. Install dependencies
python -m uv sync

# 3. Set up environment variables
cp .env.example .env
# Edit .env: add your MISTRAL_API_KEY (or ilaas.fr key + base URL)

# 4. Place your CV
# Put cv_saad_filali.tex in data/cv/

# 5. Edit your profile
# Edit data/profile.yaml: interests, keywords, excluded funding, form fields
```

### Requirements

- Python 3.11+
- [uv](https://github.com/astral-sh/uv) for dependency management
- pdflatex (MiKTeX or TeX Live) or Docker for LaTeX compilation
- An LLM API key (Mistral-compatible endpoint)

## Commands

```bash
# Probe the API (fetch 1 page, inspect schema)
PYTHONPATH=. python -m uv run python -m core.cli probe

# Refresh offers (Scout + Filter)
PYTHONPATH=. python -m uv run python -m core.cli refresh

# Match offers against your profile (requires LLM API)
PYTHONPATH=. python -m uv run python -m core.cli match

# Generate application package for an offer
PYTHONPATH=. python -m uv run python -m core.cli apply <offer_id>

# Print the LangGraph pipeline diagram (Mermaid)
PYTHONPATH=. python -m uv run python -m core.cli graph

# Launch the Streamlit UI
PYTHONPATH=. python -m uv run streamlit run app/main.py

# Run tests
python -m uv run pytest

# Lint
python -m uv run ruff check
```

## Phases

### Phase 1: Scout + Filter
- API client with 1 req/s rate limit and local caching
- SQLite database with Offer and AgentLog models (SQLModel)
- Scout: fetches all pages, upserts offers, detects new/updated via `dateMaj`
- Filter: pure Python rules (deadline, sujet attribue, CEFR language level, excluded funding)
- CLI: `refresh` command

### Phase 2: Matcher
- TF-IDF cosine similarity to rank all eligible offers against your profile
- LLM judge (mistral-small-4-119b) on the top 30: returns score 0-100, matching points, gaps, pitch
- Offers with score >= 70 become `matched`
- LangGraph StateGraph skeleton with all 9 nodes
- `profile.yaml` with interests, keywords, profile summary, thresholds

### Phase 3: Researcher + Writer + Critic
- **Researcher**: queries OpenAlex (supervisor's publications by name or ORCID), theses.fr (supervised theses), and lab URLs to build a 3-5 fact brief with sources
- **Writer**: LLM produces a JSON patch per CV section (reorder, emphasize, drop weak bullets), a motivation message (<=180 words, in the offer's language), and a research aptitude LaTeX document focused on the offer's topic
- **Critic**: anti-hallucination validator (every skill/claim must exist in source CV, every supervisor fact must exist in Researcher brief), PDF compilation check (1 page), message length check, language check. Loops back to Writer up to 2x on failure.
- LaTeX compilation: pdflatex (local), Docker (texlive image), or tectonic fallback
- Generated files stored in `data/cv/generated/{offer_id}/`

### Phase 4: UI + Approval
- Streamlit web UI with Kanban board (one column per pipeline step)
- Live agent panel showing node execution (from agent_logs)
- Approval page: offer details, researcher brief, inline PDF viewer (CV, aptitude doc), editable message, diff view, Critic report
- LangGraph interrupt/resume for human-in-the-loop approval
- Actions: Approve & send, Edit then approve, Regenerate (with comment), Reject

### Phase 5: Submitter
- Playwright (Chromium) automation for doctorat.gouv.fr contact forms
- Dry-run mode by default (fills form, screenshots, doesn't send)
- Handles online candidature and external URL cases
- Screenshot before send + confirmation screenshot
- Respects daily submission cap (configurable)

### Phase 6: Tracker + Polish
- Submission tracking: dates, channels, follow-up reminders (+10 days)
- Deadline alerts for unapproved offers (< 7 days)
- Follow-up draft generation (draft only, you send manually)
- Status progression: submitted -> reply_received / interview / refused / accepted
- Daily summary dashboard
- Full test suite: API parsing, filter rules, LaTeX escaping, section patching, Critic checks, Submitter dry-run

## Architecture

```
phd-agent/
  app/              # Streamlit UI
  agent/            # LangGraph graph + nodes
    graph.py        # 9-node StateGraph
    nodes.py        # Node functions
    state.py        # PipelineState
  core/             # Business logic
    api_client.py   # Rate-limited httpx client
    cli.py          # CLI entry point
    db.py           # SQLite setup
    filter.py       # Filter rules (pure Python)
    html_clean.py   # Strip HTML from API fields
    latex.py        # LaTeX compilation (pdflatex/Docker/tectonic)
    matching.py     # TF-IDF + LLM judge
    models.py       # SQLModel models
    researcher.py   # OpenAlex + theses.fr briefs
    scout.py        # API fetch + upsert
    writer.py       # CV patching + message + aptitude doc
    critic.py       # Anti-hallucination + format validation
  data/
    cv/             # Source CV + generated per-offer CVs
    profile.yaml    # Your profile, interests, thresholds
    phd.db          # SQLite database
  scripts/          # Utility scripts
  tests/            # pytest suite
```

## Hard rules

1. **Never invent anything in the CV.** Only reorder, select, emphasize and rephrase facts from the source CV. A validator rejects any adapted CV containing a technology or claim missing from source files.
2. **Nothing is sent without your approval.** The Submitter runs only after you click "Approve & send" for one specific offer. No batch approval.
3. **Polite to the site:** 1 request/second max, clear User-Agent, local caching, only fetch new/changed offers.
4. **Privacy:** supervisor names and emails stay in the local database only.
5. **Secrets in `.env`**, never committed.

## Tech stack

Python 3.11+ | uv | SQLModel | LangGraph | Mistral/OpenAI-compatible LLM | scikit-learn | Streamlit | Playwright | pdflatex/Docker
