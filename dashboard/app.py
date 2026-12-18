"""
dashboard/app.py - the project dashboard (Objective 3): a small FastAPI server + a React page.

It only READS the results the other scripts wrote (data/results/...). Nothing is scanned, no LLM is called
and no website is contacted. Start it from the project folder:

    python -m uvicorn dashboard.app:app --port 8000

then open http://127.0.0.1:8000 in Chrome. Stop it with Ctrl + C.

API (JSON), used by the React page in dashboard/static/:
  GET  /api/overview            key numbers for the four tabs
  GET  /api/airlines            one row per airline (audit results)
  GET  /api/rules               failing rules (audit) and repair results per rule
  GET  /api/fixes               all repair attempts with verdict, label, reasons and predicted risk
  GET  /api/fixes/{id}/{model}  one attempt in detail (HTML before/after, checks, screenshots)
  POST /api/predict             risk score for a new fix (the trained XGBoost model)
"""

import json
import math
import sys
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "data" / "results"
sys.path.insert(0, str(ROOT / "src"))

app = FastAPI(title="Airline accessibility audit + AI repair dashboard")


def read_csv(name):
    p = RESULTS / name
    return pd.read_csv(p) if p.exists() else pd.DataFrame()


def clean(records):
    """NaN -> None so the JSON is valid."""
    out = []
    for r in records:
        out.append({k: (None if isinstance(v, float) and math.isnan(v) else v) for k, v in r.items()})
    return out


# ---------------------------------------------------------------- load everything once at start

AIRLINES = read_csv("summary_per_airline.csv")
PAGES = read_csv("pages_summary.csv")
VIOL = read_csv("violations_all.csv")
REPAIRS = read_csv("repairs_full_summary.csv")
LABELS = read_csv("labels_auto.csv")
PRED = read_csv("predictor_predictions.csv")
METRICS = read_csv("predictor_metrics.csv")
SHAP = read_csv("predictor_shap_importance.csv")
AGREE = read_csv("human_vs_auto.csv")
FULL = {}
if (RESULTS / "repairs_full.json").exists():
    for r in json.load(open(RESULTS / "repairs_full.json", encoding="utf-8"))["repairs"]:
        FULL[(r["element_id"], r["model"])] = r

if not VIOL.empty and "capture_artifact" in VIOL:
    VIOL = VIOL[~VIOL.capture_artifact.astype(str).eq("True")]
if not REPAIRS.empty and "capture_artifact" in REPAIRS:
    REPAIRS = REPAIRS[~REPAIRS.capture_artifact.astype(str).eq("True")]

FIXES = REPAIRS.copy()
if not LABELS.empty:
    FIXES = FIXES.merge(LABELS[["element_id", "model", "label", "reasons", "name_before", "name_after"]],
                        on=["element_id", "model"], how="left")
if not PRED.empty:
    FIXES = FIXES.merge(PRED[["element_id", "model", "risk"]], on=["element_id", "model"], how="left")


def final(row):
    """works = accepted by axe-core AND passed the extra checks; fails = everything else."""
    if row.get("verdict") not in ("fixed", "fixed_but_new_issue"):
        return "fails"
    lab = row.get("label")
    if lab in ("works", "fails"):
        return "works" if (row["verdict"] == "fixed" and lab == "works") else "fails"
    return "not checked"


if not FIXES.empty:
    FIXES["final"] = FIXES.apply(final, axis=1)


# ---------------------------------------------------------------- API

@app.get("/api/overview")
def overview():
    o = {}
    if not PAGES.empty:
        failing = PAGES[PAGES.elements_failed > 0] if "elements_failed" in PAGES else PAGES
        o["audit"] = {"airlines": int(PAGES.airline_id.nunique()), "pages": int(len(PAGES)),
                      "pages_failing": int(len(failing)), "elements": int(len(VIOL)) if not VIOL.empty else None,
                      "rules": int(VIOL.rule_id.nunique()) if not VIOL.empty else None}
        if "region" in PAGES:
            reg = PAGES.groupby("region").elements_failed.agg(["count", "mean"]).reset_index()
            o["regions"] = clean(reg.rename(columns={"count": "pages", "mean": "per_page"}).round(1).to_dict("records"))
        if "page_type" in PAGES:
            pt = PAGES.groupby("page_type").elements_failed.agg(["count", "mean"]).reset_index()
            o["page_types"] = clean(pt.rename(columns={"count": "pages", "mean": "per_page"}).round(1).to_dict("records"))
    if not FIXES.empty:
        per = []
        for m, g in FIXES.groupby("model"):
            acc = g.verdict.isin(["fixed", "fixed_but_new_issue"])
            per.append({"model": m, "attempts": int(len(g)), "accepted": int((g.verdict == "fixed").sum()),
                        "new_issue": int((g.verdict == "fixed_but_new_issue").sum()),
                        "not_fixed": int((g.verdict == "not_fixed").sum()),
                        "invalid": int((g.verdict == "invalid_output").sum()),
                        "works": int((g.final == "works").sum()),
                        "checked": int(g.loc[acc, "label"].isin(["works", "fails"]).sum()) if "label" in g else 0})
        o["models"] = per
    if not METRICS.empty:
        o["predictor"] = clean(METRICS.to_dict("records"))
    if not SHAP.empty:
        o["shap"] = clean(SHAP.head(12).rename(columns={SHAP.columns[0]: "feature"}).to_dict("records"))
    from sklearn.metrics import cohen_kappa_score
    for key, df in (("human", AGREE),):
        if not df.empty:
            col = "review_label" if "review_label" in df else "human_label"
            o[key] = {"n": int(len(df)), "agreement": float((df[col] == df.auto_label).mean()),
                      "kappa": float(cohen_kappa_score(df[col], df.auto_label))}
    o["charts"] = sorted(p.name for p in (RESULTS / "charts").glob("*.png")) if (RESULTS / "charts").exists() else []
    return o


