// dashboard/static/app.js - the React page of the dashboard (no build step: React + htm from static/vendor/).
// All data comes from the FastAPI server in dashboard/app.py.
const { useState, useEffect, useMemo } = React;
const html = htm.bind(React.createElement);

const get = (url) => fetch(url).then((r) => r.json());
const pct = (x) => (x == null ? "–" : Math.round(x * 100) + "%");
const short = (m) => (m || "").replace("qwen2.5-coder:7b", "Qwen 2.5 Coder 7B").replace("llama3.1:8b", "Llama 3.1 8B").replace("gemma2:9b", "Gemma 2 9B");

function Pill({ v }) {
  const cls = v === "works" ? "works" : v === "fails" ? "fails" : "nc";
  return html`<span class=${"pill " + cls}>${v || "not checked"}</span>`;
}

// ------------------------------------------------------------ Overview
function Overview({ o }) {
  if (!o) return html`<p>Loading…</p>`;
  const a = o.audit || {};
  const models = o.models || [];
  const tot = models.reduce((s, m) => ({ attempts: s.attempts + m.attempts, accepted: s.accepted + m.accepted, works: s.works + m.works }), { attempts: 0, accepted: 0, works: 0 });
  const chart = (n, alt) => (o.charts || []).includes(n) ? html`<figure style=${{ margin: 0 }}><img class="chart" src=${"/charts/" + n} alt=${alt} /><figcaption class="note">${alt}</figcaption></figure>` : null;
  return html`
    <h2>Objective 1 – Audit of airline websites</h2>
    <div class="cards">
      <div class="card"><div class="big">${a.airlines ?? "–"}</div><div class="lbl">airlines (5 regions)</div></div>
      <div class="card"><div class="big">${a.pages ?? "–"}</div><div class="lbl">pages checked (home, check-in, assistance)</div></div>
      <div class="card"><div class="big">${a.pages ? pct(a.pages_failing / a.pages) : "–"}</div><div class="lbl">pages fail at least one WCAG rule (${a.pages_failing} of ${a.pages})</div></div>
      <div class="card"><div class="big">${a.elements ?? "–"}</div><div class="lbl">failing HTML elements (${a.rules} rules)</div></div>
    </div>
    <div class="grid2" style=${{ marginTop: "14px" }}>
      ${chart("top10_violation_types.png", "Figure: the 10 most common failing rules")}
      ${chart("violations_by_region.png", "Figure: failing elements per page, by region")}
    </div>
    <h2>Objective 2 – AI repair (3 local models)</h2>
    <div class="cards">
      <div class="card"><div class="big">${tot.attempts}</div><div class="lbl">repair attempts (578 elements × 3 models)</div></div>
      <div class="card"><div class="big">${tot.accepted}</div><div class="lbl">accepted by axe-core (${pct(tot.accepted / tot.attempts)})</div></div>
      <div class="card"><div class="big">${tot.works}</div><div class="lbl">really work after all extra checks (${pct(tot.works / tot.attempts)})</div></div>
      ${o.human ? html`<div class="card"><div class="big">${o.human.kappa.toFixed(2)}</div><div class="lbl">Cohen's kappa, person vs automatic labels (${o.human.n} fixes, ${pct(o.human.agreement)} agree)</div></div>` : null}
    </div>
    <table style=${{ marginTop: "12px" }}>
      <caption class="note" style=${{ textAlign: "left", padding: "4px 0" }}>Per model: what happened to the 578 attempts</caption>
      <thead><tr><th scope="col">Model</th><th scope="col">Accepted by axe-core</th><th scope="col">Accepted + new problem</th><th scope="col">Not fixed</th><th scope="col">Invalid answer</th><th scope="col">Really works</th><th scope="col">Works share</th></tr></thead>
      <tbody>${models.map((m) => html`<tr key=${m.model}><th scope="row">${short(m.model)}</th><td>${m.accepted}</td><td>${m.new_issue}</td><td>${m.not_fixed}</td><td>${m.invalid}</td><td>${m.works}</td>
        <td><div class="bar" role="img" aria-label=${pct(m.works / m.attempts) + " works"}><span style=${{ width: pct(m.works / m.attempts) }}></span></div> ${pct(m.works / m.attempts)}</td></tr>`)}</tbody>
    </table>
    <div class="grid2" style=${{ marginTop: "14px" }}>
      ${chart("repair_fix_rate_per_model.png", "Figure: fixes accepted by axe-core, per model")}
      ${chart("labels_works_per_model.png", "Figure: accepted fixes that really work, per model")}
    </div>`;
}

// ------------------------------------------------------------ Airlines
function SortTable({ rows, cols, initial }) {
  const [sort, setSort] = useState(initial);
  const sorted = useMemo(() => {
    const [k, dir] = sort;
    return [...rows].sort((a, b) => ((a[k] ?? -1) > (b[k] ?? -1) ? 1 : -1) * dir);
  }, [rows, sort]);
  return html`<div class="scroll"><table>
    <thead><tr>${cols.map(([k, label]) => html`<th scope="col" key=${k} aria-sort=${sort[0] === k ? (sort[1] > 0 ? "ascending" : "descending") : "none"}>
      <button onClick=${() => setSort([k, sort[0] === k ? -sort[1] : -1])}>${label}${sort[0] === k ? (sort[1] > 0 ? " ▲" : " ▼") : ""}</button></th>`)}</tr></thead>
    <tbody>${sorted.map((r, i) => html`<tr key=${i}>${cols.map(([k]) => html`<td key=${k}>${r[k] ?? "–"}</td>`)}</tr>`)}</tbody>
  </table></div>`;
}

function Airlines() {
  const [rows, setRows] = useState([]);
  const [rules, setRules] = useState([]);
  useEffect(() => { get("/api/airlines").then(setRows); get("/api/rules").then(setRules); }, []);
  return html`
    <h2>Airlines</h2>
    <p class="note">Saved copies of each airline's pages, checked offline with axe-core (WCAG 2.0/2.1 A + AA). Click a column title to sort.</p>
    <${SortTable} rows=${rows} initial=${["elements_per_page", -1]} cols=${[["airline", "Airline"], ["region", "Region"], ["pages_scanned", "Pages"],
      ["elements_failed", "Failing elements"], ["elements_per_page", "Per page"], ["rules_failed_distinct", "Rules failed"], ["critical", "Critical"], ["access_result", "Automated access"]]} />
    <h2>Rules: audit and repair</h2>
    <${SortTable} rows=${rules} initial=${["pages", -1]} cols=${[["rule_id", "Rule"], ["help", "What it means"], ["impact", "Impact"], ["pages", "Pages"], ["elements", "Elements"],
      ["attempts", "Repair attempts"], ["accepted", "Accepted"], ["works", "Really work"]]} />`;
}

// ------------------------------------------------------------ AI fixes
function Fixes() {
  const [rows, setRows] = useState([]);
  const [f, setF] = useState({ model: "", rule: "", final: "", sort: "risk" });
  const [sel, setSel] = useState(null);
  const [detail, setDetail] = useState(null);
  useEffect(() => { get("/api/fixes").then(setRows); }, []);
  useEffect(() => { if (sel) get(`/api/fixes/${sel[0]}/${encodeURIComponent(sel[1])}`).then(setDetail); }, [sel]);
  const models = [...new Set(rows.map((r) => r.model))].sort();
  const rules = [...new Set(rows.map((r) => r.rule_id))].sort();
  const shown = rows.filter((r) => (!f.model || r.model === f.model) && (!f.rule || r.rule_id === f.rule) && (!f.final || r.final === f.final))
    .sort((a, b) => f.sort === "risk" ? (b.risk ?? 0) - (a.risk ?? 0) : a.element_id.localeCompare(b.element_id));
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const shotName = (p) => (p ? p.split("/").pop() : null);
  return html`
    <h2>AI fixes (${shown.length} of ${rows.length})</h2>
    <p class="note">Every repair attempt. <b>Risk</b> = the predictor's chance that the attempt fails, from a model that never saw that airline. Select a row for details.</p>
    <div class="filters">
      <label>Model<select value=${f.model} onChange=${set("model")}><option value="">all</option>${models.map((m) => html`<option key=${m} value=${m}>${short(m)}</option>`)}</select></label>
      <label>Rule<select value=${f.rule} onChange=${set("rule")}><option value="">all</option>${rules.map((m) => html`<option key=${m}>${m}</option>`)}</select></label>
      <label>Result<select value=${f.final} onChange=${set("final")}><option value="">all</option><option value="works">works</option><option value="fails">fails</option></select></label>
      <label>Order<select value=${f.sort} onChange=${set("sort")}><option value="risk">highest risk first</option><option value="id">element id</option></select></label>
    </div>
    <div class="scroll"><table>
      <thead><tr><th scope="col">Element</th><th scope="col">Model</th><th scope="col">Rule</th><th scope="col">Airline / page</th><th scope="col">axe-core verdict</th><th scope="col">Result</th><th scope="col">Why it fails</th><th scope="col">Risk</th></tr></thead>
      <tbody>${shown.slice(0, 400).map((r) => html`<tr key=${r.element_id + r.model} class="click" tabindex="0"
          onClick=${() => setSel([r.element_id, r.model])} onKeyDown=${(e) => (e.key === "Enter" || e.key === " ") && setSel([r.element_id, r.model])}>
        <td>${r.element_id}</td><td>${short(r.model)}</td><td>${r.rule_id}</td><td>${r.airline_id} / ${r.page_type}</td><td>${r.verdict}</td>
        <td><${Pill} v=${r.final} /></td><td class="note">${r.verdict === "not_fixed" ? "axe-core: rule still fails" : r.verdict === "invalid_output" ? "answer was not one HTML element" : (r.reasons || "").replaceAll(";", ", ")}</td>
        <td>${r.risk == null ? "–" : html`<div class="bar" role="img" aria-label=${pct(r.risk) + " risk"}><span style=${{ width: pct(r.risk) }}></span></div>${pct(r.risk)}`}</td></tr>`)}</tbody>
    </table></div>
    ${shown.length > 400 ? html`<p class="note">Showing the first 400; use the filters to narrow down.</p>` : null}
    ${detail && html`<section class="detail" aria-live="polite">
      <h2 style=${{ marginTop: 0 }}>${detail.element_id} · ${short(detail.model)} · ${detail.rule_id} (WCAG ${detail.wcag}) <${Pill} v=${detail.row && detail.row.final} /></h2>
      <p class="note">${detail.airline_id} / ${detail.page_type} · axe-core verdict: <b>${detail.verdict}</b>${detail.row && detail.row.risk != null ? html` · predicted risk: <b>${pct(detail.row.risk)}</b>` : null} · model answered in ${detail.llm_seconds} s</p>
      <div class="grid2">
        <div><b>Before (failing HTML)</b>${detail.checks && detail.checks.shot_before ? html`<br/><img class="shot" alt="Element before the fix" src=${"/shots/" + shotName(detail.checks.shot_before)} />` : null}<pre>${detail.before_html}</pre>
          ${detail.checks ? html`<p class="note">Screen reader name: “${detail.checks.name_before || ""}” · role: ${detail.checks.role_before}</p>` : null}</div>
        <div><b>After the AI fix</b>${detail.checks && detail.checks.shot_after ? html`<br/><img class="shot" alt="Element after the fix" src=${"/shots/" + shotName(detail.checks.shot_after)} />` : null}<pre>${detail.after_html || "(no valid answer)"}</pre>
          ${detail.checks ? html`<p class="note">Screen reader name: “${detail.checks.name_after || ""}” · role: ${detail.checks.role_after}</p>` : null}</div>
      </div>
      ${detail.checks ? html`<p><b>Extra checks:</b> ${detail.checks.reasons ? detail.checks.reasons.replaceAll(";", ", ") : "all passed"}
        · keyboard stops ${detail.checks.focusable_before} → ${detail.checks.focusable_after}
        · size change ${pct(detail.checks.size_change)}${detail.checks.pixels_changed != null ? " · pixels changed " + pct(detail.checks.pixels_changed) : ""}</p>` : null}
      ${detail.flags ? html`<p class="note">Step 5 review flags: ${Object.entries(detail.flags).filter(([, v]) => v).map(([k]) => k).join(", ") || "none"}</p>` : null}
    </section>`}`;
}

// ------------------------------------------------------------ Predictor
function Predictor({ o }) {
  const [form, setForm] = useState({ rule_id: "image-alt", model: "qwen2.5-coder:7b", impact: "critical", page_type: "assistance", region: "Middle East/Oceania", wcag_criteria: "1.1.1",
    before_html: '<img src="data:removed-1" class="open-icon">', after_html: '<img src="data:removed-1" class="open-icon" alt="Image description">' });
  const [res, setRes] = useState(null);
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const run = () => fetch("/api/predict", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(form) })
    .then((r) => r.json()).then(setRes);
  const m = (o && o.predictor) || [];
  const chart = (n, alt) => (o && (o.charts || []).includes(n)) ? html`<figure style=${{ margin: 0 }}><img class="chart" src=${"/charts/" + n} alt=${alt} /><figcaption class="note">${alt}</figcaption></figure>` : null;
  return html`
    <h2>Objective 3 – Which AI fixes will fail?</h2>
    <p class="note">Trained on all attempts (works = accepted by axe-core and passed every extra check). 5-fold cross-validation grouped by airline: each score comes from a model that never saw that airline. Metrics are for the class "fails".</p>
    <table><thead><tr><th scope="col">Features</th><th scope="col">Model</th><th scope="col">Precision</th><th scope="col">Recall</th><th scope="col">F1</th><th scope="col">ROC-AUC</th></tr></thead>
      <tbody>${m.map((r, i) => html`<tr key=${i}><td>${r.feature_set}</td><th scope="row">${r.model}</th><td>${r.precision.toFixed(2)}</td><td>${r.recall.toFixed(2)}</td><td>${r.f1.toFixed(2)}</td><td>${r.roc_auc.toFixed(2)}</td></tr>`)}</tbody></table>
    <div class="grid2" style=${{ marginTop: "14px" }}>
      ${chart("predictor_review_curve.png", "Figure: review the riskiest fixes first – how many failures are found")}
      ${chart("predictor_shap.png", "Figure: what drives the predicted risk (SHAP)")}
    </div>
    <h2>Try it: score a new fix</h2>
    <div class="card">
      <div class="filters">
        <label>Rule<input value=${form.rule_id} onInput=${set("rule_id")} /></label>
        <label>WCAG<input value=${form.wcag_criteria} onInput=${set("wcag_criteria")} size="6" /></label>
        <label>Model<select value=${form.model} onChange=${set("model")}><option>qwen2.5-coder:7b</option><option>llama3.1:8b</option><option>gemma2:9b</option></select></label>
        <label>Impact<select value=${form.impact} onChange=${set("impact")}><option>critical</option><option>serious</option><option>moderate</option><option>minor</option></select></label>
        <label>Page<select value=${form.page_type} onChange=${set("page_type")}><option>home</option><option>checkin</option><option>assistance</option></select></label>
        <label>Region<select value=${form.region} onChange=${set("region")}><option>India</option><option>Japan/Asia</option><option>Europe</option><option>North America</option><option>Middle East/Oceania</option></select></label>
      </div>
      <div class="grid2">
        <label>Failing HTML (before)<textarea rows="4" value=${form.before_html} onInput=${set("before_html")}></textarea></label>
        <label>AI fix (after)<textarea rows="4" value=${form.after_html} onInput=${set("after_html")}></textarea></label>
      </div>
      <p><button class="primary" onClick=${run}>Predict risk</button></p>
      ${res && (res.detail ? html`<p>${res.detail}</p>` : html`<div aria-live="polite"><span class="risk" style=${{ color: res.risk >= 0.5 ? "var(--bad)" : "var(--ok)" }}>${pct(res.risk)}</span> risk of failing – <b>${res.advice}</b>
        <p class="note">Review flags: ${Object.entries(res.flags).filter(([, v]) => v).map(([k]) => k).join(", ") || "none"} · attributes added ${res.attributes_added}, removed ${res.attributes_removed}</p></div>`)}
    </div>`;
}

// ------------------------------------------------------------ App
function App() {
  const tabs = ["Overview", "Airlines", "AI fixes", "Predictor"];
  const [tab, setTab] = useState(0);
  const [o, setO] = useState(null);
  useEffect(() => { get("/api/overview").then(setO); }, []);
  const key = (e) => { if (e.key === "ArrowRight") setTab((tab + 1) % tabs.length); if (e.key === "ArrowLeft") setTab((tab + tabs.length - 1) % tabs.length); };
  return html`
    <header><h1>Airline websites: accessibility audit and AI repair</h1>
      <p>29 airlines · WCAG 2.1 AA · 3 local LLMs · works/fails checks · failure predictor (Objective 3 dashboard)</p></header>
    <nav role="tablist" aria-label="Sections" onKeyDown=${key}>${tabs.map((t, i) => html`<button key=${t} role="tab" id=${"tab" + i} aria-selected=${tab === i} aria-controls="panel" tabindex=${tab === i ? 0 : -1} onClick=${() => setTab(i)}>${t}</button>`)}</nav>
    <main id="panel" role="tabpanel" aria-labelledby=${"tab" + tab}>
      ${tab === 0 && html`<${Overview} o=${o} />`}${tab === 1 && html`<${Airlines} />`}${tab === 2 && html`<${Fixes} />`}${tab === 3 && html`<${Predictor} o=${o} />`}
    </main>`;
}

ReactDOM.createRoot(document.getElementById("root")).render(html`<${App} />`);
