# PhD Agent — Architecture complète

## Vue d'ensemble

PhD Agent est un pipeline automatisé qui :
1. **Récupère** les offres de doctorat depuis l'API officielle `doctorat.gouv.fr`
2. **Filtre** selon des règles (deadline, langue, financement)
3. **Match** chaque offre au profil du candidat (TF-IDF + LLM juge)
4. **Génère** un dossier de candidature adapté (CV, lettre de motivation, document d'aptitude)
5. **Soumet** le dossier via Playwright ou le prépare pour soumission manuelle
6. **Suit** les candidatures (relances, alertes deadline)

### Diagramme du pipeline

![Pipeline Architecture](docs/pipeline.png)

> Le fichier interactif animé est disponible dans [`pipeline.html`](pipeline.html) (ouvrir dans un navigateur).
> Un GIF animé est aussi disponible : [`pipeline.gif`](pipeline.gif).

---

## Table des matières

- [Structure du projet](#structure-du-projet)
- [D'où viennent les offres ?](#doù-viennent-les-offres-)
- [Pipeline complet](#pipeline-complet)
  - [Phase 1 — Scout](#phase-1--scout)
  - [Phase 2 — Filter](#phase-2--filter)
  - [Phase 3 — Matcher](#phase-3--matcher)
  - [Phase 4 — Researcher](#phase-4--researcher)
  - [Phase 5 — Writer](#phase-5--writer)
  - [Phase 6 — Critic](#phase-6--critic)
  - [Phase 7 — Human Approval](#phase-7--human-approval)
  - [Phase 8 — Submitter](#phase-8--submitter)
  - [Phase 9 — Tracker](#phase-9--tracker)
- [Coordinator Agent (AI Assistant)](#coordinator-agent-ai-assistant)
- [LangGraph — Orchestration](#langgraph--orchestration)
- [Base de données](#base-de-données)
- [Interface Streamlit](#interface-streamlit)
- [Compilation LaTeX](#compilation-latex)
- [Profil candidat](#profil-candidat)
- [Dépendances](#dépendances)
- [Comment exécuter chaque partie](#comment-exécuter-chaque-partie)
- [Flux de données complet](#flux-de-données-complet)

---

## Structure du projet

```
phd-agent/
├── agent/                    # Orchestration LangGraph
│   ├── graph.py              # 3 graphes (refresh, application, full)
│   ├── nodes.py              # 9 fonctions de nœud
│   ├── runner.py             # Points d'entrée run_refresh(), run_application()
│   └── state.py              # PipelineState TypedDict (22 champs)
├── app/                      # Interface Streamlit
│   ├── main.py               # Point d'entrée, navigation 4 pages
│   ├── helpers.py             # Requêtes DB, générateurs partiels, dispatcher
│   ├── theme.py              # CSS dark theme (Inter font, couleurs #5E6AD2)
│   ├── components/
│   │   └── pdf_viewer.py     # Iframe base64 pour afficher les PDF
│   └── pages/
│       ├── dashboard.py      # Kanban board + filtres + métriques
│       ├── offer_detail.py   # 4 onglets : Info, Package, Actions, AI Assistant
│       ├── tracker.py        # Alertes deadline, relances, résumé quotidien
│       └── agent_logs.py     # Table pandas des logs d'agents
├── core/                     # Logique métier
│   ├── api_client.py         # Client HTTP pour doctorat.gouv.fr
│   ├── cli.py                # Interface ligne de commande
│   ├── coordinator.py        # Agent coordinateur (classification d'intent)
│   ├── critic.py             # 8 vérifications qualité
│   ├── db.py                 # Setup SQLite + sessions
│   ├── filter.py             # 5 règles de filtrage
│   ├── html_clean.py         # Nettoyage HTML des champs API
│   ├── latex.py              # Compilation TeX → PDF (pdflatex/tectonic/docker)
│   ├── matching.py           # TF-IDF + LLM juge (scoring 0-100)
│   ├── models.py             # SQLModel : Offer (42 champs) + AgentLog
│   ├── researcher.py         # Recherche superviseur (OpenAlex + theses.fr)
│   ├── scout.py              # Fetch + upsert des offres
│   ├── submitter.py          # Soumission Playwright (dry-run par défaut)
│   ├── tracker.py            # Suivi candidatures + relances
│   └── writer.py             # Génération CV/lettre/aptitude par LLM
├── data/
│   ├── cv/
│   │   ├── cv_saad_filali.tex   # CV source avec marqueurs de section
│   │   ├── cv_saad_filali.pdf   # PDF compilé
│   │   ├── photo/               # Photo pour \includegraphics
│   │   └── generated/           # Dossiers par offre (cv.tex, cv.pdf, aptitude.pdf, results.json)
│   ├── profile.yaml             # Profil candidat, intérêts, mots-clés
│   ├── phd.db                   # SQLite (auto-créé)
│   └── raw/cache/               # Cache JSON des réponses API
├── .streamlit/config.toml       # Thème Streamlit (dark mode)
├── pyproject.toml               # Dépendances + config ruff
└── .env                         # Clés API (MISTRAL_API_KEY, etc.)
```

---

## D'où viennent les offres ?

Les offres proviennent de **l'API publique de doctorat.gouv.fr**, le portail officiel du ministère français de l'Enseignement supérieur.

### URL de l'API

```
https://app.doctorat.gouv.fr/api
```

### Endpoints utilisés

| Endpoint | Méthode | Description |
|----------|---------|-------------|
| `/propositions-these` | GET | Liste paginée de toutes les offres de doctorat |
| `/filters/all` | GET | Options de filtrage disponibles (caché localement) |

### Paramètres de pagination

```
page=0          # Numéro de page (0-indexed)
size=100        # Nombre d'offres par page (100 par défaut dans le code)
sortField=dateMiseEnLigne
sortDirection=DESC
```

La réponse est paginée : `data["content"]` contient les offres, `data["last"]` indique la dernière page, `data["totalPages"]` le nombre total de pages.

### Rate limiting

Le client respecte un délai minimum de **1 seconde entre chaque requête** (`MIN_REQUEST_INTERVAL = 1.0`). Avant chaque appel HTTP, il calcule le temps écoulé depuis la dernière requête et dort si nécessaire.

### Cache

- Dossier : `data/raw/cache/`
- Clé : SHA-256 de `"{url_path}|{sorted_json_params}"`
- Les pages d'offres sont toujours fetchées en live (`skip_cache=True`)
- Seul `fetch_filters()` utilise le cache

### Headers HTTP

```python
httpx.Client(
    timeout=30,
    headers={"User-Agent": "phd-agent/0.1 (academic research, polite bot)"}
)
```

### Format d'une offre brute (extrait)

L'API retourne du JSON avec des champs en camelCase. Le code les convertit en snake_case via `API_FIELD_MAP` dans `core/models.py` :

```
theseTitre          → these_titre
theseTitreAnglais   → these_titre_anglais
resume              → resume
dateMAJ             → date_maj
dateLimiteCandidature → date_limite_candidature
motsCles            → mots_cles (aplati : dict/list → string)
financementTypes    → financement_types (aplati)
etablissement.libelle → etablissement_libelle
directionThese.nom    → direction_these_nom
...
```

Le JSON brut complet est aussi stocké dans le champ `raw_json` de la DB pour référence.

---

## Pipeline complet

```
Scout → Filter → Matcher → Researcher → Writer → Critic → Human → Submitter → Tracker
```

Les 3 premiers nœuds forment le **pipeline de refresh** (exécuté périodiquement).
Les 6 suivants forment le **pipeline d'application** (exécuté par offre).

---

### Phase 1 — Scout

**Fichier :** `core/scout.py`
**Fonction :** `scout(session) -> dict`

#### Ce qu'il fait

1. Crée un `DoctoratClient(use_cache=False)` — toujours du live
2. Appelle `client.fetch_all_offers()` — parcourt toutes les pages de l'API
3. Pour chaque offre brute :
   - `parse_offer(raw)` : convertit camelCase → snake_case, parse les dates, aplatit les champs JSON
   - `_clean_offer_fields(data)` : nettoie le HTML de 10 champs texte (via `core/html_clean.py`)
   - Vérifie si l'offre existe déjà dans la DB (`session.get(Offer, offer_id)`)
4. Logique d'upsert :
   - **Nouvelle offre** : crée `Offer(**data)` avec `status="new"`, insère en DB
   - **Offre existante, mise à jour** : si `date_maj` a changé, met à jour tous les champs **sauf `status`** (pour ne pas écraser le statut pipeline)
   - **Offre existante, inchangée** : skip
5. `session.commit()` une seule fois à la fin

#### Nettoyage HTML

Le module `core/html_clean.py` applique 6 transformations regex :
1. `<br>` / `<br/>` → `\n`
2. Toutes les balises HTML → supprimées
3. `&nbsp;` → espace
4. `&amp;` → `&`
5. `&lt;` → `<`, `&gt;` → `>`
6. 3+ sauts de ligne → 2

Champs nettoyés : `resume`, `resume_anglais`, `contexte`, `objectif`, `methode_de_travail`, `profil_recherche`, `profil_recherche_anglais`, `specialite`, `thematique_recherche`, `financement_details`.

#### Retour

```python
{"total_fetched": 1500, "new": 50, "updated": 10, "unchanged": 1440}
```

#### Comment exécuter

```bash
PYTHONPATH=. python -m uv run python -m core.cli refresh
# ou via LangGraph :
PYTHONPATH=. python -m uv run python -m core.cli run refresh
```

---

### Phase 2 — Filter

**Fichier :** `core/filter.py`
**Fonction :** `filter_offers(session) -> dict`

#### Ce qu'il fait

Prend toutes les offres avec `status == "new"` et applique 5 règles de filtrage dans l'ordre. La première règle qui échoue exclut l'offre.

#### Les 5 règles

**Règle 1 — Deadline dépassée :**
```python
if offer.date_limite_candidature < today:
    → "Deadline passed"
```

**Règle 2 — Sujet déjà attribué :**
```python
if offer.sujet_attribue.lower() == "oui":
    → "Subject already attributed"
```

**Règle 3 — Niveau de français trop élevé :**

Compare le niveau CEFR requis (`niveau_francais_requis`) au niveau du candidat (`profile.yaml: french_level`). L'échelle CEFR est indexée : `A1=0, A2=1, B1=2, B2=3, C1=4, C2=5`. Si `requis > candidat` → exclusion.

Exemple : si l'offre demande C1 et le candidat a B2 → `"Language required: C1, mine: B2"`.

**Règle 4 — Niveau d'anglais trop élevé :**

Même logique que le français.

**Règle 5 — Financement exclu :**

Vérifie `financement_origine` (correspondance exacte) et `financement_types` (liste séparée par virgules). Pour `financement_types`, l'exclusion ne s'applique que si **tous** les types sont dans la liste exclue. Comparaison en minuscules.

Les financements exclus (depuis `profile.yaml`) :
- `"China Scholarship Council / CSC"`
- `"CSC"`

#### Résultat

- Offre éligible → `status = "eligible"`
- Offre filtrée → `status = "filtered_out"`, `exclusion_reason = "<raison>"`

#### Comment exécuter

```bash
# Inclus dans la commande refresh :
PYTHONPATH=. python -m uv run python -m core.cli refresh
```

---

### Phase 3 — Matcher

**Fichier :** `core/matching.py`
**Fonction :** `match_offers(session, top_n_tfidf=30, score_threshold=70) -> dict`

#### Pipeline en 2 étapes

**Étape 1 — TF-IDF (pré-filtrage rapide) :**

1. Construit un texte pour chaque offre en concaténant : `these_titre`, `these_titre_anglais`, `resume`, `resume_anglais`, `mots_cles`, `mots_cles_anglais`, `profil_recherche`, `profil_recherche_anglais`, `thematique_recherche`, `domaine`
2. Construit le texte du profil depuis `profile.yaml` : `profile_summary` + `"Research interests: ..."` + `"Keywords: ..."`
3. Ajuste un `TfidfVectorizer` scikit-learn :
   ```python
   TfidfVectorizer(
       max_features=5000,
       stop_words="english",
       ngram_range=(1, 2),
       sublinear_tf=True
   )
   ```
4. Calcule la similarité cosinus entre le vecteur profil (index 0) et tous les vecteurs d'offres
5. Trie par similarité décroissante, garde les **top 30**

**Étape 2 — LLM Juge (scoring précis) :**

Pour chaque offre du top 30, appelle `judge_offer()` :

- **Client LLM :** OpenAI-compatible SDK vers `llm.ilaas.fr` (si `MISTRAL_BASE_URL` est défini) ou Mistral directement
- **Modèle :** `JUDGE_MODEL` env var, défaut `"mistral-small-4-119b"`
- **Temperature :** 0.1 (quasi-déterministe)
- **Format de sortie :** `response_format={"type": "json_object"}`

Le prompt système instruit un scoring strict par domaine, mais généreux pour les offres IA/ML/NLP appliquées.

Le LLM retourne un `MatchJudgment` :
```python
{
    "score": 85,              # 0-100
    "matching_points": [...],  # Points forts
    "gaps": [...],            # Lacunes
    "must_have_missing": [...],# Prérequis manquants
    "one_line_pitch": "..."   # Résumé en 1 ligne
}
```

#### Seuils

- `score >= 70` (configurable via `profile.yaml: match_score_threshold`) → `status = "matched"`
- `score < 70` (dans le top 30) → `status = "low_match"`
- Offres éligibles hors top 30 → `status = "low_match"` (sans passer par le LLM)

#### Stockage

Sur chaque offre :
- `match_score` : score 0-100 du LLM
- `match_details` : JSON string contenant `tfidf_similarity`, `matching_points`, `gaps`, `must_have_missing`, `one_line_pitch`

#### Comment exécuter

```bash
PYTHONPATH=. python -m uv run python -m core.cli match
```

---

### Phase 4 — Researcher

**Fichier :** `core/researcher.py`
**Fonction :** `research_supervisor(offer) -> dict`

#### Ce qu'il fait

Collecte des informations sur le directeur de thèse via 2 sources API publiques.

#### Source 1 — OpenAlex (`api.openalex.org`)

L'API OpenAlex est une base de données académique ouverte.

1. **Si l'offre a un ORCID** (`direction_these_orcid`) :
   - `GET /authors?filter=orcid:{orcid}` → trouve l'ID interne de l'auteur
   - `GET /works?filter=authorships.author.id:{id}&sort=publication_year:desc&per_page=10` → 10 publications récentes
2. **Sinon (recherche par nom)** :
   - `GET /authors?search={prénom nom}` → premier résultat
   - Même requête de publications

L'ORCID est normalisé : suppression du préfixe URL (`https://orcid.org/`), ajout de tirets si format 16 chars sans tirets.

Les abstracts OpenAlex sont reconstitués depuis un index inversé (`word → [positions]`), tronqués à 500 caractères.

Toutes les requêtes incluent `mailto=saadfilali410@gmail.com` (politesse API).

#### Source 2 — theses.fr (`theses.fr/api/v1`)

```
GET /theses/recherche?q=directeur:"{nom}"&nombre=10&tri=dateDesc
```

Retourne les thèses dirigées : titre, statut (`en cours` / `soutenue`), date, URL (`theses.fr/{nnt}`).

#### Construction du brief

Le brief est un texte structuré avec 5 faits numérotés :

```
Supervisor: Pr. Jean Dupont

Key facts:
1. Published "Attention Mechanisms for Low-Resource NLP" (2024) in ACL. [Source: OpenAlex]
2. Published "Multilingual RAG Systems" (2023) in EMNLP. [Source: OpenAlex]
3. Research focuses on NLP, low-resource languages, and retrieval-augmented generation. [Source: OpenAlex]
4. Currently supervising 3 active PhD students. [Source: theses.fr]
5. Lab: LITIS - Laboratoire d'Informatique. [Source: offer data]
```

#### Rate limiting

1 seconde entre chaque requête HTTP (variable module-level `_last_request`).

#### Retour

```python
{
    "supervisor_name": "Jean Dupont",
    "facts": [{"text": "...", "source": "OpenAlex", "url": "..."}],
    "publications": [...],  # jusqu'à 5
    "theses": [...],        # jusqu'à 5
    "brief": "..."          # texte complet
}
```

#### Comment exécuter

```bash
# Inclus dans le pipeline d'application :
PYTHONPATH=. python -m uv run python -m core.cli apply <offer_id>
```

---

### Phase 5 — Writer

**Fichier :** `core/writer.py`
**Fonction :** `write_application_package(offer, researcher_brief, critic_feedback="") -> dict`

#### Ce qu'il fait

Génère 3 documents adaptés à l'offre via le LLM :

#### 5.1 — Patches CV (`generate_cv_patches`)

Le CV source (`data/cv/cv_saad_filali.tex`) utilise des marqueurs de section :
```latex
% <<SECTION:profile>>
...contenu LaTeX...
% <</SECTION:profile>>
```

**Sections existantes :** `header`, `education`, `certifications`, `profile`, `experience`, `projects`, `skills`

**Sections modifiables par le LLM :** uniquement `profile`, `experience`, `projects`, `skills`

Les sections `header`, `education`, `certifications` ne sont **jamais** envoyées au LLM et ne peuvent pas être modifiées.

**Prompt pour le LLM :**
- `profile` : réécrire pour mettre en avant la pertinence avec l'offre (max 90 mots, anglais)
- `experience` : réordonner les bullets (plus pertinent en premier), peut supprimer le moins pertinent
- `projects` : réordonner (plus pertinent en premier)
- `skills` : réordonner catégories et items
- Garder les commandes LaTeX intactes (`\entry`, `\textbf`, `\begin{itemize}`, etc.)
- Le CV doit tenir sur 1 page
- Si `critic_feedback` est fourni, corriger les problèmes soulevés

**Sortie LLM :** JSON `{"profile": "...", "experience": "...", "projects": "...", "skills": "..."}`

**Application des patches :** `apply_cv_patches()` utilise des regex pour remplacer le contenu entre les marqueurs `% <<SECTION:name>>` et `% <</SECTION:name>>`.

**Compilation :** Le TeX adapté est compilé en PDF via `core/latex.py`. Le dossier `photo/` est copié dans le répertoire de travail pour que `\includegraphics{photo/photo}` fonctionne.

**Configuration LLM :**
- Client : OpenAI SDK compatible, `MISTRAL_API_KEY` + `MISTRAL_BASE_URL` (optionnel)
- Modèle : `WRITER_MODEL` env var, défaut `"mistral-medium-latest"`
- Temperature : 0.3

#### 5.2 — Lettre de motivation (`generate_motivation_message`)

**Contraintes :**
- Maximum **180 mots** (strict)
- Langue auto-détectée : français si l'offre a un titre français sans titre anglais, sinon anglais
- Doit mentionner 1-2 faits du researcher brief
- Doit référencer l'expérience au LITIS (stage sur la langue normande, RAG, LLMs)
- Ne doit **jamais inventer** d'expérience ou de compétence
- Temperature : 0.4

**Sortie :** texte brut (pas de JSON)

#### 5.3 — Document d'aptitude (`generate_aptitude_doc`)

Document LaTeX d'1 page avec 3 sections :
- **Research Context** : 2-3 phrases, max 80 mots
- **Relevant Experience** : expérience LITIS + autres pertinentes, max 120 mots
- **Alignment with the Proposed Research** : lien avec le doctorat + 1 fait du brief, max 100 mots

Le LLM retourne du JSON avec 3 clés. Le contenu est échappé LaTeX (`&`, `%`, `$`, `#`, `_` → commandes LaTeX) puis inséré dans un template LaTeX prédéfini.

**Template :** `\documentclass[11pt,a4paper]{article}` avec nom/email hardcodés (Saad Filali), couleur accent `#1F3A5F`.

#### Règle critique du Writer

Le prompt système contient :
```
CRITICAL RULES:
1. NEVER invent skills, tools, dates, results, publications, or numbers
   that don't exist in the source CV.
2. You may ONLY reorder, select, emphasize, and rephrase facts that already exist.
3. Every technology, skill, or claim MUST come from the source CV.
```

#### Retour complet

```python
{
    "cv_patches": {"profile": "...", "experience": "...", ...},
    "cv_tex": "...full adapted tex...",
    "cv_pdf_path": "data/cv/generated/12345/cv.pdf",
    "motivation_message": "Madame, Monsieur...",
    "aptitude_tex": "...full aptitude tex...",
    "aptitude_pdf_path": "data/cv/generated/12345/aptitude.pdf"
}
```

#### Comment exécuter

```bash
PYTHONPATH=. python -m uv run python -m core.cli apply <offer_id>
```

---

### Phase 6 — Critic

**Fichier :** `core/critic.py`
**Fonction :** `critique_package(offer, cv_tex, cv_pdf_path, aptitude_pdf_path, motivation_message, researcher_brief) -> dict`

#### Ce qu'il fait

8 vérifications purement Python (pas de LLM) pour garantir la qualité :

#### Check 1 — Technologies hallucinées dans le CV

Extrait les items de la section `skills` du CV adapté (parsing des lignes de tableau LaTeX séparées par `&`). Compare chaque item à une liste connue construite depuis :
- Le CV source : contenus de `\textbf{}`, `\textit{}`, lignes de tableau skills
- `profile.yaml` : tous les `keywords` et `interests`
- Mots individuels extraits des items multi-mots

Si un item n'est pas trouvé (même en correspondance partielle) → `"Possibly hallucinated technology in CV: '{item}'"`.

#### Check 2 — Faits sur le superviseur

**Actuellement un stub** — retourne toujours `[]`. Prévu pour vérifier que les faits cités dans la lettre correspondent au researcher brief.

#### Check 3 — Longueur du message

```python
word_count = len(message.split())
if word_count > 180:
    → "Motivation message is {word_count} words (max 180)"
```

#### Check 4 — Pages du CV PDF

Vérifie que le PDF compilé fait exactement 1 page. Utilise `pdfinfo` (ligne de commande) ou fallback regex sur les bytes du PDF (`/Type /Page`).

#### Check 5 — Pages du document d'aptitude

Même vérification : exactement 1 page.

#### Check 6 — Placeholders dans le CV

Cherche (insensible à la casse) : `[INSERT`, `[YOUR`, `[NAME`, `[DATE`, `[TODO`, `PLACEHOLDER`, `XXX`, `TBD`, `FIXME`, `[...]`, `lorem ipsum`.

#### Check 7 — Placeholders dans la lettre

Même recherche dans le texte du message.

#### Check 8 — Langue du message

Si l'offre est en français (titre français sans anglais, ou résumé français sans anglais), vérifie que le message contient au moins 2 mots-outils français parmi : `je, mon, mes, une, des, dans, pour, avec, cette`.

#### Boucle Writer-Critic

Si le critic échoue, les issues sont concaténées et renvoyées au Writer comme `critic_feedback`. Le Writer régénère en tenant compte du feedback. Maximum :
- **3 itérations** via l'UI Streamlit (`generate_application_package`)
- **2 itérations** via LangGraph (`_route_after_critic`)

#### Retour

```python
{"pass": True, "issues": []}
# ou
{"pass": False, "issues": ["Motivation message is 195 words (max 180)", ...]}
```

---

### Phase 7 — Human Approval

**Via l'UI Streamlit** (chemin principal) :

L'onglet "Actions" de la page offer_detail affiche :
- La lettre de motivation **éditable** (textarea)
- Un champ commentaire
- 4 boutons :
  - **Approve** : sauvegarde `approval.json`, met `status = "approved"`
  - **Regenerate** : remet `status = "matched"` pour relancer la génération
  - **Reject** : sauvegarde le rejet, met `status = "rejected"`
  - **Back to Dashboard**

**Via LangGraph** (chemin alternatif) :

Le nœud `human_approval_node` appelle `langgraph.types.interrupt()` qui suspend le graphe et sérialise l'état dans SQLite (`data/checkpoints.db`). Le graphe peut être repris avec `graph.invoke()` et le même `thread_id`.

**Fichier d'audit :** `data/cv/generated/{offer_id}/approval.json`
```json
{
    "action": "approve_edited",
    "comment": "Looks good, minor tone adjustment",
    "edited_message": "..."
}
```

---

### Phase 8 — Submitter

**Fichier :** `core/submitter.py`
**Fonction :** `submit_offer(offer, dry_run=None) -> SubmitResult`

#### Vérifications préalables

1. `results.json` doit exister pour cette offre
2. `critic_pass` doit être `True`
3. Limite quotidienne : max `5` soumissions/jour (configurable via `profile.yaml: max_submissions_per_day`)

#### 3 chemins de soumission

**Chemin A — Plateforme externe (adum.fr, theses.fr) :**

Si l'URL de candidature contient `adum.fr` ou `theses.fr` :
- Copie `cv.pdf`, `aptitude.pdf`, `results.json` dans `data/applications/{offer_id}/`
- Écrit `message.txt` (avec message édité si dispo) et `instructions.json`
- Retourne `status = "needs_manual"`

**Chemin B — Pas de candidature en ligne :**

Si `offer.candidature_en_ligne_possible != "oui"` :
- Même sauvegarde manuelle
- Retourne `status = "needs_manual"`

**Chemin C — Soumission Playwright (formulaire web) :**

1. Lance Chromium **headless=False** (viewport 1280×900)
2. Navigue vers `https://app.doctorat.gouv.fr/offre/{offer_id}`
3. **Détection de blocages :**
   - CAPTCHA : cherche `[class*="captcha"], iframe[src*="recaptcha"]` → `needs_manual`
   - Login : cherche `form[action*="login"], input[name="password"]` → `needs_manual`
4. Cherche le bouton "Mise en relation" ou "Candidater"
5. Clique → attend 3 secondes → formulaire apparaît
6. **Remplissage du formulaire :**
   - Nom : `input[id*="nom"]` ← `profile["name"]`
   - Email : `input[type="email"]` ← `profile["email"]`
   - Message : `textarea` ← lettre de motivation (version éditée si dispo)
   - Fichiers : upload `cv.pdf` + `aptitude.pdf`
7. Screenshot avant soumission
8. **Dry run (défaut)** : s'arrête ici, retourne `dry_run_success`
9. **Soumission réelle** : clique sur "Envoyer", screenshot après, retourne `submitted`

#### Dry run

Par défaut, `SUBMIT_DRY_RUN=true` (variable d'environnement). La soumission réelle nécessite `SUBMIT_DRY_RUN=false`.

#### Comment exécuter

```bash
# Dry run (défaut) :
PYTHONPATH=. python -m uv run python -m core.cli submit <offer_id>

# Soumission réelle :
SUBMIT_DRY_RUN=false PYTHONPATH=. python -m uv run python -m core.cli submit <offer_id>
```

---

### Phase 9 — Tracker

**Fichier :** `core/tracker.py`

#### Suivi de candidature

`track_offer(offer)` calcule `follow_up_date = today + 10 jours` et retourne un dict de suivi.

#### Alertes deadline

`get_deadline_alerts(session)` : offres avec `status ∈ [matched, to_approve, needs_manual]` dont la deadline est dans les **7 prochains jours**. Chaque alerte inclut `{offer_id, title, deadline, days_left, urgent: days_left <= 3}`.

#### Relances

`get_follow_up_due(session)` : offres avec `status ∈ [submitted, needs_manual]` dont la date de soumission + 10 jours est dépassée.

#### Brouillon de relance

`generate_follow_up_draft(offer)` génère un email poli en français :

```
Objet : Suivi de ma candidature - {titre}

Cher {Prénom Nom} / Madame, Monsieur,

Je me permets de vous écrire pour donner suite à ma candidature...
```

#### Résumé quotidien

`get_daily_summary(session)` retourne :
```python
{
    "date": "2026-12-27",
    "status_counts": {"matched": 15, "submitted": 3, ...},
    "total_offers": 1500,
    "deadline_alerts": 5,
    "alerts": [...top 5...],
    "follow_ups_due": 2,
    "follow_ups": [...top 5...],
    "today_submissions": 1
}
```

#### Statuts de tracking

`["submitted", "needs_manual", "reply_received", "interview", "refused", "accepted"]`

#### Comment exécuter

```bash
PYTHONPATH=. python -m uv run python -m core.cli tracker
PYTHONPATH=. python -m uv run python -m core.cli tracker followup <offer_id>
```

---

## Coordinator Agent (AI Assistant)

**Fichier :** `core/coordinator.py`
**Fonction :** `coordinate(user_message, offer, results) -> dict`

#### Ce qu'il fait

L'agent coordinateur permet de modifier les outputs de l'application via un chat en langage naturel. Au lieu de tout régénérer, il identifie quelle partie modifier et ne relance que le spécialiste concerné.

#### Classification d'intent

Le coordinateur fait un seul appel LLM (temperature 0.1, format JSON) pour classifier l'instruction utilisateur en l'un des 5 intents :

| Intent | Spécialiste | Quand |
|--------|------------|-------|
| `cv_patches` | `generate_cv_patches()` | "mets plus de RAG dans le CV", "réordonne les projets" |
| `motivation_message` | `generate_motivation_message()` | "rends la lettre plus formelle", "raccourcis le message" |
| `aptitude_doc` | `generate_aptitude_doc()` | "change le document d'aptitude", "plus de détails sur l'expérience" |
| `researcher` | `research_supervisor()` | "re-cherche les publications", "mets à jour le brief" |
| `full_regeneration` | `generate_application_package()` | "refais tout", "recommence à zéro" |
| `unknown` | — | Demande de clarification |

#### Contexte fourni au LLM

Le prompt inclut :
- Titre, domaine, mots-clés de l'offre
- État actuel : nombre de mots du message, sections CV patchées, existence du document d'aptitude, extrait du brief

#### Retour

```python
{
    "intent": "motivation_message",
    "instruction": "Make the tone more formal and address the supervisor as Professeur",
    "reasoning": "User wants to adjust the motivation letter's tone"
}
```

L'`instruction` est passée comme `critic_feedback` à la fonction spécialiste — c'est le canal d'injection naturel puisque toutes les fonctions Writer l'acceptent déjà.

#### Dispatch

`dispatch_coordinator_action(offer_id, coordinator_result)` dans `app/helpers.py` route l'intent vers la bonne fonction de régénération partielle :

```python
"motivation_message" → regenerate_motivation_message(offer_id, instruction)
"cv_patches"         → regenerate_cv_patches(offer_id, instruction)
"aptitude_doc"       → regenerate_aptitude_doc(offer_id, instruction)
"researcher"         → regenerate_researcher(offer_id)
"full_regeneration"  → generate_application_package(offer_id)
```

Chaque fonction :
1. Charge l'offre depuis la DB
2. Charge `results.json` existant (pour le `researcher_brief` et les autres artefacts)
3. Appelle la fonction core ciblée avec l'instruction comme `critic_feedback`
4. Recompile le PDF si nécessaire
5. Met à jour `results.json` (uniquement le champ modifié)

---

## LangGraph — Orchestration

**Fichiers :** `agent/graph.py`, `agent/nodes.py`, `agent/state.py`, `agent/runner.py`

### État du pipeline (`PipelineState`)

22 champs dans un TypedDict qui étend `MessagesState` :

| Catégorie | Champs |
|-----------|--------|
| Contrôle | `mode` ("refresh" / "apply"), `offer_id` |
| Refresh | `scout_stats`, `filter_stats`, `match_stats` |
| Researcher | `researcher_brief`, `researcher_sources` |
| Writer | `cv_patch`, `cv_tex`, `cv_pdf_path`, `motivation_message`, `aptitude_tex`, `aptitude_doc_path` |
| Critic | `critic_pass`, `critic_issues`, `critic_loops` |
| Human | `approved`, `approval_action`, `approval_comment` |
| Post-approval | `submission_status`, `submission_screenshot`, `tracker_info` |

### 3 graphes compilés

**Graphe Refresh** (sans checkpointer) :
```
scout → filter → matcher → END
```

**Graphe Application** (avec SqliteSaver pour interrupt/resume) :
```
researcher → writer → critic ─→ human_approval ─→ submitter → tracker → END
                        ↑              |
                        └── writer ←──┘ (si regenerate)
```

**Graphe Full** (les 9 nœuds combinés) :
```
scout → filter → matcher ─[refresh]→ END
                         ─[apply]→ researcher → ...
```

### Routage conditionnel

```python
_route_after_critic:
    critic_pass == True           → "human_approval"
    critic_pass == False, loops<2 → "writer"  (retry)
    critic_pass == False, loops≥2 → "human_approval"  (abandon)

_route_after_approval:
    action == "approve"     → "submitter"
    action == "regenerate"  → "writer"
    action == "reject"      → END
```

### Runner

- `run_refresh()` : compile le graphe refresh, invoque avec `{"mode": "refresh"}`
- `run_application(offer_id)` : utilise `SqliteSaver` depuis `data/checkpoints.db`, thread ID unique par exécution, compile le graphe application, invoque avec `{"mode": "apply", "offer_id": offer_id}`

### Note importante

L'UI Streamlit **ne passe pas par LangGraph** pour le pipeline d'application. Elle appelle directement les fonctions core (`generate_application_package` dans `app/helpers.py`) car Streamlit est stateless et incompatible avec le mécanisme `interrupt()`/`resume()` de LangGraph. LangGraph est utilisé uniquement via le CLI (`core.cli run apply <offer_id>`).

---

## Base de données

**Fichier :** `core/db.py`
**Chemin :** `data/phd.db` (SQLite, auto-créé)

### Table `offers` — 42 colonnes

| Colonne | Type | Description |
|---------|------|-------------|
| `id` | INTEGER PK | ID depuis l'API doctorat.gouv.fr |
| `these_titre` | TEXT | Titre français |
| `these_titre_anglais` | TEXT | Titre anglais |
| `resume` / `resume_anglais` | TEXT | Résumé FR/EN |
| `contexte` | TEXT | Contexte de recherche |
| `objectif` | TEXT | Objectifs |
| `methode_de_travail` | TEXT | Méthodologie |
| `profil_recherche` / `_anglais` | TEXT | Profil requis FR/EN |
| `mots_cles` / `_anglais` | TEXT | Mots-clés (aplatis) |
| `domaine` | TEXT | Domaine de recherche |
| `domaine_scientifique` | TEXT | Code domaine scientifique |
| `specialite` | TEXT | Spécialité |
| `thematique_recherche` | TEXT | Thématique |
| `date_limite_candidature` | DATE | Deadline |
| `date_debut_these` | DATE | Date de début |
| `date_mise_en_ligne` | DATE | Date de publication |
| `date_maj` | DATETIME | Dernière modification |
| `financement_types` | TEXT | Types de financement (aplatis) |
| `financement_origine` | TEXT | Origine du financement |
| `financement_details` | TEXT | Détails |
| `niveau_francais_requis` | TEXT | Niveau CEFR français |
| `niveau_anglais_requis` | TEXT | Niveau CEFR anglais |
| `etablissement_libelle` | TEXT | Nom de l'institution |
| `etablissement_ville` | TEXT | Ville |
| `unite_recherche_libelle` | TEXT | Nom du laboratoire |
| `ecole_doctorale_libelle` | TEXT | École doctorale |
| `direction_these_nom/prenom/email/orcid` | TEXT | Directeur de thèse |
| `codirection_these_nom/prenom/email/orcid` | TEXT | Co-directeur |
| `candidature_en_ligne_possible` | TEXT | "oui" / "non" |
| `url_candidature` | TEXT | URL de candidature |
| `url_infos_complementaires` | TEXT | URL infos complémentaires |
| `sujet_attribue` | TEXT | "oui" si déjà attribué |
| `source` | TEXT | Source |
| `raw_json` | TEXT | JSON brut complet de l'API |
| `status` | TEXT | Statut pipeline (new/eligible/filtered_out/matched/low_match/to_approve/needs_manual/approved/rejected/submitted) |
| `exclusion_reason` | TEXT | Raison de filtrage |
| `match_score` | FLOAT | Score LLM 0-100 |
| `match_details` | TEXT | JSON d'analyse du matching |

### Table `agent_logs`

| Colonne | Type | Description |
|---------|------|-------------|
| `id` | INTEGER PK | Auto-incrémenté |
| `run_id` | TEXT | Identifiant du run ("refresh", "apply_12345") |
| `node` | TEXT | Nom du nœud (scout, filter, matcher, ...) |
| `offer_id` | INTEGER | Offre associée (NULL pour les nœuds refresh) |
| `status` | TEXT | "running", "success", "error", "pass", "fail" |
| `message` | TEXT | Résumé lisible |
| `duration_s` | FLOAT | Durée d'exécution en secondes |
| `tokens_used` | INTEGER | Tokens LLM consommés |
| `created_at` | DATETIME | Timestamp UTC |

---

## Interface Streamlit

### Lancement

```bash
PYTHONPATH=. streamlit run app/main.py
```

L'application tourne sur `http://localhost:8501`.

### 4 pages

#### 1. Dashboard (`app/pages/dashboard.py`)

- Titre + 2 boutons pipeline ("Run Refresh Pipeline", "Run Match Only")
- Barre de recherche + filtres (ville, domaine, score minimum)
- Métriques résumé (Total, Matched, To Approve, Approved, ...)
- **Kanban board** à 6 colonnes : Matched, To Approve, Approved, Rejected, Eligible, New
- Section repliable "Filtered Out" pour les offres exclues
- Chaque carte affiche : ID, score (coloré), titre (tronqué 80 chars), ville, deadline
- Bouton "View" → navigue vers la page de détail
- Maximum 30 cartes par colonne

#### 2. Offer Detail (`app/pages/offer_detail.py`)

**Onglet 1 — Offer Info :** métadonnées complètes (institution, labo, directeur, financement, niveaux de langue, deadline, dates). Sections expansibles : Abstract, Context, Objective, Methodology, Required Profile, Match Analysis.

**Onglet 2 — Application Package :** researcher brief, lettre de motivation (lecture seule), PDF côte à côte (CV + Aptitude), diff unifiée du CV LaTeX, rapport du critic.

**Onglet 3 — Actions :** bouton "Generate Application Package" (si status=matched), lettre éditable, commentaire, boutons Approve/Regenerate/Reject/Back.

**Onglet 4 — AI Assistant :** chat avec le coordinateur (voir section Coordinator Agent ci-dessus).

#### 3. Tracker (`app/pages/tracker.py`)

- 5 métriques : Total, Soumissions du jour, Alertes deadline, Relances dues, Matched
- Alertes deadline (point rouge si urgent ≤3 jours, ambre sinon)
- Relances avec brouillon d'email affichable
- Formulaire de mise à jour de statut

#### 4. Agent Logs (`app/pages/agent_logs.py`)

- 500 logs les plus récents dans un DataFrame pandas
- Filtres : nœud, statut, run ID
- Colonnes : Time, Run ID, Node, Offer ID, Status, Message, Duration, Tokens

### Thème dark

**`.streamlit/config.toml` :**
```toml
[theme]
primaryColor = "#5E6AD2"
backgroundColor = "#08090A"
secondaryBackgroundColor = "#0F1011"
textColor = "#C1C2C5"
font = "sans serif"
```

**`app/theme.py` :** CSS personnalisé injecté via `st.markdown` avec la police Inter, bordures `#2A2B2D`, boutons stylisés, scrollbar custom, branding Streamlit masqué.

---

## Compilation LaTeX

**Fichier :** `core/latex.py`

### Chaîne de fallback

Le compilateur est détecté automatiquement dans cet ordre :

1. **pdflatex** (MiKTeX ou TeX Live) — exécuté 2 fois pour les références croisées, timeout 60s
2. **tectonic** — exécution unique, timeout 60s
3. **docker** — image `texlive/texlive:latest-small`, monte le répertoire de travail, timeout 90s

### Fonctions

- `compile_offer_cv(offer_id, tex_content)` : écrit `cv.tex` dans `data/cv/generated/{offer_id}/`, copie le dossier `photo/`, compile
- `compile_aptitude_doc(offer_id, tex_content)` : écrit `aptitude.tex`, compile
- `get_pdf_page_count(pdf_path)` : essaie `pdfinfo` (ligne de commande), fallback regex sur les bytes PDF

---

## Profil candidat

**Fichier :** `data/profile.yaml`

```yaml
name: Saad Filali
email: saadfilali410@gmail.com
phone: +33 7 43 05 24 24
phone_2: +212 6 73 96 98 32
civilite: M.
linkedin: https://www.linkedin.com/in/saadfilali1
master_confirmed: true
master_institution: ENSA Fès
master_field: Computer Science - Data & AI
master_years: 2023-2026
french_level: B2
english_level: B2
arabic_level: native

match_score_threshold: 70
max_submissions_per_day: 5

excluded_funding:
  - "China Scholarship Council / CSC"
  - "CSC"

interests:  # 19 domaines de recherche
  - NLP
  - LLMs
  - RAG
  - agentic AI
  - ...
  - AI for Finance

keywords:  # 33 mots-clés pour booster le TF-IDF
  - transformer
  - language model
  - retrieval
  - ...
  - finance

profile_summary: >
  ENSA Fès Data & AI, LITIS internship on Norman language
  LLM adaptation, multimodal workflows, RAG architectures,
  conversational AI, NLP pipelines, LangChain/LangGraph/
  HuggingFace/PyTorch/TensorFlow, ...
```

Ce fichier est lu par :
- `core/filter.py` — niveaux de langue, financements exclus
- `core/matching.py` — `profile_summary`, `interests`, `keywords`, `match_score_threshold`
- `core/writer.py` — nom, `profile_summary` pour la lettre de motivation
- `core/critic.py` — `keywords` et `interests` pour détecter les hallucinations
- `core/submitter.py` — nom, email, `max_submissions_per_day`

---

## Dépendances

| Package | Usage |
|---------|-------|
| `httpx` | Client HTTP pour l'API doctorat.gouv.fr et OpenAlex |
| `langgraph` | Orchestration du pipeline (StateGraph) |
| `langsmith` | Tracing/monitoring des exécutions LangGraph |
| `langgraph-checkpoint-sqlite` | Persistence de l'état pour interrupt/resume |
| `mistralai` | SDK Mistral (optionnel, le code utilise surtout OpenAI SDK) |
| `openai` | SDK OpenAI-compatible pour les appels LLM (Mistral via base_url) |
| `playwright` | Automatisation navigateur pour la soumission |
| `pydantic` | Validation de données (via SQLModel) |
| `pytest` | Tests |
| `python-dotenv` | Chargement des `.env` |
| `pyyaml` | Parsing de `profile.yaml` |
| `ruff` | Linting Python |
| `scikit-learn` | TF-IDF vectorizer + similarité cosinus |
| `sqlmodel` | ORM (Pydantic + SQLAlchemy) pour SQLite |
| `streamlit` | Interface web |
| `tenacity` | Retries avec backoff (utilisé dans le matching) |

---

## Comment exécuter chaque partie

### Installation

```bash
python -m uv sync
```

### Variables d'environnement (`.env`)

```env
MISTRAL_API_KEY=votre_clé
MISTRAL_BASE_URL=https://llm.ilaas.fr/v1    # optionnel, pour serveur privé
WRITER_MODEL=mistral-medium-latest            # optionnel
JUDGE_MODEL=mistral-small-4-119b              # optionnel
SUBMIT_DRY_RUN=true                           # défaut, mettre false pour soumission réelle
LANGCHAIN_TRACING_V2=true                     # optionnel, pour LangSmith
LANGCHAIN_API_KEY=votre_clé_langsmith         # optionnel
```

### Commandes CLI

```bash
# Sonder l'API (1 page, liste des champs)
PYTHONPATH=. python -m uv run python -m core.cli probe

# Refresh : Scout + Filter
PYTHONPATH=. python -m uv run python -m core.cli refresh

# Match : TF-IDF + LLM juge
PYTHONPATH=. python -m uv run python -m core.cli match

# Application complète (Researcher + Writer + Critic)
PYTHONPATH=. python -m uv run python -m core.cli apply <offer_id>

# Soumission (dry-run par défaut)
PYTHONPATH=. python -m uv run python -m core.cli submit <offer_id>

# Résumé quotidien du tracker
PYTHONPATH=. python -m uv run python -m core.cli tracker

# Brouillon de relance
PYTHONPATH=. python -m uv run python -m core.cli tracker followup <offer_id>

# LangGraph : refresh via le graphe
PYTHONPATH=. python -m uv run python -m core.cli run refresh

# LangGraph : application via le graphe (avec checkpoint)
PYTHONPATH=. python -m uv run python -m core.cli run apply <offer_id>

# Afficher le diagramme Mermaid du graphe
PYTHONPATH=. python -m uv run python -m core.cli graph

# Lancer Playwright codegen (découverte de sélecteurs CSS)
PYTHONPATH=. python -m uv run python -m core.cli codegen

# Interface Streamlit
PYTHONPATH=. streamlit run app/main.py

# Tests
python -m uv run pytest

# Lint
python -m uv run ruff check
```

---

## Flux de données complet

```
doctorat.gouv.fr/api/propositions-these
         │
         │  httpx GET paginé (100/page, 1 req/s)
         ▼
   ┌─────────────┐
   │    Scout     │  parse_offer() + clean_html()
   │  core/scout  │  upsert → SQLite offers (status="new")
   └──────┬──────┘
          │
          ▼
   ┌─────────────┐
   │   Filter     │  5 règles Python
   │ core/filter  │  "new" → "eligible" ou "filtered_out"
   └──────┬──────┘
          │
          ▼
   ┌─────────────┐
   │   Matcher    │  TF-IDF top 30 → LLM juge (score 0-100)
   │core/matching │  "eligible" → "matched" ou "low_match"
   └──────┬──────┘
          │
          │  L'utilisateur consulte le Kanban dans Streamlit
          │  et clique "Generate Application Package"
          ▼
   ┌─────────────┐
   │ Researcher   │  OpenAlex API (publications ORCID/nom)
   │core/research │  theses.fr API (thèses dirigées)
   │              │  → researcher_brief (5 faits sourcés)
   └──────┬──────┘
          │
          ▼
   ┌─────────────┐
   │   Writer     │  3 appels LLM (Mistral)
   │ core/writer  │  → cv_patches (4 sections LaTeX)
   │              │  → motivation_message (≤180 mots)
   │              │  → aptitude_doc (LaTeX 1 page)
   │              │  Compilation pdflatex → cv.pdf + aptitude.pdf
   └──────┬──────┘
          │
          ▼
   ┌─────────────┐
   │   Critic     │  8 vérifications Python (pas de LLM)
   │ core/critic  │  hallucinations, longueur, pages, placeholders, langue
   │              │  Si FAIL → feedback renvoyé au Writer (max 3 boucles)
   └──────┬──────┘
          │
          │  status → "to_approve"
          │  Artefacts sauvés dans data/cv/generated/{offer_id}/
          ▼
   ┌─────────────┐
   │   Human      │  Onglet Actions dans Streamlit
   │  Approval    │  Approve / Regenerate / Reject
   │              │  Lettre de motivation éditable
   │              │  → approval.json sauvé
   └──────┬──────┘
          │
          │  OU : AI Assistant (onglet chat)
          │  Coordinateur LLM → dispatch partiel
          │  (ne relance que le spécialiste concerné)
          │
          │  status → "approved"
          ▼
   ┌─────────────┐
   │  Submitter   │  Playwright (Chromium)
   │core/submitter│  Formulaire doctorat.gouv.fr :
   │              │    1. Naviguer vers l'offre
   │              │    2. Cliquer "Mise en relation"
   │              │    3. Remplir nom, email, message
   │              │    4. Upload cv.pdf + aptitude.pdf
   │              │    5. Cliquer "Envoyer" (si pas dry_run)
   │              │  OU : sauvegarde manuelle si externe/CAPTCHA
   └──────┬──────┘
          │
          │  status → "submitted" ou "needs_manual"
          ▼
   ┌─────────────┐
   │   Tracker    │  follow_up_date = soumission + 10 jours
   │core/tracker  │  Alertes deadline (fenêtre 7 jours)
   │              │  Brouillons de relance en français
   │              │  Résumé quotidien
   └─────────────┘
```
