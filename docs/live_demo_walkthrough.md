# FieldLink — Live Demo Script & Viva Explanation Guide

> A complete, timed walkthrough and technical defense guide for presenting **FieldLink** live.

---

## 1. Pre-Demo Setup Checklist (2 Minutes Before Presenting)

Run these commands from `s:\Workplace\fieldlink` to guarantee a clean, known starting state:

```powershell
cd s:\Workplace\fieldlink
.\.venv\Scripts\Activate.ps1
python manage.py seed_demo
python manage.py runserver
```

Keep two browser tabs ready:
1. **Tab 1:** `http://127.0.0.1:8000/` (Hero + Control Tower Dashboard)
2. **Tab 2:** `http://127.0.0.1:8000/accounts/login/` (Workspace Sign-In)

### Demo Credentials
| Role | Username | Password | Used For |
|---|---|---|---|
| **Site Engineer** | `site_engineer` | `fieldlink123` | Submitting daily site logs & DPR photos |
| **Project Planner** | `planner` | `fieldlink123` | Confirming/rejecting review-queue links, importing CSV/XML, running **Simulate Day** |
| **Project Manager** | `admin` | `admin123` | Full access + `/admin/` |

---

## 2. How to Explain the Project in 30 Seconds (The Pitch)

> *"On infrastructure sites like pipelines, highways, and buildings, planners build structured WBS schedules (e.g. Primavera/MS Project), while site engineers report daily work in messy free text like `'Laid 120m 300mm DI pipe near ch 2+400'`. FieldLink bridges that gap: it extracts quantities, units, chainages, and work types from messy updates, scores and links each update to the right schedule activity with a confidence gate and human review queue, and immediately recomputes planned vs. actual progress, S-curves, Gantt overlays, delay alerts, and finish-date forecasts."*

---

## 3. Timed 5-Minute Live Walkthrough

### Step 1: Hero Showcase & Multi-Sector Vision (~45 sec)
- Open `http://127.0.0.1:8000/`.
- Move the cursor across the glass to show the interactive condensation/droplet overlay (`Fog Glass On/Off`).
- Click through the sector pills (**Water Pipeline**, **Roads & Highways**, **Buildings**, **Bridges & Flyovers**, **Metro & Rail**, **Urban Utilities**):
  - **What to say:** *"Our demo dataset models an 8 km water pipeline across 4 sections, and the same chainage/WBS linking architecture generalizes across roads, buildings, bridges, metro corridors, and urban utilities."*
- Click **Explore Control Tower** to smooth-scroll into `#control-tower`.

### Step 2: Baseline Dashboard, S-Curve & Auto-Centered Gantt (~45 sec)
- Point out the **4 KPI Cards**: weighted **Actual %**, **Baseline Planned %**, **Schedule Variance / SPI**, and **Red / Amber / Green Activity Health**.
- Show the **Project S-Curve** (Chart.js) comparing planned vs. actual cumulative progress up to `2026-08-15`.
- Show the **Schedule Gantt with Actual Overlay** (`frappe-gantt`):
  - Explain the **Active / Delayed / All / Sec 1–4** filter pills and **Day / Week / Month** zoom buttons with automatic horizontal centering.
  - Click one red **Delay Alert** card (e.g. `PL-02-LAY`) to show the Gantt auto-centering on that bar and the **Activity Inspector** loading linked entries, 7-day rolling productivity, finish forecast, and downstream dependency impact.

### Step 3: Submit a Clear Field Update as Site Engineer (~60 sec)
- Go to `/accounts/login/`, click the **`site_engineer`** preset, and sign in.
- Navigate to **Capture** (`/entries/new/`).
- Click **"Clear laying update"** (or type):
  > `"Laid 120m 300mm DI pipe near ch 2+400, dewatering ongoing"`
- Click **Submit & Link Update** and point out the live HTMX result card:
  - Notice `300mm` was ignored as a pipe diameter spec, `2+400` was parsed to `2400 m`, `120 m` was extracted, and `work_type` was classified as `laying`.
  - Because `top_score >= 0.85` and the margin over rank #2 is `>= 0.15`, it **auto-links** directly to `PL-02-LAY` (`Pipe laying - Section 2`) with a full 5-signal score breakdown.
