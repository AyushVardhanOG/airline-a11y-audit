"""
label_repairs.py - Step 6 (Objective 3): does an AI fix that axe-core ACCEPTED really work?

axe-core only tells us that its rule no longer fails. That is not proof that a disabled user is
helped (e.g. alt="image" passes). So every attempt with verdict "fixed" or "fixed_but_new_issue"
(capture artifacts left out) is checked again, automatically, in four independent ways, by
comparing the CONTROL copy (unchanged element, made in Step 5) with the REPAIRED copy:

  1. Accessibility tree   (what a screen reader gets, read from Chromium itself):
                          name, role, hidden or not, named content inside the element
  2. Keyboard             number of keyboard-focusable elements; a new interactive role
                          (role="button" etc.) on something a keyboard cannot reach
  3. Second checker       HTML_CodeSniffer (the engine inside Pa11y, WCAG2AA, errors only)
                          run on the element before and after the fix
  4. Screenshot           picture of the element before and after: did the page LOOK different?

An attempt is labelled FAILS if any check finds a problem (the reasons are saved), else WORKS.
These automatic labels are then checked against 150 human labels (`sample` + `agreement`).

Usage (from the project folder, with the virtual environment active):
  python src/label_repairs.py run            # all attempts; resumable (skips what is done)
  python src/label_repairs.py run --limit 5  # quick test
  python src/label_repairs.py report         # labels_auto.csv + summary section + chart
  python src/label_repairs.py sample         # 150 attempts -> data/labels/human_check.html
  python src/label_repairs.py agreement      # Cohen's kappa: human vs automatic labels

Everything is offline: the saved copies are opened with page scripts off and all network blocked
(same open_offline() as Steps 4-5). No website is contacted and no saved copy is changed (rules 4, 6).
"""

import argparse
import base64
import csv
import io
import json
import os
import random
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

from playwright.sync_api import sync_playwright, Error as PlaywrightError

import axe_runner as ax
import repair as rp

RESULTS = ax.PROJECT_ROOT / "data" / "results"
FULL_JSON = RESULTS / "repairs_full.json"
LABELS_LOG = RESULTS / "labels_log.jsonl"          # one line per checked attempt (resumable)
LABELS_CSV = RESULTS / "labels_auto.csv"            # one row per attempt, flat (for ML + dashboard)
LABELS_DIR = ax.PROJECT_ROOT / "data" / "labels"    # crops + human-check page (git-ignored: airline content)
SHOTS_DIR = LABELS_DIR / "shots"
HUMAN_HTML = LABELS_DIR / "human_check.html"
HUMAN_SAMPLE_CSV = RESULTS / "human_sample.csv"     # which 150 attempts were sampled (no labels in it)
HUMAN_LABELS_CSV = RESULTS / "human_labels.csv"     # filled in by a person (downloaded from the page)
CONTROLS_DIR = ax.PROJECT_ROOT / "data" / "repaired" / "full" / "controls"
HTMLCS_PATH = ax.PROJECT_ROOT / "node_modules" / "@pa11y" / "html_codesniffer" / "build" / "HTMLCS.js"

ACCEPTED = {"fixed", "fixed_but_new_issue"}
# Rules whose fix is SUPPOSED to change how the element looks.
VISUAL_RULES = {"color-contrast", "link-in-text-block"}
# Rules about an element's accessible name.
NAME_RULES = {"image-alt", "link-name", "button-name", "input-button-name", "select-name", "label",
              "aria-command-name", "aria-input-field-name", "aria-toggle-field-name", "aria-meter-name",
              "aria-progressbar-name", "aria-tooltip-name", "aria-dialog-name", "role-img-alt", "svg-img-alt",
              "frame-title", "input-image-alt", "object-alt", "label-content-name-mismatch", "document-title"}
# Rules whose correct fix may REMOVE a keyboard stop (a hidden or nested focusable element).
FOCUS_MAY_DROP = {"aria-hidden-focus", "nested-interactive"}
INTERACTIVE_ROLES = {"button", "link", "checkbox", "radio", "switch", "tab", "menuitem", "menuitemcheckbox",
                     "menuitemradio", "option", "combobox", "textbox", "searchbox", "slider", "spinbutton",
                     "listbox", "treeitem"}
# Accessible names that say nothing useful (a screen reader user learns nothing from them).
GENERIC_NAME_RE = re.compile(
    r"^(image|img|icon|picture|pic|photo|graphic|logo|banner|link|button|btn|click|click here|here|more|"
    r"read more|learn more|details|description|image description|alt|alt text|alternative text|text|label|"
    r"placeholder|insert .*|todo|\.\.\.|untitled|null|undefined)( \d+)?$")
