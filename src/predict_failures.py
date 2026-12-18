"""
predict_failures.py - Step 7 (Objective 3): predict which AI fix attempts will FAIL.

Target (one row per attempt, 3 models x 578 elements, capture artifacts left out):
  works = axe-core accepted the fix (Step 5) AND it passed all extra checks (Step 6, labels_auto.csv)
  fails = everything else: not fixed, invalid output, new axe issue, or failed an extra check
So "works" means "a reviewer could accept this fix", and the predictor tells a team which
attempts to send to a human first.

Two feature sets, so we can see how much the LLM's answer itself tells us:
  A  "before asking the LLM": rule, impact, page type, region, which LLM, and facts about the
     failing HTML element (tag, length, nesting depth, ARIA, text, images, links...)
  B  A + "after the answer, before review": answer length, what changed, Step 5 review flags

Models: logistic regression (baseline), random forest, XGBoost. Evaluation: 5-fold cross-validation
GROUPED BY AIRLINE (an airline is never in training and test at the same time), so the scores show
how the predictor does on airlines it has never seen. Metrics for the class "fails": precision,
recall, F1, ROC-AUC. SHAP explains the XGBoost model.

Usage:  python src/predict_failures.py
Output: data/results/predictor_*.csv / .md, charts/predictor_*.png, predictor_model.json (XGBoost)
"""

import json
import re
import sys
from html.parser import HTMLParser

import numpy as np
import pandas as pd

import axe_runner as ax

RESULTS = ax.PROJECT_ROOT / "data" / "results"
CHARTS = RESULTS / "charts"
SEED = 42
FOLDS = 5

INTERACTIVE_TAGS = {"a", "button", "input", "select", "textarea", "summary", "details", "iframe"}


# ---------------------------------------------------------------- features from the HTML element

