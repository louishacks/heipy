// Accessibility check in Chromium with axe-core (WCAG 2 A/AA, 2.1 AA, best practices).
// Visits every kind of page and the main flows (question -> draft -> result, file upload)
// at desktop and phone widths, in the four languages. Fails on any violation.
//
// Needs the offline server: `uv run python scripts/ui_server.py 8765`, then `npm run a11y`.
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const require = createRequire(import.meta.url);
const AXE = readFileSync(require.resolve("axe-core/axe.min.js"), "utf8");
const BASE = process.env.HEIPY_URL || "http://127.0.0.1:8765";
const SALES = fileURLToPath(new URL("../data/sales.csv", import.meta.url));
const TEAM = fileURLToPath(new URL("../data/team.csv", import.meta.url)); // headers name no field
const LANGS = ["fr", "de", "it", "en"];
const QUESTION = {
  fr: "Combien vaudront 25 000 francs placés à 1,5 % par an pendant 8 ans ?",
  de: "Ich spare 15 Jahre lang 300 Franken pro Monat zu 2,5 % Jahreszins. Wie viel habe ich am Ende?",
  it: "Quanto varranno in potere d'acquisto 1'000 franchi tra 10 anni con un'inflazione del 2 % all'anno?",
  en: "Revenue grew from CHF 1.2 million to CHF 1.8 million in 5 years. What is the CAGR?",
};
const INFO = ["manifesto", "business", "research", "developers", "support", "roadmap", "faq"];
const PAGES = (l) => [`/${l}/`, `/${l}/skills/`, `/${l}/skills/swiss-payroll`,
  `/${l}/skills/csv-data-analyzer`, `/${l}/journeys/new-child`, `/${l}/benchmarks`, `/${l}/create`,
  `/embed/swiss-vat?lang=${l}`, ...INFO.map((s) => `/${l}/${s}`)];

let failures = 0;
const errors = [];

async function audit(page, name) {
  await page.addScriptTag({ content: AXE });
  const result = await page.evaluate(() =>
    window.axe.run(document, { runOnly: ["wcag2a", "wcag2aa", "wcag21aa", "best-practice"] }));
  for (const v of result.violations) {
    failures += 1;
    console.log(`✗ ${name}: ${v.id} (${v.impact}) ${v.help}`);
    for (const n of v.nodes.slice(0, 3)) console.log(`    ${n.target.join(" ")}`);
  }
  if (!result.violations.length) console.log(`✓ ${name}`);
}

// CHROMIUM_PATH: a Chromium already on the machine, instead of the one Playwright installs.
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined });
for (const [width, height, scheme] of [[1280, 860, "light"], [390, 844, "light"], [1280, 860, "dark"]]) {
  // The axe script is added by the test, so the page's strict CSP is bypassed for it only.
  // Reduced motion: entrance animations are skipped, so axe checks the final colours.
  const context = await browser.newContext({
    bypassCSP: true, viewport: { width, height }, reducedMotion: "reduce", colorScheme: scheme,
  });
  const page = await context.newPage();
  page.on("pageerror", (e) => errors.push(`${page.url()}: ${e.message}`));
  page.on("console", (m) => m.type() === "error" && errors.push(`${page.url()}: ${m.text()}`));
  for (const lang of LANGS) {
    for (const path of PAGES(lang)) {
      await page.goto(BASE + path);
      await page.waitForLoadState("networkidle");
      await audit(page, `${width}px ${scheme} ${path}`);
    }
    await page.goto(`${BASE}/${lang}/support`);
    await page.fill("#c-name", "Test");
    await page.fill("#c-email", "test@example.ch");
    await page.fill("#c-message", "Accessibility check of the contact form.");
    await page.click("form.contact button[type=submit]");
    await page.waitForLoadState("networkidle");
    await audit(page, `${width}px ${lang} contact sent`);
    await page.goto(`${BASE}/${lang}/`);
    await page.fill("#ask-input", QUESTION[lang]);
    await page.click("form.chat button[type=submit]");
    await page.waitForSelector("#draft-title");
    await audit(page, `${width}px ${lang} draft`);
    await page.click("form.skill-form button.primary[type=submit]");
    await page.waitForSelector("#result-title");
    await audit(page, `${width}px ${lang} result`);
  }
  await page.goto(`${BASE}/fr/skills/csv-data-analyzer`);
  await page.waitForSelector("#doc-file", { state: "attached" });
  await page.setInputFiles("#doc-file", SALES);
  await page.waitForSelector("#draft-title");
  await audit(page, `${width}px csv draft`);
  await page.click("form.skill-form button.primary[type=submit]");
  await page.waitForSelector("#result-title");
  await audit(page, `${width}px csv result`);
  await page.goto(`${BASE}/fr/skills/swiss-payroll-batch`);
  await page.waitForSelector("#doc-file", { state: "attached" });
  await page.setInputFiles("#doc-file", TEAM);
  await page.waitForSelector("form.columns");
  await audit(page, `${width}px columns`);
  await page.click("form.columns button.primary");
  await audit(page, `${width}px columns missing`);
  const selects = page.locator("form.columns select");
  await selects.nth(0).selectOption("Nom");
  await selects.nth(1).selectOption("Salaire mensuel brut");
  await page.click("form.columns button.primary");
  await page.waitForSelector("form.columns", { state: "detached" });
  await audit(page, `${width}px columns draft`);
  await page.goto(`${BASE}/fr/prereview`);
  await page.waitForLoadState("networkidle");
  await audit(page, `${width}px prereview`);
  await page.click("#pr-manual > summary");
  await audit(page, `${width}px prereview documents one by one`);
  await page.click("#pr-demo");
  await page.waitForSelector(".pr-card");
  await page.click(".pr-card:nth-child(4) .pr-toggle");
  await page.click(".pr-infos > summary");
  await page.waitForLoadState("networkidle");
  await audit(page, `${width}px prereview findings and sources`);
  await page.click(".pr-detail:not([hidden]) .pr-fix > summary");
  await page.click(".pr-detail:not([hidden]) .pr-fix button");
  await page.waitForSelector(".pr-explained");
  await page.click(".pr-reminder button");
  await page.waitForSelector(".pr-mail:not([hidden])");
  await audit(page, `${width}px prereview explained and reminder`);
  await context.close();
}
await browser.close();

for (const e of errors) console.log(`✗ script error: ${e}`);
console.log(`${failures} violation(s), ${errors.length} script error(s)`);
process.exit(failures || errors.length ? 1 : 0);
