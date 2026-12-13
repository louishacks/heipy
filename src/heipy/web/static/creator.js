// Heipy Skill Creator: a guided, no-code editor for community skills.
//
// Plain ES module, no build step and no dependency. The page (heipy.pages.creator_page) has
// an element #creator with data-lang. The draft lives in this browser (localStorage) until
// the person sends it. Nothing is computed here: POST /community/preview runs the draft's
// steps on the values typed in "Try it" (no model, no network), and POST /community/check
// validates the whole file, runs its examples and returns the YAML and a GitHub link.
// Every text is inserted as text, never as HTML.

const LANGS = ["fr", "de", "it", "en"];
const STORE = "heipy.creator.draft.v2";
const OLD_STORE = "heipy.creator.draft";
const API_KEY = "heipy.key";
const CATEGORIES = ["accounting", "biology", "business", "chemistry", "dates", "family", "finance", "health", "household", "housing", "law", "math", "pensions", "physics", "statistics", "work"];
const UNITS = ["CHF", "ratio", "number", "days", "months", "years", "hours", "km", "kg"];
const TYPES = ["number", "integer", "choice", "boolean", "date", "canton", "postcode"];
const KINDS = ["calc", "condition", "brackets", "lookup", "date"];
const DATE_OPS = ["days_between", "months_between", "years_between", "working_days", "add_days", "add_months", "add_working_days"];
const CANTONS = ["AG", "AI", "AR", "BE", "BL", "BS", "FR", "GE", "GL", "GR", "JU", "LU", "NE", "NW", "OW", "SG", "SH", "SO", "SZ", "TG", "TI", "UR", "VD", "VS", "ZG", "ZH"];
// Sources must be official sites; the server has the same list (heipy.community.OFFICIAL_DOMAINS).
const OFFICIAL = ["admin.ch", "ch.ch", "snb.ch", "finma.ch", "ahv-iv.ch", "lexfind.ch", "bger.ch", "parlament.ch", ...CANTONS.map((c) => `${c.toLowerCase()}.ch`)];
const STEPS = ["start", "about", "inputs", "values", "calc", "result", "examples", "send"];
const ROUNDING = ["none", "2", "0.05", "0", "4"];

const root = document.getElementById("creator");
const state = { lang: root?.dataset.lang || "en", dict: {}, fallback: {}, step: 0, draft: null, report: null, preview: null, values: {}, checking: false, timers: {}, adding: false };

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
    localStorage.getItem("heipy.test");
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

// "Taux AVS (part salariale)" -> "taux_avs_part_salariale": names the formulas use.
function slugName(label, taken, fallback = "value") {
  let base = String(label || "").normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 32);
  if (!base || !/^[a-z]/.test(base)) base = `${fallback}${base ? "_" + base : ""}`.slice(0, 32);
  if (["round", "abs", "min", "max", "sqrt", "on", "yes", "no", "true", "false"].includes(base)) base += "_1";
  let name = base;
  for (let n = 2; taken.has(name); n++) name = `${base}_${n}`;
  return name;
}

function slugFile(text) {
  return String(text || "").normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").replace(/^[^a-z]+/, "").slice(0, 60);
}

function text(obj) {
  if (!obj) return "";
  return obj[state.lang] || obj.en || obj.fr || obj.de || obj.it || "";
}

function setText(obj, value) {
  obj[state.lang] = value;
}

function allNames(except) {
  const d = state.draft;
  return new Set([...d.inputs, ...d.constants, ...d.formulas].filter((x) => x !== except).map((x) => x.name));
}

// Renames a value everywhere it is used: formulas, conditions, references, summary, examples.
function rename(oldName, newName) {
  if (!oldName || oldName === newName) return;
  const d = state.draft;
  const re = new RegExp(`\\b${oldName}\\b`, "g");
  const fix = (s) => (typeof s === "string" ? s.replace(re, newName) : s);
  const fixWhen = (when) => when.forEach((c) => { c.left = fix(c.left); if (c.op !== "is" && c.op !== "is_not") c.right = fix(c.right); });
  for (const f of d.formulas) {
    for (const k of ["expression", "otherwise", "of", "amount"]) if (f[k]) f[k] = fix(f[k]);
    for (const k of ["by", "start", "end", "canton"]) if (f[k] === oldName) f[k] = newName;
    for (const c of f.cases || []) { fixWhen(c.when); c.then = fix(c.then); }
  }
  for (const m of d.messages || []) fixWhen(m.when);
  if (d.summary) for (const l of LANGS) if (d.summary[l]) d.summary[l] = d.summary[l].replaceAll(`{${oldName}}`, `{${newName}}`);
  if (d.reference_date === oldName) d.reference_date = newName;
  if (d.main === oldName) d.main = newName;
  for (const c of d.tests) {
    if (oldName in c.inputs) { c.inputs[newName] = c.inputs[oldName]; delete c.inputs[oldName]; }
    if (oldName in c.expect) { c.expect[newName] = c.expect[oldName]; delete c.expect[oldName]; }
  }
  if (oldName in state.values) { state.values[newName] = state.values[oldName]; delete state.values[oldName]; }
}

// The label of an item sets its name, unless the person chose the name themselves.
function relabel(item, value, fallback) {
  setText(item.label, value);
  if (item.fixed_name) return;
  const name = slugName(value, allNames(item), fallback);
  rename(item.name, name);
  item.name = name;
}

const isoToday = () => new Date().toISOString().slice(0, 10);
const isoIn = (days) => new Date(Date.now() + days * 864e5).toISOString().slice(0, 10);
const label = (s) => ({ [state.lang]: s });
const source = () => ({ url: "", institution: "", title: "" });

function newDraft() {
  return {
    format: 1,
    name: "",
    version: "0.1.0",
    category: "finance",
    owner: "",
    trust: "community",
    checked_on: isoToday(),
    review_by: isoIn(365),
    title: {},
    description: {},
    inputs: [],
    constants: [],
    formulas: [],
    messages: [],
    summary: {},
    tests: [],
  };
}

// Starting points. Numbers are placeholders, marked as such; the person replaces them with
// the official value and its source (the check refuses a value without an official source).
function template(kind) {
  const d = newDraft();
  const L = (key) => label(t(key));
  if (kind === "percent") {
    d.inputs = [{ name: "amount", type: "number", unit: "CHF", minimum: 0, label: L("cr.tpl.amount") }];
    d.constants = [{ name: "rate", unit: "ratio", label: L("cr.tpl.rate"), periods: [{ start: `${new Date().getFullYear()}-01-01`, value: 0.1, source: source() }] }];
    d.formulas = [{ name: "result", kind: "calc", unit: "CHF", decimals: 2, expression: "amount * rate", label: L("cr.tpl.result") }];
  } else if (kind === "brackets") {
    d.inputs = [{ name: "income", type: "number", unit: "CHF", minimum: 0, label: L("cr.tpl.income") }];
    d.formulas = [{ name: "amount_due", kind: "brackets", unit: "CHF", decimals: 2, of: "income", mode: "progressive", label: L("cr.tpl.due"), brackets: [{ start: `${new Date().getFullYear()}-01-01`, source: source(), rows: [{ up_to: 10000, rate: 0 }, { up_to: 50000, rate: 0.05 }, { rate: 0.1 }] }] }];
  } else if (kind === "canton") {
    d.inputs = [{ name: "amount", type: "number", unit: "CHF", minimum: 0, label: L("cr.tpl.amount") }, { name: "canton", type: "canton", label: L("cr.tpl.canton") }];
    d.formulas = [
      { name: "rate", kind: "lookup", unit: "ratio", by: "canton", label: L("cr.tpl.rate"), table: [{ start: `${new Date().getFullYear()}-01-01`, source: source(), values: { VD: 0.01, ZH: 0.02 } }] },
      { name: "result", kind: "calc", unit: "CHF", decimals: 2, expression: "amount * rate", label: L("cr.tpl.result") },
    ];
    d.main = "result";
  } else if (kind === "deadline") {
    d.inputs = [{ name: "start", type: "date", label: L("cr.tpl.start") }, { name: "canton", type: "canton", label: L("cr.tpl.canton") }];
    d.formulas = [{ name: "deadline", kind: "date", op: "add_working_days", unit: "date", start: "start", amount: "10", canton: "canton", label: L("cr.tpl.deadline") }];
    d.summary = label(t("cr.tpl.deadline_summary"));
  } else if (kind === "condition") {
    d.inputs = [{ name: "amount", type: "number", unit: "CHF", minimum: 0, label: L("cr.tpl.amount") }];
    d.formulas = [{ name: "result", kind: "condition", unit: "CHF", decimals: 2, label: L("cr.tpl.result"), cases: [{ when: [{ left: "amount", op: ">", right: "1000" }], match: "all", then: "amount * 0.1" }], otherwise: "0" }];
  } else {
    d.inputs = [{ name: "amount", type: "number", unit: "CHF", minimum: 0, label: L("cr.tpl.amount") }];
    d.formulas = [{ name: "result", kind: "calc", unit: "CHF", decimals: 2, expression: "amount", label: L("cr.tpl.result") }];
  }
  return d;
}

