# FieldLink Project Checklist

> Tracks progress against `implementation_plan (1).md` (Django Edition).
> Update this file as tasks are completed, verified, or adjusted.

## Phase 1: Foundations & Synthetic Dataset
- [x] Project directory and virtual environment (`.venv`, Python 3.13, Django 5.2.19)
- [x] Split Django settings (`config/settings/{base,dev,prod}.py`), `django-environ`, `.env.example`, `.gitignore`, `pytest.ini`, `pyproject.toml`
- [x] Synthetic schedule CSV (`data/synthetic_schedule.csv` — 8 km water pipeline, 4 sections of 2 km, 35 activities)
- [x] Dependencies CSV (`data/dependencies.csv` — 37 FS dependencies within & across sections)
- [x] 60 labelled field updates (`data/labelled_updates.json` — 20 dev / 40 held-out, covering synonyms, abbreviations, typos, missing/wrong units, missing chainage, multi-activity)
- [x] Living project documentation (`checklist.md`, `project_context.md`)

## Phase 2: Schedule App & Ingestion
- [x] `apps/schedule/models.py` (`Project`, `WBSNode`, `Activity` with `with_actual_qty()` annotation, `Dependency`) + initial migration (`0001_initial.py`)
- [x] `apps/schedule/admin.py` (all models registered with search/filters)
- [x] `apps/linking/chainage.py` (pure-Python chainage parser & overlap helper: `"2+400"`, `"CH 2400"`, `"km 2.4"`)
- [x] `apps/schedule/importers.py` (CSV & MS Project XML import, date/unit validation, `networkx` cycle check)
- [x] Management commands: `seed_demo`, `import_schedule`
- [x] Views: project list (`/projects/`), activity list with section & work-type filters (`/projects/<id>/activities/`), CSV/XML upload (`/projects/<id>/import/`)

## Phase 3: Field Update Capture
- [x] `apps/capture/models.py` (`ProgressEntry` with `extracted` JSON audit trail, `photo` ImageField, link status) + initial migration (`0001_initial.py`)
- [x] `apps/capture/admin.py`
- [x] `apps/capture/forms.py` (`ProgressEntryForm`)
- [x] Mobile-friendly capture UI (`/entries/new/`), entry list & HTMX review queue (`/entries/`, `/entries/<id>/link/`)
- [x] Global HTMX CSRF header setup in `templates/base.html`

## Phase 4: Extraction & Linking Engine
- [x] `apps/linking/models.py` (`LinkCandidate`) + initial migration (`0001_initial.py`) & admin
- [x] `apps/linking/extraction.py` (optional LLM JSON extraction with timeout/schema validation + regex fallback + unit normalisation)
- [x] `apps/linking/scoring.py` (pure Python: `rapidfuzz` + `char_wb` TF-IDF cosine, unit match, chainage overlap, date fit, work-type match)
- [x] `apps/linking/service.py` (candidate filtering, scoring, auto-link vs. review decision inside `transaction.atomic()`)
- [x] Management command: `evaluate_linking` (Top-1, Top-3, Auto-link precision, Review rate + baseline ablation table on dev/held-out splits)

## Phase 5: Progress Analytics
- [x] `apps/analytics/progress.py` (pure Python: activity actual/planned %, weighted project %, variance, SPI, amber/red delay flags, S-curve series)
- [x] `apps/analytics/forecast.py` (pure Python: lookback productivity, forecast finish, forecast delay, topological delay propagation)
- [x] JSON & HTMX endpoints: `/api/analytics/s-curve/`, `/api/analytics/gantt/`, `/api/analytics/delays/`, `/api/analytics/activity/<id>/`

## Phase 6: Dashboard & Live Demo Tools
- [x] `templates/analytics/dashboard.html` (KPI summary cards, S-curve with Chart.js, Gantt with `frappe-gantt` + actual overlay)
- [x] Unified Deep Misty-Emerald Frosted-Glass Theme (`static/css/theme.css`) and AyurVarta-inspired Hero (`templates/analytics/partials/hero.html`, `static/css/hero.css`, `static/js/hero.js`) with crossfading domain scenery backdrops (`scene-waterpipeline.png`, `scene-road.png`, `scene-buildings.png`, `scene-bridges.png`, `scene-metro.png`, `hero-infra.png`), dark-glass KPIs/charts/Gantt/forms, and themed scenery banners across all subpages
- [x] Real-time polling delay alerts panel (`hx-trigger="every 5s"`)
- [x] Activity detail panel (linked entries, photos, forecast, dependency impact)
- [x] `simulate_day` management command + `/demo/simulate-day/` endpoint/button

## Phase 7: Verification & Definition of Done
- [x] Unit tests (`test_chainage.py`, `test_extraction_scoring.py`, `test_progress_forecast.py`, `test_importers.py`, `test_ocr_embeddings.py`)
- [x] Integration test (`test_workflow_integration.py`: RBAC login/role checks → seed → capture → auto-link & review confirm → dashboard/endpoints → simulate_day)
- [x] Role-based access control (`config/permissions.py`: `@login_required` + `@role_required` for `Site Engineer`, `Planner`, `Project Manager`, plus themed login/403 views)
- [x] Optional Week 7 stretch: DPR photo OCR (`apps/linking/ocr.py` via LLM Vision / `pytesseract`) and singleton `sentence-transformers` embeddings (`apps/linking/embeddings.py` behind `USE_EMBEDDINGS`)
- [x] `pytest -v` passing (16 passed)
- [x] `ruff check .` passing (0 errors)
- [x] `python manage.py check` passing (0 issues)
- [x] `python manage.py evaluate_linking` verified on `dev` (20) and `test` (40) splits
- [x] `README.md` with setup instructions and command reference
- [x] Live demo walkthrough & viva defense guide (`docs/live_demo_walkthrough.md`)
- [ ] Remaining non-code college deliverables: final written report, presentation slides, ER diagram, backup demo video
