# FieldLink — Project Context

> Living architectural & implementation reference for **FieldLink** (Intelligent Data Capture & Schedule-Linking Layer for Infrastructure Project Management).

## 1. Goal & Scope
- **One-line goal:** Take messy daily site updates, extract structured fields, link each update to the correct schedule activity with confidence scoring & human review, and show real-time planned vs. actual progress with delay alerts and finish forecasts.
- **Demo Domain:** 8 km water pipeline laying project (`0+000` to `8+000`), divided into 4 sections of 2 km each, spanning ~6 months (`2026-06-01` to `2026-11-30`), with mid-project demo "today" at `2026-08-15`.
- **Out of Scope:** Live Primavera P6 / XER parsing, drone/IoT feeds, multi-tenant isolation, cost/resource levelling, Celery/Redis queues.

## 2. Tech Stack & Conventions
- **Backend:** Python 3.13.1, Django 5.2.19 LTS (`config/settings/{base,dev,prod}.py`, `django-environ`).
- **Database:** SQLite in dev (`db.sqlite3`), PostgreSQL via `DATABASE_URL` in prod.
- **Frontend:** Server-rendered Django templates + **HTMX** (`hx-headers` CSRF on `<body>`) + Tailwind CSS (CDN) + **Chart.js** (S-curve) + **frappe-gantt** (Gantt with actual overlay) + unified Deep Misty-Emerald Frosted-Glass dark theme (`static/css/theme.css`, zero white backgrounds) and AyurVarta-inspired Hero (`templates/analytics/partials/hero.html`, `static/css/hero.css`, `static/js/hero.js`) with 6 crossfading domain scenery images (`scene-waterpipeline.png`, `scene-road.png`, `scene-buildings.png`, `scene-bridges.png`, `scene-metro.png`, `hero-infra.png`) and themed scenery banners across all capture/schedule views.
- **NLP / Graph:** `rapidfuzz`, `scikit-learn` (`char_wb` TF-IDF cosine similarity), `networkx` (cycle detection + topological delay propagation), optional LLM HTTP call (`httpx` + `pydantic`) with automatic regex fallback.
- **Testing & Lint:** `pytest` + `pytest-django`, `ruff` (configured in `pyproject.toml`).

## 3. Core Architectural Invariants
1. **Thin views, pure-Python services:** Chainage parsing (`apps/linking/chainage.py`), scoring (`apps/linking/scoring.py`), progress (`apps/analytics/progress.py`), and forecasting (`apps/analytics/forecast.py`) do **not** import Django views or request objects, making them fast and deterministic to unit test.
2. **Never store `actual_qty` on `Activity`:** Always derive credited quantity via `Activity.objects.with_actual_qty()`, which annotates:
   `Coalesce(Sum("entries__quantity", filter=Q(entries__link_status__in=["auto", "confirmed"])), Decimal("0.00"))`.
3. **Audit trail vs. credited values:** `ProgressEntry.extracted` (JSON) preserves raw extractor output; `ProgressEntry.quantity` & `unit` are editable relational columns used for aggregation.
4. **Confidence-gated linking:**
   - Auto-link only if `top_score >= LINK_AUTO_SCORE_THRESHOLD` (0.85) **and** `top_score - second_score >= LINK_AUTO_MARGIN_THRESHOLD` (0.15).
   - Otherwise mark `pending` and persist top `LinkCandidate` rows with per-signal `breakdown` JSON for human review.
5. **Chainage canonicalisation:** Internally stored in integer metres (`2+400` → `2400`).

## 4. Repository Layout
```
fieldlink/
├── manage.py
├── checklist.md
├── project_context.md
├── pyproject.toml
├── pytest.ini
├── requirements.txt
├── README.md
├── config/
│   ├── settings/{base.py, dev.py, prod.py}
│   ├── urls.py
│   └── wsgi.py
├── apps/
│   ├── schedule/       # Project, WBSNode, Activity, Dependency, importers, seed_demo, import_schedule
│   ├── capture/        # ProgressEntry, forms, entry capture & review queue views
│   ├── linking/        # LinkCandidate, chainage, extraction, scoring, service, evaluate_linking
│   └── analytics/      # progress, forecast, dashboard, JSON/HTMX endpoints, simulate_day
├── templates/          # base.html, analytics/, capture/, schedule/
├── data/               # synthetic_schedule.csv, dependencies.csv, labelled_updates.json
├── docs/               # live_demo_walkthrough.md (5-min demo script & viva Q&A)
└── tests/              # 16 unit & integration tests
```

