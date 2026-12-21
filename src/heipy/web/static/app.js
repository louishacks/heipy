// Heipy Playground: a skill library in the browser.
//
// Plain ES module, no build step and no dependency. It talks only to the Heipy HTTP API
// on the same origin (see docs/library.md and docs/playground.md):
//   GET /health, GET /models, GET /skills, GET /skills/{name}, POST /prefill, POST /prefill/document,
//   POST /skills/{name}/run, and GET /privacy when the server offers it.
// Nothing is computed here: the browser shows forms, sends confirmed values and renders the
// result. Every text from the server is inserted as text, never as HTML.
//
// The same script runs the calculator of the server-rendered pages (heipy.pages): when the
// page has an element #app with data-skill, only that skill is shown, in the page's language
// (data-lang), mounted in #app. data-embed marks the iframe of the widget: the page tells its
// parent its height. data-journey and data-carry fill fields from earlier steps of a journey.

const LANGS = ["fr", "de", "it", "en"];
const LANG_KEY = "heipy.lang";
const API_KEY = "heipy.key"; // sessionStorage only: gone when the tab closes
const HEADLINE_KEYS = new Set(["operation", "result", "headline", "unit", "display", "formula", "assumptions", "sources", "summary", "messages"]);

// Storage can be refused (a third-party iframe with blocked storage): then nothing is kept.
function safeStorage(name) {
  try {
    const store = window[name];
    store.getItem("heipy.test");
    return store;
  } catch {
    return { getItem: () => null, setItem: () => {}, removeItem: () => {} };
  }
}
const session = typeof window !== "undefined" ? safeStorage("sessionStorage") : null;

const PAGE = (typeof document !== "undefined" && document.getElementById("app")?.dataset) || null;
const MODEL_KEY = "heipy.model"; // localStorage: the AI model picked in the header
// Requests that call the model: they carry the picked model (GET /models lists the choices).
const MODEL_ROUTES = /^\/(prefill(\/document)?|skills\/[^/?]+\/run|share\/open)$/;
const CARRY_KEY = "heipy.journey."; // sessionStorage: values of the journey's earlier steps

const state = {
  lang: "en",
  dict: {},
  fallback: {},
  health: null,
  models: null,
  skills: [],
  privacy: null,
  suggestions: null, // {query, cards, reason}
  draft: null, // the last pre-filled draft, until the person leaves its skill
  skill: null, // {card, forms} of the open skill
  letters: [], // letter templates: [{name, title, form}]
  result: null,
  busy: false,
};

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

// Only http(s) links are made clickable: never javascript:, data: or other schemes.
function isWebUrl(v) {
  return typeof v === "string" && /^https?:\/\/[^\s]+$/i.test(v);
}

function t(key, vars) {
  let s = state.dict[key] ?? state.fallback[key] ?? key;
  for (const [k, v] of Object.entries(vars || {})) s = s.replaceAll(`{${k}}`, String(v));
  return s;
}

function humanize(name) {
  const s = String(name).replace(/[_-]+/g, " ").trim();
  return s.charAt(0).toUpperCase() + s.slice(1);
}

// Result keys: a shared glossary (out.<key>) in each language, else the key made readable.
function outLabel(key) {
  const skill = state.skill && state.skill.card ? state.skill.card.name : "";
  for (const k of [`out.${skill}.${key}`, `out.${key}`]) if (k in state.dict || k in state.fallback) return t(k);
  return humanize(key);
}

// Rates are ratios in results (0.053): shown as percentages (5.3 %).
const RATE_KEY = /(^|_)rate(_per_period)?$|^cagr$|(^|_)inflation$|^loss_of_purchasing_power$/;

function isRate(key, v) {
  return typeof v === "number" && RATE_KEY.test(String(key)) && Math.abs(v) <= 1;
}

function fmtPercent(v) {
  return `${fmtNumber(Number((v * 100).toPrecision(10)))} %`;
}

function categoryLabel(cat) {
  if (!cat) return t("category.other");
  const key = `category.${cat}`;
  return key in state.dict || key in state.fallback ? t(key) : humanize(cat);
}

const LOCALES = { fr: "fr-CH", de: "de-CH", it: "it-CH", en: "en-CH" };
const NUMBER_LOCALE = "de-CH"; // 1'234.50 in every language, as on Swiss invoices and in results

function fmtNumber(n, decimals) {
  if (typeof n !== "number" || !Number.isFinite(n)) return String(n);
  const abs = Math.abs(n);
  const opts = decimals !== undefined ? { minimumFractionDigits: decimals, maximumFractionDigits: decimals } : Number.isInteger(n) ? { maximumFractionDigits: 0 } : { maximumFractionDigits: abs < 1 ? 6 : 4 };
  return new Intl.NumberFormat(NUMBER_LOCALE, opts).format(n);
}

// Where Python found a value ("row 2, column 'Nom'", "page 3", "line 4"), in the page's language.
function fmtLocation(text) {
  const m = /^(?:row (\d+), )?column '(.*)'$|^(page|line) (\d+)$/.exec(text);
  if (!m) return text;
  if (m[3]) return t(`doc.${m[3]}`, { n: m[4] });
  return m[1] ? t("doc.row_column", { n: m[1], column: m[2] }) : t("doc.column", { column: m[2] });
}

function fmtSize(bytes) {
  return bytes < 1024 ? t("doc.bytes", { n: fmtNumber(bytes) }) : t("doc.kb", { n: fmtNumber(Math.round(bytes / 102.4) / 10) });
}

function fmtDate(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  return new Intl.DateTimeFormat(LOCALES[state.lang], { dateStyle: "medium" }).format(d);
}