FILE_NAME_RE = re.compile(r"\.(png|jpe?g|gif|svg|webp|avif)$")
SMALL_ICON_AREA = 48 * 48      # px; hiding an image this small (or smaller) is treated as decorative
PIXEL_DIFF = 32                 # a pixel "changed" if any colour channel differs by more than this
VISUAL_SHARE = 0.05             # > 5% changed pixels = the element looks different
SIZE_CHANGE = 0.10              # > 10% change in width or height = the element looks different
LAYOUT_CHANGE = 0.25            # for contrast fixes: > 25% size change = layout changed (e.g. font size)

# ---------------------------------------------------------------- JavaScript run inside the page

ELEMENT_INFO = """(id) => {
    const el = document.querySelector('[data-repair-id="' + id + '"]');
    if (!el) return null;
    el.scrollIntoView({block: 'center', inline: 'center'});
    const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    const FOCUSABLE = 'a[href],area[href],button,input:not([type=hidden]),select,textarea,iframe,summary,' +
                      '[tabindex],[contenteditable=""],[contenteditable=true],audio[controls],video[controls]';
    const shown = (e) => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length) &&
                         getComputedStyle(e).visibility !== 'hidden';
    const all = [el, ...el.querySelectorAll('*')].filter(e => e.matches(FOCUSABLE));
    const focusable = all.filter(e => !e.disabled && e.tabIndex >= 0 && shown(e) && !e.closest('[inert]'));
    return {
        tag: el.tagName.toLowerCase(),
        role_attr: el.getAttribute('role'),
        text: (el.innerText || '').replace(/\\s+/g, ' ').trim(),
        x: r.x, y: r.y, w: r.width, h: r.height,
        visible: r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none',
        self_focusable: el.tabIndex >= 0 && el.matches(FOCUSABLE) && !el.disabled,
        tabindex: el.getAttribute('tabindex'),
        focusable_count: focusable.length,
        aria_hidden_ancestor: !!el.closest('[aria-hidden="true"]'),
        img_area: (el.tagName === 'IMG' || el.tagName.toLowerCase() === 'svg' || el.getAttribute('role') === 'img')
                  ? Math.round(r.width * r.height) : null,
    };
}"""

# HTML_CodeSniffer, run on the element only (fast). type 1 = error, 2 = warning, 3 = notice.
HTMLCS_RUN = """(id) => new Promise((resolve) => {
    const el = document.querySelector('[data-repair-id="' + id + '"]');
    if (!el || !window.HTMLCS) { resolve(null); return; }
    let done = false;
    const finish = () => {
        if (done) return; done = true;
        const out = [];
        for (const m of HTMLCS.getMessages()) {
            if (m.type !== 1) continue;
            if (m.element && m.element.nodeType === 1 && !(el === m.element || el.contains(m.element))) continue;
            out.push(m.code);
        }
        resolve(out);
    };
    try { HTMLCS.process('WCAG2AA', el, finish, finish, 'en'); } catch (e) { resolve(['ERROR: ' + e]); }
    setTimeout(finish, 20000);
})"""


# ---------------------------------------------------------------- helpers

def load_attempts():
    """All attempts axe-core accepted, capture artifacts left out (same rule as every other count)."""
    data = json.load(open(FULL_JSON, encoding="utf-8"))
    return [r for r in data["repairs"] if r.get("verdict") in ACCEPTED and not r.get("capture_artifact")]


def read_log():
    if not LABELS_LOG.exists():
        return {}
    out = {}
    for line in open(LABELS_LOG, encoding="utf-8"):
        if line.strip():
            r = json.loads(line)
            out[(r["element_id"], r["model"])] = r
    return out


def safe_model(model):
    return model.replace(":", "_").replace("/", "_")


def ax_node(page, element_id):
    """Ask Chromium's own accessibility tree about the element: role, name, hidden, named content inside."""
    cdp = page.context.new_cdp_session(page)
    try:
        doc = cdp.send("DOM.getDocument", {"depth": 0})
        q = cdp.send("DOM.querySelector", {"nodeId": doc["root"]["nodeId"],
                                           "selector": f'[data-repair-id="{element_id}"]'})
        if not q.get("nodeId"):
            return None
        node = cdp.send("Accessibility.getPartialAXTree", {"nodeId": q["nodeId"], "fetchRelatives": False})["nodes"][0]
        sub = cdp.send("Accessibility.queryAXTree", {"nodeId": q["nodeId"]}).get("nodes", [])
        named = [n for n in sub if not n.get("ignored") and (n.get("name") or {}).get("value", "").strip()]
        interactive = [n for n in sub if not n.get("ignored") and (n.get("role") or {}).get("value") in INTERACTIVE_ROLES]
        return {
            "role": (node.get("role") or {}).get("value"),
            "name": ((node.get("name") or {}).get("value") or "").strip(),
            "ignored": bool(node.get("ignored")),
            "named_nodes": len(named),
            "interactive_nodes": len(interactive),
        }
    finally:
        cdp.detach()


