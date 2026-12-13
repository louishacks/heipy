// Heipy closing pre-review of a client file (page /{lang}/prereview).
//
// Plain ES module, no build step and no dependency. The documents are read as text in this
// browser and sent once to POST /skills/swiss-closing-prereview/run; nothing is stored.
// Python computes every finding, lead and question; the model only writes the note
// (`answer`). Every text is inserted as text, never as HTML.

const API_KEY = "heipy.key";
const SKILL = "swiss-closing-prereview";
const DEMO = {
  balance: "/static/demo/balance-2026.csv",
  journal: "/static/demo/journal-2026.csv",
  bank: "/static/demo/releve-camt053-2026-12.xml",
  vat: "298400; 312600; 305200; 325600",
  ahv: "404500",
  legal_form: "ag",
  year_end: "2026-12-31",
};
const FILES = ["balance", "journal", "bank"];
const MAX_FILE = 5 * 1024 * 1024;

const root = document.getElementById("prereview");
const state = {
  lang: root?.dataset.lang || "en",
  dict: {},
  fallback: {},
  files: {},
  running: false,
  last: null,
  data: null,
  phrases: {},
  explanations: [],
  reviews: {},
  client: "",
};

function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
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

const $ = (id) => document.getElementById(id);

function session() {
  try {
    return window.sessionStorage;
  } catch {
    return { getItem: () => null };
  }
}

const money = (x) =>
  new Intl.NumberFormat("de-CH", { style: "currency", currency: "CHF" }).format(x);

function date(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || "");
  return m ? `${m[3]}.${m[2]}.${m[1]}` : iso || "";
}

