# Data protection (Swiss nFADP / nLPD)

Notes for anyone operating a Heipy deployment. They describe what the software does
and what the operator still has to do. They are not legal advice: have the final privacy
notice reviewed for your situation.

The revised Federal Act on Data Protection (FADP, SR 235.1; in French nLPD, in German
revDSG) applies since 1 September 2023.

## Who is responsible

The operator of a deployment is the controller ("responsable du traitement"). The
Heipy project ships software and processes no one's data. A model provider that
receives text for pre-fill is a processor of the operator (FADP art. 9): the operator
needs a contract or terms that cover it.

## What Heipy processes

| Data | When | Kept by Heipy |
|---|---|---|
| Form values and requests typed by the person | Every computation and pre-fill | No. Only in memory for the request. Traces only if the operator turns on `HEIPY_API_KEEP_TRACES`. |
| Uploaded CSV/PDF files | Pre-fill from a document | No. Read in memory (Starlette may spool large uploads to a temporary file deleted at the end of the request). |
| Text sent to the model | Pre-fill (`/prefill`, `/prefill/document`), and the explanation of a result (`/skills/{name}/run` with `explain`, on by default when a model is configured) | No, but the model provider receives it. With `explain: false` a computation calls no model. See "What reaches the model" below. |
| Client address and API key | Rate limiting | In memory for at most one minute, the key as a hash. Not written to disk. |
| Share links (`/share`) | When the person creates one | No. The confirmed values are packed into the link itself (not encrypted: whoever has the link can read them); the web app keeps the token in the URL fragment, which browsers do not send to servers. |
| Contact form (`/{lang}/contact`) | When the person sends a message | No. Forwarded by e-mail to `HEIPY_CONTACT_TO` (name, e-mail, optional organisation, message), then forgotten. The operator's mailbox keeps it: say so in the privacy notice. |
| Usage ledger | Every paid model call | Time, model, token counts and cost only. No content. |

The content can include data about third parties (employees in a payroll computation,
tenants in a rent letter) and, in some uploads, sensitive data (health, in a salary
statement with sick leave). Treat all uploads as potentially sensitive.

## What reaches the model

Python reads and computes; the model only chooses a skill, fills a form Python checks,
and explains a result. What it receives is kept to that:

- Pre-fill from a request: the request text (at most a few thousand characters).
- Pre-fill from a file: Python reads CSV, Excel and bank statements itself. When a file is
  a whole input of a skill (a question about a table, a statement to reconcile), the model
  sees only the header and a few rows to name the operation and columns. Only a document
  Python cannot read (a PDF letter, for example) is sent as text, up to 12,000
  characters; a longer one is refused, not cut.
- Explanation: the form values and the computed result. A whole file given to a skill is
  replaced by its line count. Turn explanations off (`explain: false`) to send nothing.
- Never: API keys, the client address, other people's requests, files on the server.

Community skills have no model step, and runs let through without a key
(`HEIPY_API_PUBLIC_RUNS`) never call the model.

## Principles and how the software supports them

- Privacy by default (art. 7): no retention, no content logs, no accounts, no cookies
  needed by the API, no third-party scripts in the Playground (CSP `'self'` only).
- Data security (art. 8): see [threat-model.md](threat-model.md) and
  [deployment-security.md](deployment-security.md).
- Purpose limitation and proportionality (art. 6): data is used only to compute the
  result the person asked for, and only for the duration of the request.
- Disclosure abroad (art. 16 to 18): if the model provider processes data outside
  Switzerland, the destination must offer adequate protection (Federal Council list,
  annex 1 of the Data Protection Ordinance) or other safeguards must apply. For the
  United States, the Federal Council recognised the Swiss-US Data Privacy Framework from
  15 September 2024, for recipients certified under it. Check the provider's
  certification before relying on it. A provider processing in Switzerland avoids the
  question.
- Duty to inform (art. 19 to 21): the operator publishes a privacy notice. A template is
  in [privacy-notice.md](privacy-notice.md); `GET /privacy` gives the Playground the
  facts to display.
- Rights of the person (art. 25 and following): since nothing is kept, a request for
  access or deletion usually has nothing to return. Say so in the notice and answer
  within 30 days.
- Data breaches (art. 24): report to the FDPIC as soon as possible a breach likely to
  create a high risk for the persons concerned. Keeping no content limits what a breach
  can expose.

## Operator checklist

1. Fill in `HEIPY_OPERATOR`, `HEIPY_PRIVACY_CONTACT`, `HEIPY_HOSTING_LOCATION` and
   `MODEL_DATA_LOCATION`.
2. Host the API, its temporary directory, logs and backups in Switzerland if the notice
   says so.
3. Choose the model provider; sign its data processing terms; check where it processes
   and how long it keeps prompts; record it in the notice.
4. Turn off access logs (or strip query strings and bodies), keep traces off.
5. Publish the privacy notice in the languages of the site.
6. Keep a short record of processing activities if your organisation must keep one
   (art. 12), and a procedure for breaches (art. 24).