def crop(page, info, path):
    """Screenshot of the element (8 px around it), clipped to the visible window. None if not visible."""
    if not info or not info["visible"]:
        return None
    vw, vh = ax.VIEWPORT["width"], ax.VIEWPORT["height"]
    x0, y0 = max(0, info["x"] - 8), max(0, info["y"] - 8)
    x1, y1 = min(vw, info["x"] + info["w"] + 8), min(vh, info["y"] + info["h"] + 8)
    if x1 - x0 < 2 or y1 - y0 < 2:
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(path), clip={"x": x0, "y": y0, "width": x1 - x0, "height": y1 - y0},
                    type="jpeg", quality=85, timeout=30_000)
    return path


def look(browser, html_path, element_id, htmlcs_source, shot_path):
    """Open one saved copy offline and collect everything about the marked element."""
    context, page = rp.open_offline(browser, html_path)
    try:
        info = page.evaluate(ELEMENT_INFO, element_id)
        if info is None:
            return {"found": False}
        time.sleep(0.3)  # let the scroll settle before the screenshot
        shot = crop(page, info, shot_path)
        acc = ax_node(page, element_id)
        page.evaluate(htmlcs_source)
        htmlcs = page.evaluate(HTMLCS_RUN, element_id)
        return {"found": True, "info": info, "ax": acc, "htmlcs": htmlcs,
                "shot": ax.project_relative(shot) if shot else None}
    finally:
        context.close()


def image_diff(a_path, b_path):
    """Share of pixels that changed between two crops, or None if they cannot be compared."""
    from PIL import Image, ImageChops
    a, b = Image.open(a_path).convert("RGB"), Image.open(b_path).convert("RGB")
    if a.size != b.size:
        return None
    diff = ImageChops.difference(a, b).convert("L").point(lambda v: 255 if v > PIXEL_DIFF else 0)
    changed = diff.histogram()[255]
    return changed / (a.size[0] * a.size[1])


def norm(text):
    return re.sub(r"\s+", " ", (text or "")).strip()


def criterion_code(wcag):
    """'1.4.3;4.1.2' -> {'1_4_3', '4_1_2'} (HTML_CodeSniffer writes criteria like Principle1.Guideline1_4.1_4_3)."""
    return {c.strip().replace(".", "_") for c in str(wcag).split(";") if c.strip()}


# ---------------------------------------------------------------- the checks

