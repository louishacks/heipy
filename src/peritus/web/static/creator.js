// Peritus Skill Creator: writes a community skill file without programming.
//
// Plain ES module, no build step and no dependency. The page (peritus.pages.creator_page)
// has an element #creator with data-lang. The draft lives in this browser (localStorage)
// until the person sends it. Nothing is computed here: POST /community/check validates the
// draft, runs its tests on the server (no model, no network) and returns the YAML file and
// a GitHub link that opens a pull request. Every text is inserted as text, never as HTML.

const LANGS = ["fr", "de", "it", "en"];
const LANG_NAMES = { fr: "Français", de: "Deutsch", it: "Italiano", en: "English" };
const STORE = "peritus.creator.draft";
const API_KEY = "peritus.key";
const CATEGORIES = ["accounting", "biology", "business", "chemistry", "dates", "family", "finance", "health", "household", "housing", "law", "math", "pensions", "physics", "statistics", "work"];
const UNITS = ["CHF", "ratio", "number", "days", "months", "years", "hours", "km", "kg"];
const TYPES = ["number", "integer", "choice", "boolean", "date"];
const STEPS = ["identity", "inputs", "rules", "formulas", "tests", "send"];

const root = document.getElementById("creator");
const state = { lang: root?.dataset.lang || "en", dict: {}, fallback: {}, step: 0, draft: null, report: null, checking: false, timer: null };

// ------------------------------------------------------------------ helpers

function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (v === true) el.setAttribute(k, "");
    else el.setAttribute(k, String(v));
  }
  for (const c of children.flat(Infinity)) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

function t(key, vars) {
  let s = state.dict[key] ?? state.fallback[key] ?? key;
  for (const [k, v] of Object.entries(vars || {})) s = s.replaceAll(`{${k}}`, String(v));
  return s;
}

let uid = 0;
const nextId = (p) => `${p}-${++uid}`;

function storage() {
  try {
    localStorage.getItem("peritus.test");
    return localStorage;
  } catch {
    return { getItem: () => null, setItem: () => {}, removeItem: () => {} };
  }
}
const store = storage();

function announce(message) {
  const el = document.getElementById("status");
  if (!el) return;
  el.textContent = "";
  setTimeout(() => (el.textContent = message), 30);
}