// Amounts as people type them: 298'400, 298 400, 298400.50; a list split by ; or new lines.
function amount(text) {
  const clean = text.replace(/[’'\s]/g, "").replace(/^CHF/i, "");
  return /^\d+(\.\d+)?$/.test(clean) ? Number(clean) : null;
}

function amounts(text) {
  const parts = text.split(/[;\n]+/).map((s) => s.trim()).filter(Boolean);
  const values = parts.map(amount);
  const bad = parts.find((p, i) => values[i] === null);
  if (bad !== undefined) throw new Error(t("pr.bad_number", { value: bad }));
  return values;
}

function loaded(key, name) {
  $(`pr-${key}-loaded`).textContent = name ? t("pr.file_loaded", { name }) : "";
}

async function readFile(key, input) {
  const file = input.files && input.files[0];
  if (!file) {
    delete state.files[key];
    loaded(key, "");
    return;
  }
  if (file.size > MAX_FILE) {
    input.value = "";
    showError(t("error.too_large"));
    return;
  }
  state.files[key] = { name: file.name, text: await file.text() };
  loaded(key, file.name);
}

async function loadDemo() {
  for (const key of FILES) {
    const res = await fetch(DEMO[key]);
    const name = DEMO[key].split("/").pop();
    state.files[key] = { name, text: await res.text() };
    $(`pr-${key}`).value = "";
    loaded(key, name);
  }
  $("pr-vat").value = DEMO.vat;
  $("pr-ahv").value = DEMO.ahv;
  $("pr-legal_form").value = DEMO.legal_form;
  $("pr-year_end").value = DEMO.year_end;
  showError("");
}

function showError(text) {
  $("pr-error").textContent = text;
}

function values() {
  if (!state.files.balance) throw new Error(t("pr.need_balance"));
  const v = { year_end: $("pr-year_end").value, trial_balance: state.files.balance.text };
  if ($("pr-legal_form").value) v.legal_form = $("pr-legal_form").value;
  if (state.files.journal) v.journal = state.files.journal.text;
  if (state.files.bank) v.bank_statement = state.files.bank.text;
  const vat = $("pr-vat").value.trim();
  if (vat) v.declared_turnover = amounts(vat);
  const ahv = $("pr-ahv").value.trim();
  if (ahv) {
    const x = amount(ahv);
    if (x === null) throw new Error(t("pr.bad_number", { value: ahv }));
    v.ahv_wages = x;
  }
  if (state.explanations.length) v.explanations = state.explanations;
  return v;
}

async function post(path, body) {
  const res = await fetch(path, { method: "POST", headers: authHeaders(), body: JSON.stringify(body) });
  const json = await res.json().catch(() => null);
  if (res.status === 401) throw new Error(t("pr.auth"));
  if (!res.ok) {
    const detail = json && typeof json.detail === "string" ? json.detail : res.statusText;
    throw new Error(t("pr.error", { message: detail }));
  }
  return json;
}

// Two passes: the findings come back at once (Python only), the model's note after.
async function analyse(values) {
  return post(`/skills/${SKILL}/run`, { values, as_typed: false, explain: false });
}

async function run(event) {
  event.preventDefault();
  if (state.running) return;
  showError("");
  let v;
  try {
    v = values();
  } catch (err) {
    showError(err.message);
    return;
  }
  const button = $("pr-run");
  state.running = true;
  button.disabled = true;
  button.textContent = t("pr.running");
  try {
    const json = await analyse(v);
    state.last = { values: v, note: undefined, noteKeys: null };
    state.reviews = {};
    render(json);
    writeNote();
  } catch (err) {
    showError(err.message || t("error.generic"));
  } finally {
    state.running = false;
    button.disabled = false;
    button.textContent = t("pr.run");
  }
}

// After an explanation is given or taken back: the findings are computed again at once.
async function recompute() {
  if (!state.last) return;
  const v = { ...state.last.values };
  if (state.explanations.length) v.explanations = state.explanations;
  else delete v.explanations;
  try {
    const json = await analyse(v);
    state.last.values = v;
    render(json);
  } catch (err) {
    showError(err.message || t("error.generic"));
  }
}

const findingKeys = () => (state.data?.findings || []).map((f) => f.key).join("\n");

async function writeNote() {
  const box = $("pr-note-box");
  if (!box || !state.last) return;
  const keys = findingKeys();
  box.replaceChildren(h("p", { class: "hint pr-writing" }, t("pr.note_writing")));
  try {
    const json = await post(`/skills/${SKILL}/run`, {
      values: state.last.values,
      as_typed: false,
      explain: true,
      request: t("pr.request"),
    });
    state.last.note = (json.result || {}).answer || null;
    state.last.noteKeys = keys;
  } catch {
    state.last.note = null;
  }
  showNote();
}

function showNote() {
  const box = $("pr-note-box");
  if (!box || !state.last) return;
  box.replaceChildren();
  const stale = state.last.note && state.last.noteKeys !== findingKeys();
  if (state.last.note) box.append(h("div", { class: "pr-note" }, state.last.note));
  else box.append(h("p", { class: "hint" }, t("pr.note_missing")));
  if (stale || !state.last.note) {
    if (stale) box.append(h("p", { class: "hint" }, t("pr.note_stale")));
    const again = h("button", { type: "button" }, t("pr.note_again"));
    again.addEventListener("click", writeNote);
    box.append(again);
  }
}

function render(response) {
  const result = response.result || {};
  const data = result.data || {};
  state.data = data;
  state.phrases = (response.phrases || {})[state.lang] || {};
  const say = (s) => state.phrases[s] || s;
  const out = $("pr-result");
  out.replaceChildren();

  out.append(
    h("h2", {}, say(data.display || "")),
    h("p", {}, `${t("pr.checks_run")}: `, (data.checks_run || []).map((a) => t(`pr.area.${a}`)).join(", ")),
  );
  if ((data.checks_skipped || []).length) {
    out.append(h("p", { class: "hint" }, `${t("pr.checks_skipped")}: `, data.checks_skipped.map((a) => t(`pr.area.${a}`)).join(", ")));
  }
  if ((data.unused_explanations || []).length) {
    out.append(h("p", { class: "hint" }, t("pr.dossier_unused", { n: data.unused_explanations.length })));
  }

  const body = h("tbody", {});
  for (const f of data.findings || []) {
    const row = h(
      "tr",
      { class: `pr-sev-${f.severity}` },
      h("th", { scope: "row" }, f.id),
      h("td", {}, h("span", { class: `pr-badge pr-badge-${f.severity}` }, t(`pr.sev.${f.severity}`)), " ", t(`pr.area.${f.area}`)),
      h(
        "td",
        {},
        say(f.message),
        (f.leads || []).length
          ? h(
              "ul",
              { class: "pr-leads" },
              f.leads.map((l) =>
                h("li", {}, t("pr.lead_line", { voucher: l.voucher || "–", date: date(l.date), account: l.account, amount: money(l.amount), text: l.text })),
              ),
            )
          : null,
      ),
      h("td", { class: "pr-num" }, f.count !== null && f.count !== undefined ? String(f.count) : money(f.amount)),
      h("td", { class: "hint" }, say(f.source)),
      reviewCell(f),
    );
    const detail = h("tr", { class: "pr-detail", hidden: true }, h("td", { colspan: "6" }, detailPanel(f)));
    const toggle = h("button", { type: "button", class: "pr-toggle", "aria-expanded": "false", "aria-label": t("pr.details_label", { id: f.id }) }, t("pr.details"));
    toggle.addEventListener("click", () => {
      const open = detail.hidden;
      detail.hidden = !open;
      toggle.setAttribute("aria-expanded", String(open));
    });
    row.children[2].append(h("div", {}, toggle));
    body.append(row, detail);
  }
  out.append(
    h("h3", {}, t("pr.findings")),
    h(
      "div",
      { class: "pr-table-wrap" },
      h(
        "table",
        { class: "pr-table" },
        h("thead", {}, h("tr", {}, ["pr.col_id", "pr.col_area", "pr.col_finding", "pr.col_amount", "pr.col_source", "pr.col_done"].map((k) => h("th", { scope: "col" }, t(k))))),
        body,
      ),
    ),
    h("p", { class: "hint" }, t("pr.review_hint")),
  );

  if (state.explanations.length) out.append(explainedBox(data));

  const questions = (data.questions || []).map((q) => `${q.finding} · ${say(q.text)}`);
  out.append(h("h3", {}, t("pr.questions")));
  if (questions.length) {
    out.append(h("ol", { class: "pr-questions" }, questions.map((q) => h("li", {}, q))));
    const copy = h("button", { type: "button" }, t("pr.copy"));
    copy.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(questions.map((q, i) => `${i + 1}. ${q}`).join("\n"));
        copy.textContent = t("pr.copied");
      } catch {
        /* clipboard refused: the list stays on screen */
      }
    });
    out.append(copy);
  } else {
    out.append(h("p", {}, t("pr.no_questions")));
  }

  out.append(h("h3", {}, t("pr.note")), h("div", { id: "pr-note-box", "aria-live": "polite" }));
  out.append(exportBox());
  out.append(
    h("details", {}, h("summary", {}, t("pr.assumptions")), h("ul", {}, (data.assumptions || []).map((a) => h("li", {}, say(a))))),
  );
  const first = out.hidden;
  out.hidden = false;
  if (state.last && state.last.note !== undefined) showNote();
  if (first) out.scrollIntoView({ behavior: "smooth", block: "start" });
}