def judge(att, before, after):
    """Compare before/after and return (label, reasons, measurements)."""
    rule = att["rule_id"]
    reasons = []
    bi, ai = before["info"], after["info"]
    ba, aa = before["ax"] or {}, after["ax"] or {}
    m = {"name_before": ba.get("name", ""), "name_after": aa.get("name", ""),
         "role_before": ba.get("role"), "role_after": aa.get("role"),
         "ignored_before": ba.get("ignored"), "ignored_after": aa.get("ignored"),
         "named_nodes_before": ba.get("named_nodes"), "named_nodes_after": aa.get("named_nodes"),
         "focusable_before": bi["focusable_count"], "focusable_after": ai["focusable_count"],
         "w_before": round(bi["w"]), "h_before": round(bi["h"]), "w_after": round(ai["w"]), "h_after": round(ai["h"]),
         "htmlcs_before": ";".join(sorted(before["htmlcs"] or [])), "htmlcs_after": ";".join(sorted(after["htmlcs"] or []))}

    # 0. axe-core itself saw a new problem (Step 5 verdict)
    if att["verdict"] == "fixed_but_new_issue":
        reasons.append("new_axe_issue")

    # 1. Accessibility tree: name
    name_a, name_b = norm(aa.get("name")).lower(), norm(ba.get("name")).lower()
    if rule in NAME_RULES and not aa.get("ignored"):
        if not name_a:
            reasons.append("name_missing")
        elif name_a != name_b and (GENERIC_NAME_RE.match(name_a.strip(" .:-_")) or FILE_NAME_RE.search(name_a)):
            reasons.append("name_meaningless")
    # 1b. hidden from screen readers
    became_hidden = (aa.get("ignored") and not ba.get("ignored")) or (ai["aria_hidden_ancestor"] and not bi["aria_hidden_ancestor"])
    lost_content = (ba.get("named_nodes") or 0) > 0 and (aa.get("named_nodes") or 0) == 0
    if became_hidden or lost_content:
        small_image = (ai["img_area"] is not None and ai["img_area"] <= SMALL_ICON_AREA and bi["focusable_count"] == 0)
        if not small_image:
            reasons.append("content_hidden")
    if (aa.get("interactive_nodes") or 0) < (ba.get("interactive_nodes") or 0) and rule not in FOCUS_MAY_DROP:
        reasons.append("control_removed")

    # 2. Keyboard
    if ai["focusable_count"] < bi["focusable_count"]:
        if not (rule in FOCUS_MAY_DROP and ai["focusable_count"] >= 1 or rule == "aria-hidden-focus"):
            reasons.append("keyboard_access_lost")
    new_interactive = aa.get("role") in INTERACTIVE_ROLES and ba.get("role") not in INTERACTIVE_ROLES
    if new_interactive and not ai["self_focusable"]:
        reasons.append("role_not_keyboard_reachable")

    # 3. Visible text and look
    if norm(ai["text"]) != norm(bi["text"]):
        reasons.append("visible_text_changed")
    size_change = max(abs(ai["w"] - bi["w"]) / max(bi["w"], 1), abs(ai["h"] - bi["h"]) / max(bi["h"], 1)) \
        if bi["visible"] else 0.0
    m["size_change"] = round(size_change, 3)
    share = None
    if before.get("shot") and after.get("shot"):
        share = image_diff(ax.PROJECT_ROOT / before["shot"], ax.PROJECT_ROOT / after["shot"])
    m["pixels_changed"] = None if share is None else round(share, 3)
    if bi["visible"] and not ai["visible"]:
        reasons.append("element_disappeared")
    elif rule in VISUAL_RULES:
        if size_change > LAYOUT_CHANGE:
            reasons.append("layout_changed")
    elif size_change > SIZE_CHANGE or (share is not None and share > VISUAL_SHARE):
        reasons.append("looks_different")

    # 4. Second checker (HTML_CodeSniffer = Pa11y's engine)
    hb, ha = Counter(before["htmlcs"] or []), Counter(after["htmlcs"] or [])
    new_codes = sorted((ha - hb).keys())
    m["htmlcs_new"] = ";".join(new_codes)
    if new_codes:
        reasons.append("second_checker_new_error")
    same_sc = [c for c in ha if any(k in c for k in criterion_code(att["wcag_criteria"]))]
    m["htmlcs_same_criterion"] = ";".join(sorted(same_sc))
    if same_sc:
        reasons.append("second_checker_still_fails")

    return ("fails" if reasons else "works"), reasons, m


# ---------------------------------------------------------------- run

def cmd_run(args):
    attempts = load_attempts()
    done = read_log()
    todo = [a for a in attempts if (a["element_id"], a["model"]) not in done][: args.limit or None]
    print(f"{len(attempts)} accepted attempts, {len(done)} already labelled, {len(todo)} to do")
    if not todo:
        return
    htmlcs_source = HTMLCS_PATH.read_text(encoding="utf-8")
    by_element = defaultdict(list)
    for a in todo:
        by_element[a["element_id"]].append(a)
    launch = {"executable_path": os.environ["CHROMIUM_PATH"]} if os.environ.get("CHROMIUM_PATH") else {}
    n = 0
    with sync_playwright() as p:
        browser = p.chromium.launch(**launch)
        for eid, atts in by_element.items():
            t0 = time.time()
            try:
                before = look(browser, CONTROLS_DIR / f"{eid}_control.html", eid, htmlcs_source,
                              SHOTS_DIR / f"{eid}_before.jpg")
            except PlaywrightError as e:
                before = {"found": False, "error": str(e)[:300]}
            for a in atts:
                n += 1
                rec = {"element_id": eid, "model": a["model"], "rule_id": a["rule_id"], "verdict": a["verdict"],
                       "labelled_utc": ax.utc_now()}
                try:
                    after = look(browser, ax.PROJECT_ROOT / a["after"]["repaired_file"], eid, htmlcs_source,
                                 SHOTS_DIR / f"{eid}_{safe_model(a['model'])}_after.jpg")
                except PlaywrightError as e:
                    after = {"found": False, "error": str(e)[:300]}
                if not before.get("found") or not after.get("found"):
                    rec.update({"label": "error", "reasons": ["element_not_found"],
                                "error": before.get("error") or after.get("error")})
                else:
                    label, reasons, meas = judge(a, before, after)
                    rec.update({"label": label, "reasons": reasons, **meas,
                                "shot_before": before["shot"], "shot_after": after["shot"]})
                with open(LABELS_LOG, "a", encoding="utf-8") as f:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                print(f"[{n}/{len(todo)}] {eid} {a['model']:<17} {a['rule_id']:<28} {rec['label']:<6} "
                      f"{','.join(rec['reasons'])}", flush=True)
            print(f"      ({time.time() - t0:.1f} s for {eid})", flush=True)
        browser.close()