// Reads numbers as people type them in Switzerland: 1'234.50, 1 234,50, 1’234, 8,1.
export function parseNumber(text) {
  let s = String(text).trim().replace(/[\s'’`]/g, "");
  if (s === "") return null;
  if (s.includes(",") && s.includes(".")) s = s.replaceAll(",", "");
  else if (s.includes(",")) s = s.replace(",", ".");
  if (!/^[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?$/i.test(s)) return NaN;
  return Number(s);
}

function announce(message) {
  const el = document.getElementById("status");
  el.textContent = "";
  setTimeout(() => (el.textContent = message), 30);
}

// ------------------------------------------------------------------ API

class ApiError extends Error {
  constructor(status, message, detail) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

async function api(path, options = {}) {
  const headers = new Headers(options.headers || {});
  const key = session.getItem(API_KEY);
  if (key) headers.set("Authorization", `Bearer ${key}`);
  const model = pickedModel();
  if (model && MODEL_ROUTES.test(path)) {
    if (options.json !== undefined) options = { ...options, json: { model, ...options.json } };
    else if (options.body instanceof FormData && !options.body.has("model")) options.body.append("model", model);
  }
  if (options.json !== undefined) {
    headers.set("Content-Type", "application/json");
    options = { ...options, method: options.method || "POST", body: JSON.stringify(options.json) };
  }
  let res;
  try {
    res = await fetch(path, { ...options, headers });
  } catch {
    throw new ApiError(0, t("error.network"));
  }
  if (res.ok) return res.json();
  let body = null;
  try {
    body = await res.json();
  } catch {
    /* not JSON */
  }
  const detail = body && body.detail !== undefined ? body.detail : null;
  if (res.status === 401) {
    document.getElementById("key-button").hidden = false;
    openKeyDialog();
    throw new ApiError(401, t("error.auth"), detail);
  }
  if (res.status === 413) throw new ApiError(413, t("error.too_large"), detail);
  if (res.status === 429) {
    const wait = Number.parseInt(res.headers.get("Retry-After") || "", 10);
    throw new ApiError(429, Number.isFinite(wait) ? t("error.rate_wait", { s: wait }) : t("error.rate"), detail);
  }
  if (res.status === 503) throw new ApiError(503, t("error.no_model"), detail);
  const text = typeof detail === "string" ? detail : res.statusText || t("error.generic");
  throw new ApiError(res.status, text, detail);
}

// ------------------------------------------------------------------ i18n

async function loadLanguage(lang) {
  if (!state.allDicts) {
    const res = await fetch("/static/i18n.json");
    state.allDicts = await res.json();
  }
  state.lang = LANGS.includes(lang) ? lang : "en";
  state.dict = state.allDicts[state.lang] || {};
  state.fallback = state.allDicts.en || {};
  document.documentElement.lang = state.lang;
  for (const b of document.querySelectorAll("#lang [data-lang]")) b.setAttribute("aria-pressed", String(b.dataset.lang === state.lang));
  const links = { "pages-link": `/${state.lang}/`, "creator-link": `/${state.lang}/create`, "bench-link": `/${state.lang}/benchmarks` };
  for (const [id, href] of Object.entries(links)) {
    const a = document.getElementById(id);
    if (a) a.href = href;
  }
  for (const el of document.querySelectorAll("[data-i18n]")) el.textContent = t(el.dataset.i18n);
  for (const el of document.querySelectorAll("[data-i18n-label]")) el.setAttribute("aria-label", t(el.dataset.i18nLabel));
  renderPrivacy();
}

function initialLanguage() {
  const asked = new URLSearchParams(location.search).get("lang"); // from the home page's form
  if (LANGS.includes(asked)) return asked;
  const saved = localStorage.getItem(LANG_KEY);
  if (LANGS.includes(saved)) return saved;
  for (const l of navigator.languages || [navigator.language || "en"]) {
    const base = String(l).slice(0, 2).toLowerCase();
    if (LANGS.includes(base)) return base;
  }
  return "fr";
}

function renderPrivacy() {
  const el = document.getElementById("privacy");
  const p = state.privacy;
  if (p && p.stores_content === false) el.textContent = t("privacy.no_storage");
  else el.textContent = t("privacy.default");
  if (state.health && state.health.model) el.textContent += " " + t("privacy.model");
}

// ------------------------------------------------------------------ key dialog

function openKeyDialog() {
  const dialog = document.getElementById("key-dialog");
  if (dialog.open) return;
  document.getElementById("key-input").value = session.getItem(API_KEY) || "";
  dialog.showModal();
}

function setupKeyDialog() {
  const dialog = document.getElementById("key-dialog");
  document.getElementById("key-button").addEventListener("click", openKeyDialog);
  dialog.addEventListener("close", () => {
    const value = document.getElementById("key-input").value.trim();
    if (dialog.returnValue === "save" && value) session.setItem(API_KEY, value);
    if (dialog.returnValue === "clear") session.removeItem(API_KEY);
    if (dialog.returnValue === "save" || dialog.returnValue === "clear") boot();
  });
}

// ------------------------------------------------------------------ routing

function parseRoute() {
  const raw = location.hash.replace(/^#/, "") || "/";
  const [path, query] = raw.split("?");
  const params = new URLSearchParams(query || "");
  const parts = path.split("/").filter(Boolean);
  if (raw.startsWith("share=")) return { view: "share", token: raw.slice("share=".length) };
  if (PAGE) {
    // A skill page: its own skill only; the hash may pick an operation.
    const op = parts[0] === "skill" && parts[1] === PAGE.skill ? params.get("op") : null;
    return { view: "skill", name: PAGE.skill, op: op || PAGE.op || null };
  }
  if (parts[0] === "letter" && parts[1]) return { view: "letter", name: decodeURIComponent(parts[1]) };
  if (parts[0] === "skill" && parts[1]) return { view: "skill", name: decodeURIComponent(parts[1]), op: params.get("op") };
  return { view: "home" };
}

function go(hash) {
  if (location.hash === hash) render();
  else location.hash = hash;
}

function mountPoint() {
  return document.getElementById(PAGE ? "app" : "main");
}

async function render() {
  const route = parseRoute();
  const main = mountPoint();
  if (route.view === "share") {
    await renderShare(main, route.token);
  } else if (route.view === "letter") {
    renderLetter(main, route.name);
  } else if (route.view === "skill") {
    if (state.draft && state.draft.skill !== route.name) state.draft = null;
    if (state.shared && state.shared.skill !== route.name) state.shared = null;
    await renderSkill(main, route);
  } else {
    renderHome(main);
  }
}

function focusHeading(main) {
  if (PAGE) return; // the server wrote the page's heading and title: keep the reader's place
  const h1 = main.querySelector("h1");
  document.title = h1 && parseRoute().view !== "home" ? `${h1.textContent} · Heipy` : "Heipy";
  if (h1) {
    h1.setAttribute("tabindex", "-1");
    h1.focus({ preventScroll: false });
  }
}

// ------------------------------------------------------------------ home

// The home page is the server's /{lang}/ page. The Playground's own home only shows the
// answer to a question asked there (?q=...), or the calculators found for it.
function homeQuery() {
  return new URLSearchParams(location.search).get("q") || "";
}

function renderHome(main) {
  if (!state.suggestions && !homeQuery()) {
    location.replace(`/${state.lang}/`);
    return;
  }
  const hasModel = Boolean(state.health && state.health.model);
  const askInput = h("textarea", {
    id: "ask-input",
    rows: 2,
    maxlength: 4000,
    placeholder: t("home.placeholder"),
    "aria-describedby": "ask-hint",
  });
  askInput.value = state.suggestions ? state.suggestions.query : homeQuery();
  const fileInput = h("input", { id: "home-file", type: "file", accept: ".pdf,.csv,.tsv,.xlsx,.xlsm,.txt,.xml", class: "visually-hidden", onchange: onHomeFile });

  const ask = h(
    "form",
    { class: "ask", onsubmit: onAsk },
    h("label", { for: "ask-input", class: "ask-label" }, t("home.ask_label")),
    h("div", { class: "ask-row" }, askInput, h("button", { type: "submit", class: "primary" }, hasModel ? t("home.ask_button") : t("home.search_button"))),
    h(
      "div",
      { class: "ask-tools" },
      h("p", { id: "ask-hint", class: "hint" }, hasModel ? t("home.hint_model") : t("home.hint_no_model")),
      hasModel ? h("label", { for: "home-file", class: "button ghost" }, t("home.upload")) : null,
      hasModel ? fileInput : null,
    ),
  );
  askInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      ask.requestSubmit();
    }
  });

  main.replaceChildren(
    h("section", { class: "hero" }, h("h1", {}, t("home.title")), ask),
    h("section", { id: "suggestions", "aria-live": "polite" }, renderSuggestions()),
    h("p", {}, h("a", { href: `/${state.lang}/` }, t("home.all_link"))),
  );
  if (state.health === null) main.prepend(h("p", { class: "notice error" }, t("error.server_down")));
  focusHeading(main);
  // A question sent from the home page: asked once, as if typed here.
  if (!state.suggestions && !state.asked && homeQuery()) {
    state.asked = true;
    ask.requestSubmit();
  }
}

async function onAsk(event) {
  event.preventDefault();
  const query = document.getElementById("ask-input").value.trim();
  if (!query || state.busy) return;
  const hasModel = Boolean(state.health && state.health.model);
  await withBusy(event.submitter || event.target.querySelector("button"), async () => {
    if (hasModel) {
      const draft = await api("/prefill", { json: { query } });
      await handleDraft(draft, query);
    } else {
      const cards = await api(`/skills?q=${encodeURIComponent(query)}&lang=${state.lang}`);
      state.suggestions = { query, cards };
      refreshSuggestions();
      announce(t("home.found", { n: cards.length }));
    }
  }, (err) => {
    state.suggestions = { query, cards: [], error: err.message };
    refreshSuggestions();
  });
}

async function onHomeFile(event) {
  const file = event.target.files[0];
  if (!file) return;
  const instruction = document.getElementById("ask-input").value.trim();
  const form = new FormData();
  form.append("file", file);
  if (instruction) form.append("instruction", instruction);
  const label = document.querySelector("label[for=home-file]");
  state.docFile = file;
  await withBusy(label, async () => {
    const draft = await api("/prefill/document", { method: "POST", body: form });
    await handleDraft(draft, instruction);
  }, (err) => {
    state.suggestions = { query: file.name, cards: [], error: err.message };
    refreshSuggestions();
  });
  event.target.value = "";
}

async function handleDraft(draft, query) {
  if (draft.status === "no_match" || !draft.skill) {
    // The candidates are the router's shortlist, often the whole library: not shown.
    state.suggestions = { query, cards: [], reason: t("home.no_match") };
    refreshSuggestions();
    announce(t("home.no_match"));
    return;
  }
  state.draft = draft;
  const op = draft.operation ? `?op=${encodeURIComponent(draft.operation)}` : "";
  // Answer in the language of the question, unless the person chose a language.
  if (draft.lang && draft.lang !== state.lang && LANGS.includes(draft.lang) && !localStorage.getItem(LANG_KEY)) {
    await loadLanguage(draft.lang);
    announce(t("lang.from_request"));
    try {
      state.skills = await api(`/skills?lang=${state.lang}`);
    } catch {
      /* keep the cards already shown */
    }
  }
  go(`#/skill/${encodeURIComponent(draft.skill)}${op}`);
}

function refreshSuggestions() {
  const el = document.getElementById("suggestions");
  if (el) el.replaceChildren(renderSuggestions());
}

function renderSuggestions() {
  const s = state.suggestions;
  if (!s) return "";
  const box = h("div", { class: "suggestions" });
  if (s.error) box.append(h("p", { class: "notice error" }, s.error));
  if (s.reason) box.append(h("p", { class: "notice" }, s.reason));
  if (s.cards.length) {
    box.append(h("h2", {}, t("home.suggested")), h("ul", { class: "cards" }, s.cards.map((c) => h("li", {}, skillCard(c)))));
  } else if (!s.error && !s.reason) {
    box.append(h("p", { class: "notice" }, t("home.nothing")));
  }
  return box;
}

function skillCard(card) {
  return h(
    "a",
    { class: "card", href: `#/skill/${encodeURIComponent(card.name)}` },
    h("span", { class: "card-cat" }, categoryLabel(card.category)),
    h("span", { class: "card-title" }, card.title),
    h("span", { class: "card-desc" }, firstSentence(card.description)),
    card.network ? h("span", { class: "tag" }, t("skill.online_data")) : null,
  );
}

function firstSentence(text) {
  const s = String(text || "");
  const cut = s.search(/[.!?]\s/);
  return cut > 0 && cut < 220 ? s.slice(0, cut + 1) : s.length > 220 ? s.slice(0, 217) + "…" : s;
}

// ------------------------------------------------------------------ skill page

async function renderSkill(main, route) {
  if (!state.skill || state.skill.card.name !== route.name || state.skill.lang !== state.lang) {
    main.replaceChildren(h("p", { class: "notice" }, t("common.loading")));
    try {
      const keep = state.skill && state.skill.card.name === route.name;
      state.skill = await api(`/skills/${encodeURIComponent(route.name)}?lang=${state.lang}`);
      state.skill.lang = state.lang;
      if (!keep) state.result = null; // a new language keeps the result on screen
    } catch (err) {
      main.replaceChildren(h("h1", {}, t("skill.not_found")), h("p", { class: "notice error" }, err.message), h("p", {}, h("a", { href: `/${state.lang}/` }, t("common.back"))));
      focusHeading(main);
      return;
    }
  }
  const { card, forms } = state.skill;
  const draft = state.draft && state.draft.skill === card.name ? state.draft : null;
  let form = forms.find((f) => f.operation === route.op) || (draft && forms.find((f) => f.operation === draft.operation)) || forms[0];

  const head = h(
    "header",
    { class: "skill-head" },
    h("p", { class: "crumbs" }, h("a", { href: `/${state.lang}/` }, t("common.library")), " / ", categoryLabel(card.category)),
    h("h1", {}, card.title),
    h("p", { class: "lead" }, card.description),
    h(
      "p",
      { class: "tags" },
      card.network ? h("span", { class: "tag" }, t("skill.online_data")) : null,
    ),
  );

  const opPicker =
    forms.length > 1
      ? h(
          "fieldset",
          { class: "ops" },
          h("legend", {}, t("skill.operation")),
          forms.map((f) =>
            h(
              "label",
              { class: "op" },
              h("input", {
                type: "radio",
                name: "operation",
                value: f.operation,
                checked: f === form,
                onchange: () => {
                  state.result = null;
                  go(`#/skill/${encodeURIComponent(card.name)}?op=${encodeURIComponent(f.operation)}`);
                },
              }),
              h("span", {}, f.title),
            ),
          ),
        )
      : null;

  // Draft values fill the form of the operation they were found for, and no other.
  const shared = state.shared && state.shared.skill === card.name && (state.shared.operation ?? null) === (form.operation ?? null) ? state.shared : null;
  let values = shared ? shared.display : draft && (draft.operation ?? null) === (form.operation ?? null) ? draft.display || {} : {};
  if (!shared && !draft && !state.result) values = { ...carried(form), ...values };
  const typed = state.typed && state.typed.key === formKey(form) ? state.typed.values : null;
  state.typed = null;
  const formEl = buildForm(form, typed || values, draft);
  main.replaceChildren(
    PAGE ? "" : head,
    carriedNotice(form, values),
    draft && draft.status === "columns" ? renderColumnsCard(card, form, draft) : draft ? renderDraftCard(draft, form, formEl.querySelector("details.advanced") !== null) : renderSkillAsk(card, shared, form, formEl),
    shared ? h("p", { class: "notice" }, t("share.opened", { date: fmtDate(shared.shared_on) })) : "",
    h(
      "section",
      { class: "panel", "aria-labelledby": "form-title" },
      // In the widget the partner's page gives the context: the heading is for screen readers.
      h("h2", { id: "form-title", class: PAGE && PAGE.embed ? "visually-hidden" : null }, t("skill.form_title")),
      opPicker,
      form.description && forms.length === 1 ? h("p", { class: "hint" }, form.description) : null,
      formEl,
      attachDropZone(card, form, formEl) ? null : renderDocumentFill(card, form),
    ),
    h("section", { id: "result", "aria-live": "polite" }, state.result ? renderResult(state.result) : ""),
  );
  focusHeading(main);
}

// "Describe it in your own words" on a calculator's page: the same pre-filled card as on
// the home page, for people who arrive on the page from a search engine.
function renderSkillAsk(card, shared, form, formEl) {
  if (!state.health || !state.health.model || shared || state.result || (PAGE && PAGE.embed)) return "";
  const input = h("textarea", { id: "skill-ask-input", rows: 2, maxlength: 4000, "aria-describedby": "skill-ask-guide skill-ask-hint" });
  const out = h("div", { "aria-live": "polite" });
  const askForm = h(
    "form",
    {
      class: "panel skill-ask",
      onsubmit: async (e) => {
        e.preventDefault();
        const query = input.value.trim();
        if (!query || state.busy) return;
        await withBusy(e.submitter || askForm.querySelector("button"), async () => {
          const draft = await api("/prefill", { json: { query, skill: card.name } });
          if (draft.status === "no_match" || !draft.skill) {
            out.replaceChildren(h("p", { class: "notice" }, t("home.no_match")));
            return;
          }
          state.draft = draft;
          await render();
          const title = document.getElementById("draft-title");
          if (title) {
            title.setAttribute("tabindex", "-1");
            title.focus();
          }
        }, (err) => out.replaceChildren(h("p", { class: "notice error" }, err.message)));
      },
    },
    h("label", { for: "skill-ask-input", class: "ask-label" }, t("skill.ask_title")),
    askGuide(form, formEl, input),
    h("div", { class: "ask-row" }, input, h("button", { type: "submit", class: "primary" }, t("skill.ask_button"))),
    h("p", { id: "skill-ask-hint", class: "hint" }, t("skill.ask_hint")),
    out,
  );
  return askForm;
}

// What to write so that the form gets filled: the labels of its required fields, the other
// fields shown (not folded), and a complete example request when the skill has one.
function askGuide(form, formEl, input) {
  const folded = new Set([...formEl.querySelectorAll("details.advanced [name]")].map((el) => el.name));
  const required = form.fields.filter((f) => f.required);
  const optional = form.fields.filter((f) => !f.required && !folded.has(f.name));
  // A table or group names what each row needs: "Employees (name, gross salary, age)".
  const label = (f) => {
    if (!f.fields || !f.fields.length) return f.label;
    const subs = f.fields.filter((s) => s.required);
    return `${f.label} (${(subs.length ? subs : f.fields.slice(0, 3)).map((s) => (/^.[a-zà-ÿ]/.test(s.label) ? s.label[0].toLowerCase() + s.label.slice(1) : s.label)).join(", ")})`;
  };
  const chips = (fields) => h("ul", { class: "need-chips" }, fields.map((f) => h("li", {}, label(f))));
  const example = state.skill.example;
  return h(
    "div",
    { class: "ask-guide", id: "skill-ask-guide" },
    required.length ? h("div", { class: "need-row" }, h("p", {}, t("skill.ask_needs")), chips(required)) : null,
    optional.length ? h("div", { class: "need-row" }, h("p", {}, t("skill.ask_optional")), chips(optional)) : null,
    example
      ? h(
          "div",
          { class: "ask-example" },
          h("p", {}, h("span", { class: "ask-example-label" }, t("skill.ask_example")), " ", h("q", {}, example)),
          h("button", { type: "button", class: "ghost small", onclick: () => { input.value = example; input.focus(); } }, t("skill.ask_use_example")),
        )
      : null,
  );
}

// ------------------------------------------------------------------ journeys

// Fields named in data-carry take the value typed in an earlier step of the journey (same
// field name). Only those fields, only in this tab, and the person sees and confirms them.
function carryNames() {
  return PAGE && PAGE.journey && PAGE.carry ? PAGE.carry.split(",") : [];
}

function journeyValues() {
  if (!PAGE || !PAGE.journey) return {};
  try {
    return JSON.parse(session.getItem(CARRY_KEY + PAGE.journey) || "{}") || {};
  } catch {
    return {};
  }
}

function carried(form) {
  const names = new Set(form.fields.map((f) => f.name));
  const saved = journeyValues();
  const out = {};
  for (const name of carryNames()) if (names.has(name) && saved[name] !== undefined && saved[name] !== null && saved[name] !== "") out[name] = saved[name];
  return out;
}

function carriedNotice(form, values) {
  const used = Object.keys(carried(form)).filter((k) => values[k] !== undefined);
  return used.length ? h("p", { class: "notice" }, t("journey.carried")) : "";
}

function rememberForJourney(values) {
  if (!PAGE || !PAGE.journey) return;
  const saved = journeyValues();
  for (const [k, v] of Object.entries(values)) if (v !== null && typeof v !== "object") saved[k] = v;
  try {
    session.setItem(CARRY_KEY + PAGE.journey, JSON.stringify(saved));
  } catch {
    /* storage full or refused: the next step starts empty */
  }
}

const ORIGIN_CLASS = { request: "ok", document: "ok", lexicon: "ok", default: "muted", model: "warn" };

// The form's own labels, in the page's language, for paths such as "sales/0/amount".
function labelsOf(fields, paths) {
  const labels = new Map();
  const walk = (items, prefix) => {
    for (const f of items || []) {
      labels.set(prefix + f.name, f.label);
      if (f.fields) walk(f.fields, `${prefix}${f.name}/`);
    }
  };
  walk(fields, "");
  const name = (p) => {
    const parts = String(p).split("/").filter((x) => !/^\d+$/.test(x));
    return labels.get(parts.join("/")) || labels.get(parts[0]) || humanize(parts[parts.length - 1] || p);
  };
  return [...new Set(paths.map(name))].join(", ");
}

// What the person must look at before computing; the rest of the doubts stay quiet.
const TODO_KINDS = ["missing", "invalid", "unsupported", "low_confidence", "unused"];

function todoText(d, form) {
  const fields = labelsOf(form.fields, d.fields || []);
  if (d.kind === "unused") return t("draft.todo.unused", { numbers: (d.numbers || []).map((n) => fmtNumber(n)).join(", ") || "?" });
  if (d.kind === "low_confidence") return t("draft.todo.low_confidence");
  return fields ? t(`draft.todo.${d.kind}`, { fields }) : t(`doubt.${d.kind}`);
}

function renderDraftCard(draft, form, advanced) {
  const doubts = draft.doubts || [];
  const todo = doubts.filter((d) => TODO_KINDS.includes(d.kind));
  const repaired = doubts.filter((d) => d.kind === "repaired").flatMap((d) => d.fields || []);
  const ready = !todo.length;
  const source = draft.document ? t("draft.from_document", { name: draft.document.name }) : draft.query ? t("draft.from_text", { text: draft.query }) : "";
  return h(
    "section",
    { class: `draft ${ready ? "ready" : "review"}`, "aria-labelledby": "draft-title" },
    h("h2", { id: "draft-title" }, ready ? t(draft.document ? "draft.doc_ready_title" : "draft.ready_title") : t("draft.review_title")),
    source ? h("p", { class: "draft-source" }, source) : null,
    h("p", {}, ready ? t(draft.document ? "draft.doc_ready_text" : "draft.ready_text") : t(draft.document ? "draft.doc_review_text" : "draft.review_text")),
    todo.length ? h("ul", { class: "doubts" }, todo.map((d) => h("li", {}, todoText(d, form)))) : null,
    repaired.length ? h("p", { class: "hint" }, t("draft.understood", { fields: labelsOf(form.fields, repaired) })) : null,
    advanced ? h("p", { class: "hint" }, t("draft.defaults")) : null,
    h("p", { class: "draft-actions" }, h("button", { type: "button", class: "link-button", onclick: () => { state.draft = null; render(); } }, t("draft.discard"))),
  );
}

function provenanceFor(draft, path) {
  if (!draft || !draft.fields) return null;
  return draft.fields.find((f) => f.path === path) || null;
}

function doubted(draft, path) {
  if (!draft || !draft.doubts) return false;
  // Defaults are listed in the card but not highlighted: they are often right.
  return draft.doubts.some((d) => TODO_KINDS.includes(d.kind) && (d.fields || []).some((f) => f === path || f.startsWith(`${path}/`)));
}

function provenanceBadge(src) {
  if (!src || src.origin === "default") return null; // defaults are the usual case: no badge
  let text = t(`origin.${src.origin}`);
  const whole = src.evidence && /^(the whole file|sheet '(.*)'|the tables of the PDF) \((\d+) bytes\)$/.exec(src.evidence);
  if (whole) text += `${t("punct.colon")}${t(whole[2] !== undefined ? "doc.whole_sheet" : whole[1] === "the whole file" ? "doc.whole_file" : "doc.whole_pdf", { sheet: whole[2], size: fmtSize(Number(whole[3])) })}`;
  else if (src.evidence) text += `${t("punct.colon")}${t("punct.quote", { text: src.evidence })}`;
  if (src.location) text += ` (${fmtLocation(src.location)})`;
  return h("span", { class: `prov ${ORIGIN_CLASS[src.origin] || ""}` }, text);
}

// ------------------------------------------------------------------ form

function formKey(form) {
  return `${form.skill}/${form.operation ?? ""}`;
}

function fieldId(path) {
  return `f-${path.replace(/[^a-zA-Z0-9_-]/g, "-")}`;
}

// Optional numbers, dates and lists that nobody filled in are folded under "Advanced
// options", when there are enough of them to crowd the form. Choices stay visible.
const FOLDABLE = new Set(["number", "integer", "date", "string", "text_list", "number_list"]);

function filled(v) {
  return v !== undefined && v !== null && v !== "" && !(Array.isArray(v) && !v.length);
}

function advancedFields(form, values, draft) {
  const fromDraft = (name) => {
    const src = provenanceFor(draft, name);
    return src && src.origin !== "default";
  };
  const fold = form.fields.filter((f) => !f.required && FOLDABLE.has(f.type) && !fromDraft(f.name) && !(filled(values[f.name]) && !draft));
  return form.fields.length > 4 && fold.length >= 3 ? fold : [];
}

function buildForm(form, values, draft, options = {}) {
  const errorSummary = h("div", { class: "error-summary", id: "error-summary", tabindex: "-1", hidden: true });
  const advanced = new Set(advancedFields(form, values, draft));
  const main = form.fields.filter((f) => !advanced.has(f));
  const body = h(
    "div",
    { class: "fields" },
    main.map((f) => renderField(f, values[f.name], f.name, draft)),
    advanced.size
      ? h(
          "details",
          { class: "advanced" },
          h("summary", {}, t("form.advanced", { n: advanced.size })),
          h("div", { class: "fields" }, [...advanced].map((f) => renderField(f, values[f.name], f.name, draft))),
        )
      : null,
  );
  const submit = h("button", { type: "submit", class: "primary" }, options.submitLabel || t("form.compute"));
  const el = h(
    "form",
    { class: "skill-form", novalidate: true, onsubmit: (e) => (options.onSubmit || onCompute)(e, form, el) },
    errorSummary,
    body,
    h(
      "div",
      { class: "actions" },
      submit,
      options.extraButtons || null,
      h("button", { type: "button", onclick: () => { state.draft = null; state.result = null; render(); } }, t("form.reset")),
    ),
  );
  el._form = form;
  return el;
}

function describedBy(...ids) {
  return ids.filter(Boolean).join(" ") || null;
}

function fieldLabel(field) {
  return h(
    "span",
    { class: "label-text" },
    field.label,
    field.display === "percent" ? " (%)" : "",
    field.required ? h("span", { class: "req", "aria-hidden": "true" }, " *") : h("span", { class: "opt" }, ` ${t("form.optional")}`),
  );
}

function renderField(field, value, path, draft) {
  const id = fieldId(path);
  const descId = field.description ? `${id}-desc` : null;
  const errId = `${id}-err`;
  const src = provenanceFor(draft, path);
  const wrapClass = `field type-${field.type}${doubted(draft, path) ? " doubt" : ""}`;
  const desc = field.description ? h("span", { class: "hint", id: descId }, field.description) : null;
  const err = h("span", { class: "field-error", id: errId, hidden: true });
  let def = field.default !== null && field.default !== undefined && typeof field.default !== "object" ? field.default : null;
  // The schema's default is the stored ratio (0.01): show it as typed, a percentage (1).
  if (field.display === "percent" && typeof def === "number") def = Number((def * 100).toPrecision(12));
  const initial = value !== undefined && value !== null ? value : def;
  const common = { id, name: path, "data-path": path, "aria-describedby": describedBy(descId, errId), required: field.required };

  if (field.type === "group") {
    const v = value && typeof value === "object" ? value : {};
    return h(
      "fieldset",
      { class: wrapClass, "data-path": path, "data-type": "group" },
      h("legend", {}, fieldLabel(field)),
      desc,
      (field.fields || []).map((sub) => renderField(sub, v[sub.name], `${path}/${sub.name}`, draft)),
      err,
    );
  }
  if (field.type === "table") return renderTable(field, Array.isArray(value) ? value : [], path, draft, wrapClass, desc, err);
  if (field.type === "map") return renderMap(field, value && typeof value === "object" ? value : {}, path, wrapClass, desc, err);

  let control;
  if (field.type === "boolean") {
    control = h("input", { ...common, type: "checkbox", checked: initial === true, "data-type": "boolean" });
    return h("div", { class: `${wrapClass} check` }, h("label", { for: id }, control, " ", fieldLabel(field)), provenanceBadge(src), desc, err);
  }
  if (field.type === "choice") {
    const options = [];
    if (!field.required || initial === null) options.push(h("option", { value: "" }, field.required ? t("form.choose") : "—"));
    const labels = field.choice_labels || {};
    for (const c of field.choices || []) options.push(h("option", { value: String(c), selected: String(c) === String(initial) }, labels[String(c)] || humanize(c)));
    control = h("select", { ...common, "data-type": "choice" }, options);
    control._choices = field.choices || [];
  } else if (field.type === "number" || field.type === "integer") {
    control = h("input", { ...common, type: "text", inputmode: field.type === "integer" ? "numeric" : "decimal", autocomplete: "off", value: initial === null ? "" : fmtAmountInput(initial), "data-type": field.type });
  } else if (field.type === "date") {
    control = h("input", { ...common, type: "date", value: initial ?? "", "data-type": "date" });
  } else if (field.type === "text_list") {
    control = h("textarea", { ...common, rows: 3, "data-type": "text_list", placeholder: t("form.lines_placeholder") });
    control.value = Array.isArray(initial) ? initial.join("\n") : "";
  } else if (field.type === "number_list") {
    control = h("textarea", { ...common, rows: 3, "data-type": "number_list", placeholder: t("form.list_placeholder") });
    control.value = Array.isArray(initial) ? initial.map(fmtInput).join("\n") : "";
  } else {
    const long = field.name === "text" || (field.max_length && field.max_length > 300);
    control = long ? h("textarea", { ...common, rows: 6, "data-type": "string", spellcheck: "false" }) : h("input", { ...common, type: "text", "data-type": "string", maxlength: field.max_length || null });
    control.value = initial ?? "";
  }
  return h(
    "div",
    { class: wrapClass },
    h("label", { for: id }, fieldLabel(field)),
    h("div", { class: field.display === "percent" ? "with-suffix" : "control" }, control, field.display === "percent" ? h("span", { class: "suffix", "aria-hidden": "true" }, "%") : null),
    provenanceBadge(src),
    desc,
    err,
  );
}

// A large amount reads better grouped (25'000); parseNumber reads it back as typed.
function fmtAmountInput(v) {
  if (typeof v !== "number" || Math.abs(v) < 10000) return fmtInput(v);
  return new Intl.NumberFormat(NUMBER_LOCALE, { maximumFractionDigits: 10, useGrouping: true }).format(v);
}

function fmtInput(v) {
  if (typeof v === "number") return String(v);
  return v === null || v === undefined ? "" : String(v);
}

function renderTable(field, rows, path, draft, wrapClass, desc, err) {
  const columns = field.fields || [];
  const tbody = h("tbody");
  const addRow = (row) => {
    const i = tbody.children.length;
    const tr = h(
      "tr",
      { "data-row": "" },
      columns.map((col) => {
        const cell = renderField({ ...col, description: null }, row ? row[col.name] : undefined, `${path}/${i}/${col.name}`, draft);
        // Column headers name the cells: keep labels for screen readers only.
        for (const lab of cell.querySelectorAll("label .label-text")) lab.classList.add("visually-hidden");
        return h("td", {}, cell);
      }),
      h("td", {}, h("button", { type: "button", class: "link-button", "aria-label": t("form.remove_row_n", { n: i + 1 }), onclick: () => { tr.remove(); renumber(); } }, t("form.remove_row"))),
    );
    tbody.append(tr);
  };
  const renumber = () => {
    // Paths carry the row index: keep them in order after a removal.
    [...tbody.children].forEach((tr, i) => {
      for (const el of tr.querySelectorAll("[data-path]")) el.dataset.path = el.dataset.path.replace(new RegExp(`^${path}/\\d+/`), `${path}/${i}/`);
    });
  };
  (rows.length ? rows : [null]).forEach(addRow);
  return h(
    "fieldset",
    { class: `${wrapClass} table-field`, "data-path": path, "data-type": "table" },
    h("legend", {}, fieldLabel(field)),
    desc,
    h("div", { class: "table-scroll" }, h("table", {}, h("thead", {}, h("tr", {}, columns.map((c) => h("th", { scope: "col" }, c.label, c.display === "percent" ? " (%)" : "")), h("th", {}, h("span", { class: "visually-hidden" }, t("form.actions"))))), tbody)),
    h("button", { type: "button", class: "ghost small", onclick: () => addRow(null) }, t("form.add_row")),
    err,
  );
}

function renderMap(field, value, path, wrapClass, desc, err) {
  const list = h("div", { class: "map-rows" });
  const addRow = (k, v) => {
    const row = h(
      "div",
      { class: "map-row", "data-map-row": "" },
      h("input", { type: "text", class: "map-key", value: k ?? "", "aria-label": t("form.map_key"), placeholder: t("form.map_key") }),
      h("span", { "aria-hidden": "true" }, "="),
      h("input", { type: "text", class: "map-value", inputmode: "decimal", value: v === undefined ? "" : fmtInput(v), "aria-label": t("form.map_value"), placeholder: t("form.map_value") }),
      h("button", { type: "button", class: "link-button", onclick: () => row.remove() }, t("form.remove_row")),
    );
    list.append(row);
  };
  for (const [k, v] of Object.entries(value)) addRow(k, v);
  return h(
    "fieldset",
    { class: `${wrapClass} map-field`, "data-path": path, "data-type": "map" },
    h("legend", {}, fieldLabel(field)),
    desc,
    list,
    h("button", { type: "button", class: "ghost small", onclick: () => addRow("", undefined) }, t("form.add_variable")),
    err,
  );
}

// Reads the form back into values (as typed: percentages stay percentages).
function collect(container, fields, prefix, errors) {
  const out = {};
  for (const field of fields) {
    const path = prefix ? `${prefix}/${field.name}` : field.name;
    const v = collectField(container, field, path, errors);
    if (v !== undefined) out[field.name] = v;
  }
  return out;
}

function collectField(container, field, path, errors) {
  if (field.type === "group") {
    const v = collect(container, field.fields || [], path, errors);
    return Object.keys(v).length ? v : undefined;
  }
  if (field.type === "table") {
    const fs = container.querySelector(`fieldset[data-path="${CSS.escape(path)}"]`);
    const rows = [...fs.querySelectorAll("tbody > tr")].map((tr, i) => collect(tr, field.fields || [], `${path}/${i}`, errors));
    const filled = rows.filter((r) => Object.keys(r).length);
    return filled.length ? filled : undefined;
  }
  if (field.type === "map") {
    const fs = container.querySelector(`fieldset[data-path="${CSS.escape(path)}"]`);
    const out = {};
    for (const row of fs.querySelectorAll("[data-map-row]")) {
      const k = row.querySelector(".map-key").value.trim();
      const raw = row.querySelector(".map-value").value;
      if (!k && !raw.trim()) continue;
      const n = parseNumber(raw);
      if (!k || n === null || Number.isNaN(n)) errors.push({ path, message: t("form.bad_variable", { name: k || "?" }) });
      else out[k] = n;
    }
    return Object.keys(out).length ? out : undefined;
  }
  const el = container.querySelector(`[data-path="${CSS.escape(path)}"]:not(fieldset)`);
  if (!el) return undefined;
  if (field.type === "boolean") return el.checked;
  const raw = el.value;
  if (field.type === "choice") {
    if (raw === "") return undefined;
    const match = (el._choices || []).find((c) => String(c) === raw);
    return match !== undefined ? match : raw;
  }
  if (field.type === "number" || field.type === "integer") {
    const n = parseNumber(raw);
    if (n === null) return undefined;
    if (Number.isNaN(n)) errors.push({ path, message: t("form.not_a_number") });
    else if (field.type === "integer" && !Number.isInteger(n)) errors.push({ path, message: t("form.not_an_integer") });
    return n;
  }
  if (field.type === "text_list") {
    const lines = raw.split("\n").map((s) => s.trim()).filter(Boolean);
    return lines.length ? lines : undefined;
  }
  if (field.type === "number_list") {
    const parts = raw.split(/[\n;\t]+|\s{2,}|,\s+/).map((s) => s.trim()).filter(Boolean);
    if (!parts.length) return undefined;
    const nums = parts.map(parseNumber);
    if (nums.some((n) => n === null || Number.isNaN(n))) errors.push({ path, message: t("form.bad_list") });
    return nums;
  }
  return raw.trim() === "" ? undefined : raw;
}

function clearErrors(formEl) {
  for (const el of formEl.querySelectorAll(".field-error")) {
    el.hidden = true;
    el.textContent = "";
  }
  for (const el of formEl.querySelectorAll("[aria-invalid]")) el.removeAttribute("aria-invalid");
  const summary = formEl.querySelector("#error-summary");
  summary.hidden = true;
  summary.replaceChildren();
}

function showErrors(formEl, errors) {
  const summary = formEl.querySelector("#error-summary");
  const items = [];
  for (const e of errors) {
    const target = findFieldForPath(formEl, e.path);
    if (target) {
      const fold = target.wrap.closest("details");
      if (fold) fold.open = true;
      const errEl = target.wrap.querySelector(":scope > .field-error");
      if (errEl) {
        errEl.hidden = false;
        errEl.textContent = errEl.textContent ? `${errEl.textContent} ${e.message}` : e.message;
      }
      if (target.control) target.control.setAttribute("aria-invalid", "true");
    }
    const link = target && target.control ? h("a", { href: `#${target.control.id}`, onclick: (ev) => { ev.preventDefault(); target.control.focus(); } }, e.message) : e.message;
    items.push(h("li", {}, e.path ? `${pathLabel(formEl, e.path)}${t("punct.colon")}` : "", link));
  }
  summary.append(h("h3", {}, t("form.errors_title")), h("ul", {}, items));
  summary.hidden = false;
  summary.focus();
}

function findFieldForPath(formEl, path) {
  let p = path || "";
  while (p) {
    const control = formEl.querySelector(`[data-path="${CSS.escape(p)}"]:not(fieldset)`);
    const fs = formEl.querySelector(`fieldset[data-path="${CSS.escape(p)}"]`);
    if (control) return { control, wrap: control.closest(".field") };
    if (fs) return { control: fs.querySelector("input,select,textarea"), wrap: fs };
    p = p.includes("/") ? p.slice(0, p.lastIndexOf("/")) : "";
  }
  return null;
}

function pathLabel(formEl, path) {
  const target = findFieldForPath(formEl, path);
  if (!target) return humanize(path);
  const label = target.wrap.querySelector("label .label-text, legend .label-text");
  return label ? label.firstChild.textContent : humanize(path);
}

async function onCompute(event, form, formEl) {
  event.preventDefault();
  if (state.busy) return;
  clearErrors(formEl);
  const errors = [];
  const values = collect(formEl, form.fields, "", errors);
  if (errors.length) {
    showErrors(formEl, errors);
    return;
  }
  if (form.operation) values.operation = form.operation;
  const draft = state.draft && state.draft.skill === form.skill ? state.draft : null;
  const body = {
    values,
    operation: form.operation,
    as_typed: true,
    explain: Boolean(state.health && state.health.model),
    request: draft && draft.query ? draft.query : null,
    proposed: draft ? draft.values : null,
  };
  const button = formEl.querySelector("button[type=submit]");
  await withBusy(button, async () => {
    const res = await api(`/skills/${encodeURIComponent(form.skill)}/run`, { json: body });
    rememberForJourney(values);
    state.result = { ...res, form, body, at: new Date().toISOString() };
    const box = document.getElementById("result");
    box.replaceChildren(renderResult(state.result));
    box.querySelector("h2").focus();
    announce(res.result.status === "success" ? t("result.done") : t("result.failed"));
  }, (err) => {
    if (err.status === 422 && err.detail && Array.isArray(err.detail.errors)) showErrors(formEl, err.detail.errors);
    else showErrors(formEl, [{ path: "", message: err.message }]);
  });
}

async function withBusy(button, task, onError) {
  state.busy = true;
  const original = button ? button.textContent : "";
  if (button) {
    button.setAttribute("aria-busy", "true");
    button.disabled = button.tagName === "BUTTON";
    button.textContent = t("common.working");
  }
  announce(t("common.working"));
  try {
    await task();
  } catch (err) {
    if (!(err instanceof ApiError)) console.error(err);
    onError(err instanceof ApiError ? err : new ApiError(0, t("error.generic")));
    announce(err.message || t("error.generic"));
  } finally {
    state.busy = false;
    if (button && button.isConnected) {
      button.removeAttribute("aria-busy");
      button.disabled = false;
      button.textContent = original;
    }
  }
}

// ------------------------------------------------------------------ documents

// The file's headers do not name the fields: the person says which column holds what, then
// Python reads the cells (the same file is sent again, with the chosen columns).
function renderColumnsCard(card, form, draft) {
  const choice = draft.columns;
  const out = h("div", { class: "doc-out", "aria-live": "polite" });
  const selects = choice.targets.map((target, i) => {
    const id = `col-${i}`;
    const select = h(
      "select",
      { id, "data-path": target.path, required: target.required },
      h("option", { value: "" }, target.required ? t("form.choose") : t("columns.none")),
      choice.header.map((name) => h("option", { value: name, selected: name === target.found }, name)),
    );
    return h("div", { class: "field" }, h("label", { for: id }, labelsOf(form.fields, [target.path]), target.required ? h("span", { class: "req", "aria-hidden": "true" }, " *") : null), select);
  });
  const preview = h(
    "div",
    { class: "table-scroll", tabindex: "0", role: "region", "aria-label": t("columns.preview") },
    h("table", { class: "data" }, h("thead", {}, h("tr", {}, choice.header.map((name) => h("th", { scope: "col" }, name)))), h("tbody", {}, choice.preview.map((row) => h("tr", {}, row.map((cell) => h("td", {}, cell)))))),
  );
  const submit = h("button", { type: "submit", class: "primary" }, t("columns.read"));
  return h(
    "form",
    {
      class: "draft review columns",
      "aria-labelledby": "draft-title",
      novalidate: true,
      onsubmit: async (e) => {
        e.preventDefault();
        const missing = selects.map((w) => w.querySelector("select")).filter((el) => el.required && !el.value);
        if (missing.length) {
          out.replaceChildren(h("p", { class: "notice error" }, t("columns.missing", { fields: labelsOf(form.fields, missing.map((el) => el.dataset.path)) })));
          missing[0].focus();
          return;
        }
        if (!state.docFile) return;
        const columns = Object.fromEntries(selects.map((w) => w.querySelector("select")).map((el) => [el.dataset.path, el.value]));
        await uploadDocument(card, form, state.docFile, submit, out, columns);
      },
    },
    h("h2", { id: "draft-title" }, t("columns.title")),
    h("p", { class: "draft-source" }, t("draft.from_document", { name: draft.document ? draft.document.name : "" })),
    h("p", {}, t("columns.text")),
    h("div", { class: "fields" }, selects),
    h("h3", {}, t("columns.preview")),
    preview,
    h("div", { class: "actions" }, submit, h("button", { type: "button", onclick: () => { state.draft = null; render(); } }, t("common.cancel"))),
    out,
  );
}

// Python reads the file (`/prefill/document`) and the form comes back pre-filled.
async function uploadDocument(card, form, file, busy, out, columns = null) {
  const data = new FormData();
  data.append("file", file);
  data.append("skill", card.name);
  if (form.operation) data.append("operation", form.operation);
  if (columns) data.append("columns", JSON.stringify(columns));
  state.docFile = file;
  await withBusy(busy, async () => {
    const draft = await api("/prefill/document", { method: "POST", body: data });
    state.draft = draft;
    state.result = null;
    const op = draft.operation ? `?op=${encodeURIComponent(draft.operation)}` : "";
    go(`#/skill/${encodeURIComponent(card.name)}${op}`);
    announce(t("draft.filled"));
  }, (err) => out.replaceChildren(h("p", { class: "notice error" }, err.message)));
}

const DOC_SUFFIXES = { csv: [".csv", ".tsv", ".txt"], xlsx: [".xlsx", ".xlsm"], pdf: [".pdf"], xml: [".xml"], text: [".txt", ".md"] };

// A field that takes a whole file (`documents` in skill.yaml) gets its own drop zone, under
// the box where the content can also be pasted. Returns false when no field takes files.
function attachDropZone(card, form, formEl) {
  const field = form.fields.find((f) => f.documents && f.documents.length);
  const wrap = field && formEl.querySelector(`#${fieldId(field.name)}`)?.closest(".field");
  if (!wrap) return false;
  const accept = [...new Set(field.documents.flatMap((k) => DOC_SUFFIXES[k] || []))];
  const input = h("input", { type: "file", id: "doc-file", accept: accept.join(","), class: "visually-hidden" });
  const label = h("label", { for: "doc-file", class: "button ghost" }, t("doc.button"));
  const out = h("div", { class: "doc-out", "aria-live": "polite" });
  const send = (file) => file && uploadDocument(card, form, file, label, out);
  input.addEventListener("change", () => { send(input.files[0]); input.value = ""; });
  const zone = h("div", { class: "drop" }, label, input, h("span", { class: "hint" }, t("doc.drop", { types: accept.map((x) => x.slice(1).toUpperCase()).join(", ") })));
  for (const el of [wrap, zone]) {
    el.addEventListener("dragover", (e) => { e.preventDefault(); wrap.classList.add("dragging"); });
    el.addEventListener("dragleave", (e) => { if (!wrap.contains(e.relatedTarget)) wrap.classList.remove("dragging"); });
    el.addEventListener("drop", (e) => { e.preventDefault(); wrap.classList.remove("dragging"); send(e.dataTransfer.files[0]); });
  }
  wrap.querySelector(".control, .with-suffix").after(zone, out);
  return true;
}

function renderDocumentFill(card, form) {
  const hasModel = Boolean(state.health && state.health.model);
  const input = h("input", { type: "file", id: "doc-file", accept: hasModel ? ".pdf,.csv,.tsv,.xlsx,.xlsm,.txt,.xml" : ".csv,.tsv,.xlsx,.xlsm,.txt,.xml", class: "visually-hidden" });
  const out = h("div", { class: "doc-out", "aria-live": "polite" });
  input.addEventListener("change", async () => {
    const file = input.files[0];
    if (!file) return;
    await uploadDocument(card, form, file, label, out);
    input.value = "";
  });
  const label = h("label", { for: "doc-file", class: "button ghost" }, t("doc.button"));
  return h(
    "div",
    { class: "doc-fill" },
    h("h3", {}, t("doc.title")),
    h("p", { class: "hint" }, hasModel ? t("doc.hint_model") : t("doc.hint_no_model")),
    label,
    input,
    out,
  );
}

// ------------------------------------------------------------------ result

function renderValue(v, depth = 0, key = "") {
  if (v === null || v === undefined) return h("span", { class: "muted" }, "—");
  if (typeof v === "number" && /year/i.test(key) && Number.isInteger(v)) return String(v);
  if (isRate(key, v)) return h("span", { class: "num" }, fmtPercent(v));
  if (typeof v === "number") return h("span", { class: "num" }, fmtNumber(v));
  if (typeof v === "boolean") return t(v ? "common.yes" : "common.no");
  if (typeof v === "string") {
    if (isWebUrl(v)) return h("a", { href: v, rel: "noopener noreferrer", target: "_blank" }, v);
    if (ISO_DATE.test(v)) return fmtDate(v);
    return tr(v);
  }
  if (Array.isArray(v)) {
    if (!v.length) return h("span", { class: "muted" }, "—");
    if (v.every((x) => x === null || typeof x !== "object")) {
      if (v.length > 12 || v.some((x) => typeof x === "string" && x.length > 40)) return h("ul", { class: "plain" }, v.map((x) => h("li", {}, renderValue(x, depth + 1))));
      return v.map((x, i) => [i ? ", " : "", renderValue(x, depth + 1)]);
    }
    if (v.every((x) => x && typeof x === "object" && !Array.isArray(x))) {
      const cols = [...new Set(v.flatMap((x) => Object.keys(x)))].slice(0, 10);
      const rows = v.slice(0, 500);
      const kinds = Object.fromEntries(cols.map((c) => [c, columnKind(rows, c)]));
      const cell = (row, c) => {
        const x = row[c];
        if (depth > 3) return JSON.stringify(x);
        if (kinds[c] === "cents" && typeof x === "number") return h("span", { class: "num" }, fmtNumber(x, 2));
        return renderValue(x, depth + 1, c);
      };
      // A wide table scrolls: keyboard users reach it with Tab (WCAG 2.1.1).
      return h(
        "div",
        { class: "table-scroll", tabindex: "0", role: "region", "aria-label": key ? outLabel(key) : t("result.details") },
        h("table", { class: "data" }, h("thead", {}, h("tr", {}, cols.map((c) => h("th", { scope: "col", class: kinds[c] ? "n" : null }, outLabel(c))))), h("tbody", {}, rows.map((row) => h("tr", {}, cols.map((c) => h("td", { class: kinds[c] ? "n" : null }, cell(row, c))))))),
      );
    }
    return h("pre", {}, JSON.stringify(v, null, 2));
  }
  if (depth > 4) return h("pre", {}, JSON.stringify(v, null, 2));
  // Machine copies of a value (end_yyyymmdd) are for programs, not for the reader; empty
  // entries (a schedule that was not asked for) say nothing.
  return h("dl", { class: "kv" }, Object.entries(v).filter(([k, x]) => !/_yyyymmdd$/.test(k) && x !== null && !(Array.isArray(x) && !x.length)).map(([k, x]) => [h("dt", {}, outLabel(k)), h("dd", {}, renderValue(x, depth + 1, /(^|_)rates(_|$)/.test(key) ? `${k}_rate` : k))]));
}

// A column of numbers is right-aligned; amounts in cents (25'375, 25'755.62) all get two decimals.
function columnKind(rows, col) {
  const xs = rows.map((r) => r[col]).filter((x) => x !== null && x !== undefined);
  if (!xs.length || !xs.every((x) => typeof x === "number")) return null;
  if (isRate(col, xs[0])) return "number";
  const cents = xs.some((x) => !Number.isInteger(x)) && xs.every((x) => Math.abs(x * 100 - Math.round(x * 100)) < 1e-6);
  return cents ? "cents" : "number";
}

// The key that holds the same value as `result` names the headline ("net_per_salary").
function resultKey(data) {
  // The last match: results list intermediate values first and the final one last.
  const same = (v) => v === data.result && v !== null && v !== undefined;
  const top = Object.entries(data).filter(([k, v]) => !HEADLINE_KEYS.has(k) && same(v));
  if (top.length) return top[top.length - 1][0];
  const details = Object.entries(data.details && typeof data.details === "object" ? data.details : {}).filter(([, v]) => same(v));
  return details.length ? details[details.length - 1][0] : null;
}

function headlineOf(data) {
  if (!data || typeof data !== "object") return null;
  if (!data.display && typeof data.result !== "number") return null;
  const key = resultKey(data);
  const r = data.result;
  let value = null;
  if (typeof r === "number") {
    if (data.unit === "ratio" || isRate(key, r)) value = fmtPercent(r);
    else if (data.unit === "CHF") value = `CHF ${fmtNumber(r)}`;
    else value = `${fmtNumber(r)}${data.unit ? " " + data.unit : ""}`;
  } else if (typeof r === "string" && ISO_DATE.test(r)) {
    value = fmtDate(r);
  }
  // A sentence written by Python is English: without a translation, other languages show the
  // figure and its label.
  const display = typeof data.display === "string" ? data.display : null;
  const sentence = display && /[a-z]{3,}/i.test(display.replace(/\b(CHF|EUR|USD)\b/g, ""));
  const known = (text) => typeof text === "string" && (state.lang === "en" || tr(text) !== text);
  if (display && (!sentence || known(display) || value === null)) value = tr(display);
  const label = key ? outLabel(key) : known(data.headline) ? tr(data.headline) : null;
  return { value, label };
}

// Sentences the tools write in English, in the page's language (`phrases` of the run,
// from heipy.phrases). A sentence without a template stays in English.
let phrasesNow = {};
function tr(text) {
  return typeof text === "string" && Object.prototype.hasOwnProperty.call(phrasesNow, text) ? phrasesNow[text] : text;
}

// Sentences a community skill's author wrote (heipy.tools.formula): the result sentence and
// the messages whose conditions hold, in the page's language or the one written.
function authored(obj) {
  if (!obj || typeof obj !== "object") return "";
  return obj[state.lang] || obj.en || obj.fr || obj.de || obj.it || "";
}

function renderAuthored(data) {
  if (!data || typeof data !== "object") return null;
  const summary = authored(data.summary);
  const messages = Array.isArray(data.messages) ? data.messages : [];
  if (!summary && !messages.length) return null;
  return h("div", { class: "authored" },
    summary ? h("p", { class: "lead" }, summary) : null,
    messages.map((m) => h("p", { class: `notice ${m.level === "warning" ? "warn" : ""}` }, authored(m.text))));
}

function renderResult(res) {
  phrasesNow = (res.phrases && res.phrases[state.lang]) || {};
  const r = res.result;
  const data = r.data;
  const headline = headlineOf(data);
  const verify = r.outputs && r.outputs.verify ? r.outputs.verify.value : null;
  let rest = data && typeof data === "object" && !Array.isArray(data) ? Object.fromEntries(Object.entries(data).filter(([k]) => !HEADLINE_KEYS.has(k))) : data;
  // "details" under the "Details" heading would be said twice: its entries come up one level.
  if (rest && rest.details && typeof rest.details === "object" && !Array.isArray(rest.details)) {
    const { details, ...others } = rest;
    rest = { ...details, ...others };
  }
  const ok = r.status === "success";

  const section = h(
    "article",
    { class: `result ${ok ? "" : "failed"}`, "aria-labelledby": "result-title" },
    h("div", { class: "print-only print-head" }, h("strong", {}, "Heipy"), ` · ${state.skill.card.title} · ${fmtDate(res.at)}`),
    h("h2", { id: "result-title", tabindex: "-1" }, ok ? t("result.title") : t("result.failed")),
    !ok && r.error ? h("p", { class: "notice error" }, r.error.message || JSON.stringify(r.error)) : null,
    headline ? h("div", { class: "headline" }, headline.label ? h("span", { class: "headline-label" }, headline.label) : null, h("span", { class: "big" }, headline.value)) : null,
    verify ? renderVerify(verify) : null,
    renderAuthored(data),
    r.answer ? h("div", { class: "answer" }, h("h3", {}, t("result.explanation")), h("p", { class: "label generated" }, t("kind.generated_note")), h("p", {}, r.answer)) : null,
    rest && (typeof rest !== "object" || Object.keys(rest).length) ? h("div", { class: "details" }, h("h3", {}, t("result.details")), renderValue(rest)) : null,
    data && data.formula ? h("div", {}, h("h3", {}, t("result.formula")), h("p", { class: "formula" }, data.formula)) : null,
    // Secondary parts are folded: the figure, its check and the details come first.
    data && Array.isArray(data.assumptions) && data.assumptions.length ? h("details", { class: "more" }, h("summary", {}, `${t("result.assumptions")} (${data.assumptions.length})`), h("ul", {}, data.assumptions.map((a) => h("li", {}, tr(a))))) : null,
    renderLetterText(r),
    renderInputs(res),
    renderSources(r.sources || []),
    renderTrace(r),
    h(
      "div",
      { class: "actions result-actions no-print" },
      h("button", { type: "button", class: "primary", onclick: printResult }, t("result.pdf")),
      h("button", { type: "button", onclick: () => downloadJson(res) }, t("result.json")),
      res.form ? h("button", { type: "button", onclick: (e) => shareResult(e, res) }, t("share.button")) : null,
      ok && deadlineOf(data) ? h("button", { type: "button", onclick: (e) => addToCalendar(e, res) }, t("calendar.button")) : null,
      ok && qrBillOf(res) ? h("button", { type: "button", onclick: (e) => downloadQrBill(e, res) }, t("qrbill.pdf")) : null,
      ok && res.body && state.health && state.health.model ? h("button", { type: "button", onclick: (e) => explainSimply(e, res) }, t("result.simple")) : null,
    ),
    h("div", { class: "share-out no-print", "aria-live": "polite" }),
  );
  return section;
}

// ------------------------------------------------------------------ outputs: calendar, letters

const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;

// A result whose value is a date (a last working day, a deadline) can go to a calendar.
function deadlineOf(data) {
  return data && typeof data.result === "string" && ISO_DATE.test(data.result) ? data.result : null;
}

async function addToCalendar(event, res) {
  const data = res.result.data;
  const date = deadlineOf(data);
  const source = (res.result.sources || []).find((s) => s.url);
  const title = `${state.skill.card.title}: ${tr(data.display) || fmtDate(date)}`.slice(0, 200);
  const description = [tr(data.headline), ...(Array.isArray(data.assumptions) ? data.assumptions.map(tr) : [])].filter(Boolean).join("\n").slice(0, 2000);
  await withBusy(event.currentTarget, async () => {
    const blob = await apiBlob("/calendar", { calendar: "Heipy", deadlines: [{ title, date, description: description || null, source_url: source ? source.url : null }] });
    saveBlob(blob, `heipy-${date}.ics`);
    showShareMessage(h("p", { class: "notice" }, t("calendar.done")));
  }, (err) => showShareMessage(h("p", { class: "notice error" }, err.message)));
}

// A valid QR-bill check can be printed as an A4 PDF with its payment part (POST /qr-bill/pdf).
function qrBillOf(res) {
  const data = res.result.data;
  return state.skill && state.skill.card.name === "swiss-qr-bill" && data && data.operation === "check" && data.valid && res.inputs ? res.inputs : null;
}

async function downloadQrBill(event, res) {
  const bill = { ...qrBillOf(res), operation: "check" };
  await withBusy(event.currentTarget, async () => {
    const blob = await apiBlob("/qr-bill/pdf", { bill, language: state.lang });
    saveBlob(blob, "qr-bill.pdf");
  }, (err) => showShareMessage(h("p", { class: "notice error" }, err.message)));
}

// POST that returns a file (PDF, .ics): same errors as api(), the body as a Blob.
async function apiBlob(path, json) {
  const headers = new Headers({ "Content-Type": "application/json" });
  const key = session.getItem(API_KEY);
  if (key) headers.set("Authorization", `Bearer ${key}`);
  let res;
  try {
    res = await fetch(path, { method: "POST", headers, body: JSON.stringify(json) });
  } catch {
    throw new ApiError(0, t("error.network"));
  }
  if (res.ok) return res.blob();
  // Let api() turn the error into a message: replay the body as JSON.
  let body = null;
  try {
    body = await res.json();
  } catch {
    /* not JSON */
  }
  if (res.status === 401) {
    document.getElementById("key-button").hidden = false;
    openKeyDialog();
    throw new ApiError(401, t("error.auth"));
  }
  if (res.status === 429) {
    const wait = Number.parseInt(res.headers.get("Retry-After") || "", 10);
    throw new ApiError(429, Number.isFinite(wait) ? t("error.rate_wait", { s: wait }) : t("error.rate"));
  }
  if (res.status === 413) throw new ApiError(413, t("error.too_large"));
  const detail = body && body.detail !== undefined ? body.detail : null;
  throw new ApiError(res.status, typeof detail === "string" ? detail : t("error.generic"), detail);
}

function saveBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = h("a", { href: url, download: filename });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

// A skill output that drafts a letter ({applicable, text, blanks}), e.g. a rent reduction request.
function renderLetterText(r) {
  const out = Object.values(r.outputs || {}).map((o) => o.value).find((v) => v && typeof v === "object" && "blanks" in v && "text" in v);
  if (!out || !out.applicable || !out.text) return null;
  const copy = async (e) => {
    try {
      await navigator.clipboard.writeText(out.text);
      e.target.textContent = t("letter.copied");
    } catch {
      e.target.textContent = t("letter.copy_failed");
    }
  };
  return h(
    "div",
    { class: "letter-text" },
    h("h3", {}, t("letter.ready")),
    out.blanks && out.blanks.length ? h("p", { class: "hint" }, t("letter.blanks", { blanks: out.blanks.join(", ") })) : null,
    h("pre", { class: "letter-body", tabindex: "0" }, out.text),
    (out.notes || []).map((n) => h("p", { class: "hint" }, n)),
    h(
      "div",
      { class: "actions no-print" },
      h("button", { type: "button", onclick: copy }, t("letter.copy")),
      h("button", { type: "button", onclick: () => saveBlob(new Blob([out.text], { type: "text/plain;charset=utf-8" }), "heipy-letter.txt") }, t("letter.download_text")),
    ),
  );
}

function letterTitle(letter) {
  const key = `letters.${letter.name}.title`;
  return key in state.dict || key in state.fallback ? t(key) : letter.title;
}

function localizeLetterForm(form) {
  const walk = (fields) =>
    fields.map((f) => {
      const key = `letterfield.${f.name}`;
      const label = key in state.dict || key in state.fallback ? t(key) : f.label;
      const translated = (f.choices || []).filter((v) => `letterchoice.${f.name}.${v}` in state.dict || `letterchoice.${f.name}.${v}` in state.fallback);
      const choiceLabels = f.name === "language" ? { fr: "Français", de: "Deutsch", it: "Italiano", en: "English" } : translated.length ? Object.fromEntries(translated.map((v) => [String(v), t(`letterchoice.${f.name}.${v}`)])) : f.choice_labels;
      return { ...f, label, description: state.dict[`${key}.desc`] ?? (state.lang === "en" ? f.description : null), choice_labels: choiceLabels, fields: f.fields ? walk(f.fields) : f.fields };
    });
  return { ...form, fields: walk(form.fields) };
}

function renderLetter(main, name) {
  const letter = state.letters.find((l) => l.name === name);
  if (!letter) {
    main.replaceChildren(h("h1", {}, t("letters.not_found")), h("p", {}, h("a", { href: `/${state.lang}/` }, t("common.back"))));
    focusHeading(main);
    return;
  }
  state.skill = null;
  const form = localizeLetterForm(letter.form);
  const defaults = { language: state.lang, date: new Date().toISOString().slice(0, 10) };
  const preview = h("section", { id: "result", "aria-live": "polite" });
  const download = h("button", { type: "button" }, t("letters.pdf"));
  const formEl = buildForm(form, defaults, null, {
    submitLabel: t("letters.preview"),
    onSubmit: (e, f, el) => onLetter(e, f, el, name, "json", preview),
    extraButtons: download,
  });
  download.addEventListener("click", (e) => onLetter(e, form, formEl, name, "pdf", preview));
  main.replaceChildren(
    h("header", { class: "skill-head" }, h("p", { class: "crumbs" }, h("a", { href: `/${state.lang}/` }, t("common.library")), " / ", t("letters.title")), h("h1", {}, letterTitle(letter)), h("p", { class: "lead" }, t(`letters.${name}.desc`))),
    h("section", { class: "panel", "aria-labelledby": "form-title" }, h("h2", { id: "form-title" }, t("skill.form_title")), formEl),
    preview,
  );
  focusHeading(main);
}

async function onLetter(event, form, formEl, name, format, preview) {
  event.preventDefault();
  if (state.busy) return;
  clearErrors(formEl);
  const errors = [];
  const values = collect(formEl, form.fields, "", errors);
  if (errors.length) {
    showErrors(formEl, errors);
    return;
  }
  const button = event.submitter || event.currentTarget;
  await withBusy(button, async () => {
    if (format === "pdf") {
      const blob = await apiBlob(`/letters/${encodeURIComponent(name)}`, values);
      saveBlob(blob, `${name}.pdf`);
      announce(t("letters.downloaded"));
      return;
    }
    const out = await api(`/letters/${encodeURIComponent(name)}?format=json`, { json: values });
    preview.replaceChildren(renderLetterPreview(out));
    preview.querySelector("h2").focus();
  }, (err) => showErrors(formEl, [{ path: "", message: err.message }]));
}

function renderLetterPreview(out) {
  const l = out.letter;
  const check = out.check || {};
  return h(
    "article",
    { class: "result", "aria-labelledby": "letter-title" },
    h("h2", { id: "letter-title", tabindex: "-1" }, t("letters.preview_title")),
    h(
      "div",
      { class: "letter-page" },
      h("p", {}, l.sender.name, (l.sender.address || []).map((a) => [h("br"), a])),
      h("p", { class: "letter-recipient" }, l.recipient.name, (l.recipient.address || []).map((a) => [h("br"), a])),
      h("p", {}, `${l.place}, ${fmtDate(l.date)}`, l.delivery ? [h("br"), h("strong", {}, l.delivery)] : null),
      h("p", {}, h("strong", {}, l.subject)),
      h("p", {}, l.salutation),
      l.paragraphs.map((p) => h("p", {}, p)),
      h("p", {}, l.closing),
      h("p", {}, l.signatories.map((s, i) => [i ? h("br") : null, s])),
      l.enclosures && l.enclosures.length ? h("p", {}, `${l.enclosures_label}: ${l.enclosures.join(", ")}`) : null,
      l.reply_form && l.reply_form.length ? h("div", { class: "letter-reply" }, h("hr"), h("p", {}, h("strong", {}, l.reply_form[0])), l.reply_form.slice(1).map((p) => h("p", {}, p))) : null,
    ),
    check.citations && check.citations.length
      ? h("div", { class: "sources" }, h("h3", {}, t("letters.citations")), h("ul", {}, check.citations.map((c) => h("li", {}, isWebUrl(c.url) ? h("a", { href: c.url, rel: "noopener noreferrer", target: "_blank" }, `art. ${c.article} ${c.code}`) : `art. ${c.article} ${c.code}`, c.title ? ` — ${c.title}` : ""))))
      : null,
    out.notes && out.notes.length ? h("div", {}, h("h3", {}, t("letters.notes")), h("ul", {}, out.notes.map((n) => h("li", {}, n)))) : null,
  );
}

async function explainSimply(event, res) {
  await withBusy(event.currentTarget, async () => {
    const again = await api(`/skills/${encodeURIComponent(res.form.skill)}/run`, { json: { ...res.body, style: "simple" } });
    state.result = { ...res, result: again.result, simple: true };
    const box = document.getElementById("result");
    box.replaceChildren(renderResult(state.result));
    const answer = box.querySelector(".answer h3");
    if (answer) answer.scrollIntoView({ block: "center" });
    announce(t("result.done"));
  }, (err) => showShareMessage(h("p", { class: "notice error" }, err.message)));
}

function showShareMessage(node) {
  const out = document.querySelector("#result .share-out");
  if (out) out.replaceChildren(node);
}

async function shareResult(event, res) {
  await withBusy(event.currentTarget, async () => {
    const shared = await api("/share", { json: { skill: res.form.skill, operation: res.form.operation, values: res.body ? res.body.values : res.inputs, as_typed: Boolean(res.body) } });
    const url = `${location.origin}${PAGE && PAGE.share ? PAGE.share : location.pathname}#${shared.fragment}`;
    const input = h("input", { type: "text", readonly: true, value: url, id: "share-url", onfocus: (e) => e.target.select() });
    let copied = false;
    try {
      await navigator.clipboard.writeText(url);
      copied = true;
    } catch {
      /* clipboard refused: the link is shown to copy by hand */
    }
    showShareMessage(
      h("div", { class: "share-box" }, h("label", { for: "share-url" }, copied ? t("share.copied") : t("share.copy")), input, h("p", { class: "hint" }, t("share.note"))),
    );
    input.focus();
  }, (err) => showShareMessage(h("p", { class: "notice error" }, err.message)));
}

// A shared link carries the skill and its inputs only: the server recomputes the result.
async function renderShare(main, token) {
  main.replaceChildren(h("p", { class: "notice" }, t("common.loading")));
  let opened;
  try {
    // No explanation by default: the values come from the link, unchecked. "Explain simply" stays available.
    opened = await api("/share/open", { json: { token, explain: false } });
  } catch (err) {
    main.replaceChildren(h("h1", {}, t("share.invalid")), h("p", { class: "notice error" }, err.message), h("p", {}, h("a", { href: `/${state.lang}/` }, t("common.back"))));
    focusHeading(main);
    return;
  }
  const name = opened.result.skill;
  try {
    state.skill = await api(`/skills/${encodeURIComponent(name)}?lang=${state.lang}`);
    state.skill.lang = state.lang;
  } catch (err) {
    main.replaceChildren(h("h1", {}, t("skill.not_found")), h("p", { class: "notice error" }, err.message));
    return;
  }
  const operation = opened.inputs.operation ?? null;
  const form = state.skill.forms.find((f) => (f.operation ?? null) === operation) || state.skill.forms[0];
  state.draft = null;
  state.shared = { skill: name, operation, shared_on: opened.shared_on, display: toDisplay(form, opened.inputs) };
  const body = { values: { ...state.shared.display, ...(operation ? { operation } : {}) }, operation, as_typed: true, explain: Boolean(state.health && state.health.model) };
  state.result = { result: opened.result, inputs: opened.inputs, phrases: opened.phrases, edits: null, form, body, at: new Date().toISOString() };
  await renderSkill(main, { name, op: operation });
}

// Ratios stored by the skill are typed as percentages in the form (0.081 -> 8.1).
function toDisplay(form, values) {
  const out = { ...values };
  for (const f of form.fields) {
    if (f.display === "percent" && typeof out[f.name] === "number") out[f.name] = Number((out[f.name] * 100).toPrecision(12));
  }
  return out;
}

function renderVerify(v) {
  if (v.consistent === true) return h("p", { class: "verify ok" }, "✓ ", t("result.verified"), v.method && state.lang === "en" ? h("span", { class: "hint" }, ` (${v.method})`) : null);
  if (v.consistent === false) return h("p", { class: "verify warn" }, "⚠ ", t("result.not_verified"));
  return null;
}

function renderInputs(res) {
  const edits = res.edits;
  const changed = Array.isArray(edits) ? edits.filter((p) => p !== "operation") : [];
  const fields = (res.form && res.form.fields) || [];
  const byName = new Map(fields.map((f) => [f.name, f]));
  const shown = (k, v) => {
    const f = byName.get(k);
    if (f && f.choice_labels && v !== null && typeof v !== "object" && f.choice_labels[String(v)]) return f.choice_labels[String(v)];
    if (f && f.display === "percent" && typeof v === "number") return fmtPercent(v);
    return renderValue(v, 1, k);
  };
  const entries = Object.entries(res.inputs || {}).filter(([k]) => k !== "operation");
  // A value left at its default was not changed by the person, even if the draft omitted it.
  const atDefault = (p) => {
    const f = byName.get(p);
    return f && f.default !== undefined && f.default !== null && String(res.inputs[p]) === String(f.default);
  };
  const edited = changed.filter((p) => !atDefault(p));
  return h(
    "details",
    { class: "inputs more" },
    h("summary", {}, t("result.inputs")),
    h("dl", { class: "kv" }, entries.map(([k, v]) => [h("dt", {}, byName.has(k) ? byName.get(k).label : outLabel(k)), h("dd", {}, shown(k, v))])),
    edited.length ? h("p", { class: "hint" }, t("result.edited", { fields: labelsOf(fields, edited) })) : null,
  );
}

function renderSources(sources) {
  if (!sources.length) return h("div", { class: "sources" }, h("h3", {}, t("result.sources")), h("p", { class: "hint" }, t("result.no_sources")));
  return h(
    "details",
    { class: "sources more" },
    h("summary", {}, t("result.sources_n", { n: sources.length })),
    h(
      "ol",
      {},
      sources.map((s) =>
        h(
          "li",
          {},
          h("strong", {}, tr(s.institution || "")),
          s.title ? [" — ", tr(s.title)] : "",
          s.dataset_id ? h("span", { class: "tag muted" }, s.dataset_id) : null,
          h(
            "span",
            { class: "source-meta" },
            [s.period ? `${t("source.period")}${t("punct.colon")}${tr(s.period)}` : null, s.units ? `${t("source.units")}${t("punct.colon")}${tr(s.units)}` : null, s.retrieved_at ? `${t("source.retrieved")}${t("punct.colon")}${fmtDate(s.retrieved_at)}` : null, s.licence ? `${t("source.licence")}${t("punct.colon")}${tr(s.licence)}` : null]
              .filter(Boolean)
              .join(" · "),
          ),
          s.url ? (isWebUrl(s.url) ? h("a", { href: s.url, rel: "noopener noreferrer", target: "_blank", class: "source-url" }, s.url) : h("span", { class: "source-url" }, s.url)) : null,
        ),
      ),
    ),
  );
}

function renderTrace(r) {
  const steps = (r.trace && r.trace.steps) || [];
  const outputs = Object.entries(r.outputs || {});
  return h(
    "details",
    { class: "trace" },
    h("summary", {}, t("result.trace")),
    h("p", { class: "hint" }, t("result.trace_hint")),
    h(
      "div",
      { class: "table-scroll" },
      h(
        "table",
        { class: "data" },
        h("thead", {}, h("tr", {}, ["#", t("trace.step"), t("trace.kind"), t("trace.by"), t("trace.status"), t("trace.time")].map((c) => h("th", { scope: "col" }, c)))),
        h(
          "tbody",
          {},
          steps.map((s, i) =>
            h(
              "tr",
              {},
              h("td", {}, String(i + 1)),
              h("td", {}, h("code", {}, s.id)),
              h("td", {}, t(`step.${s.type}`)),
              h("td", {}, s.tool ? h("code", {}, s.tool) : s.model ? s.model : "Python"),
              h("td", { class: s.status === "success" ? "ok" : s.status === "skipped" ? "muted" : "warn" }, t(`status.${s.status}`), s.attempts > 1 ? ` (×${s.attempts})` : "", s.error ? h("span", { class: "hint" }, ` ${s.error.message || s.error}`) : null),
              h("td", { class: "num" }, s.duration_ms !== null && s.duration_ms !== undefined ? `${fmtNumber(Math.round(s.duration_ms * 10) / 10)} ms` : "—"),
            ),
          ),
        ),
      ),
    ),
    outputs.map(([name, o]) =>
      h(
        "details",
        { class: "output" },
        h("summary", {}, h("code", {}, name), " ", h("span", { class: `label ${o.kind}` }, t(`kind.${o.kind}`))),
        h("pre", {}, JSON.stringify(o.value, null, 2)),
      ),
    ),
    h("p", { class: "hint" }, t("result.run_id", { id: r.run_id })),
  );
}

function printResult() {
  const article = document.querySelector("#result .result");
  if (!article) return;
  const opened = [...article.querySelectorAll("details:not([open])")];
  for (const d of opened) d.open = true;
  document.body.classList.add("printing");
  window.print();
  document.body.classList.remove("printing");
  for (const d of opened) d.open = false;
}

function downloadJson(res) {
  const blob = new Blob([JSON.stringify({ result: res.result, inputs: res.inputs, edits: res.edits }, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const a = h("a", { href: url, download: `heipy-${res.result.skill}-${res.result.run_id.slice(0, 8)}.json` });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

// ------------------------------------------------------------------ model choice

function pickedModel() {
  const saved = localStorage.getItem(MODEL_KEY);
  const ids = (state.models && state.models.choices || []).map((c) => c.id);
  return saved && ids.includes(saved) ? saved : null;
}

// The header's model menu, shown only when the server offers more than one model.
function setupModelPick() {
  const wrap = document.getElementById("model-pick");
  const select = document.getElementById("model-select");
  const choices = (state.models && state.models.choices) || [];
  if (!wrap || !select || choices.length < 2) return;
  const current = pickedModel() || state.models.default;
  select.replaceChildren(...choices.map((c) => {
    const option = h("option", { value: c.id }, c.label);
    option.selected = c.id === current;
    return option;
  }));
  select.addEventListener("change", () => {
    if (select.value === state.models.default) localStorage.removeItem(MODEL_KEY);
    else localStorage.setItem(MODEL_KEY, select.value);
    announce(t("model.changed"));
  });
  wrap.hidden = false;
}

// ------------------------------------------------------------------ boot

async function boot() {
  try {
    state.health = await api("/health");
  } catch {
    state.health = null;
  }
  try {
    state.models = await api("/models");
  } catch {
    state.models = null;
  }
  setupModelPick();
  if (!PAGE) {
    // The library and letter cards: only the Playground's home shows them.
    try {
      state.skills = await api(`/skills?lang=${state.lang}`);
      state.skillsError = null;
    } catch (err) {
      state.skills = [];
      // Say why (access key needed, too many requests...) rather than a bare failure.
      state.skillsError = err instanceof ApiError && err.status ? err.message : null;
    }
    try {
      state.letters = await api("/letters");
    } catch {
      state.letters = [];
    }
  }
  try {
    state.privacy = await api("/privacy");
  } catch {
    state.privacy = null;
  }
  renderPrivacy();
  await render();
}

// In the widget's iframe: tell the embedding page how tall the content is, so that its
// frame needs no scroll bar. Only a number is sent, never a value or a result.
function reportHeight() {
  if (!PAGE || !PAGE.embed || window.parent === window) return;
  let last = 0;
  const send = () => {
    const height = Math.ceil(document.body.getBoundingClientRect().height);
    if (height === last) return;
    last = height;
    window.parent.postMessage({ type: "heipy:height", height }, "*");
  };
  new ResizeObserver(send).observe(document.body);
  send();
}

async function start() {
  await loadLanguage(PAGE ? PAGE.lang : initialLanguage());
  setupKeyDialog();
  if (session.getItem(API_KEY)) document.getElementById("key-button").hidden = false;
  reportHeight();
  if (PAGE) {
    window.addEventListener("hashchange", () => render());
    await boot();
    return;
  }
  // A plain visit goes straight to the home page, before anything is loaded.
  if (parseRoute().view === "home" && !homeQuery()) {
    location.replace(`/${state.lang}/`);
    return;
  }
  document.getElementById("lang").addEventListener("click", async (e) => {
    const button = e.target.closest("[data-lang]");
    if (!button || button.dataset.lang === state.lang) return;
    // Keep what was typed: the form is rebuilt with labels in the new language.
    const formEl = document.querySelector("form.skill-form");
    if (formEl && formEl._form) state.typed = { key: formKey(formEl._form), values: collect(formEl, formEl._form.fields, "", []) };
    localStorage.setItem(LANG_KEY, button.dataset.lang);
    await loadLanguage(button.dataset.lang);
    try {
      state.skills = await api(`/skills?lang=${state.lang}`);
    } catch {
      /* keep the cards already shown */
    }
    await render();
  });
  window.addEventListener("hashchange", () => render());
  await boot();
}

if (typeof document !== "undefined" && (PAGE || document.getElementById("main"))) start();
