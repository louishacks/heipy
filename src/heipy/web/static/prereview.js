// Heipy closing pre-review of a client file (page /{lang}/prereview).
//
// Plain ES module, no build step and no dependency. The documents are read as text in this
// browser (Excel and PDF files by POST /prereview/read) and sent to POST /skills/swiss-closing-prereview/run; nothing is stored.
// Python computes every finding, lead and question; the model only writes the note
// (`answer`). Every text is inserted as text, never as HTML.

const API_KEY = "heipy.key";
const SKILL = "swiss-closing-prereview";
const DEMO = "/static/demo/menuiserie-exemple-sa.zip";
const FILES = ["balance", "journal", "bank"];
const MAX_FILE = 5 * 1024 * 1024;

const root = document.getElementById("prereview");
const state = {
  lang: root?.dataset.lang || "en",
  dict: {},
  fallback: {},
  files: {},
  figures: { vat: [], ahv: null },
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

const plain = (x) => new Intl.NumberFormat("de-CH", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(x);
const money = (x) => `CHF ${plain(x)}`;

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
  try {
    state.files[key] = { name: file.name, text: await textOf(file.name, file) };
    loaded(key, file.name);
  } catch (err) {
    input.value = "";
    showError(err.message);
  }
}

// Excel and PDF files are read by the server, in memory; CSV and XML here.
async function textOf(name, blob) {
  const data = await blob.arrayBuffer(); // a copy: a file from a folder can change on disk
  if (!READ_FILE.test(name)) return decode(data);
  const form = new FormData();
  form.append("file", new Blob([data]), name.split("/").pop());
  const headers = authHeaders();
  headers.delete("Content-Type");
  const res = await fetch("/prereview/read", { method: "POST", headers, body: form });
  const json = await res.json().catch(() => null);
  if (res.status === 401) throw new Error(t("pr.auth"));
  if (!res.ok) throw new Error(t("pr.error", { message: json?.detail || res.statusText }));
  return json.text;
}

// Accounting exports are often in Windows-1252.
function decode(buffer) {
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(buffer);
  } catch {
    return new TextDecoder("windows-1252").decode(buffer);
  }
}