# ---------------------------------------------------------------- report

REASON_TEXT = {
    "new_axe_issue": "axe-core found a new problem",
    "name_missing": "no accessible name",
    "name_meaningless": "meaningless name (e.g. 'image', 'icon', a file name)",
    "content_hidden": "content hidden from screen readers",
    "control_removed": "an interactive control disappeared",
    "keyboard_access_lost": "keyboard access lost",
    "role_not_keyboard_reachable": "new interactive role, but not reachable by keyboard",
    "visible_text_changed": "visible text changed",
    "element_disappeared": "element disappeared",
    "layout_changed": "layout changed (contrast fix)",
    "looks_different": "element looks different",
    "second_checker_new_error": "second checker: new error",
    "second_checker_still_fails": "second checker: same criterion still fails",
}


def cmd_report(args):
    import pandas as pd
    log = read_log()
    attempts = {(a["element_id"], a["model"]): a for a in load_attempts()}
    missing = [k for k in attempts if k not in log]
    rows = []
    for key, rec in log.items():
        if key not in attempts:
            continue
        a = attempts[key]
        row = {"element_id": a["element_id"], "model": a["model"], "rule_id": a["rule_id"], "impact": a["impact"],
               "airline_id": a["airline_id"], "page_type": a["page_type"], "verdict": a["verdict"],
               "label": rec["label"], "reasons": ";".join(rec.get("reasons", []))}
        for k in ("name_before", "name_after", "role_before", "role_after", "focusable_before", "focusable_after",
                  "size_change", "pixels_changed", "htmlcs_new", "htmlcs_same_criterion", "shot_before", "shot_after"):
            row[k] = rec.get(k)
        rows.append(row)
    df = pd.DataFrame(rows).sort_values(["element_id", "model"])
    df.to_csv(LABELS_CSV, index=False, encoding="utf-8")
    print(f"{len(df)} labelled attempts -> {ax.project_relative(LABELS_CSV)}; not yet labelled: {len(missing)}")

    ok = df[df.label != "error"]
    lines = ["## Do the accepted fixes really work? (Objective 3, Step 6: automatic labels)", "",
             f"Every attempt that axe-core accepted in Step 5 ({len(attempts)} attempts; capture artifacts left out) was checked "
             "again by `src/label_repairs.py`, comparing the control copy with the repaired copy offline: Chromium's accessibility "
             "tree (name, role, hidden), keyboard focus, HTML_CodeSniffer (Pa11y's engine, WCAG2AA errors) on the element, and a "
             "screenshot of the element. Any problem = **fails**.", ""]
    if len(df) - len(ok):
        lines.append(f"- {len(df) - len(ok)} attempts could not be checked (element not found): left out below.")
    lines += ["| model | rule fixed per axe-core (incl. new issue) | works | fails | works % of these | works % of all 578 attempts |",
              "|---|---|---|---|---|---|"]
    for model, g in ok.groupby("model"):
        w = (g.label == "works").sum()
        lines.append(f"| {model} | {len(g)} | {w} | {len(g) - w} | {w / len(g):.0%} | {w / 578:.0%} |")
    w = (ok.label == "works").sum()
    lines += [f"| **all** | {len(ok)} | {w} | {len(ok) - w} | {w / len(ok):.0%} | {w / (3 * 578):.0%} |", "",
              "Why accepted fixes fail (an attempt can have several reasons):", ""]
    reason_counts = Counter(r for rs in ok.reasons.dropna() for r in rs.split(";") if r)
    for r, c in reason_counts.most_common():
        lines.append(f"- {REASON_TEXT.get(r, r)}: {c}")
    lines += ["", "Works share per rule (rules with at least 10 accepted attempts):", "",
              "| rule | accepted | works |", "|---|---|---|"]
    for rule, g in ok.groupby("rule_id"):
        if len(g) >= 10:
            lines.append(f"| {rule} | {len(g)} | {(g.label == 'works').mean():.0%} |")
    lines += ["", "These labels are automatic. How far they agree with a person is measured on 150 attempts "
              "(see 'Human check' below, once done). Chart: `charts/labels_works_per_model.png`.", ""]
    section = "\n".join(lines)
    (RESULTS / "labels_summary.md").write_text(section, encoding="utf-8")
    print(section)

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    models = sorted(ok.model.unique())
    works = [int(((ok.model == m) & (ok.label == "works")).sum()) for m in models]
    fails = [int(((ok.model == m) & (ok.label == "fails")).sum()) for m in models]
    fig, axp = plt.subplots(figsize=(8, 4.3))
    axp.barh(models, works, color="#2E7D32", label="works (passes all checks)")
    axp.barh(models, fails, left=works, color="#E07B39", label="fails a check")
    for i, (w_, f_) in enumerate(zip(works, fails)):
        axp.text(w_ / 2, i, str(w_), va="center", ha="center", color="white", fontsize=10)
        axp.text(w_ + f_ / 2, i, str(f_), va="center", ha="center", color="white", fontsize=10)
    axp.set_xlabel("attempts where axe-core says the rule is fixed (of 578 per model)")
    axp.set_title("Accepted AI fixes: how many really work?")
    axp.legend(loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=2, fontsize=9, frameon=False)
    for s in ("top", "right"):
        axp.spines[s].set_visible(False)
    fig.tight_layout()
    out = RESULTS / "charts" / "labels_works_per_model.png"
    out.parent.mkdir(exist_ok=True)
    fig.savefig(out, dpi=150)
    pd.DataFrame({"model": models, "works": works, "fails": fails}).to_csv(out.with_suffix(".csv"), index=False)
    print(f"chart -> {ax.project_relative(out)}")