// ------------------------------------------------------------- documents of a finding

const DOC_FILE = { trial_balance: "balance", journal: "journal", bank_statement: "bank" };

// The lines a finding comes from, shown in the documents as loaded, highlighted; one
// column per document, so the statement line sits next to the booking.
function sourcesView(f) {
  const refs = f.refs || [];
  if (!refs.length) return h("p", { class: "hint" }, t("pr.no_source"));
  const columns = [];
  for (const doc of ["bank_statement", "journal", "trial_balance"]) {
    const mine = refs.filter((r) => r.document === doc);
    const file = state.files[DOC_FILE[doc]];
    if (!mine.length || !file) continue;
    const lines = file.text.split(/\r?\n/);
    const marked = new Set();
    for (const r of mine) for (let n = r.line; n <= r.end; n++) marked.add(n);
    const ranges = [];
    for (const r of [...mine].sort((a, b) => a.line - b.line)) {
      const from = Math.max(1, r.line - (doc === "bank_statement" ? 0 : 1));
      const to = Math.min(lines.length, r.end + (doc === "bank_statement" ? 0 : 1));
      const last = ranges[ranges.length - 1];
      if (last && from <= last.to + 1) last.to = Math.max(last.to, to);
      else ranges.push({ from, to });
    }
    const header = doc === "bank_statement" ? null : lines.findIndex((x) => x.trim()) + 1;
    columns.push(
      h(
        "div",
        { class: "pr-source" },
        h("h4", {}, t(`pr.doc.${doc}`), " ", h("span", { class: "hint" }, file.name)),
        ranges.map((rg) => {
          const shown = [];
          if (header && rg.from > header) shown.push([header, true]);
          for (let n = rg.from; n <= rg.to; n++) shown.push([n, false]);
          return h(
            "pre",
            { class: "pr-excerpt", tabindex: "0", role: "region", "aria-label": t("pr.lines", { from: rg.from, to: rg.to }) },
            shown.map(([n, head]) =>
              h("span", { class: `pr-line${marked.has(n) ? " pr-hit" : ""}${head ? " pr-head" : ""}` }, h("span", { class: "pr-ln" }, String(n)), lines[n - 1] ?? ""),
            ),
          );
        }),
      ),
    );
  }
  return columns.length ? h("div", { class: "pr-sources" }, columns) : h("p", { class: "hint" }, t("pr.no_source"));
}

