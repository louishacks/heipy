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
const state = { lang: root?.dataset.lang || "en", dict: {}, fallback: {}, files: {}, running: false, last: null };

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
  return v;
}

async function run(event) {
  event.preventDefault();
  if (state.running) return;
  showError("");
  let body;
  try {
    body = { values: values(), as_typed: false, explain: true, request: t("pr.request") };
  } catch (err) {
    showError(err.message);
    return;
  }
  const headers = new Headers({ "Content-Type": "application/json" });
  const key = session().getItem(API_KEY);
  if (key) headers.set("Authorization", `Bearer ${key}`);
  const button = $("pr-run");
  state.running = true;
  button.disabled = true;
  button.textContent = t("pr.running");
  try {
    const res = await fetch(`/skills/${SKILL}/run`, { method: "POST", headers, body: JSON.stringify(body) });
    const json = await res.json().catch(() => null);
    if (res.status === 401) throw new Error(t("pr.auth"));
    if (!res.ok) {
      const detail = json && typeof json.detail === "string" ? json.detail : res.statusText;
      throw new Error(t("pr.error", { message: detail }));
    }
    state.last = { values: body.values, note: (json.result || {}).answer || null, reviews: {} };
    render(json);
  } catch (err) {
    showError(err.message || t("error.generic"));
  } finally {
    state.running = false;
    button.disabled = false;
    button.textContent = t("pr.run");
  }
}

function render(response) {
  const result = response.result || {};
  const data = result.data || {};
  const phrases = (response.phrases || {})[state.lang] || {};
  const say = (s) => phrases[s] || s;
  const out = $("pr-result");
  out.replaceChildren();

  out.append(
    h("h2", {}, say(data.display || "")),
    h("p", {}, `${t("pr.checks_run")}: `, (data.checks_run || []).map((a) => t(`pr.area.${a}`)).join(", ")),
  );
  if ((data.checks_skipped || []).length) {
    out.append(h("p", { class: "hint" }, `${t("pr.checks_skipped")}: `, data.checks_skipped.map((a) => t(`pr.area.${a}`)).join(", ")));
  }

  const rows = (data.findings || []).map((f) =>
    h(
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
      reviewCell(f.id),
    ),
  );
  out.append(
    h("h3", {}, t("pr.findings")),
    h(
      "div",
      { class: "pr-table-wrap" },
      h(
        "table",
        { class: "pr-table" },
        h("thead", {}, h("tr", {}, ["pr.col_id", "pr.col_area", "pr.col_finding", "pr.col_amount", "pr.col_source", "pr.col_done"].map((k) => h("th", { scope: "col" }, t(k))))),
        h("tbody", {}, rows),
      ),
    ),
    h("p", { class: "hint" }, t("pr.review_hint")),
  );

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

  out.append(h("h3", {}, t("pr.note")));
  out.append(result.answer ? h("div", { class: "pr-note" }, result.answer) : h("p", { class: "hint" }, t("pr.note_missing")));

  out.append(exportBox());

  out.append(
    h("details", {}, h("summary", {}, t("pr.assumptions")), h("ul", {}, (data.assumptions || []).map((a) => h("li", {}, say(a))))),
  );
  out.hidden = false;
  out.scrollIntoView({ behavior: "smooth", block: "start" });
}

// The reviewer's tick and comment per finding; sent with the export and the reminder.
function reviewCell(id) {
  const review = () => (state.last.reviews[id] ||= { done: false, comment: null });
  const box = h("input", { type: "checkbox", "aria-label": t("pr.done_label", { id }) });
  box.addEventListener("change", () => {
    review().done = box.checked;
  });
  const comment = h("input", {
    type: "text",
    class: "pr-comment",
    maxlength: "1000",
    autocomplete: "off",
    placeholder: t("pr.comment_placeholder"),
    "aria-label": t("pr.comment_label", { id }),
  });
  comment.addEventListener("input", () => {
    review().comment = comment.value.trim() || null;
  });
  return h("td", { class: "pr-review" }, box, comment);
}

function exportBody(client) {
  const body = { values: state.last.values, lang: state.lang, note: state.last.note, reviews: state.last.reviews };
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
  $("pr-form").addEventListener("submit", run);
}

start();