# ---------------------------------------------------------------- human check

def b64_image(rel):
    if not rel:
        return ""
    p = ax.PROJECT_ROOT / rel
    if not p.exists():
        return ""
    return "data:image/jpeg;base64," + base64.b64encode(p.read_bytes()).decode()


def short(html_text, n=1200):
    html_text = re.sub(r'data:[\w.+/-]+;base64,[A-Za-z0-9+/=]+', 'data:…', html_text or "")
    html_text = re.sub(r'="([^"]{100})[^"]+"', r'="\1…"', html_text)  # very long attribute values (SVG paths)
    return html_text if len(html_text) <= n else html_text[:n] + " …"


def what_changed(before, after):
    """Short 'removed / added' text, like the demo shows (whitespace ignored)."""
    import difflib
    a = re.findall(r"<[^>]*>|[^<]+", re.sub(r"\s+", " ", short(before, 100000)))
    b = re.findall(r"<[^>]*>|[^<]+", re.sub(r"\s+", " ", short(after, 100000)))
    rem, add = [], []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op != "equal":
            rem.append("".join(a[i1:i2]).strip()); add.append("".join(b[j1:j2]).strip())
    if not any(rem + add):
        return "(no tags or words)", "only spaces / line breaks between tags"
    cut = lambda parts: (" … ".join(p for p in parts if p) or "(nothing)")[:500]
    return cut(rem), cut(add)