// ------------------------------------------------------------- explanations

const AMOUNT_REASON = { vat_turnover_difference: "exempt_turnover", wage_difference: "non_ahv_wages" };
const REASONS = ["shareholder_loan", "closing_entry", "next_period", "not_duplicate", "known_change", "other"];

function detailPanel(f) {
  const id = (x) => `pr-fix-${x}-${f.id}`;
  const reasons = AMOUNT_REASON[f.check] ? [AMOUNT_REASON[f.check], ...REASONS] : REASONS;
  const select = h("select", { id: id("reason") }, reasons.map((r) => h("option", { value: r }, t(`pr.reason.${r}`))));
  const amountInput = h("input", { id: id("amount"), type: "text", inputmode: "decimal", autocomplete: "off" });
  const amountField = h("div", { class: "pr-field" }, h("label", { for: id("amount") }, t("pr.fix_amount")), amountInput);
  const comment = h("input", { id: id("comment"), type: "text", maxlength: "500", autocomplete: "off" });
  const error = h("p", { class: "pr-error", role: "alert" });
  const sync = () => {
    amountField.hidden = !(select.value in { exempt_turnover: 1, non_ahv_wages: 1 });
  };
  select.addEventListener("change", sync);
  sync();
  const apply = h("button", { type: "button" }, t("pr.fix_apply"));
  apply.addEventListener("click", async () => {
    error.textContent = "";
    const e = { key: f.key, reason: select.value };
    if (!amountField.hidden) {
      const x = amount(amountInput.value.trim());
      if (x === null) {
        error.textContent = t("pr.bad_number", { value: amountInput.value });
        return;
      }
      e.amount = x;
    }
    if (comment.value.trim()) e.comment = comment.value.trim();
    // One amount per kind of difference, one explanation per finding.
    state.explanations = state.explanations.filter((x) => x.key !== e.key && !(e.amount !== undefined && x.reason === e.reason));
    state.explanations.push(e);
    apply.disabled = true;
    await recompute();
  });
  return h(
    "div",
    { class: "pr-detail-body" },
    sourcesView(f),
    h(
      "div",
      { class: "pr-fix" },
      h("h4", {}, t("pr.fix")),
      h("div", { class: "pr-row" }, h("div", { class: "pr-field" }, h("label", { for: id("reason") }, t("pr.fix_reason")), select), amountField),
      h("div", { class: "pr-field" }, h("label", { for: id("comment") }, t("pr.fix_comment")), comment),
      h("div", {}, apply),
      error,
    ),
  );
}

