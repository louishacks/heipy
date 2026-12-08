# Outputs people can use directly

Four free outputs that any skill can feed. None of them calls a model to compute or write a
figure, and none stores anything on the server.

| Output | Module | API | CLI |
|---|---|---|---|
| Letters ready to send (PDF) | `peritus.letters`, `peritus.letter_templates` | `GET /letters`, `POST /letters/{template}`, `POST /letters/render` | `peritus letter` |
| Deadlines in a calendar (.ics) | `peritus.ics` | `POST /calendar` | — |
| Share links | `peritus.share` | `POST /share`, `POST /share/open` | — |
| "Explain simply" | `peritus.workflow` (`style`) | `style: "simple"` on `/skills/{name}/run` and `/share/open` | `peritus run --simple`, `peritus ask --simple` |

## Letters

`Letter` holds everything printed on the page, already in its language (fr, de, it, en):
sender, recipient, place and date, delivery mention ("Recommandé", "Einschreiben"), subject,
salutation, paragraphs, closing, signatories and enclosures. `render_pdf()` lays it out on A4
for a right-window envelope (recipient block 118 mm from the left, 50 mm from the top, fold
marks at 105 and 210 mm) with fpdf2: pure Python, no system libraries, same result on
Windows, macOS and Linux.

Before rendering, every citation of the CC, CO or CP in the letter is checked against the
pinned Fedlex snapshot (`peritus.law`). A letter citing an article that the code does not
have is refused, and `check()` returns the Fedlex URL of each cited article. Characters
outside Windows-1252 (the encoding of the built-in PDF fonts) are refused by name rather
than printed wrong.

Templates (`peritus.letter_templates`) are fixed sentences filled with confirmed values:

- `payment-reminder`, levels 1 to 3: reminder; formal notice (art. 102 al. 1 CO) with 5 %
  default interest from a given day (art. 104 al. 1 CO); last notice before debt collection.
  Interest and fees are inputs (computed by a tool, or typed); the total is an exact
  decimal sum. IBANs are validated. Levels 2 and 3 are marked for registered mail.
- `lease-termination`: notice of one or more tenants, in writing (art. 266l al. 1 CO), with
  the express consent and signature of a spouse or registered partner who is not a party
  to the lease when the dwelling is the family home (art. 266m CO). The template does not
  check the end date; its notes tell the person what to check (art. 266c, 266a al. 2 CO).

- `balance-confirmation`: the audited company asks a customer or supplier to confirm a
  balance directly to the auditor (external confirmation), with the balance stated or blank.
  The reply form is printed on its own page (`Letter.reply_form`). A blank request asks the
  counterparty for its balance.
- `limited-audit-report`: draft of the auditor's report to the general meeting after a
  limited audit, with the elements of art. 729b al. 1 CO. The opinion (unmodified,
  qualified, adverse) and the findings come from the auditor; the template only words them,
  with the subject and verb agreeing in German and Italian. The firm aligns the wording with
  its own limited-audit standard template before signing.

Skill-specific letters are built by their skills with the same model (for example the rent
reduction request of `swiss-rent-adjustment`) and rendered by `POST /letters/render`.

## Calendar export

`ics.to_ics(deadlines)` writes an RFC 5545 calendar: one all-day event per `Deadline`
(title, date, description, source URL), reminders at 09:00 a number of days before (7 and 1
by default), lines folded at 75 octets, UIDs derived from the calendar name, title and date
so that importing an updated export replaces the events instead of duplicating them. The
dates come from the tools that own the rules (VAT periods, notice periods, working days with
cantonal holidays in `tools/workdays.py`); this module computes none.

## Share links

`share.encode(skill, values)` packs the skill and the confirmed inputs (after conversion of
typed percentages) into a compressed, base64url token. The web app puts it in the URL
fragment (`/#share=<token>`), which browsers do not send to the server. Opening the link
posts the token to `/share/open`, which validates the inputs again and recomputes the result
with today's rules and sources: the recipient sees a result computed by Python, never a copy
that could have been edited. Limits: 6,000 characters per token, 32 KB once decompressed.
Tokens are not encrypted: whoever has the link can read the values. Results computed from an
uploaded file cannot be shared (the file is not in the token).

## Explain simply

`style="simple"` adds one instruction to the prompt of text steps: short sentences, everyday
words, the result first, then how it was obtained and what to check. The data, the
placeholder figures and the number check are the same as for the standard explanation, so a
simple explanation cannot contain a figure the standard one could not. Structured
extraction steps ignore the style. Not measured live yet with Apertus.