- *(Optional RBAC proof)* Mention or show that `site_engineer` cannot modify schedules or approve review items (`403 Access Restricted` on Planner-only actions).

### Step 4: Submit an Ambiguous Update -> Human Review Queue (~60 sec)
- On `/entries/new/`, click **"Ambiguous update"** (or type):
  > `"Dug 180 m in hard rock stretch"`
- Submit and point out why it **does not** auto-link:
  - Missing chainage and unit mismatch (`m` vs `m3` for excavation) keep confidence below the auto-link threshold, so FieldLink **never silently mis-links** — it routes the entry to `Pending Review`.
- Sign out and sign in as **`planner`** (`fieldlink123`).
- Open **Review Queue** (`/entries/?status=pending`).
- Show the top-3 candidates with per-signal breakdown (`text_similarity`, `unit_match`, `chainage_overlap`, `date_fit`, `work_type_match`), correct the unit/activity if desired, and click **Confirm** (HTMX updates the card in place).

### Step 5: Live Simulation & Real-Time Delay Refresh (~45 sec)
- Return to `#control-tower` on `/` and click **Simulate Day** (`POST /demo/simulate-day/`).
- Explain what happened: a batch of 5 new daily site updates was processed through extraction + linking, automatically updating `Activity` actuals, KPI percentages, S-curve, Gantt progress overlays, and the 5-second HTMX-polling **Delay Alerts** panel.

### Step 6: Rigorous Evaluation & Ablation Results (~45 sec)
In the terminal, run:
```powershell
python manage.py evaluate_linking --split test
```
Point out the held-out (`n=40`) ablation table:
- **Fuzzy text only:** 82.5% Top-1 (100% sent to review)
- **+ Candidate filters:** 92.5% Top-1
- **+ Unit & chainage scoring:** 100.0% Top-1, 100.0% Auto Precision, 7.5% Review
- **+ TF-IDF semantic (full):** 100.0% Top-1, 100.0% Top-3, 100.0% Auto Precision, 15.0% Review

*(Also show `pytest -v` passing 16/16 unit + integration tests if time permits.)*

---

## 4. Architecture Talking Points (Viva Q&A Cheat Sheet)

1. **Why keep `chainage.py`, `scoring.py`, `progress.py`, and `forecast.py` as pure Python without Django views?**
   - Views stay thin (parse HTTP, call service, return HTML/JSON). Pure-Python domain modules are fast, deterministic, and easy to unit-test with hand-computed values (`pytest` runs in ~4s).
2. **Why is `actual_qty` never stored as a column on `Activity`?**
   - Storing a cached sum on `Activity` drifts out of sync whenever an entry is edited, reassigned, or rejected. Deriving it via `Activity.objects.with_actual_qty()` (`Coalesce(Sum("entries__quantity", filter=Q(entries__link_status__in=["auto", "confirmed"])), 0)`) guarantees single-source-of-truth consistency.
3. **Why keep both `ProgressEntry.extracted` (JSON) and `quantity`/`unit` columns?**
   - `extracted` is an immutable audit trail of what the extractor/OCR produced; `quantity` and `unit` are editable relational columns used for SQL aggregation after human review.
4. **How does extraction work offline vs. with an LLM?**
   - If `LLM_API_KEY` is set, [apps/linking/extraction.py](../apps/linking/extraction.py) requests strict JSON (validated with Pydantic, 8s timeout, 1 retry) and [apps/linking/ocr.py](../apps/linking/ocr.py) uses Vision OCR; when offline or on timeout, it seamlessly falls back to regex + `pytesseract`.
5. **Why start with `rapidfuzz` + `char_wb` TF-IDF instead of always loading `sentence-transformers`?**
   - `sentence-transformers` pulls in PyTorch (multi-GB). Our TF-IDF + fuzzy + domain-filter pipeline already achieves 100% Top-1 / 100% Auto Precision on the 40-item held-out split, while [apps/linking/embeddings.py](../apps/linking/embeddings.py) keeps `SentenceTransformer` optional behind `USE_EMBEDDINGS=True` using a module-level singleton cache.
6. **How is schedule cycle integrity protected?**
   - [apps/schedule/importers.py](../apps/schedule/importers.py) validates dates, quantities, and units, then builds a `networkx.DiGraph` to reject dependency cycles before committing inside `transaction.atomic()`.