function explainedBox(data) {
  const say = (s) => state.phrases[s] || s;
  const byKey = Object.fromEntries((data.explained || []).map((f) => [f.key, f]));
  const unused = new Set(data.unused_explanations || []);
  const items = state.explanations.map((e) => {
    const f = byKey[e.key];
    const label = [t(`pr.reason.${e.reason}`), e.amount !== undefined ? money(e.amount) : null, e.comment].filter(Boolean).join(" · ");
    const undo = h("button", { type: "button" }, t("pr.undo"));
    undo.addEventListener("click", async () => {
      state.explanations = state.explanations.filter((x) => x !== e);
      undo.disabled = true;
      await recompute();
    });
    return h("li", { class: unused.has(e.key) ? "hint" : null }, f ? `${say(f.message)} — ` : "", h("strong", {}, label), " ", undo);
  });
  return h("section", { class: "pr-explained" }, h("h3", {}, t("pr.applied")), h("p", { class: "hint" }, t("pr.explained_hint")), h("ul", {}, items));
}

// ------------------------------------------------------------- client file (dossier)

// The client file keeps the explanations only, never the documents; it stays with the
// person and brings the explanations back next time.
function saveDossier(client) {
  const file = { format: "heipy-dossier", version: 1, client: client || null, year_end: state.last?.values.year_end || null, explanations: state.explanations };
  const url = URL.createObjectURL(new Blob([JSON.stringify(file, null, 1)], { type: "application/json" }));
  const name = `heipy-dossier-${(client || "client").replace(/[^\p{L}\p{N}-]+/gu, "-")}.json`;
  const link = h("a", { href: url, download: name });
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function loadDossier(input) {
  const file = input.files && input.files[0];
  $("pr-dossier-loaded").textContent = "";
  if (!file) return;
  try {
    const data = JSON.parse(await file.text());
    if (data.format !== "heipy-dossier" || !Array.isArray(data.explanations)) throw new Error();
    state.explanations = data.explanations.filter((e) => e && typeof e.key === "string" && typeof e.reason === "string").slice(0, 200);
    if (data.client) state.client = String(data.client).slice(0, 200);
    $("pr-dossier-loaded").textContent = t("pr.dossier_loaded", { n: state.explanations.length, name: file.name });
  } catch {
    input.value = "";
    showError(t("pr.dossier_bad"));
  }
}

// The reviewer's tick and comment, kept by finding key so they survive a recomputation;
// sent with the export and the reminder under the ids of the moment.
function reviewCell(f) {
  const saved = state.reviews[f.key] || { done: false, comment: null };
  const review = () => (state.reviews[f.key] ||= { done: false, comment: null });
  const box = h("input", { type: "checkbox", "aria-label": t("pr.done_label", { id: f.id }) });
  box.checked = saved.done;
  box.addEventListener("change", () => {
    review().done = box.checked;
  });
  const comment = h("input", {
    type: "text",
    class: "pr-comment",
    maxlength: "1000",
    autocomplete: "off",
    placeholder: t("pr.comment_placeholder"),
    "aria-label": t("pr.comment_label", { id: f.id }),
  });
  comment.value = saved.comment || "";
  comment.addEventListener("input", () => {
    review().comment = comment.value.trim() || null;
  });
  return h("td", { class: "pr-review" }, box, comment);
}

function exportBody(client) {
  const reviews = {};
  for (const f of state.data?.findings || []) if (state.reviews[f.key]) reviews[f.id] = state.reviews[f.key];
  const body = { values: state.last.values, lang: state.lang, note: state.last.note, reviews };
  if (client) body.client = client;
  return body;
}

function authHeaders() {
  const headers = new Headers({ "Content-Type": "application/json" });
  const key = session().getItem(API_KEY);
  if (key) headers.set("Authorization", `Bearer ${key}`);
  return headers;
}

// The server computes the findings again from the same documents and sends the file
// straight back; only the note (the model's text) travels as given.
function exportBox() {
  const client = h("input", { id: "pr-client", type: "text", maxlength: "200", autocomplete: "off" });
  client.value = state.client || "";
  client.addEventListener("input", () => {
    state.client = client.value.trim();
  });
  const save = h("button", { type: "button" }, t("pr.dossier_save"));
  save.addEventListener("click", () => saveDossier(client.value.trim()));
  const error = h("p", { class: "pr-error", role: "alert" });
  const button = (format, label) => {
    const b = h("button", { type: "button" }, t(label));
    b.addEventListener("click", () => download(format, client.value.trim(), b, error));
    return b;
  };
  return h(
    "section",
    { class: "pr-export" },
    h("h3", {}, t("pr.export")),
    h("p", { class: "hint" }, t("pr.export_hint")),
    h("div", { class: "pr-field" }, h("label", { for: "pr-client" }, t("pr.client")), client),
    h("div", { class: "pr-export-buttons" }, button("pdf", "pr.export_pdf"), button("xlsx", "pr.export_xlsx")),
    error,
    h("div", { class: "pr-export-buttons" }, save),
    h("p", { class: "hint" }, t("pr.dossier_save_hint")),
    reminderBox(client),
  );
}

// The reminder email is shown for reading and editing; it leaves only through the
// person's own mail app or clipboard.
function reminderBox(client) {
  const subject = h("input", { id: "pr-mail-subject", type: "text", autocomplete: "off" });
  const body = h("textarea", { id: "pr-mail-body", rows: "14" });
  const open = h("a", { class: "button" }, t("pr.reminder_open"));
  const copy = h("button", { type: "button" }, t("pr.reminder_copy"));
  const error = h("p", { class: "pr-error", role: "alert" });
  const result = h(
    "div",
    { class: "pr-mail", hidden: true },
    h("div", { class: "pr-field" }, h("label", { for: "pr-mail-subject" }, t("pr.reminder_subject")), subject),
    h("div", { class: "pr-field" }, h("label", { for: "pr-mail-body" }, t("pr.reminder_body")), body),
    h("div", { class: "pr-export-buttons" }, open, copy),
  );
  const link = () => {
    open.setAttribute("href", `mailto:?subject=${encodeURIComponent(subject.value)}&body=${encodeURIComponent(body.value)}`);
  };
  subject.addEventListener("input", link);
  body.addEventListener("input", link);
  copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(`${subject.value}\n\n${body.value}`);
      copy.textContent = t("pr.copied");
    } catch {
      /* clipboard refused: the text stays on screen */
    }
  });
  const make = h("button", { type: "button" }, t("pr.reminder_make"));
  make.addEventListener("click", async () => {
    if (!state.last) return;
    error.textContent = "";
    make.disabled = true;
    try {
      const res = await fetch("/prereview/reminder", {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify(exportBody(client.value.trim())),
      });
      if (res.status === 401) throw new Error(t("pr.auth"));
      if (!res.ok) throw new Error(t("pr.export_error"));
      const mail = await res.json();
      subject.value = mail.subject;
      body.value = mail.body;
      copy.textContent = t("pr.reminder_copy");
      link();
      result.hidden = false;
    } catch (err) {
      error.textContent = err.message || t("pr.export_error");
    } finally {
      make.disabled = false;
    }
  });
  return h(
    "div",
    { class: "pr-reminder" },
    h("h3", {}, t("pr.reminder")),
    h("p", { class: "hint" }, t("pr.reminder_hint")),
    h("div", { class: "pr-export-buttons" }, make),
    error,
    result,
  );
}