function save() {
  store.setItem(STORE, JSON.stringify(state.draft));
  schedule("preview", runPreview, 350);
  schedule("check", check, 1200);
}

function schedule(name, fn, ms) {
  clearTimeout(state.timers[name]);
  state.timers[name] = setTimeout(fn, ms);
}

// Saves and redraws the current step (for changes that add or remove parts of the page).
function redraw() {
  save();
  renderStep();
}

function find(name) {
  const d = state.draft;
  return [...d.inputs, ...d.constants, ...d.formulas].find((x) => x.name === name);
}

function unitOf(name) {
  return find(name)?.unit || "number";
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

const empty = (v) => v === "" || v === null || v === undefined;

// Drops empty optional values and texts, so the check reports only what is really missing.
function cleaned(draft) {
  const d = JSON.parse(JSON.stringify(draft));
  const drop = (o, keys) => keys.forEach((k) => empty(o[k]) && delete o[k]);
  const texts = (o) => {
    if (!o || typeof o !== "object") return o;
    for (const l of Object.keys(o)) if (!LANGS.includes(l) || empty(o[l]) || !String(o[l]).trim()) delete o[l];
    return o;
  };
  const isText = (k) => ["label", "title", "description", "help", "text", "summary"].includes(k);
  const walk = (o) => {
    if (Array.isArray(o)) return o.forEach(walk);
    if (!o || typeof o !== "object") return;
    delete o.fixed_name;
    delete o.fixed_file;
    for (const [k, v] of Object.entries(o)) if (isText(k) && v && typeof v === "object" && !Array.isArray(v)) texts(v); else walk(v);
  };
  walk(d);
  for (const i of d.inputs) {
    drop(i, ["unit", "minimum", "maximum", "default"]);
    if (i.help && !Object.keys(i.help).length) delete i.help;
    if (i.type !== "choice") delete i.choices;
  }
  for (const c of d.constants) for (const p of c.periods) drop(p, ["end"]);
  for (const f of d.formulas) {
    drop(f, ["decimals", "round_to", "fallback", "expression", "otherwise", "of", "amount", "by", "op", "start", "end", "canton"]);
    for (const p of [...(f.brackets || []), ...(f.table || [])]) drop(p, ["end"]);
    for (const p of f.brackets || []) for (const r of p.rows) drop(r, ["up_to"]);
    for (const k of ["cases", "brackets", "table"]) if (!f[k] || !f[k].length) delete f[k];
  }
  if (!d.summary || !Object.keys(d.summary).length) delete d.summary;
  if (!d.messages.length) delete d.messages;
  if (!d.reference_date) delete d.reference_date;
  if (!d.main || !d.formulas.some((f) => f.name === d.main)) delete d.main;
  for (const c of d.tests) {
    for (const k of Object.keys(c.inputs)) if (empty(c.inputs[k])) delete c.inputs[k];
    for (const k of Object.keys(c.expect)) if (empty(c.expect[k])) delete c.expect[k];
  }
  return d;
}

async function post(path, body) {
  const res = await fetch(path, { method: "POST", headers: headers(), body: JSON.stringify(body) });
  if (!res.ok) return { ok: false, errors: [{ where: "", message: `HTTP ${res.status}` }], warnings: [], tests: [] };
  return res.json();
}

async function runPreview() {
  if (!state.draft.inputs.length || !state.draft.formulas.length) {
    state.preview = null;
    renderTry();
    return;
  }
  // Answers can come back out of order: only the latest request is shown.
  const seq = (state.previewSeq = (state.previewSeq || 0) + 1);
  let answer;
  try {
    answer = await post("/community/preview", { draft: cleaned(state.draft), values: tryValues() });
  } catch (err) {
    answer = { ok: false, errors: [{ where: "", message: String(err) }] };
  }
  if (seq !== state.previewSeq) return;
  state.preview = answer;
  renderTry();
  for (const el of document.querySelectorAll("[data-live]")) el.replaceChildren(liveValue(el.dataset.live));
}

function tryValues() {
  const out = {};
  for (const i of state.draft.inputs) if (!empty(state.values[i.name])) out[i.name] = state.values[i.name];
  return out;
}

async function check() {
  clearTimeout(state.timers.check);
  state.checking = true;
  try {
    state.report = await post("/community/check", { draft: cleaned(state.draft) });
  } catch (err) {
    state.report = { ok: false, errors: [{ where: "", message: String(err) }], warnings: [], tests: [] };
  }
  state.checking = false;
  renderProgress();
  if (["examples", "send"].includes(STEPS[state.step])) renderStep();
}

// ------------------------------------------------------------------ plain-language problems

const MESSAGES = [
  [/official https site/, "cr.err.official"],
  [/Field required|field required/, "cr.err.required"],
  [/valid URL/, "cr.err.url"],
  [/at least (\d+) characters?/, "cr.err.short"],
  [/Dictionary should have at least 1 item/, "cr.err.expect_empty"],
  [/List should have at least 1 item/, "cr.err.list_empty"],
  [/review date has passed/, "cr.err.review_passed"],
  [/review at most/, "cr.err.review_long"],
  [/check date is in the future/, "cr.err.future"],
  [/unknown names?: ?(.*?)( \(|$)/, "cr.err.unknown"],
  [/at least one language/, "cr.err.required"],
  [/expected (.*), got (.*)/, "cr.err.expected"],
  [/not an option of/, "cr.err.option"],
  [/a choice needs at least two/, "cr.err.two_choices"],
  [/String should match pattern/, "cr.err.pattern"],
  [/markup characters/, "cr.err.markup"],
  [/contains a link/, "cr.err.link"],
  [/periods .* overlap/, "cr.err.overlap"],
  [/the name '(.*)' is used twice/, "cr.err.twice"],
];

function plain(message, where) {
  if (where === "owner") return t("cr.err.owner");
  for (const [re, key] of MESSAGES) {
    const m = String(message).match(re);
    if (m) return t(key, { a: m[1] ?? "", b: m[2] ?? "" });
  }
  return message;
}

// "formulas.1.cases.0.then" -> "Calcul 2 « Montant »"
function place(where) {
  const d = state.draft;
  const parts = String(where || "").split(".");
  const n = Number(parts[1]);
  const named = (list, key) => (list[n] ? `${t(key, { n: n + 1 })} « ${text(list[n].label) || list[n].name} »` : t(key, { n: n + 1 }));
  switch (parts[0]) {
    case "inputs": return named(d.inputs, "cr.where.input");
    case "constants": return named(d.constants, "cr.where.value");
    case "formulas": return named(d.formulas, "cr.where.step");
    case "messages": return t("cr.where.message", { n: n + 1 });
    case "tests": return t("cr.where.example", { n: Number.isNaN(n) ? parts[1] : n + 1 });
    case "summary": return t("cr.where.summary");
    case "title": case "description": case "category": case "name": return t("cr.step.about");
    case "owner": case "checked_on": case "review_by": return t("cr.step.send");
    default: return "";
  }
}

function problems(list, cls) {
  return h("ul", { class: `cr-problems ${cls}` }, list.map((p) => h("li", {}, place(p.where) ? h("strong", {}, place(p.where), " : ") : null, plain(p.message, p.where))));
}

function problemsFor(prefixes) {
  const errs = (state.report?.errors || []).filter((e) => prefixes.some((p) => e.where === p || e.where.startsWith(`${p}.`)));
  return errs.length ? h("div", { class: "notice warn" }, problems(errs, "")) : null;
}

// ------------------------------------------------------------------ form parts

function field(labelText, control, hint, id) {
  return h("div", { class: "field" }, h("label", { for: id }, labelText), hint ? h("span", { class: "hint", id: `${id}-hint` }, hint) : null, control);
}

function textInput(labelText, value, onchange, attrs = {}) {
  const id = nextId("f");
  const input = h("input", { id, type: attrs.type || "text", value: value ?? "", inputmode: attrs.inputmode, placeholder: attrs.placeholder, "aria-describedby": attrs.hint ? `${id}-hint` : null, autocomplete: "off", spellcheck: attrs.spellcheck ?? null, lang: attrs.lang, oninput: (e) => onchange(e.target.value), onchange: attrs.onchange });
  return field(labelText, input, attrs.hint, id);
}

function areaInput(labelText, value, onchange, hint) {
  const id = nextId("a");
  return field(labelText, h("textarea", { id, rows: 3, "aria-describedby": hint ? `${id}-hint` : null, oninput: (e) => onchange(e.target.value) }, value ?? ""), hint, id);
}

function selectInput(labelText, value, options, onchange, hint) {
  const id = nextId("s");
  const select = h("select", { id, "aria-describedby": hint ? `${id}-hint` : null, onchange: (e) => onchange(e.target.value) }, options.map(([v, txt]) => h("option", { value: v, selected: String(v) === String(value ?? "") }, txt)));
  return field(labelText, select, hint, id);
}

function checkInput(labelText, value, onchange) {
  const id = nextId("c");
  return h("div", { class: "field check" }, h("label", { for: id }, h("input", { id, type: "checkbox", checked: Boolean(value), onchange: (e) => onchange(e.target.checked) }), labelText));
}

function numberInput(labelText, value, unit, onchange, hint) {
  const suffix = unit === "ratio" ? " (%)" : unit && !["number", "date"].includes(unit) ? ` (${unit})` : "";
  return textInput(labelText + suffix, toTyped(value, unit), (v) => onchange(toStored(v, unit)), { inputmode: "decimal", hint });
}

// A text in the page's language; the three other languages are optional and folded.
function langText(labelText, obj, onchange, opts = {}) {
  const own = opts.multiline ? areaInput(labelText, obj[state.lang], onchange, opts.hint) : textInput(labelText, obj[state.lang], onchange, { hint: opts.hint, placeholder: opts.placeholder, lang: state.lang });
  if (!opts.others) return own;
  const others = LANGS.filter((l) => l !== state.lang);
  return h(
    "div",
    { class: "cr-langtext" },
    own,
    h("details", { class: "cr-other-langs", open: others.some((l) => obj[l]) },
      h("summary", {}, t("cr.other_langs")),
      h("p", { class: "hint" }, t("cr.other_langs_hint")),
      others.map((l) => textInput(t(`cr.lang.${l}`), obj[l], (v) => { obj[l] = v; save(); }, { lang: l }))),
  );
}

function iconButton(txt, aria, onclick, cls = "") {
  return h("button", { type: "button", class: `small cr-icon ${cls}`, "aria-label": aria, title: aria, onclick }, txt);
}

function moveControls(list, i, what) {
  return h("div", { class: "cr-move" },
    i > 0 ? iconButton("↑", t("cr.move_up", { what }), () => { [list[i - 1], list[i]] = [list[i], list[i - 1]]; redraw(); }) : null,
    i < list.length - 1 ? iconButton("↓", t("cr.move_down", { what }), () => { [list[i + 1], list[i]] = [list[i], list[i + 1]]; redraw(); }) : null,
    iconButton("✕", t("cr.remove", { what }), () => { list.splice(i, 1); redraw(); }, "danger"),
  );
}

function advanced(...children) {
  return h("details", { class: "cr-advanced" }, h("summary", {}, t("cr.advanced")), h("div", { class: "fields" }, children));
}

function nameField(item, fallback) {
  return textInput(t("cr.name"), item.name, (v) => {
    const name = v.trim();
    if (!/^[a-z][a-z0-9_]{0,40}$/.test(name) || allNames(item).has(name)) return;
    rename(item.name, name);
    item.name = name;
    item.fixed_name = true;
    save();
  }, { hint: t("cr.name_hint", { example: fallback }), spellcheck: "false" });
}

function unitOptions(withDate = false) {
  return [...UNITS, ...(withDate ? ["date"] : [])].map((u) => [u, t(`cr.unit.${u}`)]);
}

// Values a formula may use at step `upTo` (inputs, official values, earlier results).
function operands(upTo) {
  const d = state.draft;
  const steps = upTo === undefined ? d.formulas : d.formulas.slice(0, upTo);
  return [
    ...d.inputs.filter((x) => !["date", "canton"].includes(x.type)).map((x) => [x.name, `${text(x.label) || x.name}`, "input"]),
    ...d.constants.map((x) => [x.name, `${text(x.label) || x.name}`, "value"]),
    ...steps.filter((x) => x.unit !== "date").map((x) => [x.name, `${text(x.label) || x.name}`, "step"]),
  ];
}

function keyInputs() {
  return state.draft.inputs.filter((x) => ["choice", "canton", "postcode"].includes(x.type));
}

function dateNames(upTo) {
  const d = state.draft;
  return [
    ...d.inputs.filter((x) => x.type === "date").map((x) => [x.name, text(x.label) || x.name]),
    ...d.formulas.slice(0, upTo).filter((x) => x.unit === "date").map((x) => [x.name, text(x.label) || x.name]),
  ];
}

// ------------------------------------------------------------------ formula builder

const OPS = [["+", "+"], ["-", "−"], ["*", "×"], ["/", "÷"]];
const SIMPLE = /^\s*[a-z0-9_.]+(\s*[-+*/]\s*[a-z0-9_.]+)*\s*$/;

function tokens(expr) {
  const parts = String(expr || "").split(/\s*([-+*/])\s*/).map((s) => s.trim());
  const out = [];
  for (let i = 0; i < parts.length; i += 2) out.push({ op: i ? parts[i - 1] : null, v: parts[i] });
  return out;
}

function untokens(list) {
  return list.map((x, i) => `${i ? ` ${x.op} ` : ""}${x.v}`).join("");
}

// A sentence-like builder for simple formulas ("Salaire × Taux AVS + 5"); anything with
// parentheses or functions is edited as text ("Formula" mode).
function formulaEditor(labelText, value, onchange, upTo, unit) {
  const wrap = h("fieldset", { class: "cr-formula" });
  const draw = (mode) => {
    const current = wrap.dataset.value ?? value ?? "";
    const legend = h("legend", {}, labelText);
    if (mode === "text" || (current && !SIMPLE.test(current))) {
      const id = nextId("x");
      wrap.replaceChildren(
        legend,
        h("label", { for: id, class: "visually-hidden" }, labelText),
        h("input", { id, type: "text", class: "cr-mono", value: current, spellcheck: "false", "aria-describedby": `${id}-hint`, oninput: (e) => { wrap.dataset.value = e.target.value; onchange(e.target.value); } }),
        h("p", { class: "hint", id: `${id}-hint` }, t("cr.formula_hint"), " ", operands(upTo).map(([n], i) => [i ? ", " : "", h("code", {}, n)])),
        SIMPLE.test(current) || !current ? h("button", { type: "button", class: "link-button", onclick: () => draw("blocks") }, t("cr.formula_blocks")) : null,
      );
      return;
    }
    const list = current ? tokens(current) : [{ op: null, v: "" }];
    const opts = operands(upTo);
    const set = () => { const s = untokens(list); wrap.dataset.value = s; onchange(s); };
    const row = list.map((tok, i) => {
      const known = opts.some(([n]) => n === tok.v);
      const isNum = !known && tok.v !== "";
      const parts = [];
      if (i) {
        const sid = nextId("op");
        parts.push(h("label", { for: sid, class: "visually-hidden" }, t("cr.operation")), h("select", { id: sid, class: "cr-op", onchange: (e) => { tok.op = e.target.value; set(); } }, OPS.map(([v, txt]) => h("option", { value: v, selected: tok.op === v }, txt))));
      }
      const vid = nextId("v");
      parts.push(
        h("label", { for: vid, class: "visually-hidden" }, t("cr.operand", { n: i + 1 })),
        h("select", { id: vid, class: "cr-operand", onchange: (e) => { tok.v = e.target.value === "#" ? "1" : e.target.value; set(); draw("blocks"); } },
          h("option", { value: "", selected: tok.v === "" }, t("cr.choose")),
          opts.map(([n, txt, kind]) => h("option", { value: n, selected: tok.v === n }, `${txt} · ${t(`cr.kind_of.${kind}`)}`)),
          h("option", { value: "#", selected: isNum }, t("cr.a_number"))),
      );
      if (isNum) {
        const nid = nextId("n");
        parts.push(h("label", { for: nid, class: "visually-hidden" }, t("cr.a_number")), h("input", { id: nid, type: "text", class: "cr-num", inputmode: "decimal", value: tok.v, oninput: (e) => { const s = parseNumber(e.target.value); if (s !== null && !Number.isNaN(s)) { tok.v = String(Number(s)); set(); } } }));
      }
      if (list.length > 1) parts.push(iconButton("✕", t("cr.remove_part"), () => { list.splice(i, 1); if (list[0]) list[0].op = null; set(); draw("blocks"); }, "danger"));
      return h("span", { class: "cr-token" }, parts);
    });
    wrap.replaceChildren(
      legend,
      h("div", { class: "cr-tokens" }, row,
        h("button", { type: "button", class: "small cr-add-op", onclick: () => { list.push({ op: "*", v: "" }); set(); draw("blocks"); } }, t("cr.add_operation"))),
      h("button", { type: "button", class: "link-button", onclick: () => draw("text") }, t("cr.formula_text")),
    );
  };
  draw(null);
  return wrap;
}

// ------------------------------------------------------------------ live values

function lineOf(name) {
  return state.preview?.ok ? state.preview.result.results.find((r) => r.name === name) : null;
}

function liveValue(name) {
  const line = lineOf(name);
  if (line) return h("span", { class: "cr-live-value" }, "= ", line.display);
  if (state.preview && !state.preview.ok) return h("span", { class: "cr-live-none" }, t("cr.live_waiting"));
  return h("span", { class: "cr-live-none" }, t("cr.live_fill"));
}

function live(name) {
  return h("output", { class: "cr-live", "data-live": name, "aria-live": "polite" }, liveValue(name));
}

// ------------------------------------------------------------------ steps

function stepStart() {
  const cards = ["percent", "brackets", "canton", "deadline", "condition", "blank"];
  return [
    h("p", { class: "cr-lead" }, t("cr.start_lead")),
    h("ul", { class: "cr-templates" }, cards.map((k) =>
      h("li", {}, h("button", { type: "button", class: `cr-template tpl-${k}`, onclick: () => {
        if (hasWork() && !window.confirm(t("cr.replace_confirm"))) return;
        state.draft = template(k);
        state.values = {};
        state.report = null;
        save();
        go(1);
      } },
      h("span", { class: "cr-template-icon", "aria-hidden": "true" }, t(`cr.tpl_icon.${k}`)),
      h("span", { class: "cr-template-title" }, t(`cr.tpl.${k}.title`)),
      h("span", { class: "cr-template-desc" }, t(`cr.tpl.${k}.desc`)))))),
    h("div", { class: "actions" },
      hasWork() ? h("button", { type: "button", class: "primary", onclick: () => go(1) }, t("cr.continue_draft")) : null,
      h("button", { type: "button", onclick: loadExample }, t("cr.load_example"))),
  ];
}

function hasWork() {
  const d = state.draft;
  return Boolean(d && (text(d.title) || d.formulas.length || d.inputs.length));
}

function stepAbout() {
  const d = state.draft;
  return [
    h("p", { class: "cr-lead" }, t("cr.about_lead")),
    h("div", { class: "fields one" },
      langText(t("cr.title"), d.title, (v) => { setText(d.title, v); if (!d.fixed_file) d.name = slugFile(v); save(); }, { placeholder: t("cr.title_example"), others: true }),
      langText(t("cr.description"), d.description, (v) => { setText(d.description, v); save(); }, { multiline: true, hint: t("cr.description_hint"), others: true }),
    ),
    h("fieldset", { class: "cr-chips" },
      h("legend", {}, t("cr.category")),
      h("div", { class: "cr-chip-row" }, CATEGORIES.map((c) => {
        const id = nextId("cat");
        return h("span", { class: "cr-chip" },
          h("input", { type: "radio", name: "cr-category", id, value: c, checked: d.category === c, onchange: () => { d.category = c; save(); } }),
          h("label", { for: id }, t(`category.${c}`)));
      }))),
    advanced(textInput(t("cr.file_name"), d.name, (v) => { d.name = v.trim(); d.fixed_file = true; save(); }, { hint: t("cr.file_name_hint"), spellcheck: "false" })),
    problemsFor(["title", "description", "name", "category"]),
  ];
}

function stepInputs() {
  const d = state.draft;
  return [
    h("p", { class: "cr-lead" }, t("cr.inputs_lead")),
    h("ol", { class: "cr-cards" }, d.inputs.map((inp, i) => h("li", { class: "cr-card" },
      h("div", { class: "cr-card-head" }, h("span", { class: "cr-num-badge" }, i + 1), h("h3", {}, text(inp.label) || t("cr.new_question")), moveControls(d.inputs, i, t("cr.a_question"))),
      h("div", { class: "fields" },
        langText(t("cr.question"), inp.label, (v) => { relabel(inp, v, "input"); save(); }, { placeholder: t("cr.question_example"), others: true }),
      ),
      h("fieldset", { class: "cr-types" },
        h("legend", {}, t("cr.answer_kind")),
        h("div", { class: "cr-chip-row" }, TYPES.map((ty) => {
          const id = nextId("ty");
          const kind = ty === "number" && inp.unit === "CHF" ? "chf" : ty;
          return h("span", { class: "cr-chip" },
            h("input", { type: "radio", name: `type-${i}`, id, checked: inp.type === ty, onchange: () => { inp.type = ty; if (ty === "choice" && !inp.choices?.length) inp.choices = [{ value: "a", number: 1, label: label("") }, { value: "b", number: 2, label: label("") }]; if (!["number", "integer"].includes(ty)) delete inp.unit; redraw(); } }),
            h("label", { for: id }, t(`cr.type.${ty}`)));
        })),
        h("p", { class: "hint" }, t(`cr.type_hint.${inp.type}`))),
      ["number", "integer"].includes(inp.type)
        ? h("div", { class: "fields" },
          selectInput(t("cr.unit"), inp.unit || "number", unitOptions(), (v) => { inp.unit = v === "number" ? undefined : v; redraw(); }),
          numberInput(t("cr.minimum"), inp.minimum, inp.unit, (v) => { inp.minimum = v; save(); }),
          numberInput(t("cr.maximum"), inp.maximum, inp.unit, (v) => { inp.maximum = v; save(); }))
        : null,
      inp.type === "choice" ? choicesEditor(inp) : null,
      advanced(
        nameField(inp, "salary"),
        checkInput(t("cr.required"), inp.required !== false, (v) => { inp.required = v; save(); }),
        inp.type === "date" && d.inputs.filter((x) => x.type === "date").length > 1 ? checkInput(t("cr.reference_date"), d.reference_date === inp.name, (v) => { d.reference_date = v ? inp.name : undefined; save(); }) : null,
      ),
    ))),
    d.inputs.length < 20 ? h("button", { type: "button", class: "cr-add", onclick: () => { d.inputs.push({ name: slugName("", allNames(), "input"), type: "number", label: label("") }); redraw(); focusLast(".cr-card input[type=text]"); } }, t("cr.add_question")) : null,
    problemsFor(["inputs", "reference_date"]),
  ];
}

function choicesEditor(inp) {
  return h("fieldset", { class: "cr-sub" },
    h("legend", {}, t("cr.options")),
    inp.choices.map((c, j) => h("div", { class: "cr-option" },
      textInput(t("cr.option_n", { n: j + 1 }), text(c.label), (v) => {
        setText(c.label, v);
        const taken = new Set(inp.choices.filter((o) => o !== c).map((o) => o.value));
        let value = slugFile(v) || `option-${j + 1}`;
        for (let n = 2; taken.has(value); n++) value = `${slugFile(v) || "option"}-${n}`;
        c.value = value.slice(0, 40);
        save();
      }),
      numberInput(t("cr.option_number"), c.number, null, (v) => { c.number = v; save(); }, t("cr.option_number_hint")),
      inp.choices.length > 2 ? iconButton("✕", t("cr.remove", { what: t("cr.an_option") }), () => { inp.choices.splice(j, 1); redraw(); }, "danger") : null,
    )),
    h("button", { type: "button", class: "small", onclick: () => { inp.choices.push({ value: `option-${inp.choices.length + 1}`, number: inp.choices.length + 1, label: label("") }); redraw(); } }, t("cr.add_option")),
  );
}

function sourceFields(p) {
  const official = (() => {
    try {
      const u = new URL(p.source.url);
      return u.protocol === "https:" && OFFICIAL.some((d) => u.hostname === d || u.hostname.endsWith(`.${d}`));
    } catch {
      return null;
    }
  })();
  return h("fieldset", { class: "cr-sub cr-source" },
    h("legend", {}, t("cr.source")),
    h("div", { class: "fields" },
      textInput(t("cr.source_url"), p.source.url, (v) => { p.source.url = v.trim(); save(); }, { type: "url", hint: t("cr.source_url_hint"), spellcheck: "false", onchange: () => renderStep() }),
      textInput(t("cr.source_institution"), p.source.institution, (v) => { p.source.institution = v; save(); }, { placeholder: t("cr.source_institution_example") }),
      textInput(t("cr.source_title"), p.source.title, (v) => { p.source.title = v; save(); }, { placeholder: t("cr.source_title_example") }),
      textInput(t("cr.valid_from"), p.start, (v) => { p.start = v; save(); }, { type: "date" }),
      textInput(t("cr.valid_until"), p.end, (v) => { p.end = v || undefined; save(); }, { type: "date", hint: t("cr.valid_until_hint") }),
    ),
    p.source.url ? h("p", { class: `cr-pill ${official ? "ok" : "bad"}` }, official ? t("cr.source_ok") : t("cr.source_not_official")) : null,
  );
}

function stepValues() {
  const d = state.draft;
  return [
    h("p", { class: "cr-lead" }, t("cr.values_lead")),
    h("ol", { class: "cr-cards" }, d.constants.map((c, i) => h("li", { class: "cr-card" },
      h("div", { class: "cr-card-head" }, h("span", { class: "cr-num-badge" }, i + 1), h("h3", {}, text(c.label) || t("cr.new_value")), moveControls(d.constants, i, t("cr.a_value"))),
      h("div", { class: "fields" },
        langText(t("cr.value_name"), c.label, (v) => { relabel(c, v, "rate"); save(); }, { placeholder: t("cr.value_name_example"), others: true }),
        selectInput(t("cr.value_kind"), c.unit || "number", unitOptions(), (v) => { c.unit = v; redraw(); }),
      ),
      c.periods.map((p, j) => h("div", { class: "cr-period" },
        h("div", { class: "fields" }, numberInput(c.periods.length > 1 ? t("cr.value_n", { n: j + 1 }) : t("cr.value"), p.value, c.unit, (v) => { p.value = v; save(); })),
        sourceFields(p),
        c.periods.length > 1 ? iconButton("✕", t("cr.remove", { what: t("cr.a_period") }), () => { c.periods.splice(j, 1); redraw(); }, "danger") : null,
      )),
      h("button", { type: "button", class: "small", onclick: () => { const last = c.periods[c.periods.length - 1]; c.periods.push({ start: "", value: null, source: { ...last.source } }); redraw(); } }, t("cr.add_period")),
      advanced(nameField(c, "rate")),
    ))),
    h("button", { type: "button", class: "cr-add", onclick: () => { d.constants.push({ name: slugName("", allNames(), "value"), unit: "ratio", label: label(""), periods: [{ start: `${new Date().getFullYear()}-01-01`, value: null, source: source() }] }); redraw(); focusLast(".cr-card input[type=text]"); } }, t("cr.add_value")),
    d.constants.length ? null : h("p", { class: "hint" }, t("cr.values_none")),
    problemsFor(["constants"]),
  ];
}

function newStep(kind) {
  const d = state.draft;
  const name = slugName("", allNames(), "step");
  const year = `${new Date().getFullYear()}-01-01`;
  const first = operands()[0]?.[0] || "";
  const base = { name, kind, label: label(""), unit: "CHF", decimals: 2 };
  if (kind === "calc") return { ...base, expression: first };
  if (kind === "condition") return { ...base, cases: [{ when: [{ left: first || "0", op: ">", right: "0" }], match: "all", then: first || "0" }], otherwise: "0" };
  if (kind === "brackets") return { ...base, of: first, mode: "progressive", brackets: [{ start: year, source: source(), rows: [{ up_to: 10000, rate: 0 }, { rate: 0.05 }] }] };
  if (kind === "lookup") {
    const by = keyInputs()[0];
    return { ...base, unit: "ratio", decimals: undefined, by: by?.name || "", table: [{ start: year, source: source(), values: {} }] };
  }
  const dates = dateNames(d.formulas.length);
  return { name, kind, label: label(""), op: "days_between", unit: "days", start: dates[0]?.[0] || "", end: dates[1]?.[0] || dates[0]?.[0] || "" };
}

function stepCalc() {
  const d = state.draft;
  return [
    h("p", { class: "cr-lead" }, t("cr.calc_lead")),
    h("ol", { class: "cr-cards cr-flow" }, d.formulas.map((f, i) => h("li", { class: `cr-card kind-${f.kind || "calc"}` },
      h("div", { class: "cr-card-head" },
        h("span", { class: "cr-num-badge" }, i + 1),
        h("h3", {}, text(f.label) || t("cr.new_step"), h("span", { class: "cr-kind-tag" }, t(`cr.kind.${f.kind || "calc"}`))),
        moveControls(d.formulas, i, t("cr.a_step"))),
      h("div", { class: "fields" },
        langText(t("cr.step_name"), f.label, (v) => { relabel(f, v, "step"); save(); }, { placeholder: t(`cr.step_name_example.${f.kind || "calc"}`), others: true }),
        f.kind === "date" ? null : selectInput(t("cr.result_kind"), f.unit, unitOptions(), (v) => { f.unit = v; redraw(); }),
        f.kind === "date" ? null : selectInput(t("cr.rounding"), roundingOf(f), ROUNDING.map((r) => [r, t(`cr.round.${r}`)]), (v) => { setRounding(f, v); save(); }),
      ),
      STEP_EDITORS[f.kind || "calc"](f, i),
      h("div", { class: "cr-card-foot" }, live(f.name)),
      advanced(nameField(f, "total")),
      h("div", { class: "cr-main-row" },
        h("button", { type: "button", class: `small cr-main ${isMain(f, i) ? "on" : ""}`, "aria-pressed": isMain(f, i) ? "true" : "false", onclick: () => { d.main = f.name; redraw(); } }, isMain(f, i) ? "★ " : "☆ ", t("cr.main_result")),
        h("span", { class: "hint" }, t("cr.main_hint"))),
    ))),
    state.adding
      ? h("div", { class: "cr-kind-picker", role: "group", "aria-label": t("cr.pick_kind") },
        h("p", { class: "cr-kind-picker-title" }, t("cr.pick_kind")),
        h("ul", {}, KINDS.map((k) => h("li", {}, h("button", { type: "button", class: `cr-kind kind-${k}`, onclick: () => { d.formulas.push(newStep(k)); state.adding = false; redraw(); focusLast(".cr-card input[type=text]"); } },
          h("span", { class: "cr-kind-icon", "aria-hidden": "true" }, t(`cr.kind_icon.${k}`)),
          h("span", { class: "cr-kind-title" }, t(`cr.kind.${k}`)),
          h("span", { class: "cr-kind-desc" }, t(`cr.kind_desc.${k}`)))))),
        h("button", { type: "button", class: "link-button", onclick: () => { state.adding = false; renderStep(); } }, t("cr.cancel")))
      : d.formulas.length < 20 ? h("button", { type: "button", class: "cr-add", onclick: () => { state.adding = true; renderStep(); } }, t("cr.add_step")) : null,
    problemsFor(["formulas"]),
  ];
}

function isMain(f, i) {
  const d = state.draft;
  const main = d.formulas.some((x) => x.name === d.main) ? d.main : d.formulas[0]?.name;
  return f.name === main && (i === d.formulas.findIndex((x) => x.name === main));
}

function roundingOf(f) {
  if (f.round_to) return String(f.round_to);
  if (f.decimals === undefined || f.decimals === null) return "none";
  return String(f.decimals);
}

function setRounding(f, v) {
  delete f.round_to;
  delete f.decimals;
  if (v === "0.05") f.round_to = 0.05;
  else if (v !== "none") f.decimals = Number(v);
}

function comparisonEditor(c, i) {
  const keys = keyInputs();
  const keyField = keys.find((x) => x.name === c.left);
  const lid = nextId("l");
  const leftOptions = [
    ...operands(i).map(([n, txt]) => [n, txt]),
    ...keys.map((x) => [x.name, text(x.label) || x.name]),
  ];
  const opsFor = keyField ? [["is", t("cr.cmp.is")], ["is_not", t("cr.cmp.is_not")]] : ["<", "<=", ">", ">=", "=", "!="].map((o) => [o, t(`cr.cmp.${o}`)]);
  const oid = nextId("o");
  const rid = nextId("r");
  let right;
  if (keyField) {
    const options = keyField.type === "choice" ? keyField.choices.map((o) => [o.value, text(o.label) || o.value]) : CANTONS.map((k) => [k, k]);
    right = h("select", { id: rid, onchange: (e) => { c.right = e.target.value; save(); } }, options.map(([v, txt]) => h("option", { value: v, selected: c.right === v }, txt)));
  } else {
    right = h("input", { id: rid, type: "text", class: "cr-mono", value: c.right, spellcheck: "false", oninput: (e) => { c.right = e.target.value; save(); } });
  }
  return h("span", { class: "cr-compare" },
    h("label", { for: lid, class: "visually-hidden" }, t("cr.cmp_left")),
    h("select", { id: lid, onchange: (e) => {
      c.left = e.target.value;
      const k = keys.find((x) => x.name === c.left);
      if (k) { c.op = "is"; c.right = k.type === "choice" ? k.choices[0]?.value || "" : "VD"; } else if (["is", "is_not"].includes(c.op)) { c.op = ">"; c.right = "0"; }
      redraw();
    } }, leftOptions.map(([v, txt]) => h("option", { value: v, selected: c.left === v }, txt)),
    leftOptions.some(([v]) => v === c.left) ? null : h("option", { value: c.left, selected: true }, c.left)),
    h("label", { for: oid, class: "visually-hidden" }, t("cr.cmp_op")),
    h("select", { id: oid, onchange: (e) => { c.op = e.target.value; save(); } }, opsFor.map(([v, txt]) => h("option", { value: v, selected: c.op === v }, txt))),
    h("label", { for: rid, class: "visually-hidden" }, t("cr.cmp_right")),
    right,
  );
}

function conditionsEditor(cond, i, onchange) {
  const mid = nextId("m");
  return h("div", { class: "cr-when" },
    cond.when.map((c, j) => h("div", { class: "cr-when-row" },
      j === 0 ? h("span", { class: "cr-word" }, t("cr.if")) : h("span", { class: "cr-word" }, cond.match === "any" ? t("cr.or") : t("cr.and")),
      comparisonEditor(c, i),
      cond.when.length > 1 ? iconButton("✕", t("cr.remove", { what: t("cr.a_condition") }), () => { cond.when.splice(j, 1); onchange(); }, "danger") : null)),
    h("div", { class: "cr-when-tools" },
      cond.when.length < 5 ? h("button", { type: "button", class: "small", onclick: () => { cond.when.push({ left: cond.when[0].left, op: cond.when[0].op, right: cond.when[0].right }); onchange(); } }, t("cr.add_condition")) : null,
      cond.when.length > 1 ? h("span", { class: "cr-inline" }, h("label", { for: mid }, t("cr.match")), h("select", { id: mid, onchange: (e) => { cond.match = e.target.value; onchange(); } }, h("option", { value: "all", selected: cond.match !== "any" }, t("cr.match_all")), h("option", { value: "any", selected: cond.match === "any" }, t("cr.match_any")))) : null),
  );
}

const STEP_EDITORS = {
  calc: (f, i) => formulaEditor(t("cr.how_computed"), f.expression, (v) => { f.expression = v; save(); }, i, f.unit),
  condition: (f, i) => h("div", { class: "cr-cases" },
    f.cases.map((c, j) => h("div", { class: "cr-case" },
      conditionsEditor(c, i, redraw),
      formulaEditor(t("cr.then"), c.then, (v) => { c.then = v; save(); }, i, f.unit),
      f.cases.length > 1 ? iconButton("✕", t("cr.remove", { what: t("cr.a_case") }), () => { f.cases.splice(j, 1); redraw(); }, "danger") : null)),
    h("button", { type: "button", class: "small", onclick: () => { f.cases.push({ when: [{ left: operands(i)[0]?.[0] || "0", op: ">", right: "0" }], match: "all", then: "0" }); redraw(); } }, t("cr.add_case")),
    formulaEditor(t("cr.otherwise"), f.otherwise, (v) => { f.otherwise = v; save(); }, i, f.unit)),
  brackets: (f, i) => {
    const p = f.brackets[0];
    const mid = nextId("mode");
    return h("div", { class: "cr-brackets" },
      formulaEditor(t("cr.brackets_of"), f.of, (v) => { f.of = v; save(); }, i),
      h("fieldset", { class: "cr-chips" }, h("legend", {}, t("cr.brackets_mode")),
        h("div", { class: "cr-chip-row" }, ["progressive", "step"].map((m) => h("span", { class: "cr-chip" },
          h("input", { type: "radio", id: `${mid}-${m}`, name: mid, checked: f.mode === m, onchange: () => { f.mode = m; redraw(); } }),
          h("label", { for: `${mid}-${m}` }, t(`cr.mode.${m}`))))),
        h("p", { class: "hint" }, t(`cr.mode_hint.${f.mode}`))),
      h("table", { class: "cr-table" },
        h("caption", { class: "visually-hidden" }, t("cr.brackets_table")),
        h("thead", {}, h("tr", {}, h("th", { scope: "col" }, t("cr.up_to")), h("th", { scope: "col" }, t("cr.rate")), f.mode === "step" ? h("th", { scope: "col" }, t("cr.fixed_amount")) : null, h("th", { scope: "col" }, h("span", { class: "visually-hidden" }, t("cr.actions"))))),
        h("tbody", {}, p.rows.map((r, j) => {
          const last = j === p.rows.length - 1;
          return h("tr", {},
            h("td", {}, last ? h("span", { class: "cr-muted" }, t("cr.and_more")) : cellInput(t("cr.up_to_n", { n: j + 1 }), r.up_to, null, (v) => { r.up_to = v; save(); })),
            h("td", {}, cellInput(t("cr.rate_n", { n: j + 1 }), r.rate, "ratio", (v) => { r.rate = v ?? 0; save(); })),
            f.mode === "step" ? h("td", {}, cellInput(t("cr.fixed_amount_n", { n: j + 1 }), r.amount, null, (v) => { r.amount = v ?? 0; save(); })) : null,
            h("td", {}, p.rows.length > 1 ? iconButton("✕", t("cr.remove", { what: t("cr.a_bracket") }), () => { p.rows.splice(j, 1); if (p.rows.length) delete p.rows[p.rows.length - 1].up_to; redraw(); }, "danger") : null));
        }))),
      h("button", { type: "button", class: "small", onclick: () => { const lastRow = p.rows[p.rows.length - 1]; const prev = p.rows[p.rows.length - 2]?.up_to || 0; lastRow.up_to = prev ? prev * 2 : 10000; p.rows.push({ rate: lastRow.rate || 0 }); redraw(); } }, t("cr.add_bracket")),
      sourceFields(p));
  },
  lookup: (f) => {
    const p = f.table[0];
    const by = keyInputs().find((x) => x.name === f.by);
    const options = by ? (by.type === "choice" ? by.choices.map((o) => [o.value, text(o.label) || o.value]) : CANTONS.map((k) => [k, k])) : [];
    return h("div", { class: "cr-lookup" },
      keyInputs().length
        ? selectInput(t("cr.lookup_by"), f.by, [["", t("cr.choose")], ...keyInputs().map((x) => [x.name, text(x.label) || x.name])], (v) => { f.by = v; p.values = {}; redraw(); })
        : h("p", { class: "notice warn" }, t("cr.lookup_needs_choice")),
      by ? h("div", { class: "cr-lookup-grid" }, options.map(([v, txt]) => cellInput(txt, p.values[v], f.unit, (x) => { if (x === null) delete p.values[v]; else p.values[v] = x; save(); }, true))) : null,
      by ? numberInput(t("cr.fallback"), f.fallback, f.unit, (v) => { f.fallback = v ?? undefined; save(); }, t("cr.fallback_hint")) : null,
      sourceFields(p));
  },
  date: (f, i) => {
    const dates = dateNames(i);
    const adds = ["add_days", "add_months", "add_working_days"].includes(f.op);
    const working = ["working_days", "add_working_days"].includes(f.op);
    const cantonInputs = state.draft.inputs.filter((x) => ["canton", "postcode"].includes(x.type));
    return h("div", { class: "cr-date" },
      dates.length ? null : h("p", { class: "notice warn" }, t("cr.date_needs_date")),
      h("div", { class: "fields" },
        selectInput(t("cr.date_op"), f.op, DATE_OPS.map((o) => [o, t(`cr.date_op.${o}`)]), (v) => {
          f.op = v;
          f.unit = v.startsWith("add") ? "date" : v === "months_between" ? "months" : v === "years_between" ? "years" : "days";
          if (v.startsWith("add")) { delete f.end; f.amount = f.amount || "30"; } else { delete f.amount; f.end = f.end || dates[0]?.[0]; }
          if (["working_days", "add_working_days"].includes(v) && !f.canton) f.canton = cantonInputs[0]?.name || "VD";
          redraw();
        }),
        selectInput(adds ? t("cr.date_from") : t("cr.date_start"), f.start, [["", t("cr.choose")], ...dates], (v) => { f.start = v; save(); }),
        adds ? null : selectInput(t("cr.date_end"), f.end, [["", t("cr.choose")], ...dates], (v) => { f.end = v; save(); }),
        working ? selectInput(t("cr.date_canton"), f.canton, [...cantonInputs.map((x) => [x.name, `${text(x.label) || x.name} · ${t("cr.kind_of.input")}`]), ...CANTONS.map((k) => [k, k])], (v) => { f.canton = v; save(); }) : null),
      adds ? formulaEditor(t(`cr.date_amount.${f.op}`), f.amount, (v) => { f.amount = v; save(); }, i) : null);
  },
};

function cellInput(labelText, value, unit, onchange, visible = false) {
  const id = nextId("cell");
  const input = h("input", { id, type: "text", inputmode: "decimal", value: toTyped(value, unit), oninput: (e) => onchange(toStored(e.target.value, unit)) });
  if (visible) return h("div", { class: "field cr-cell" }, h("label", { for: id }, labelText + (unit === "ratio" ? " (%)" : "")), input);
  return h("span", { class: "cr-cell" }, h("label", { for: id, class: "visually-hidden" }, labelText), input, unit === "ratio" ? h("span", { class: "cr-suffix", "aria-hidden": "true" }, "%") : null);
}

function stepResult() {
  const d = state.draft;
  d.summary = d.summary || {};
  const names = [...d.inputs, ...d.formulas].filter((x) => x.name);
  const sid = nextId("sum");
  return [
    h("p", { class: "cr-lead" }, t("cr.result_lead")),
    h("section", { class: "cr-card", "aria-labelledby": `${sid}-t` },
      h("h3", { id: `${sid}-t` }, t("cr.summary")),
      langText(t("cr.summary_sentence"), d.summary, (v) => { setText(d.summary, v); save(); }, { hint: t("cr.summary_hint"), placeholder: t("cr.summary_example"), others: true }),
      h("div", { class: "cr-insert", role: "group", "aria-label": t("cr.insert_value") },
        h("span", { class: "hint" }, t("cr.insert_value")),
        names.map((x) => h("button", { type: "button", class: "small cr-chip-button", onclick: () => { setText(d.summary, `${text(d.summary)}${text(d.summary) ? " " : ""}{${x.name}}`); redraw(); } }, text(x.label) || x.name))),
      problemsFor(["summary"])),
    h("h3", { class: "cr-section-title" }, t("cr.messages")),
    h("p", { class: "hint" }, t("cr.messages_lead")),
    h("ol", { class: "cr-cards" }, d.messages.map((m, i) => h("li", { class: `cr-card msg-${m.level}` },
      h("div", { class: "cr-card-head" }, h("span", { class: "cr-num-badge" }, i + 1), h("h3", {}, t("cr.message_n", { n: i + 1 })), moveControls(d.messages, i, t("cr.a_message"))),
      conditionsEditor(m, d.formulas.length, redraw),
      h("div", { class: "fields" },
        langText(t("cr.message_text"), m.text, (v) => { setText(m.text, v); save(); }, { placeholder: t("cr.message_example"), others: true }),
        selectInput(t("cr.message_level"), m.level, [["info", t("cr.level.info")], ["warning", t("cr.level.warning")]], (v) => { m.level = v; save(); })),
    ))),
    d.messages.length < 10 ? h("button", { type: "button", class: "cr-add", onclick: () => { const left = operands()[0]?.[0] || "0"; d.messages.push({ when: [{ left, op: ">", right: "0" }], match: "all", level: "info", text: label("") }); redraw(); } }, t("cr.add_message")) : null,
    problemsFor(["messages"]),
  ];
}

function stepExamples() {
  const d = state.draft;
  const outcomes = state.report?.tests || [];
  return [
    h("p", { class: "cr-lead" }, t("cr.examples_lead")),
    d.tests.length ? null : h("p", { class: "notice" }, t("cr.examples_none")),
    h("ol", { class: "cr-cards" }, d.tests.map((c, i) => {
      const outcome = outcomes.find((o) => o.name === c.name);
      return h("li", { class: "cr-card" },
        h("div", { class: "cr-card-head" }, h("span", { class: "cr-num-badge" }, i + 1), h("h3", {}, c.name || t("cr.example_n", { n: i + 1 }),
          outcome ? h("span", { class: `cr-pill ${outcome.ok ? "ok" : "bad"}` }, outcome.ok ? t("cr.example_ok") : t("cr.example_bad")) : null),
        moveControls(d.tests, i, t("cr.an_example"))),
        h("div", { class: "fields one" }, textInput(t("cr.example_name"), c.name, (v) => { c.name = v; save(); }, { placeholder: t("cr.example_name_hint") })),
        h("p", { class: "cr-given" }, t("cr.example_given"), " ", Object.entries(c.inputs).map(([k, v], j) => [j ? " · " : "", h("strong", {}, text(find(k)?.label) || k), " ", String(v)])),
        h("div", { class: "fields" }, d.formulas.filter((f) => f.name).map((f) => {
          const got = outcome?.got?.[f.name];
          return h("div", { class: "cr-expect" },
            f.unit === "date"
              ? textInput(text(f.label) || f.name, c.expect[f.name], (v) => { c.expect[f.name] = v || undefined; save(); }, { type: "date" })
              : numberInput(text(f.label) || f.name, c.expect[f.name], f.unit, (v) => { c.expect[f.name] = v; save(); }, t("cr.expect_hint")),
          );
        })),
        outcome && !outcome.ok && outcome.error ? h("p", { class: "field-error" }, plain(outcome.error)) : null,
      );
    })),
    h("p", { class: "hint" }, t("cr.examples_how")),
  ];
}

function download(name, body) {
  const url = URL.createObjectURL(new Blob([body], { type: "application/yaml" }));
  const a = h("a", { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function stepSend() {
  const r = state.report;
  const d = state.draft;
  const p = r?.proposal;
  const passed = (r?.tests || []).filter((x) => x.ok).length;
  return [
    h("p", { class: "cr-lead" }, t("cr.send_lead")),
    h("div", { class: "fields" },
      textInput(t("cr.owner"), d.owner, (v) => { d.owner = v.trim().replace(/^@/, ""); save(); }, { hint: t("cr.owner_hint"), spellcheck: "false" }),
      textInput(t("cr.checked_on"), d.checked_on, (v) => { d.checked_on = v; save(); }, { type: "date", hint: t("cr.checked_on_hint") }),
      textInput(t("cr.review_by"), d.review_by, (v) => { d.review_by = v; save(); }, { type: "date", hint: t("cr.review_by_hint") })),
    !r || state.checking ? h("p", { class: "notice" }, t("cr.checking")) : null,
    r && r.ok ? h("div", { class: "cr-ready" }, h("p", { class: "cr-ready-title" }, t("cr.ready")), h("p", {}, t("cr.examples_passed", { ok: passed, n: (r.tests || []).length }))) : null,
    r && !r.ok ? h("div", { class: "notice warn" }, h("p", {}, h("strong", {}, t("cr.to_fix", { n: r.errors.length }))), problems(r.errors, "")) : null,
    r && r.warnings?.length ? h("details", { class: "cr-warnings" }, h("summary", {}, t("cr.remarks", { n: r.warnings.length })), problems(r.warnings, "")) : null,
    h("h3", { class: "cr-section-title" }, t("cr.send_how")),
    h("ol", { class: "cr-howto" }, h("li", {}, t("cr.send1")), h("li", {}, t("cr.send2")), h("li", {}, t("cr.send3"))),
    h("div", { class: "actions" },
      r?.ok && p?.new_file_url ? h("a", { class: "button primary", href: p.new_file_url, target: "_blank", rel: "noopener noreferrer" }, t("cr.propose")) : null,
      p ? h("button", { type: "button", onclick: () => download(`${d.name || "skill"}.yaml`, p.yaml) }, t("cr.download")) : null,
      r?.ok && p && !p.new_file_url ? h("a", { class: "button", href: p.upload_url, target: "_blank", rel: "noopener noreferrer" }, t("cr.upload")) : null),
    p ? h("details", { class: "cr-yaml" }, h("summary", {}, t("cr.see_file", { path: p.path })), h("pre", {}, p.yaml)) : null,
  ];
}

const RENDER = { start: stepStart, about: stepAbout, inputs: stepInputs, values: stepValues, calc: stepCalc, result: stepResult, examples: stepExamples, send: stepSend };

// ------------------------------------------------------------------ "Try it" panel

function tryField(inp) {
  const id = nextId("try");
  const v = state.values[inp.name];
  const set = (x) => { state.values[inp.name] = x; schedule("preview", runPreview, 300); };
  const lab = text(inp.label) || inp.name;
  if (inp.type === "boolean") return h("div", { class: "field check" }, h("label", { for: id }, h("input", { id, type: "checkbox", checked: Boolean(v), onchange: (e) => set(e.target.checked) }), lab));
  let control;
  if (inp.type === "choice") control = h("select", { id, onchange: (e) => set(e.target.value || null) }, h("option", { value: "" }, "—"), (inp.choices || []).map((o) => h("option", { value: o.value, selected: v === o.value }, text(o.label) || o.value)));
  else if (inp.type === "canton") control = h("select", { id, onchange: (e) => set(e.target.value || null) }, h("option", { value: "" }, "—"), CANTONS.map((k) => h("option", { value: k, selected: v === k }, k)));
  else if (inp.type === "date") control = h("input", { id, type: "date", value: v || "", oninput: (e) => set(e.target.value || null) });
  else control = h("input", { id, type: "text", inputmode: inp.type === "postcode" || inp.type === "integer" ? "numeric" : "decimal", value: toTyped(v, inp.unit), oninput: (e) => { const s = toStored(e.target.value, inp.unit); set(typeof s === "number" ? (inp.type === "postcode" || inp.type === "integer" ? Math.trunc(s) : s) : null); } });
  const unit = inp.unit && inp.unit !== "number" ? ` (${inp.unit === "ratio" ? "%" : inp.unit})` : "";
  return field(lab + unit, control, null, id);
}

function renderTry() {
  const panel = document.getElementById("cr-try-body");
  if (!panel) return;
  const d = state.draft;
  if (!d.inputs.length || !d.formulas.length) {
    panel.replaceChildren(h("p", { class: "hint" }, t("cr.try_empty")));
    return;
  }
  const pv = state.preview;
  const res = pv?.ok ? pv.result : null;
  const lang = state.lang;
  panel.replaceChildren(
    h("form", { class: "cr-try-form", onsubmit: (e) => e.preventDefault() }, d.inputs.map(tryField)),
    h("div", { class: "cr-try-result", "aria-live": "polite" },
      res
        ? [
          h("p", { class: "cr-try-head" }, res.headline),
          h("p", { class: "cr-try-big" }, res.display),
          res.results.length > 1 ? h("dl", { class: "cr-try-lines" }, res.results.filter((l) => !(l.label === res.headline && l.display === res.display)).map((l) => [h("dt", {}, l.label), h("dd", {}, l.display)])) : null,
          (res.messages || []).map((m) => h("p", { class: `notice ${m.level === "warning" ? "warn" : ""}` }, m.text[lang] || Object.values(m.text)[0])),
          Object.keys(res.summary || {}).length ? h("p", { class: "cr-try-summary" }, res.summary[lang] || Object.values(res.summary)[0]) : null,
          h("p", { class: `cr-pill ${pv.verified ? "ok" : "bad"}` }, pv.verified ? t("cr.verified") : t("cr.not_verified")),
          h("button", { type: "button", class: "small", onclick: keepExample }, t("cr.keep_example")),
        ]
        : pv && !pv.ok ? h("div", { class: "cr-try-wait" }, h("p", {}, t("cr.try_missing")), problems(pv.errors.slice(0, 4), "")) : h("p", { class: "hint" }, t("cr.live_fill")),
    ),
  );
}

// Keeps the values typed in "Try it" as an example; the expected results are typed by the
// person (worked out by hand), not copied from Heipy.
function keepExample() {
  const d = state.draft;
  const n = d.tests.length + 1;
  d.tests.push({ name: t("cr.example_n", { n }), inputs: { ...tryValues() }, expect: {} });
  save();
  announce(t("cr.example_kept"));
  go(STEPS.indexOf("examples"));
}

// ------------------------------------------------------------------ layout

function renderProgress() {
  const el = document.getElementById("cr-progress");
  if (!el) return;
  const r = state.report;
  if (!r || state.step === 0) {
    el.replaceChildren();
    return;
  }
  el.replaceChildren(h("span", { class: `cr-pill ${r.ok ? "ok" : "todo"}` }, r.ok ? t("cr.status_ready") : t("cr.status_todo", { n: r.errors.length })));
}

function focusLast(selector) {
  const all = root.querySelectorAll(selector);
  all[all.length - 1]?.focus();
}

function go(step) {
  state.step = Math.max(0, Math.min(STEPS.length - 1, step));
  state.adding = false;
  renderStep();
  if (["examples", "send"].includes(STEPS[state.step])) check();
  document.getElementById("cr-step-title")?.focus();
}

function renderStep() {
  const name = STEPS[state.step];
  const nav = h("nav", { class: "cr-stepper", "aria-label": t("cr.steps") },
    h("ol", {}, STEPS.map((s, i) => h("li", { class: i < state.step ? "done" : i === state.step ? "current" : "" },
      h("button", { type: "button", "aria-current": i === state.step ? "step" : null, onclick: () => go(i) },
        h("span", { class: "cr-dot", "aria-hidden": "true" }, i < state.step ? "✓" : i + 1),
        h("span", { class: "cr-step-name" }, t(`cr.step.${s}`)))))));
  const body = h("section", { class: `cr-step step-${name}`, "aria-labelledby": "cr-step-title" },
    h("div", { class: "cr-step-head" },
      h("p", { class: "cr-kicker" }, t("cr.step_of", { n: state.step + 1, total: STEPS.length })),
      h("h2", { id: "cr-step-title", tabindex: "-1" }, t(`cr.step.${name}`)),
      h("p", { id: "cr-progress", class: "cr-progress", role: "status" })),
    RENDER[name](),
    name === "start" ? null : h("div", { class: "actions cr-nav" },
      h("button", { type: "button", onclick: () => go(state.step - 1) }, t("cr.previous")),
      state.step < STEPS.length - 1 ? h("button", { type: "button", class: "primary", onclick: () => go(state.step + 1) }, t("cr.next"), " →") : null));
  const aside = name === "start" ? null : h("aside", { class: "cr-try", "aria-labelledby": "cr-try-title" },
    h("h2", { id: "cr-try-title" }, h("span", { class: "cr-try-dot", "aria-hidden": "true" }), t("cr.try")),
    h("p", { class: "hint" }, t("cr.try_lead")),
    h("div", { id: "cr-try-body" }));
  const layout = h("div", { class: `cr-layout ${aside ? "" : "wide"}` }, body, aside);
  root.replaceChildren(nav, layout);
  renderTry();
  renderProgress();
}

async function loadExample() {
  try {
    const res = await fetch("/community/example", { headers: headers() });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    state.draft = { ...newDraft(), ...(await res.json()) };
    state.draft.owner = "";
    state.draft.fixed_file = true;
    state.values = { ...(state.draft.tests[0]?.inputs || {}) };
    state.report = null;
    save();
    go(1);
    announce(t("cr.example_loaded"));
  } catch (err) {
    announce(String(err));
  }
}

function upgrade(d) {
  const out = { ...newDraft(), ...d };
  out.messages = out.messages || [];
  out.summary = out.summary || {};
  for (const f of out.formulas) f.kind = f.kind || "calc";
  return out;
}

async function start() {
  if (!root) return;
  try {
    const [all, own] = await Promise.all([fetch("/static/i18n.json").then((r) => r.json()), fetch("/static/creator.i18n.json").then((r) => r.json())]);
    state.dict = { ...(all[state.lang] || {}), ...(own[state.lang] || {}) };
    state.fallback = { ...(all.en || {}), ...(own.en || {}) };
  } catch {
    state.dict = {};
  }
  try {
    const saved = JSON.parse(store.getItem(STORE) || store.getItem(OLD_STORE) || "null");
    state.draft = saved ? upgrade(saved) : newDraft();
  } catch {
    state.draft = newDraft();
  }
  state.values = { ...(state.draft.tests?.[0]?.inputs || {}) };
  state.step = hasWork() ? 1 : 0;
  renderStep();
  if (hasWork()) {
    runPreview();
    check();
  }
}

start();

export { shift, parseNumber, toStored, cleaned, slugName, tokens, untokens };