async function loadDemo() {
  const res = await fetch(DEMO);
  if (!res.ok) throw new Error(t("error.generic"));
  const blob = await res.blob();
  await sortFiles([{ path: DEMO.split("/").pop(), file: async () => blob }]);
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
  event?.preventDefault();
  if (state.running) return;
  showError("");
  let v;
  try {
    v = values();
  } catch (err) {
    $("pr-manual").open = true;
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
    $("pr-manual").open = false;
    render(json);
    const dropped = $("pr-drop-result");
    (dropped.childNodes.length ? dropped : $("pr-result")).scrollIntoView({ behavior: "smooth", block: "start" });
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

  const bank = data.bank_reconciliation;
  const stat = (value, key, tone) =>
    h("li", { class: `pr-stat${tone ? ` pr-stat-${tone}` : ""}` }, h("strong", {}, String(value)), " ", h("span", {}, t(key)));
  out.append(
    h("h2", {}, [state.client, date(data.year_end)].filter(Boolean).join(" · ")),
    h(
      "ul",
      { class: "pr-stats" },
      data.journal_lines ? stat(new Intl.NumberFormat("de-CH").format(data.journal_lines), "pr.stat.entries") : null,
      bank ? stat(`${bank.matched} / ${bank.statement_lines}`, "pr.stat.bank") : null,
      stat((data.critical || 0) + (data.warnings || 0), "pr.stat.open", "warn"),
      stat((data.questions || []).length, "pr.stat.questions", "ok"),
    ),
    h("p", { class: "hint" }, `${t("pr.checks_run")}: `, (data.checks_run || []).map((a) => t(`pr.area.${a}`)).join(", ")),
  );
  if ((data.checks_skipped || []).length) {
    out.append(h("p", { class: "hint" }, `${t("pr.checks_skipped")}: `, data.checks_skipped.map((a) => t(`pr.area.${a}`)).join(", ")));
  }
  if ((data.unused_explanations || []).length) {
    out.append(h("p", { class: "hint" }, t("pr.dossier_unused", { n: data.unused_explanations.length })));
  }

  const card = (f) => findingCard(f, say);
  const main = (data.findings || []).filter((f) => f.severity !== "info");
  const infos = (data.findings || []).filter((f) => f.severity === "info");
  out.append(h("h3", {}, t("pr.findings")), h("ol", { class: "pr-cards" }, main.map(card)));
  if (infos.length) {
    out.append(h("details", { class: "pr-infos" }, h("summary", {}, t("pr.infos", { n: infos.length })), h("ol", { class: "pr-cards" }, infos.map(card))));
  }
  out.append(h("p", { class: "hint" }, t("pr.review_hint")));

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
  out.append(reminderBox());

  out.append(h("h3", {}, t("pr.note")), h("div", { id: "pr-note-box", "aria-live": "polite" }));
  out.append(exportBox());
  out.append(
    h("details", {}, h("summary", {}, t("pr.assumptions")), h("ul", {}, (data.assumptions || []).map((a) => h("li", {}, say(a))))),
  );
  out.hidden = false;
  if (state.last && state.last.note !== undefined) showNote();
}

// A finding: what, how much, the probable entry, then the documents behind it on demand.
function findingCard(f, say) {
  const body = h("div", { class: "pr-detail", id: `pr-detail-${f.id}`, hidden: true });
  const toggle = h("button", { type: "button", class: "pr-toggle", "aria-expanded": "false", "aria-controls": body.id, "aria-label": t("pr.details_label", { id: f.id }) }, t("pr.details"));
  toggle.addEventListener("click", () => {
    if (!body.childNodes.length) body.append(detailPanel(f));
    body.hidden = !body.hidden;
    toggle.setAttribute("aria-expanded", String(!body.hidden));
  });
  return h(
    "li",
    { class: `pr-card pr-sev-${f.severity}` },
    h(
      "div",
      { class: "pr-card-head" },
      h("span", { class: "pr-id" }, f.id),
      h("span", { class: `pr-badge pr-badge-${f.severity}` }, t(`pr.sev.${f.severity}`)),
      h("span", { class: "hint" }, t(`pr.area.${f.area}`)),
      h("strong", { class: "pr-num" }, f.count !== null && f.count !== undefined ? t("pr.count", { n: f.count }) : money(f.amount)),
    ),
    h("p", { class: "pr-message" }, say(f.message)),
    leadEntries(f).map((l) => h("p", { class: "pr-lead" }, t("pr.lead_entry", l))),
    h("div", { class: "pr-card-foot" }, toggle, reviewCell(f), h("span", { class: "hint" }, say(f.source))),
    body,
  );
}

// The debit and credit sides of one voucher are one lead for the reader.
function leadEntries(f) {
  const by = new Map();
  for (const l of f.leads || []) {
    const id = l.voucher || `row ${l.row}`;
    const e = by.get(id) || { voucher: l.voucher || "–", date: date(l.date), text: l.text, amount: money(Math.abs(l.amount)), accounts: [] };
    if (l.account && !e.accounts.includes(l.account)) e.accounts.push(l.account);
    by.set(id, e);
  }
  return [...by.values()].map((e) => ({ ...e, accounts: e.accounts.join(" / ") }));
}

// ------------------------------------------------------------- documents of a finding

const DOC_FILE = { trial_balance: "balance", journal: "journal", bank_statement: "bank" };

// The lines a finding comes from, read from the documents as loaded and highlighted; one
// table per document, so the statement line sits next to the booking.
const ENTRY_CHECKS = new Set(["bank_unbooked", "bank_not_on_statement", "bank_date_gaps", "duplicates", "after_year_end"]);

function sourcesView(f) {
  const columns = figureTables(f);
  for (const doc of ["bank_statement", "journal", "trial_balance"]) {
    const mine = (f.refs || []).filter((r) => r.document === doc);
    const file = state.files[DOC_FILE[doc]];
    if (!mine.length || !file || (doc === "trial_balance" && ENTRY_CHECKS.has(f.check))) continue;
    const table = doc === "bank_statement" ? statementTable(file.text, mine) : sheetTable(file.text, mine);
    if (table) columns.push(source(t(`pr.doc.${doc}`), file.name, table));
  }
  return columns.length ? h("div", { class: "pr-sources" }, columns) : h("p", { class: "hint" }, t("pr.no_source"));
}

const source = (title, name, table) =>
  h("div", { class: "pr-source" }, h("h4", {}, title, " ", h("span", { class: "hint" }, name)), h("div", { class: "pr-table-wrap", tabindex: "0", role: "region", "aria-label": `${title} ${name}` }, table));

function dataTable(header, rows, numeric) {
  const cell = (tag, x, i) => h(tag, { class: numeric.has(i) ? "pr-num" : null, scope: tag === "th" ? "col" : null }, x);
  return h(
    "table",
    { class: "pr-table" },
    h("thead", {}, h("tr", {}, header.map((x, i) => cell("th", x, i)))),
    h("tbody", {}, rows.map((r) => h("tr", { class: r.hit ? "pr-hit" : null }, r.cells.map((x, i) => cell("td", x, i))))),
  );
}

function cells(line, delimiter) {
  const out = [""];
  let quoted = false;
  for (let i = 0; i < line.length; i++) {
    const c = line[i];
    if (c === '"' && quoted && line[i + 1] === '"') out[out.length - 1] += line[++i];
    else if (c === '"') quoted = !quoted;
    else if (c === delimiter && !quoted) out.push("");
    else out[out.length - 1] += c;
  }
  return out;
}

const NUMERIC = /sold|sald|mont|betrag|import|amount|balance|d[ée]bit|cr[ée]dit|soll|haben|dare|avere|n-1|vorjahr/i;

function sheetTable(text, refs) {
  const lines = text.split(/\r?\n/);
  const hits = new Set();
  for (const r of refs) for (let n = r.line; n <= r.end; n++) hits.add(n);
  const at = Math.min(...hits);
  // The header: the leading line with the most columns (a title may come first).
  const count = (x, d) => cells(x, d).length;
  const top = lines.slice(0, Math.min(20, at - 1));
  if (!top.length) return null;
  const delimiter = [";", ",", "\t"].reduce((a, d) => (Math.max(...top.map((x) => count(x, d))) > Math.max(...top.map((x) => count(x, a))) ? d : a));
  const width = Math.max(...top.map((x) => count(x, delimiter)));
  const header = cells(top.find((x) => count(x, delimiter) === width), delimiter);
  // Money columns by name; the account columns "Compte débit", "Soll-Konto" are not money.
  const numeric = new Set(header.flatMap((x, i) => (NUMERIC.test(x) && !/compte|konto|conto|account/i.test(x) ? [i] : [])));
  const show = (x, i) => {
    if (/^\d{4}-\d{2}-\d{2}$/.test(x)) return date(x);
    return numeric.has(i) && /^-?\d+(\.\d+)?$/.test(x) ? plain(Number(x)) : x;
  };
  const rows = [...hits].sort((a, b) => a - b).map((n) => ({ hit: true, cells: cells(lines[n - 1] ?? "", delimiter).slice(0, width).map(show) }));
  return dataTable(header, rows, numeric);
}

// A camt.053 entry or balance, as a line of a bank statement.
function statementTable(xml, refs) {
  const lines = xml.split(/\r?\n/);
  const rows = [];
  for (const r of refs) {
    const block = lines.slice(r.line - 1, r.end).join("\n").replace(/<(\/?)[\w.-]+:/g, "<$1");
    const start = block.search(/<(Ntry|Bal)\b/);
    const tag = /<(Ntry|Bal)\b/.exec(block)?.[1];
    if (start < 0) continue;
    const end = block.indexOf(`</${tag}>`, start);
    const doc = new DOMParser().parseFromString(block.slice(start, end + tag.length + 3), "application/xml");
    const get = (q) => [...doc.querySelectorAll(q)].map((e) => e.textContent.trim()).filter(Boolean);
    const value = Number(get("Amt")[0]);
    if (doc.querySelector("parsererror") || !Number.isFinite(value)) continue;
    const day = get(tag === "Bal" ? "Dt > Dt" : "BookgDt > Dt")[0] || get("Dt")[0] || "";
    const what = tag === "Bal" ? t("pr.closing_balance") : [...new Set(get("Nm, Ustrd, AddtlNtryInf"))].join(" · ") || get("AcctSvcrRef")[0] || "";
    rows.push({ hit: true, cells: [date(day.slice(0, 10)), what, plain(get("CdtDbtInd")[0] === "DBIT" ? -value : value)] });
  }
  return rows.length ? dataTable([t("pr.xlsx.date"), t("pr.xlsx.text"), t("pr.col_amount")], rows, new Set([2])) : null;
}

// The figures read in the VAT returns or the wage statement, with the line they come from.
function figureTables(f) {
  const { vat, ahv } = state.figures;
  const name = (x) => x.path.split("/").pop();
  const row = (x) => ({ cells: [name(x), x.line.replace(/\s[\d'’.,]+$/, ""), plain(x.amount)] });
  const header = [t("pr.document"), t("pr.line_read"), t("pr.col_amount")];
  const table = (rows) => dataTable(header, rows, new Set([2]));
  if (f.area === "vat" && vat.length) {
    const total = vat.reduce((sum, x) => sum + Math.round(x.amount * 100), 0) / 100;
    return [source(t("pr.doc.vat_return"), "", table([...vat.map(row), { hit: true, cells: [t("pr.total"), "", plain(total)] }]))];
  }
  if (f.area === "payroll" && ahv) return [source(t("pr.doc.ahv_statement"), "", table([{ ...row(ahv), hit: true }]))];
  return [];
}

// ------------------------------------------------------------- explanations

const AMOUNT_REASON = { vat_turnover_difference: "exempt_turnover", wage_difference: "non_ahv_wages" };
const REASONS = ["shareholder_loan", "closing_entry", "next_period", "not_duplicate", "known_change", "other"];

// The reason proposed first for each check.
const LIKELY = {
  bank_unbooked: "shareholder_loan",
  duplicates: "not_duplicate",
  after_year_end: "next_period",
  large_change: "known_change",
  vat_turnover_difference: "exempt_turnover",
  wage_difference: "non_ahv_wages",
};

function detailPanel(f) {
  const id = (x) => `pr-fix-${x}-${f.id}`;
  const reasons = AMOUNT_REASON[f.check] ? [AMOUNT_REASON[f.check], ...REASONS] : REASONS;
  const select = h("select", { id: id("reason") }, reasons.map((r) => h("option", { value: r }, t(`pr.reason.${r}`))));
  select.value = f.check === "bank_unbooked" && (f.leads || []).length ? "next_period" : LIKELY[f.check] || reasons[0];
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
      "details",
      { class: "pr-fix" },
      h("summary", {}, t("pr.fix")),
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
  const box = h("input", { type: "checkbox" });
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
  return h("div", { class: "pr-review" }, h("label", {}, box, " ", t("pr.col_done")), comment);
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
  );
}

// The reminder email is shown for reading and editing; it leaves only through the
// person's own mail app or clipboard.
function reminderBox() {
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
  const make = h("button", { type: "button", class: "primary" }, t("pr.reminder_make"));
  make.addEventListener("click", async () => {
    if (!state.last) return;
    error.textContent = "";
    make.disabled = true;
    try {
      const res = await fetch("/prereview/reminder", {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify(exportBody(state.client)),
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
const READ_FILE = /\.(xlsx|xlsm|pdf)$/i;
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
        if (method === 0) return new Blob([data]);
        if (method !== 8) return null;
        const stream = new Blob([data]).stream().pipeThrough(new DecompressionStream("deflate-raw"));
        return new Response(stream).blob();
      },
    });
  }
  return out;
}

async function walk(entry, prefix, out) {
  if (out.length >= MAX_DROP) return;
  if (entry.isFile) {
    const file = () => new Promise((ok, ko) => entry.file(ok, ko));
    out.push({ path: prefix + entry.name, file, read: async () => file().then((f) => (f.size > MAX_FILE ? null : f)) });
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
    read: async () => (f.size > MAX_FILE ? null : f),
  }));

// Files -> their text (CSV and XML here, Excel and PDF by the server) -> Python sorts them from their first characters.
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
      if (!TEXT_FILE.test(e.path) && !READ_FILE.test(e.path)) {
        unread.push(e.path);
        continue;
      }
      const blob = await e.read();
      try {
        if (blob === null) unread.push(e.path);
        else texts[e.path] = await textOf(e.path, blob);
      } catch (err) {
        if (err.message === t("pr.auth")) throw err;
        unread.push(e.path); // unreadable (a scan, an encrypted PDF): the others go on
      }
    }
    const files = Object.entries(texts).map(([path, text]) => ({ path, head: text.slice(0, 4000) }));
    const sorted = files.length ? await post("/prereview/sort", { files }) : { groups: [], unknown: [] };
    showGroups(sorted, texts, [...unread, ...sorted.unknown]);
  } catch (err) {
    box.replaceChildren(h("p", { class: "pr-error", role: "alert" }, err.message || t("pr.drop_error")));
  }
}

const groupLabel = (g) => `${g.client || t("pr.drop_noclient")} · ${g.year || t("pr.drop_year_unknown")}`;

// What was recognised in a client file, and the figure read where there is one.
function groupFiles(g) {
  const item = (kind, path, read) => h("li", {}, h("strong", {}, t(`pr.doc.${kind}`)), " ", h("span", { class: "hint" }, path.split("/").pop()), read ? h("span", { class: "pr-read" }, read) : null);
  return h(
    "ul",
    { class: "pr-files" },
    Object.entries(g.files).map(([kind, path]) => item(kind, path)),
    g.vat_returns.map((v) => item("vat_return", v.path, t("pr.read_vat", { amount: money(v.amount) }))),
    g.ahv_wages ? item("ahv_statement", g.ahv_wages.path, t("pr.read_ahv", { amount: money(g.ahv_wages.amount) })) : null,
  );
}

function showGroups(sorted, texts, unknown) {
  const box = $("pr-drop-result");
  box.replaceChildren();
  const only = sorted.groups.length === 1 ? sorted.groups[0] : null;
  if (!sorted.groups.length) box.append(h("p", {}, t("pr.drop_none")));
  else {
    box.append(h("h2", {}, t(only ? "pr.recognised" : "pr.drop_groups")));
    for (const g of sorted.groups) {
      const label = groupLabel(g);
      const use = h("button", { type: "button", "aria-label": `${t("pr.drop_use")} ${label}` }, t("pr.drop_use"));
      use.addEventListener("click", () => useGroup(g, texts));
      box.append(h("section", { class: "pr-group" }, h("h3", {}, label), groupFiles(g), only ? null : use));
    }
  }
  if (unknown.length) {
    const names = unknown.slice(0, 8).map((p) => p.split("/").pop()).join(", ") + (unknown.length > 8 ? "…" : "");
    box.append(h("p", { class: "hint" }, t("pr.drop_unknown", { n: unknown.length, names })));
  }
  if (only) useGroup(only, texts);
}

// Fills the form from a client file and runs the checks at once.
function useGroup(g, texts) {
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
  state.figures = { vat: g.vat_returns, ahv: g.ahv_wages };
  $("pr-vat").value = g.vat_returns.map((v) => v.amount).join("; ");
  $("pr-ahv").value = g.ahv_wages ? String(g.ahv_wages.amount) : "";
  $("pr-legal_form").value = "";
  if (g.year) $("pr-year_end").value = `${g.year}-12-31`;
  state.client = g.client || "";
  if (!$("pr-dossier").value) state.explanations = [];
  run();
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
  // A figure typed by hand is no longer the one read in the document.
  $("pr-vat").addEventListener("input", () => (state.figures.vat = []));
  $("pr-ahv").addEventListener("input", () => (state.figures.ahv = null));
  setupDrop();
}

start();