async function download(format, client, button, error) {
  if (!state.last) return;
  error.textContent = "";
  const headers = authHeaders();
  const body = exportBody(client);
  button.disabled = true;
  try {
    const res = await fetch(`/prereview/export?format=${format}`, { method: "POST", headers, body: JSON.stringify(body) });
    if (res.status === 401) throw new Error(t("pr.auth"));
    if (!res.ok) throw new Error(t("pr.export_error"));
    const url = URL.createObjectURL(await res.blob());
    const link = h("a", { href: url, download: `prereview-${state.last.values.year_end}.${format}` });
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (err) {
    error.textContent = err.message || t("pr.export_error");
  } finally {
    button.disabled = false;
  }
}


// ------------------------------------------------------------- dropped folder or ZIP

const TEXT_FILE = /\.(csv|tsv|txt|xml)$/i;
const MAX_DROP = 300;

// A ZIP read in the browser: stored and deflated entries (DecompressionStream).
async function unzip(buffer) {
  const view = new DataView(buffer);
  let eocd = -1;
  for (let i = buffer.byteLength - 22; i >= Math.max(0, buffer.byteLength - 65557); i--) {
    if (view.getUint32(i, true) === 0x06054b50) {
      eocd = i;
      break;
    }
  }
  if (eocd < 0) throw new Error(t("pr.drop_error"));
  const count = view.getUint16(eocd + 10, true);
  let at = view.getUint32(eocd + 16, true);
  const decoder = new TextDecoder();
  const out = [];
  for (let n = 0; n < count && out.length < MAX_DROP; n++) {
    if (view.getUint32(at, true) !== 0x02014b50) throw new Error(t("pr.drop_error"));
    const method = view.getUint16(at + 10, true);
    const size = view.getUint32(at + 20, true);
    const nameLen = view.getUint16(at + 28, true);
    const extraLen = view.getUint16(at + 30, true);
    const commentLen = view.getUint16(at + 32, true);
    const local = view.getUint32(at + 42, true);
    const path = decoder.decode(new Uint8Array(buffer, at + 46, nameLen));
    at += 46 + nameLen + extraLen + commentLen;
    if (path.endsWith("/") || path.includes("__MACOSX/")) continue;
    out.push({
      path,
      read: async () => {
        if (size > MAX_FILE) return null;
        const start = local + 30 + view.getUint16(local + 26, true) + view.getUint16(local + 28, true);
        const data = new Uint8Array(buffer, start, size);
        if (method === 0) return decoder.decode(data);
        if (method !== 8) return null;
        const stream = new Blob([data]).stream().pipeThrough(new DecompressionStream("deflate-raw"));
        return decoder.decode(await new Response(stream).arrayBuffer());
      },
    });
  }
  return out;
}

async function walk(entry, prefix, out) {
  if (out.length >= MAX_DROP) return;
  if (entry.isFile) {
    const file = () => new Promise((ok, ko) => entry.file(ok, ko));
    out.push({ path: prefix + entry.name, file, read: async () => file().then((f) => (f.size > MAX_FILE ? null : f.text())) });
    return;
  }
  const reader = entry.createReader();
  for (;;) {
    const batch = await new Promise((ok, ko) => reader.readEntries(ok, ko));
    if (!batch.length) break;
    for (const e of batch) await walk(e, `${prefix}${entry.name}/`, out);
  }
}

const fromFiles = (files) =>
  [...files].slice(0, MAX_DROP).map((f) => ({
    path: f.webkitRelativePath || f.name,
    file: async () => f,
    read: () => (f.size > MAX_FILE ? Promise.resolve(null) : f.text()),
  }));

// Files -> their text (CSV and XML only) -> Python sorts them from their first characters.
async function sortFiles(entries) {
  const box = $("pr-drop-result");
  box.replaceChildren(h("p", { class: "hint" }, t("pr.drop_reading")));
  showError("");
  try {
    const zips = entries.filter((e) => /\.zip$/i.test(e.path) && e.file);
    for (const z of zips) {
      const file = await z.file();
      entries.push(...(await unzip(await file.arrayBuffer())));
    }
    const texts = {};
    const unread = [];
    for (const e of entries) {
      if (/\.zip$/i.test(e.path)) continue;
      if (!TEXT_FILE.test(e.path)) {
        unread.push(e.path);
        continue;
      }
      const text = await e.read();
      if (text === null) unread.push(e.path);
      else texts[e.path] = text;
    }
    const files = Object.entries(texts).map(([path, text]) => ({ path, head: text.slice(0, 4000) }));
    const sorted = files.length ? await post("/prereview/sort", { files }) : { groups: [], unknown: [] };
    showGroups(sorted, texts, [...unread, ...sorted.unknown]);
  } catch (err) {
    box.replaceChildren(h("p", { class: "pr-error", role: "alert" }, err.message || t("pr.drop_error")));
  }
}

function showGroups(sorted, texts, unknown) {
  const box = $("pr-drop-result");
  box.replaceChildren();
  if (!sorted.groups.length) box.append(h("p", {}, t("pr.drop_none")));
  else {
    box.append(h("h3", {}, t("pr.drop_groups")));
    const list = h("ul", { class: "pr-groups" });
    for (const g of sorted.groups) {
      const label = `${g.client || t("pr.drop_noclient")} · ${g.year || t("pr.drop_year_unknown")}`;
      const kinds = Object.keys(g.files).map((k) => t(`pr.doc.${k}`)).join(", ");
      const use = h("button", { type: "button", "aria-label": `${t("pr.drop_use")} ${label}` }, t("pr.drop_use"));
      use.addEventListener("click", () => useGroup(g, texts, label));
      list.append(h("li", {}, h("strong", {}, label), ` : ${kinds} `, use));
    }
    box.append(list);
    if (sorted.groups.length === 1) useGroup(sorted.groups[0], texts, `${sorted.groups[0].client || t("pr.drop_noclient")} · ${sorted.groups[0].year || t("pr.drop_year_unknown")}`);
  }
  if (unknown.length) {
    const names = unknown.slice(0, 8).map((p) => p.split("/").pop()).join(", ") + (unknown.length > 8 ? "…" : "");
    box.append(h("p", { class: "hint" }, t("pr.drop_unknown", { n: unknown.length, names })));
  }
}

function useGroup(g, texts, label) {
  for (const [kind, key] of Object.entries(DOC_FILE)) {
    const path = g.files[kind];
    if (path) {
      state.files[key] = { name: path.split("/").pop(), text: texts[path] };
      loaded(key, state.files[key].name);
    } else {
      delete state.files[key];
      loaded(key, "");
    }
    $(`pr-${key}`).value = "";
  }
  if (g.year) $("pr-year_end").value = `${g.year}-12-31`;
  if (g.client) state.client = g.client;
  let note = $("pr-drop-used");
  if (!note) {
    note = h("p", { id: "pr-drop-used", class: "pr-loaded" });
    $("pr-drop-result").append(note);
  }
  const [client, year] = label.split(" · ");
  note.textContent = t("pr.drop_used", { client, year });
}

function setupDrop() {
  const zone = $("pr-drop");
  zone.addEventListener("dragover", (e) => {
    e.preventDefault();
    zone.classList.add("pr-dragging");
  });
  zone.addEventListener("dragleave", () => zone.classList.remove("pr-dragging"));
  zone.addEventListener("drop", async (e) => {
    e.preventDefault();
    zone.classList.remove("pr-dragging");
    const out = [];
    const items = [...(e.dataTransfer?.items || [])].map((i) => i.webkitGetAsEntry?.()).filter(Boolean);
    if (items.length) for (const entry of items) await walk(entry, "", out);
    else out.push(...fromFiles(e.dataTransfer?.files || []));
    sortFiles(out);
  });
  $("pr-drop-folder").addEventListener("change", (e) => sortFiles(fromFiles(e.target.files || [])));
  $("pr-drop-zip").addEventListener("change", (e) => {
    const f = e.target.files && e.target.files[0];
    if (f) sortFiles([{ path: f.name, file: async () => f }]);
  });
}

async function start() {
  if (!root) return;
  try {
    const all = await (await fetch("/static/i18n.json")).json();
    state.dict = all[state.lang] || {};
    state.fallback = all.en || {};
  } catch {
    /* labels stay as keys */
  }
  for (const key of FILES) $(`pr-${key}`).addEventListener("change", (e) => readFile(key, e.target));
  $("pr-demo").addEventListener("click", () => loadDemo().catch((err) => showError(err.message)));
  $("pr-dossier").addEventListener("change", (e) => loadDossier(e.target));
  $("pr-form").addEventListener("submit", run);
  setupDrop();
}

start();