// Numbers as people type them in Switzerland: 1'234.50, 1 234,50, 8,1.
function parseNumber(text) {
  let s = String(text).trim().replace(/[\s'’`]/g, "");
  if (s === "") return null;
  if (s.includes(",") && s.includes(".")) s = s.replaceAll(",", "");
  else if (s.includes(",")) s = s.replace(",", ".");
  if (!/^[-+]?(\d+\.?\d*|\.\d+)$/.test(s)) return NaN;
  return s;
}

// Moves the decimal point of a number written in text (exact: 4.35 % -> 0.0435).
function shift(text, places) {
  const s = parseNumber(text);
  if (s === null || Number.isNaN(s)) return s;
  const neg = s.startsWith("-");
  let [int, frac = ""] = s.replace(/^[-+]/, "").split(".");
  if (places > 0) {
    frac = frac.padEnd(places, "0");
    int += frac.slice(0, places);
    frac = frac.slice(places);
  } else {
    int = int.padStart(-places + 1, "0");
    frac = int.slice(int.length + places) + frac;
    int = int.slice(0, int.length + places);
  }
  int = int.replace(/^0+(?=\d)/, "");
  frac = frac.replace(/0+$/, "");
  return Number(`${neg ? "-" : ""}${int || "0"}${frac ? "." + frac : ""}`);
}

// What a person types for a value of `unit` -> the stored number (ratios typed in %).
function toStored(text, unit) {
  const s = parseNumber(text);
  if (s === null) return null;
  if (Number.isNaN(s)) return text; // left as typed: the check names the problem
  return unit === "ratio" ? shift(s, -2) : Number(s);
}

function toTyped(value, unit) {
  if (value === null || value === undefined || value === "") return "";
  if (typeof value !== "number") return String(value);
  return unit === "ratio" ? String(shift(String(value), 2)) : String(value);
}

function emptyText() {
  return { fr: "", de: "", it: "", en: "" };
}

function newDraft() {
  const today = new Date().toISOString().slice(0, 10);
  const review = new Date(Date.now() + 365 * 864e5).toISOString().slice(0, 10);
  return {
    format: 1,
    name: "",
    version: "0.1.0",
    category: "finance",
    owner: "",
    trust: "community",
    checked_on: today,
    review_by: review,
    title: emptyText(),
    description: emptyText(),
    inputs: [{ name: "amount", type: "number", unit: "CHF", required: true, label: emptyText() }],
    constants: [],
    formulas: [{ name: "result", unit: "CHF", decimals: 2, expression: "", label: emptyText() }],
    tests: [{ name: "", inputs: {}, expect: {} }],
  };
}

function save() {
  store.setItem(STORE, JSON.stringify(state.draft));
  scheduleCheck();
}

function unitOf(name) {
  const d = state.draft;
  const item = [...d.inputs, ...d.constants, ...d.formulas].find((x) => x.name === name);
  return item ? item.unit : null;
}

// ------------------------------------------------------------------ API

function headers() {
  const out = { "Content-Type": "application/json" };
  let key = null;
  try {
    key = sessionStorage.getItem(API_KEY);
  } catch {
    key = null;
  }
  if (key) out.Authorization = `Bearer ${key}`;
  return out;
}

// Drops empty optional values, so the check reports only what is really missing.
function cleaned(draft) {
  const d = JSON.parse(JSON.stringify(draft));
  const drop = (o, keys) => keys.forEach((k) => (o[k] === "" || o[k] === null || o[k] === undefined) && delete o[k]);
  for (const i of d.inputs) {
    drop(i, ["unit", "minimum", "maximum", "default"]);
    if (i.help && LANGS.every((l) => !i.help[l])) delete i.help;
    if (i.type !== "choice") delete i.choices;
  }
  for (const c of d.constants) for (const p of c.periods) drop(p, ["end"]);
  for (const f of d.formulas) drop(f, ["decimals"]);
  for (const c of d.tests) {
    for (const k of Object.keys(c.inputs)) if (c.inputs[k] === null || c.inputs[k] === "") delete c.inputs[k];
    for (const k of Object.keys(c.expect)) if (c.expect[k] === null || c.expect[k] === "") delete c.expect[k];
  }
  return d;
}

async function check() {
  clearTimeout(state.timer);
  state.checking = true;
  renderStatus();
  try {
    const res = await fetch("/community/check", { method: "POST", headers: headers(), body: JSON.stringify({ draft: cleaned(state.draft) }) });
    state.report = res.ok ? await res.json() : { ok: false, errors: [{ where: "", message: `HTTP ${res.status}` }], warnings: [], tests: [] };
  } catch (err) {
    state.report = { ok: false, errors: [{ where: "", message: String(err) }], warnings: [], tests: [] };
  }
  state.checking = false;
  renderStatus();
  if (STEPS[state.step] === "send") renderStep();
}

function scheduleCheck() {
  clearTimeout(state.timer);
  state.timer = setTimeout(check, 900);
}

// ------------------------------------------------------------------ form parts

function textInput(label, value, onchange, attrs = {}) {
  const id = nextId("f");
  return h(
    "div",
    { class: "field" },
    h("label", { for: id }, label),
    attrs.hint ? h("span", { class: "hint", id: `${id}-hint` }, attrs.hint) : null,
    h("input", { id, type: attrs.type || "text", value: value ?? "", inputmode: attrs.inputmode, placeholder: attrs.placeholder, "aria-describedby": attrs.hint ? `${id}-hint` : null, autocomplete: "off", spellcheck: attrs.spellcheck ?? null, oninput: (e) => onchange(e.target.value) }),
  );
}

function selectInput(label, value, options, onchange) {
  const id = nextId("s");
  return h(
    "div",
    { class: "field" },
    h("label", { for: id }, label),
    h("select", { id, onchange: (e) => onchange(e.target.value) }, options.map(([v, text]) => h("option", { value: v, selected: v === value }, text))),
  );
}

function checkInput(label, value, onchange) {
  const id = nextId("c");
  return h("div", { class: "field check" }, h("label", { for: id }, h("input", { id, type: "checkbox", checked: Boolean(value), onchange: (e) => onchange(e.target.checked) }), label));
}

// The same text in the four languages.
function langTexts(label, obj, multiline = false, hint = null) {
  const hintId = hint ? nextId("h") : null;
  // The page's language first; the three others are folded until the person needs them.
  const one = (l) => {
    const id = nextId("l");
    const attrs = { id, lang: l, value: obj[l] ?? "", oninput: (e) => { obj[l] = e.target.value; save(); } };
    return h(
      "div",
      { class: "field" },
      h("label", { for: id }, l.toUpperCase(), h("span", { class: "visually-hidden" }, ` ${LANG_NAMES[l]}`)),
      multiline ? h("textarea", { ...attrs, rows: 3 }, obj[l] ?? "") : h("input", { ...attrs, type: "text" }),
    );
  };
  const others = LANGS.filter((l) => l !== state.lang);
  const filled = others.some((l) => obj[l]);
  return h(
    "fieldset",
    { class: "field type-group langs4", "aria-describedby": hintId },
    h("legend", {}, label),
    hint ? h("p", { class: "hint", id: hintId }, hint) : null,
    one(state.lang),
    h("details", { class: "other-langs", open: filled }, h("summary", {}, t("creator.other_langs")), others.map(one)),
  );
}

function numberInput(label, value, unit, onchange, hint) {
  const suffix = unit === "ratio" ? " (%)" : unit && unit !== "number" ? ` (${unit})` : "";
  return textInput(label + suffix, toTyped(value, unit), (v) => onchange(toStored(v, unit)), { inputmode: "decimal", hint });
}

function removeButton(label, onclick) {
  return h("button", { type: "button", class: "small", onclick }, label);
}

function nameHint() {
  return t("creator.name_hint");
}

function unitOptions() {
  return [["", t("creator.unit_none")], ...UNITS.map((u) => [u, t(`creator.unit.${u}`)])];
}

// ------------------------------------------------------------------ steps

function stepIdentity() {
  const d = state.draft;
  return [
    h(
      "div",
      { class: "fields" },
      textInput(t("creator.slug"), d.name, (v) => { d.name = v.trim(); save(); }, { hint: t("creator.slug_hint"), spellcheck: "false" }),
      selectInput(t("creator.category"), d.category, CATEGORIES.map((c) => [c, t(`category.${c}`)]), (v) => { d.category = v; save(); }),
    ),
    langTexts(t("creator.skill_title"), d.title),
    langTexts(t("creator.description"), d.description, true, t("creator.description_hint")),
  ];
}

function stepInputs() {
  const d = state.draft;
  return [
    h("p", { class: "hint" }, t("creator.inputs_lead")),
    d.inputs.map((inp, i) =>
      h(
        "fieldset",
        { class: "panel item" },
        h("legend", {}, t("creator.input_n", { n: i + 1 })),
        h(
          "div",
          { class: "fields" },
          textInput(t("creator.var_name"), inp.name, (v) => { inp.name = v.trim(); save(); }, { hint: nameHint(), spellcheck: "false" }),
          selectInput(t("creator.type"), inp.type, TYPES.map((x) => [x, t(`creator.type.${x}`)]), (v) => { inp.type = v; if (v === "choice" && !inp.choices) inp.choices = []; save(); renderStep(); }),
          inp.type === "number" || inp.type === "integer" ? selectInput(t("creator.unit"), inp.unit || "", unitOptions(), (v) => { inp.unit = v || undefined; save(); renderStep(); }) : null,
          inp.type === "number" || inp.type === "integer" ? numberInput(t("creator.minimum"), inp.minimum, inp.unit, (v) => { inp.minimum = v; save(); }) : null,
          inp.type === "number" || inp.type === "integer" ? numberInput(t("creator.maximum"), inp.maximum, inp.unit, (v) => { inp.maximum = v; save(); }) : null,
          checkInput(t("creator.required"), inp.required !== false, (v) => { inp.required = v; save(); }),
        ),
        langTexts(t("creator.label"), inp.label),
        inp.type === "choice" ? choicesEditor(inp) : null,
        removeButton(t("creator.remove_input"), () => { d.inputs.splice(i, 1); save(); renderStep(); }),
      ),
    ),
    h("button", { type: "button", onclick: () => { d.inputs.push({ name: "", type: "number", required: true, label: emptyText() }); save(); renderStep(); } }, t("creator.add_input")),
  ];
}

function choicesEditor(inp) {
  inp.choices = inp.choices || [];
  return h(
    "fieldset",
    { class: "field" },
    h("legend", {}, t("creator.choices")),
    h("p", { class: "hint" }, t("creator.choices_hint")),
    inp.choices.map((c, j) =>
      h(
        "div",
        { class: "item-row" },
        h(
          "div",
          { class: "fields" },
          textInput(t("creator.choice_value"), c.value, (v) => { c.value = v.trim(); save(); }, { spellcheck: "false" }),
          numberInput(t("creator.choice_number"), c.number, null, (v) => { c.number = v; save(); }),
        ),
        langTexts(t("creator.label"), c.label),
        removeButton(t("creator.remove"), () => { inp.choices.splice(j, 1); save(); renderStep(); }),
      ),
    ),
    h("button", { type: "button", class: "small", onclick: () => { inp.choices.push({ value: "", number: null, label: emptyText() }); save(); renderStep(); } }, t("creator.add_choice")),
  );
}

function stepRules() {
  const d = state.draft;
  return [
    h("p", { class: "hint" }, t("creator.rules_lead")),
    h(
      "div",
      { class: "fields" },
      textInput(t("creator.checked_on"), d.checked_on, (v) => { d.checked_on = v; save(); }, { type: "date", hint: t("creator.checked_on_hint") }),
      textInput(t("creator.review_by"), d.review_by, (v) => { d.review_by = v; save(); }, { type: "date", hint: t("creator.review_by_hint") }),
    ),
    d.constants.map((c, i) =>
      h(
        "fieldset",
        { class: "panel item" },
        h("legend", {}, t("creator.rule_n", { n: i + 1 })),
        h(
          "div",
          { class: "fields" },
          textInput(t("creator.var_name"), c.name, (v) => { c.name = v.trim(); save(); }, { hint: nameHint(), spellcheck: "false" }),
          selectInput(t("creator.unit"), c.unit || "number", unitOptions().slice(1), (v) => { c.unit = v; save(); renderStep(); }),
        ),
        langTexts(t("creator.label"), c.label),
        c.periods.map((p, j) =>
          h(
            "fieldset",
            { class: "field" },
            h("legend", {}, t("creator.period_n", { n: j + 1 })),
            h(
              "div",
              { class: "fields" },
              numberInput(t("creator.value"), p.value, c.unit, (v) => { p.value = v; save(); }),
              textInput(t("creator.start"), p.start, (v) => { p.start = v; save(); }, { type: "date" }),
              textInput(t("creator.end"), p.end, (v) => { p.end = v || undefined; save(); }, { type: "date", hint: t("creator.end_hint") }),
              textInput(t("creator.source_url"), p.source.url, (v) => { p.source.url = v.trim(); save(); }, { type: "url", hint: t("creator.source_url_hint"), spellcheck: "false" }),
              textInput(t("creator.source_institution"), p.source.institution, (v) => { p.source.institution = v; save(); }),
              textInput(t("creator.source_title"), p.source.title, (v) => { p.source.title = v; save(); }, { hint: t("creator.source_title_hint") }),
            ),
            c.periods.length > 1 ? removeButton(t("creator.remove_period"), () => { c.periods.splice(j, 1); save(); renderStep(); }) : null,
          ),
        ),
        h("div", { class: "actions" },
          h("button", { type: "button", class: "small", onclick: () => { c.periods.push({ start: "", value: null, source: { ...c.periods[c.periods.length - 1].source } }); save(); renderStep(); } }, t("creator.add_period")),
          removeButton(t("creator.remove_rule"), () => { d.constants.splice(i, 1); save(); renderStep(); }),
        ),
      ),
    ),
    h("button", { type: "button", onclick: () => { d.constants.push({ name: "", unit: "ratio", label: emptyText(), periods: [{ start: "", value: null, source: { url: "", institution: "", title: "" } }] }); save(); renderStep(); } }, t("creator.add_rule")),
  ];
}

function stepFormulas() {
  const d = state.draft;
  return [
    h("p", { class: "hint" }, t("creator.formulas_lead")),
    h("p", { class: "hint" }, t("creator.formulas_names"), " ", [...d.inputs.filter((x) => x.type !== "date"), ...d.constants].map((x, i) => [i ? ", " : "", h("code", {}, x.name || "?")])),
    d.formulas.map((f, i) =>
      h(
        "fieldset",
        { class: "panel item" },
        h("legend", {}, t("creator.formula_n", { n: i + 1 })),
        h(
          "div",
          { class: "fields" },
          textInput(t("creator.var_name"), f.name, (v) => { f.name = v.trim(); save(); }, { hint: nameHint(), spellcheck: "false" }),
          selectInput(t("creator.unit"), f.unit || "number", unitOptions().slice(1), (v) => { f.unit = v; save(); }),
          textInput(t("creator.decimals"), f.decimals ?? "", (v) => { const n = parseInt(v, 10); f.decimals = Number.isNaN(n) ? undefined : n; save(); }, { inputmode: "numeric", hint: t("creator.decimals_hint") }),
        ),
        h("div", { class: "fields one" }, textInput(t("creator.expression"), f.expression, (v) => { f.expression = v; save(); }, { hint: t("creator.expression_hint"), spellcheck: "false", placeholder: "amount * rate" })),
        langTexts(t("creator.label"), f.label),
        d.formulas.length > 1 ? removeButton(t("creator.remove_formula"), () => { d.formulas.splice(i, 1); save(); renderStep(); }) : null,
      ),
    ),
    d.formulas.length < 10 ? h("button", { type: "button", onclick: () => { d.formulas.push({ name: "", unit: "CHF", decimals: 2, expression: "", label: emptyText() }); save(); renderStep(); } }, t("creator.add_formula")) : null,
  ];
}

function stepTests() {
  const d = state.draft;
  return [
    h("p", { class: "hint" }, t("creator.tests_lead")),
    d.tests.map((c, i) => {
      const outcome = (state.report?.tests || []).find((o) => o.name === c.name);
      return h(
        "fieldset",
        { class: "panel item" },
        h("legend", {}, t("creator.test_n", { n: i + 1 }), outcome ? h("span", { class: `badge ${outcome.ok ? "ok" : "bad"}` }, outcome.ok ? t("creator.test_ok") : t("creator.test_failed")) : null),
        h("div", { class: "fields one" }, textInput(t("creator.test_name"), c.name, (v) => { c.name = v; save(); }, { placeholder: t("creator.test_name_example") })),
        h("h3", {}, t("creator.test_inputs")),
        h(
          "div",
          { class: "fields" },
          d.inputs.filter((x) => x.name).map((x) =>
            x.type === "choice"
              ? selectInput(x.label[state.lang] || x.name, c.inputs[x.name] ?? "", [["", "—"], ...(x.choices || []).map((o) => [o.value, o.label[state.lang] || o.value])], (v) => { c.inputs[x.name] = v || undefined; save(); })
              : x.type === "boolean"
                ? checkInput(x.label[state.lang] || x.name, c.inputs[x.name], (v) => { c.inputs[x.name] = v; save(); })
                : x.type === "date"
                  ? textInput(x.label[state.lang] || x.name, c.inputs[x.name], (v) => { c.inputs[x.name] = v || undefined; save(); }, { type: "date" })
                  : numberInput(x.label[state.lang] || x.name, c.inputs[x.name], x.unit, (v) => { c.inputs[x.name] = v; save(); }),
          ),
        ),
        h("h3", {}, t("creator.test_expect")),
        h(
          "div",
          { class: "fields" },
          d.formulas.filter((f) => f.name).map((f) => numberInput(f.label[state.lang] || f.name, c.expect[f.name], f.unit, (v) => { c.expect[f.name] = v; save(); })),
        ),
        outcome && !outcome.ok && outcome.error ? h("p", { class: "field-error" }, outcome.error) : null,
        d.tests.length > 1 ? removeButton(t("creator.remove_test"), () => { d.tests.splice(i, 1); save(); renderStep(); }) : null,
      );
    }),
    h("button", { type: "button", onclick: () => { d.tests.push({ name: "", inputs: {}, expect: {} }); save(); renderStep(); } }, t("creator.add_test")),
  ];
}

function problemList(items, cls) {
  return h("ul", { class: cls }, items.map((p) => h("li", {}, p.where ? [h("code", {}, p.where), " "] : null, p.message)));
}

function download(name, text) {
  const url = URL.createObjectURL(new Blob([text], { type: "application/yaml" }));
  const a = h("a", { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function stepSend() {
  const r = state.report;
  if (!r) return [h("p", {}, t("creator.checking"))];
  const p = r.proposal;
  const passed = (r.tests || []).filter((x) => x.ok).length;
  const d = state.draft;
  return [
    h("div", { class: "fields" }, textInput(t("creator.owner"), d.owner, (v) => { d.owner = v.trim().replace(/^@/, ""); save(); scheduleCheck(); }, { hint: t("creator.owner_hint"), spellcheck: "false" })),
    r.ok ? h("p", { class: "notice ok" }, t("creator.ready")) : h("div", { class: "notice error" }, h("p", {}, t("creator.problems", { n: r.errors.length })), problemList(r.errors, "problems")),
    r.warnings && r.warnings.length ? h("div", { class: "notice warn" }, h("p", {}, t("creator.warnings")), problemList(r.warnings, "problems")) : null,
    r.tests && r.tests.length ? h("p", {}, t("creator.tests_summary", { ok: passed, n: r.tests.length })) : null,
    h("h3", {}, t("creator.send_how")),
    h("ol", {}, h("li", {}, t("creator.send1")), h("li", {}, t("creator.send2")), h("li", {}, t("creator.send3"))),
    h(
      "div",
      { class: "actions" },
      r.ok && p && p.new_file_url ? h("a", { class: "button primary", href: p.new_file_url, target: "_blank", rel: "noopener noreferrer" }, t("creator.propose")) : null,
      p ? h("button", { type: "button", onclick: () => download(`${state.draft.name || "skill"}.yaml`, p.yaml) }, t("creator.download")) : null,
      r.ok && p && !p.new_file_url ? h("a", { class: "button", href: p.upload_url, target: "_blank", rel: "noopener noreferrer" }, t("creator.upload")) : null,
    ),
    !r.ok ? h("p", { class: "hint" }, t("creator.fix_first")) : null,
    p ? h("details", {}, h("summary", {}, t("creator.preview", { path: p.path })), h("pre", {}, p.yaml)) : null,
  ];
}

const RENDER = { identity: stepIdentity, inputs: stepInputs, rules: stepRules, formulas: stepFormulas, tests: stepTests, send: stepSend };

// ------------------------------------------------------------------ layout

function renderStatus() {
  const el = document.getElementById("creator-status");
  if (!el) return;
  const r = state.report;
  if (!touched()) {
    el.replaceChildren();
    el.className = "notice status-line";
    el.hidden = true;
    return;
  }
  el.hidden = false;
  el.replaceChildren(
    state.checking ? t("creator.checking") : !r ? "" : r.ok ? t("creator.status_ok", { n: (r.tests || []).length }) : t("creator.status_bad", { n: r.errors.length, ok: (r.tests || []).filter((x) => x.ok).length, total: (r.tests || []).length }),
  );
  el.className = `notice status-line ${r && !state.checking ? (r.ok ? "ok" : "warn") : ""}`;
}

// An untouched draft has nothing to fix yet: no list of problems before the first word.
function touched() {
  const d = state.draft;
  return Boolean(d && (d.name || LANGS.some((l) => d.title[l] || d.description[l]) || state.step > 0));
}

function go(step) {
  state.step = Math.max(0, Math.min(STEPS.length - 1, step));
  renderStep();
  if (STEPS[state.step] === "send") check();
  document.getElementById("creator-step-title")?.focus();
}

function renderStep() {
  const name = STEPS[state.step];
  const nav = h(
    "nav",
    { class: "stepper", "aria-label": t("creator.steps") },
    h("ol", {}, STEPS.map((s, i) => h("li", {}, h("button", { type: "button", class: "link-button", "aria-current": i === state.step ? "step" : null, onclick: () => go(i) }, `${i + 1}. ${t(`creator.step.${s}`)}`)))),
  );
  const body = h(
    "section",
    { class: "panel", "aria-labelledby": "creator-step-title" },
    h("h2", { id: "creator-step-title", tabindex: "-1" }, `${state.step + 1}. ${t(`creator.step.${name}`)}`),
    RENDER[name](),
    h(
      "div",
      { class: "actions" },
      state.step > 0 ? h("button", { type: "button", onclick: () => go(state.step - 1) }, t("creator.previous")) : null,
      state.step < STEPS.length - 1 ? h("button", { type: "button", class: "primary", onclick: () => go(state.step + 1) }, t("creator.next")) : null,
    ),
  );
  const tools = h(
    "div",
    { class: "actions creator-tools" },
    h("button", { type: "button", class: "small", onclick: loadExample }, t("creator.example")),
    h("button", { type: "button", class: "small", onclick: () => { if (window.confirm(t("creator.reset_confirm"))) { state.draft = newDraft(); state.report = null; save(); go(0); } } }, t("creator.reset")),
  );
  const status = h("p", { id: "creator-status", class: "notice status-line", role: "status", "aria-live": "polite" });
  root.replaceChildren(tools, nav, status, body);
  renderStatus();
}

async function loadExample() {
  try {
    const res = await fetch("/community/example", { headers: headers() });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    state.draft = await res.json();
    state.draft.owner = "";
    state.report = null;
    save();
    go(0);
    announce(t("creator.example_loaded"));
  } catch (err) {
    announce(String(err));
  }
}

async function start() {
  if (!root) return;
  try {
    const all = await (await fetch("/static/i18n.json")).json();
    state.dict = all[state.lang] || {};
    state.fallback = all.en || {};
  } catch {
    state.dict = {};
  }
  try {
    state.draft = JSON.parse(store.getItem(STORE) || "null") || newDraft();
  } catch {
    state.draft = newDraft();
  }
  renderStep();
  check();
}

start();

export { shift, parseNumber, toStored, cleaned };