class ElementStats(HTMLParser):
    """Walk the failing element's HTML once and count simple things about it."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth = self.max_depth = self.n_tags = self.n_attrs = 0
        self.root_tag = None
        self.tags = {}
        self.aria_attrs = self.roles = self.tabindex = self.interactive = 0
        self.text = []

    def handle_starttag(self, tag, attrs):
        if self.root_tag is None:
            self.root_tag = tag
        self.n_tags += 1
        self.n_attrs += len(attrs)
        self.tags[tag] = self.tags.get(tag, 0) + 1
        for k, _ in attrs:
            self.aria_attrs += k.startswith("aria-")
            self.roles += k == "role"
            self.tabindex += k == "tabindex"
        self.interactive += tag in INTERACTIVE_TAGS
        if tag not in {"img", "br", "hr", "input", "meta", "link", "source", "wbr", "area", "col", "path",
                       "circle", "rect", "use", "line", "polygon", "ellipse"}:
            self.depth += 1
            self.max_depth = max(self.max_depth, self.depth)

    def handle_endtag(self, tag):
        self.depth = max(0, self.depth - 1)

    def handle_data(self, data):
        self.text.append(data)


def element_features(html_text):
    p = ElementStats()
    try:
        p.feed(html_text or "")
    except Exception:
        pass
    text = re.sub(r"\s+", " ", "".join(p.text)).strip()
    return {
        "html_length": len(html_text or ""),
        "n_tags": p.n_tags,
        "nesting_depth": p.max_depth,
        "n_attributes": p.n_attrs,
        "aria_attributes": p.aria_attrs,
        "has_role": int(p.roles > 0),
        "has_tabindex": int(p.tabindex > 0),
        "interactive_tags": p.interactive,
        "text_length": len(text),
        "n_images": p.tags.get("img", 0),
        "has_svg": int("svg" in p.tags),
        "has_data_uri": int("data:removed-" in (html_text or "")),
        "root_tag": p.root_tag or "none",
    }


def changed_attributes(before, after):
    """How many attribute=value pairs the answer added and removed (a size of the change)."""
    pairs = lambda s: set(re.findall(r'\s([\w:-]+)\s*=\s*"([^"]*)"', s or ""))
    b, a = pairs(before), pairs(after)
    return len(a - b), len(b - a)


# ---------------------------------------------------------------- data

def load():
    data = json.load(open(RESULTS / "repairs_full.json", encoding="utf-8"))
    labels_path = RESULTS / "labels_auto.csv"
    if not labels_path.exists():
        sys.exit("labels_auto.csv not found: run `python src/label_repairs.py run` and `report` first (Step 6).")
    labels = pd.read_csv(labels_path).set_index(["element_id", "model"])["label"].to_dict()
    region = pd.read_csv(ax.PROJECT_ROOT / "data" / "airlines.csv").set_index("airline_id")["region"].to_dict()

    rows, skipped = [], 0
    for r in data["repairs"]:
        if r.get("capture_artifact"):
            continue
        key = (r["element_id"], r["model"])
        if r["verdict"] in ("fixed", "fixed_but_new_issue"):
            lab = labels.get(key)
            if lab not in ("works", "fails"):
                skipped += 1  # not labelled yet, or element not found in Step 6
                continue
            works = int(r["verdict"] == "fixed" and lab == "works")
        else:
            works = 0
        original = r["prompt"].split("Failing HTML:\n", 1)[-1].split("\n\nReturn ONLY", 1)[0]
        fixed = r.get("fixed_html") or ""
        added, removed = changed_attributes(original, fixed)
        flags = r.get("quality_flags") or {}
        row = {
            "element_id": r["element_id"], "airline_id": r["airline_id"], "model": r["model"],
            "rule_id": r["rule_id"], "impact": r["impact"], "page_type": r["page_type"],
            "region": region.get(r["airline_id"], "unknown"),
            "wcag_principle": str(r["wcag_criteria"]).split(".")[0],
            "copies": int(r.get("copies") or 1),
            "prompt_tokens": r.get("prompt_tokens") or 0,
            **element_features(original),
            # --- set B: known once the model has answered
            "answer_tokens": r.get("answer_tokens") or 0,
            "answer_length_ratio": round(len(fixed) / max(len(original), 1), 3),
            "answer_unchanged": int(bool(r.get("output_unchanged"))),
            "attributes_added": added, "attributes_removed": removed,
            "flag_placeholder_text": int(bool(flags.get("placeholder_text"))),
            "flag_hides_content": int(bool(flags.get("hides_content"))),
            "flag_removes_aria": int(bool(flags.get("removes_aria"))),
            "flag_changes_role": int(bool(flags.get("changes_role"))),
            "flag_text_changed": int(bool(flags.get("text_changed"))),
            "verdict": r["verdict"], "auto_label": labels.get(key, ""),
            "fails": 1 - works,
        }
        rows.append(row)
    return pd.DataFrame(rows), skipped


CAT_A = ["rule_id", "impact", "page_type", "region", "model", "wcag_principle", "root_tag"]
NUM_A = ["copies", "prompt_tokens", "html_length", "n_tags", "nesting_depth", "n_attributes", "aria_attributes",
         "has_role", "has_tabindex", "interactive_tags", "text_length", "n_images", "has_svg", "has_data_uri"]
NUM_B = ["answer_tokens", "answer_length_ratio", "answer_unchanged", "attributes_added", "attributes_removed",
         "flag_placeholder_text", "flag_hides_content", "flag_removes_aria", "flag_changes_role", "flag_text_changed"]


def matrix(df, numeric, categorical):
    X = pd.get_dummies(df[categorical].astype(str), prefix=categorical, prefix_sep="=")
    X = pd.concat([df[numeric].astype(float), X.astype(float)], axis=1)
    return X


# ---------------------------------------------------------------- models

def make_models():
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from xgboost import XGBClassifier
    return {
        "Logistic regression": lambda: make_pipeline(StandardScaler(), LogisticRegression(
            max_iter=5000, class_weight="balanced", random_state=SEED)),
        "Random forest": lambda: RandomForestClassifier(
            n_estimators=400, min_samples_leaf=3, class_weight="balanced", random_state=SEED, n_jobs=-1),
        "XGBoost": lambda: XGBClassifier(
            n_estimators=300, max_depth=4, learning_rate=0.05, subsample=0.9, colsample_bytree=0.8,
            eval_metric="logloss", random_state=SEED, n_jobs=4),
    }


def cross_validate(X, y, groups, factory):
    """Out-of-fold risk scores with folds grouped by airline."""
    from sklearn.model_selection import GroupKFold
    oof = np.zeros(len(y))
    for train, test in GroupKFold(n_splits=FOLDS).split(X, y, groups):
        m = factory()
        if type(m).__name__ == "XGBClassifier":
            pos = y.iloc[train].mean()
            m.set_params(scale_pos_weight=(1 - pos) / max(pos, 1e-6))
        m.fit(X.iloc[train], y.iloc[train])
        oof[test] = m.predict_proba(X.iloc[test])[:, 1]
    return oof


def scores(y, p, threshold=0.5):
    from sklearn.metrics import f1_score, precision_score, recall_score, roc_auc_score, accuracy_score
    pred = (p >= threshold).astype(int)
    return {"precision": precision_score(y, pred, zero_division=0), "recall": recall_score(y, pred, zero_division=0),
            "f1": f1_score(y, pred, zero_division=0), "roc_auc": roc_auc_score(y, p), "accuracy": accuracy_score(y, pred)}


def review_curve(y, p):
    """If a team reviews the riskiest x% of attempts first, which share of all failures do they catch?"""
    order = np.argsort(-p)
    caught = np.cumsum(np.asarray(y)[order]) / max(np.sum(y), 1)
    share = np.arange(1, len(y) + 1) / len(y)
    return share, caught


# ---------------------------------------------------------------- main

def main():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from sklearn.metrics import roc_curve

    df, skipped = load()
    y, groups = df["fails"], df["airline_id"]
    print(f"{len(df)} attempts ({skipped} accepted attempts without a label left out); "
          f"fails = {y.mean():.0%}; {groups.nunique()} airlines")

    no_flags = [c for c in NUM_B if not c.startswith("flag_")]
    sets = {"A (before asking the LLM)": (NUM_A, CAT_A), "B (A + the LLM's answer)": (NUM_A + NUM_B, CAT_A),
            "B without review flags": (NUM_A + no_flags, CAT_A)}
    rows, oof_all = [], {}
    for set_name, (num, cat) in sets.items():
        X = matrix(df, num, cat)
        for name, factory in make_models().items():
            p = cross_validate(X, y, groups, factory)
            oof_all[(set_name, name)] = p
            s = scores(y, p)
            rows.append({"feature_set": set_name, "model": name, **{k: round(v, 3) for k, v in s.items()}})
            print(f"{set_name:<28} {name:<20} " + " ".join(f"{k}={v:.3f}" for k, v in s.items()))
    # C: only the fixes axe-core ACCEPTED - can we spot the ones that still fail (the "hidden" failures)?
    acc = df["verdict"].isin(["fixed", "fixed_but_new_issue"]).values
    Xc = matrix(df[acc].reset_index(drop=True), NUM_A + NUM_B, CAT_A)
    yc, gc = df.loc[acc, "fails"].reset_index(drop=True), df.loc[acc, "airline_id"].reset_index(drop=True)
    oof_c = {}
    for name, factory in make_models().items():
        p = cross_validate(Xc, yc, gc, factory)
        oof_c[name] = p
        s = scores(yc, p)
        rows.append({"feature_set": "C (only fixes axe-core accepted, set B)", "model": name,
                     **{k: round(v, 3) for k, v in s.items()}})
        print(f"{'C accepted only':<28} {name:<20} " + " ".join(f"{k}={v:.3f}" for k, v in s.items()))
    # simple baselines: always "fails"; and "fails if the rule usually fails" (rule rate learned in the same folds)
    from sklearn.model_selection import GroupKFold
    rule_p = np.zeros(len(y))
    for tr, te in GroupKFold(n_splits=FOLDS).split(df, y, groups):
        rates = df.iloc[tr].groupby("rule_id")["fails"].mean()
        rule_p[te] = df.iloc[te]["rule_id"].map(rates).fillna(y.iloc[tr].mean()).values
    for nm, p in [("Baseline: always 'fails'", np.ones(len(y)) * 0.99), ("Baseline: fail rate of the rule", rule_p)]:
        s = scores(y, p)
        if nm.startswith("Baseline: always"):
            s["roc_auc"] = 0.5
        rows.append({"feature_set": "-", "model": nm, **{k: round(v, 3) for k, v in s.items()}})
    metrics = pd.DataFrame(rows)
    metrics.to_csv(RESULTS / "predictor_metrics.csv", index=False)

    # best model by ROC-AUC in set B (the realistic use: score an answer before a human reviews it)
    best_b = metrics[metrics.feature_set == "B (A + the LLM's answer)"].sort_values("roc_auc", ascending=False).iloc[0]
    best_a = metrics[metrics.feature_set.str.startswith("A")].sort_values("roc_auc", ascending=False).iloc[0]
    p_best = oof_all[(best_b.feature_set, best_b.model)]
    df_out = df[["element_id", "model", "airline_id", "rule_id", "verdict", "auto_label", "fails"]].copy()
    df_out["risk"] = np.round(p_best, 4)
    best_c = metrics[metrics.feature_set.str.startswith("C")].sort_values("roc_auc", ascending=False).iloc[0]
    p_c = oof_c[best_c.model]
    df_out["risk_accepted"] = np.nan
    df_out.loc[acc, "risk_accepted"] = np.round(p_c, 4)
    df_out.to_csv(RESULTS / "predictor_predictions.csv", index=False)

    CHARTS.mkdir(exist_ok=True)
    # ROC curves (set B)
    fig, axp = plt.subplots(figsize=(5.5, 5))
    for (set_name, name), p in oof_all.items():
        if set_name == "B (A + the LLM's answer)":
            fpr, tpr, _ = roc_curve(y, p)
            auc = metrics[(metrics.feature_set == set_name) & (metrics.model == name)].roc_auc.iloc[0]
            axp.plot(fpr, tpr, label=f"{name} (AUC {auc:.2f})")
    axp.plot([0, 1], [0, 1], "--", color="grey", lw=1, label="chance (AUC 0.50)")
    axp.set_xlabel("false positive rate (working repairs flagged)")
    axp.set_ylabel("true positive rate (failing repairs caught)")
    axp.set_title("Predicting failing repairs\n(5 folds grouped by airline, feature set B)")
    axp.legend(fontsize=8, frameon=False, loc="lower right")
    for s_ in ("top", "right"):
        axp.spines[s_].set_visible(False)
    fig.tight_layout(); fig.savefig(CHARTS / "predictor_roc.png", dpi=150); plt.close(fig)

    # review curve
    share, caught = review_curve(yc.values, p_c)
    fig, axp = plt.subplots(figsize=(6, 4.2))
    axp.plot(share * 100, caught * 100, color="#1E2761", lw=2, label=f"ordered by predicted risk ({best_c.model}, accepted repairs)")
    axp.plot([0, 100], [0, 100], "--", color="grey", lw=1, label="random order")
    marks = {}
    for target in (0.5, 0.8):
        i = int(np.argmax(caught >= target))
        marks[target] = share[i]
        axp.scatter([share[i] * 100], [caught[i] * 100], color="#E07B39", zorder=3)
        axp.annotate(f"{caught[i]:.0%} of failures\nafter reviewing {share[i]:.0%}", (share[i] * 100, caught[i] * 100),
                     xytext=(8, -28), textcoords="offset points", fontsize=8)
    axp.set_xlabel("accepted repairs reviewed (%), riskiest first")
    axp.set_ylabel("hidden failures caught (%)")
    axp.set_title("Reviewing accepted repairs in order of predicted risk")
    axp.legend(fontsize=8, frameon=False, loc="lower right")
    for s_ in ("top", "right"):
        axp.spines[s_].set_visible(False)
    fig.tight_layout(); fig.savefig(CHARTS / "predictor_review_curve.png", dpi=150); plt.close(fig)

    # SHAP on XGBoost trained on all data (set B)
    import shap
    from xgboost import XGBClassifier
    XB = matrix(df, NUM_A + NUM_B, CAT_A)
    xgb = make_models()["XGBoost"]()
    xgb.set_params(scale_pos_weight=(1 - y.mean()) / max(y.mean(), 1e-6))
    xgb.fit(XB, y)
    xgb.save_model(str(RESULTS / "predictor_model.json"))
    json.dump({"features": list(XB.columns), "numeric": NUM_A + NUM_B, "categorical": CAT_A,
               "target": "fails (1) / works (0)", "trained_on": len(df)},
              open(RESULTS / "predictor_features.json", "w"), indent=1)
    sv = shap.TreeExplainer(xgb).shap_values(XB)
    imp = pd.Series(np.abs(sv).mean(axis=0), index=XB.columns).sort_values(ascending=False)
    imp.round(4).rename("mean_abs_shap").to_csv(RESULTS / "predictor_shap_importance.csv")
    top = imp.head(15).index[::-1]
    fig, axp = plt.subplots(figsize=(7, 5.5))
    shap.summary_plot(sv[:, [XB.columns.get_loc(c) for c in imp.head(15).index]], XB[imp.head(15).index],
                      show=False, plot_size=None, max_display=15)
    plt.title("What drives the predicted risk of failure (SHAP, XGBoost)\nred = high feature value; right = more likely to fail",
              fontsize=10)
    plt.tight_layout(); plt.savefig(CHARTS / "predictor_shap.png", dpi=150); plt.close("all")

    # ---------------- summary (plain words)
    per_model = df.groupby("model")["fails"].agg(["count", "mean"])
    lines = ["## Failure predictor (Objective 3, Step 7)", "",
             f"Each of the {len(df)} repair attempts (3 models x 578 elements; {skipped} accepted attempts without a label "
             "left out) is labelled **works** (accepted by axe-core AND passed every extra check in Step 6) or **fails** "
             f"(everything else). {y.mean():.0%} of attempts fail. Per model: "
             + ", ".join(f"{m} {v['mean']:.0%}" for m, v in per_model.iterrows()) + ".", "",
             f"Evaluation: {FOLDS}-fold cross-validation grouped by airline ({groups.nunique()} airlines): every attempt is "
             "scored by a model that never saw its airline. Metrics are for the class 'fails' (threshold 0.5).", "",
             "| feature set | model | precision | recall | F1 | ROC-AUC |", "|---|---|---|---|---|---|"]
    for _, r in metrics.iterrows():
        lines.append(f"| {r.feature_set} | {r.model} | {r.precision:.2f} | {r.recall:.2f} | {r.f1:.2f} | {r.roc_auc:.2f} |")
    b2 = metrics[metrics.feature_set == "B without review flags"].sort_values("roc_auc", ascending=False).iloc[0]
    lines += ["",
              f"- Hidden failures (set C): among the {int(acc.sum())} fixes axe-core accepted, {yc.mean():.0%} fail an extra check; "
              f"the best model (**{best_c.model}**) separates them with ROC-AUC {best_c.roc_auc:.2f}.",
              f"- Best before asking the LLM (set A): **{best_a.model}**, ROC-AUC {best_a.roc_auc:.2f}.",
              f"- Best with the LLM's answer (set B): **{best_b.model}**, ROC-AUC {best_b.roc_auc:.2f}, "
              f"F1 {best_b.f1:.2f}.",
              f"- Review effort: if a reviewer checks the accepted fixes in order of predicted risk, they find 50% of the hidden "
              f"failures after checking {marks[0.5]:.0%} of the fixes and 80% after {marks[0.8]:.0%} (random order: 50% and 80%).",
              f"- Honest caveat: sets B and C contain the Step 5 review flags (text changed, content hidden, placeholder text), which "
              f"overlap with some Step 6 checks. Without those flags the best set-B model still reaches ROC-AUC {b2.roc_auc:.2f} "
              f"({b2.model}); set A has no overlap at all.",
              "- Most important features (mean |SHAP|, XGBoost on set B): "
              + ", ".join(f"{k} ({v:.2f})" for k, v in imp.head(6).items()) + ".", "",
              "Charts: `charts/predictor_roc.png`, `charts/predictor_review_curve.png`, `charts/predictor_shap.png`. "
              "Per-attempt risk scores (out-of-fold): `predictor_predictions.csv`.", ""]
    text = "\n".join(lines)
    (RESULTS / "predictor_summary.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