@app.get("/api/airlines")
def airlines():
    return clean(AIRLINES.to_dict("records"))


@app.get("/api/rules")
def rules():
    if VIOL.empty:
        return []
    audit = VIOL.groupby("rule_id").agg(elements=("rule_id", "size"), pages=("file_name", "nunique"),
                                        impact=("impact", "first"), help=("rule_help", "first")).reset_index()
    if not FIXES.empty:
        rep = FIXES.groupby("rule_id").agg(attempts=("rule_id", "size"),
                                           accepted=("verdict", lambda v: int((v == "fixed").sum())),
                                           works=("final", lambda v: int((v == "works").sum()))).reset_index()
        audit = audit.merge(rep, on="rule_id", how="left")
    return clean(audit.sort_values("pages", ascending=False).to_dict("records"))


@app.get("/api/fixes")
def fixes():
    cols = [c for c in ["element_id", "model", "rule_id", "impact", "airline_id", "page_type", "verdict", "label",
                        "final", "reasons", "risk", "needs_human_check"] if c in FIXES]
    return clean(FIXES[cols].to_dict("records"))


@app.get("/api/fixes/{element_id}/{model}")
def fix_detail(element_id: str, model: str):
    r = FULL.get((element_id, model))
    if r is None:
        raise HTTPException(404, "attempt not found")
    original = r["prompt"].split("Failing HTML:\n", 1)[-1].split("\n\nReturn ONLY", 1)[0]
    row = FIXES[(FIXES.element_id == element_id) & (FIXES.model == model)]
    lab = LABELS[(LABELS.element_id == element_id) & (LABELS.model == model)] if not LABELS.empty else pd.DataFrame()
    out = {"element_id": element_id, "model": model, "rule_id": r["rule_id"], "impact": r["impact"],
           "wcag": r["wcag_criteria"], "airline_id": r["airline_id"], "page_type": r["page_type"],
           "verdict": r["verdict"], "before_html": original, "after_html": r.get("fixed_html"),
           "flags": r.get("quality_flags"), "llm_seconds": r.get("llm_seconds"),
           "row": clean(row.to_dict("records"))[0] if len(row) else None,
           "checks": clean(lab.to_dict("records"))[0] if len(lab) else None}
    return out


@app.get("/shots/{name}")
def shot(name: str):
    p = (ROOT / "data" / "labels" / "shots" / name).resolve()
    if p.parent != (ROOT / "data" / "labels" / "shots").resolve() or not p.exists():
        raise HTTPException(404)
    return FileResponse(p)


@app.get("/charts/{name}")
def chart(name: str):
    p = (RESULTS / "charts" / name).resolve()
    if p.parent != (RESULTS / "charts").resolve() or not p.exists():
        raise HTTPException(404)
    return FileResponse(p)


class NewFix(BaseModel):
    rule_id: str
    model: str
    impact: str = "serious"
    page_type: str = "home"
    region: str = "Europe"
    wcag_criteria: str = "4.1.2"
    before_html: str
    after_html: str


_MODEL = None


@app.post("/api/predict")
def predict(fix: NewFix):
    """Score a new fix with the XGBoost model trained by src/predict_failures.py (feature set B)."""
    global _MODEL
    import predict_failures as pf
    import repair as rp
    if not (RESULTS / "predictor_model.json").exists():
        raise HTTPException(503, "train the predictor first: python src/predict_failures.py")
    meta = json.load(open(RESULTS / "predictor_features.json"))
    if _MODEL is None:
        from xgboost import XGBClassifier
        _MODEL = XGBClassifier()
        _MODEL.load_model(str(RESULTS / "predictor_model.json"))
    flags = rp.quality_flags(fix.before_html, fix.after_html)
    added, removed = pf.changed_attributes(fix.before_html, fix.after_html)
    row = {"rule_id": fix.rule_id, "impact": fix.impact, "page_type": fix.page_type, "region": fix.region,
           "model": fix.model, "wcag_principle": fix.wcag_criteria.split(".")[0], "copies": 1,
           "prompt_tokens": len(fix.before_html) // 3, **pf.element_features(fix.before_html),
           "answer_tokens": len(fix.after_html) // 3,
           "answer_length_ratio": round(len(fix.after_html) / max(len(fix.before_html), 1), 3),
           "answer_unchanged": int(fix.after_html.strip() == fix.before_html.strip()),
           "attributes_added": added, "attributes_removed": removed,
           **{f"flag_{k}": int(bool(flags[k])) for k in ("placeholder_text", "hides_content", "removes_aria",
                                                         "changes_role", "text_changed")}}
    X = pf.matrix(pd.DataFrame([row]), meta["numeric"], meta["categorical"]).reindex(columns=meta["features"], fill_value=0.0)
    risk = float(_MODEL.predict_proba(X)[0, 1])
    return {"risk": risk, "flags": flags, "attributes_added": added, "attributes_removed": removed,
            "advice": "send to a human reviewer first" if risk >= 0.5 else "lower risk (a spot check is enough)"}


@app.get("/")
def index():
    return FileResponse(Path(__file__).parent / "static" / "index.html")


app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
