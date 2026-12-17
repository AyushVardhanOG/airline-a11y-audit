# Airline Accessibility Audit

Automated accessibility auditing and LLM-based repair of airline booking websites.
College major project and planned research paper.

## What it does

1. **Audit**: scan the main booking pages of about 30 airlines for WCAG 2.1 Level AA
   violations using two automated checkers (axe-core, plus Pa11y or IBM Equal Access).
2. **Repair**: ask large language models (LLMs) to fix the violations, on **saved local copies**
   of the pages only, never on live websites.
3. **Evaluate and predict**: re-test every fix (both checkers, keyboard-only test, screenshot
   comparison), label it "works" or "fails", and train a model that predicts which fixes
   are likely to fail so a human can review them.

Automated checkers find only part of all accessibility problems. This tool supports
human audits; it does not replace them.

## How pages are collected

Most airline sites block automated browsers (found in Step 2), and we do not get around
bot protection. So every page is **saved by hand** with the SingleFile browser extension
(see [docs/capture_guide.md](docs/capture_guide.md)) and scanned **offline**. For airlines
that do allow automated access, the live page is scanned too, to check how close the
saved copy is to the live page.

| Script | What it does |
|--------|--------------|
| `src/scan_captures.py` | scans saved copies in `data/captures/` offline (main method) |
| `src/scan_live.py` | scans live pages, only for airlines that allow automated access |
| `src/compare_live_vs_capture.py` | compares live vs saved-copy results per page |
| `src/record_access.py` | records which airlines blocked automated access |
| `src/open_batch.py` | opens one region's pages as tabs in the capture Chrome profile (for saving by hand) |
| `src/scan_pa11y.js` | second checker: Pa11y (HTML_CodeSniffer, WCAG2AA) on the same saved copies, offline |
| `src/compare_checkers.py` | compares axe-core and Pa11y per page by WCAG success criterion |
| `src/analyze.py` | tables, charts and `data/results/summary.md` from the saved-copy scans |
| `src/repair.py` | Step 5 pilot: select failing elements, ask an LLM for a fix, apply it to a copy, re-scan (`select` / `run` / `report`) |
| `src/repair_full.py` | Step 5 full run: 3 local LLMs x all selected elements, with control runs (`select` / `prepare` / `run-all` / `report`) |
| `src/capture_artifacts.py` | marks elements that the saving tool (SingleFile) inserted, so they are left out of all counts |
| `src/demo.py` | presentation demo: one saved page, scan -> LLM fix -> re-scan |
| `src/label_repairs.py` | Step 6: re-checks every accepted fix (accessibility tree, keyboard, HTML_CodeSniffer, screenshots) -> works / fails; human check (`run` / `report` / `sample` / `agreement`) |
| `src/predict_failures.py` | Step 7: failure predictor (logistic regression, random forest, XGBoost; folds grouped by airline; SHAP) |
| `dashboard/` | Step 7: dashboard (FastAPI + React), read-only over `data/results/` |
| `src/register_captures.py` | renames new SingleFile captures and adds them to `data/captures/log.csv` |
| `src/axe_runner.py` | shared axe-core settings used by both scanners |

## Ethics and scanning rules

- At least 10 seconds between sites, one page at a time, no parallel requests to the same site.
- Never past the payment step. No logins, no personal data, no submitted bookings.
- No bypassing of bot protection or captchas. Blocked sites are recorded as "blocked".

## Setup (Windows)

Needs Python 3.12+ and Node.js 18+.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m playwright install chromium
npm install
.\.venv\Scripts\python.exe src\check_setup.py   # should print PASS
```

## Dashboard

```powershell
.\.venv\Scripts\python.exe -m uvicorn dashboard.app:app --port 8000
```

Then open http://127.0.0.1:8000 (Overview, Airlines, AI fixes, Predictor). Stop with Ctrl + C.

## Folders

| Folder          | Contents                                              |
|-----------------|-------------------------------------------------------|
| `src/`          | all code                                              |
| `data/raw/`     | raw scan results (JSON), never edited by hand         |
| `data/results/` | processed tables and charts                           |
| `screenshots/`  | page screenshots                                      |
| `docs/notes.md` | running log of what was tried and why                 |

## Status

- [x] Step 1: project setup
- [x] Step 2: feasibility test on 6 airline homepages
- [x] Step 3: final list of airlines and pages (78 pages captured by hand on 2026-11-11)
- [x] Step 4: full audit pipeline, axe-core + Pa11y (Objective 1): 67 of 78 pages (86%) fail, 752 failing elements
- [x] Step 5: LLM repairs with 3 local models (Objective 2): 1,734 attempts, 52-61% fixed per axe-core
- [x] Step 6: evaluate fixes (Objective 3): 24% of the accepted fixes fail a deeper check (human check of 150: in progress)
- [x] Step 7: ML failure predictor (ROC-AUC 0.87 for hidden failures, airline-grouped CV) and dashboard
- [ ] Step 8: paper draft