## 5. Implemented URLs
| Method | URL | Purpose |
|---|---|---|
| GET | `/` | Control-tower dashboard (KPIs, S-curve, Gantt, live delay alerts, activity inspector) |
| GET | `/projects/` | Project list |
| GET | `/projects/<id>/activities/` | Activity list with HTMX WBS & work-type filters |
| GET/POST | `/projects/<id>/import/` | Upload schedule CSV (+ optional dependencies CSV) or MS Project XML |
| GET/POST | `/entries/new/` | Mobile-friendly daily site update capture |
| GET | `/entries/?status=<status>` | Entry list & HTMX-filtered review queue |
| POST | `/entries/<id>/link/` | Confirm, reassign, edit quantity/unit, or reject a candidate link |
| GET | `/api/analytics/s-curve/?project=<id>` | Planned vs. actual cumulative S-curve JSON |
| GET | `/api/analytics/gantt/?project=<id>` | Gantt tasks with baseline dates, progress %, and delay classes |
| GET | `/api/analytics/delays/?project=<id>` | Delay alerts (HTML partial on `HX-Request`, else JSON) |
| GET | `/api/analytics/activity/<id>/` | Activity detail, productivity, forecast finish, and linked entries |
| POST | `/demo/simulate-day/` | Inject simulated daily site updates |

## 6. Verified Baseline & Test Results (2026-11-27)
- **Django Check:** `python manage.py check` — 0 issues.
- **Lint:** `ruff check .` — All checks passed.
- **Access Control:** `@login_required` and `@role_required(...)` ([config/permissions.py](file:///s:/Workplace/fieldlink/config/permissions.py)) enforced using Django Groups (`Site Engineer`, `Planner`, `Project Manager`) with themed `/accounts/login/` and `403.html`. Demo users seeded by `seed_demo`: `site_engineer`/`fieldlink123`, `planner`/`fieldlink123`, `admin`/`admin123`.
- **DPR Photo OCR & Optional Embeddings:** [ocr.py](file:///s:/Workplace/fieldlink/apps/linking/ocr.py) extracts text from uploaded DPR photos via LLM Vision or local `pytesseract`; [embeddings.py](file:///s:/Workplace/fieldlink/apps/linking/embeddings.py) provides a module-level singleton `SentenceTransformer` scorer gated by `USE_EMBEDDINGS=True`.
- **Test Suite:** `pytest -v` — 16 passed (`test_chainage.py`, `test_extraction_scoring.py`, `test_progress_forecast.py`, `test_importers.py`, `test_ocr_embeddings.py`, `test_workflow_integration.py`).
- **Demo Seed (`python manage.py seed_demo`):** 35 activities, 37 dependencies, 38 linked entries, 3 pending review-queue entries. Demo users: `admin` (`admin123`), `site_engineer` (`fieldlink123`).
- **Linking Evaluation (Regex Extractor):**
  - **Dev split (n=20):** Full pipeline Top-1 `100.0%`, Top-3 `100.0%`, Auto Precision `100.0%`, Review Rate `10.0%`.
  - **Held-out test split (n=40):**
    - Fuzzy text only: Top-1 `82.5%`, Top-3 `100.0%`, Review `100.0%`
    - + Candidate filters: Top-1 `92.5%`, Top-3 `100.0%`, Review `100.0%`
    - + Unit & chainage scoring: Top-1 `100.0%`, Top-3 `100.0%`, Auto Prec `100.0%`, Review `7.5%`
    - + TF-IDF semantic (full): Top-1 `100.0%`, Top-3 `100.0%`, Auto Prec `100.0%`, Review `15.0%`

## 7. Key Commands
- Activate venv: `s:\Workplace\fieldlink\.venv\Scripts\Activate.ps1`
- Migrate DB: `python manage.py migrate`
- Seed demo data: `python manage.py seed_demo`
- Evaluate linking engine: `python manage.py evaluate_linking --split test`
- Simulate a day of updates: `python manage.py simulate_day`
- Run tests & lint: `pytest -v` and `ruff check .`
- Run server: `python manage.py runserver`