def cmd_sample(args):
    """150 attempts for a person to judge: 50 per model, half auto-'works', half auto-'fails' where possible."""
    import html as h
    import pandas as pd
    df = pd.read_csv(LABELS_CSV)
    df = df[df.label.isin(["works", "fails"])]
    rng = random.Random(42)
    picked = []
    for model, g in df.groupby("model"):
        per = args.n // 3
        fails = g[g.label == "fails"].sample(frac=1, random_state=42)
        works = g[g.label == "works"].sample(frac=1, random_state=42)
        k = min(per // 2, len(fails))
        picked.append(pd.concat([fails.head(k), works.head(per - k)]))
    sample = pd.concat(picked).sample(frac=1, random_state=7)       # shuffled, so labels are not in blocks
    sample = sample.assign(sample_no=range(1, len(sample) + 1))
    sample[["sample_no", "element_id", "model", "rule_id", "label"]].rename(columns={"label": "auto_label"}) \
        .to_csv(HUMAN_SAMPLE_CSV, index=False)

    attempts = {(a["element_id"], a["model"]): a for a in load_attempts()}
    sel = {r["element_id"]: r for r in csv.DictReader(open(RESULTS / "repairs_full_selection.csv", encoding="utf-8"))}
    cards = []
    for _, r in sample.iterrows():
        a = attempts[(r.element_id, r.model)]
        s = sel[r.element_id]
        orig = a["prompt"].split("Failing HTML:\n", 1)[-1].split("\n\nReturn ONLY", 1)[0]
        removed, added = what_changed(orig, a["fixed_html"])
        cards.append(f"""
<section class="card" data-key="{r.sample_no}">
  <h2>#{r.sample_no} &nbsp;<span class="rule">{h.escape(r.rule_id)}</span> <small>(WCAG {h.escape(str(s['wcag_criteria']))})</small></h2>
  <p class="help">{h.escape(s['rule_help'])}. <i>Why it failed:</i> {h.escape(s['failure_summary'][:300])}</p>
  <div class="cols">
    <div><b>Before</b><br>{'<img src="' + b64_image(r.shot_before) + '">' if isinstance(r.shot_before, str) else '<i>(not visible on screen)</i>'}
      <pre>{h.escape(short(orig))}</pre>
      <p>Screen reader name: <q>{h.escape(str(r.name_before if isinstance(r.name_before, str) else ''))}</q> &middot; role: {h.escape(str(r.role_before))}</p></div>
    <div><b>After the AI fix</b><br>{'<img src="' + b64_image(r.shot_after) + '">' if isinstance(r.shot_after, str) else '<i>(not visible on screen)</i>'}
      <pre>{h.escape(short(a['fixed_html']))}</pre>
      <p>Screen reader name: <q>{h.escape(str(r.name_after if isinstance(r.name_after, str) else ''))}</q> &middot; role: {h.escape(str(r.role_after))}</p></div>
  </div>
  <p class="chg"><b>What changed</b> &mdash; removed: <code>{h.escape(removed)}</code><br>added: <code>{h.escape(added)}</code></p>
  <p class="q">Would this fix really help a screen-reader or keyboard user, without breaking anything for others?</p>
  <label><input type="radio" name="l{r.sample_no}" value="works"> Works</label>
  <label><input type="radio" name="l{r.sample_no}" value="fails"> Fails</label>
  <input class="note" name="n{r.sample_no}" placeholder="optional note (why?)">
</section>""")
    page = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Human check of AI fixes</title>
<style>
body{{font-family:Segoe UI,Arial,sans-serif;max-width:1100px;margin:auto;padding:16px;background:#fafafa;color:#1b1b2f}}
.top{{position:sticky;top:0;background:#1e2761;color:#fff;padding:10px 14px;border-radius:6px;z-index:2;display:flex;gap:16px;align-items:center}}
.top button{{font-size:15px;padding:6px 14px}}
.card{{background:#fff;border:1px solid #ddd;border-radius:6px;padding:12px 16px;margin:14px 0}}
.card.done{{border-left:6px solid #2e7d32}} .rule{{color:#c0392b}} .help{{color:#555;font-size:14px}}
.cols{{display:grid;grid-template-columns:1fr 1fr;gap:16px}} pre{{white-space:pre-wrap;word-break:break-all;background:#f3f3f3;padding:6px;font-size:12px;max-height:220px;overflow:auto}}
img{{max-width:100%;max-height:160px;border:1px dashed #999;margin:4px 0}} .q{{font-weight:600}}
label{{margin-right:18px;font-size:16px}} .chg{{background:#fbe5d6;padding:6px 8px;font-size:14px}} .chg code{{word-break:break-all}} .note{{width:50%}}
</style></head><body>
<div class="top"><b>Human check: {len(sample)} AI fixes</b><span id="count"></span>
<button onclick="dl()">Download human_labels.csv</button></div>
<p>For each fix, look at the HTML, the screenshots and the screen-reader name, then choose <b>Works</b> or <b>Fails</b>.
Judge as an accessibility tester: <b>Fails</b> if the fix does not really help a disabled user (meaningless or wrong text,
hides real content, breaks keyboard use, changes what sighted users see, or just silences the checker). Your answers are
kept in this browser while you work. When finished, click <b>Download</b> and put the file in <code>data/results/</code>.</p>
{''.join(cards)}
<script>
const KEY='human_labels_v1';
let st={{}}; try{{st=JSON.parse(localStorage.getItem(KEY)||'{{}}')}}catch(e){{}}
function save(){{try{{localStorage.setItem(KEY,JSON.stringify(st))}}catch(e){{}} upd()}}
function upd(){{let n=0;document.querySelectorAll('.card').forEach(c=>{{const k=c.dataset.key;const d=st[k]&&st[k].label;c.classList.toggle('done',!!d);if(d)n++}});
document.getElementById('count').textContent=n+' of {len(sample)} done'}}
document.querySelectorAll('.card').forEach(c=>{{const k=c.dataset.key;const s=st[k]||{{}};
 c.querySelectorAll('input[type=radio]').forEach(r=>{{if(r.value===s.label)r.checked=true;r.onchange=()=>{{st[k]={{...(st[k]||{{}}),label:r.value}};save()}}}});
 const n=c.querySelector('.note');n.value=s.note||'';n.oninput=()=>{{st[k]={{...(st[k]||{{}}),note:n.value}};save()}}}});
function dl(){{let rows=['sample_no,human_label,note'];Object.keys(st).sort((a,b)=>a-b).forEach(k=>{{
 rows.push(k+','+(st[k].label||'')+',"'+(st[k].note||'').replace(/"/g,'""')+'"')}});
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([rows.join('\\n')],{{type:'text/csv'}}));
 a.download='human_labels.csv';a.click()}}
upd();
</script></body></html>"""
    LABELS_DIR.mkdir(parents=True, exist_ok=True)
    HUMAN_HTML.write_text(page, encoding="utf-8")
    print(f"{len(sample)} attempts sampled -> {ax.project_relative(HUMAN_SAMPLE_CSV)}")
    print(f"open {ax.project_relative(HUMAN_HTML)} in Chrome, label all, click Download, "
          f"save as {ax.project_relative(HUMAN_LABELS_CSV)}")


def cmd_agreement(args):
    """Agreement between a reviewer's labels and the automatic labels (Cohen's kappa).
    --rater human (default): labels typed by a person on the human-check page (human_labels.csv).
    Another rater name reads <rater>_labels.csv, so a second reviewer can be compared the same way."""
    import pandas as pd
    from sklearn.metrics import cohen_kappa_score, confusion_matrix
    path = RESULTS / (args.labels or ("human_labels.csv" if args.rater == "human" else f"{args.rater}_labels.csv"))
    who = "A person" if args.rater == "human" else f"Reviewer '{args.rater}'"
    s = pd.read_csv(HUMAN_SAMPLE_CSV)
    hl = pd.read_csv(path)
    d = s.merge(hl, on="sample_no")
    d = d[d.human_label.isin(["works", "fails"])].rename(columns={"human_label": "review_label"})
    if d.empty:
        sys.exit(f"no labels in {path.name} yet")
    kappa = cohen_kappa_score(d.review_label, d.auto_label)
    agree = (d.review_label == d.auto_label).mean()
    cm = confusion_matrix(d.review_label, d.auto_label, labels=["works", "fails"])
    scale = ('almost perfect' if kappa > .8 else 'substantial' if kappa > .6 else 'moderate' if kappa > .4
             else 'fair' if kappa > .2 else 'slight' if kappa > 0 else 'no better than chance')
    lines = [f"## Review of the automatic labels ({args.rater})", "",
             f"{who} labelled {len(d)} accepted fixes from `human_sample.csv` (a third per model, half of them automatically "
             "'fails', shuffled) on the review page, without seeing the automatic label or the Step 5 verdict.", "",
             f"- Agreement: **{agree:.0%}**; Cohen's kappa: **{kappa:.2f}** ({scale} agreement, Landis & Koch scale).", "",
             "| | automatic: works | automatic: fails |", "|---|---|---|",
             f"| **reviewer: works** | {cm[0][0]} | {cm[0][1]} |", f"| **reviewer: fails** | {cm[1][0]} | {cm[1][1]} |", ""]
    rf = d[d.review_label == "fails"]
    if len(rf):
        lines.append(f"- Of the fixes the reviewer judged 'fails', the automatic checks caught {(rf.auto_label == 'fails').mean():.0%} (recall).")
    af = d[d.auto_label == "fails"]
    if len(af):
        lines.append(f"- Of the fixes the automatic checks called 'fails', the reviewer agreed for {(af.review_label == 'fails').mean():.0%} (precision).")
    for m, g in d.groupby("model"):
        lines.append(f"- {m}: agreement {(g.review_label == g.auto_label).mean():.0%}")
    lines.append("")
    text = "\n".join(lines)
    (RESULTS / f"{args.rater}_agreement.md").write_text(text, encoding="utf-8")
    d.to_csv(RESULTS / f"{args.rater}_vs_auto.csv", index=False)
    print(text)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run"); r.add_argument("--limit", type=int, default=0)
    sub.add_parser("report")
    s = sub.add_parser("sample"); s.add_argument("--n", type=int, default=150)
    g = sub.add_parser("agreement")
    g.add_argument("--rater", default="human", help="name of the rater (default human); labels file <rater>_labels.csv")
    g.add_argument("--labels", default="", help="CSV file in data/results (default depends on --rater)")
    args = ap.parse_args()
    {"run": cmd_run, "report": cmd_report, "sample": cmd_sample, "agreement": cmd_agreement}[args.cmd](args)


if __name__ == "__main__":
    main()
