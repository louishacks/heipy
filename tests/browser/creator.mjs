// Accessibility check of the Skill Creator (axe-core, like a11y.mjs): every step of the
// guided flow, the step-kind picker and each kind of step, in the four languages, at
// desktop and phone widths, in light and dark mode. Fails on any violation or page error.
//
// Needs the offline server: `uv run python scripts/ui_server.py 8765`, then
// `npm run a11y:creator`.
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { chromium } from "playwright";

const require = createRequire(import.meta.url);
const AXE = readFileSync(require.resolve("axe-core/axe.min.js"), "utf8");
const BASE = process.env.HEIPY_URL || "http://127.0.0.1:8765";
const LANGS = ["fr", "de", "it", "en"];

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

const next = async (page) => {
  await page.click(".cr-nav button.primary");
  await page.waitForSelector("#cr-step-title");
  await page.waitForLoadState("networkidle");
};

const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined });
for (const scheme of ["light", "dark"]) {
  for (const [width, height] of [[1280, 860], [390, 844]]) {
    const context = await browser.newContext({ bypassCSP: true, viewport: { width, height }, colorScheme: scheme, reducedMotion: "reduce" });
    const page = await context.newPage();
    page.on("pageerror", (e) => errors.push(`${page.url()}: ${e.message}`));
    page.on("console", (m) => m.type() === "error" && errors.push(`${page.url()}: ${m.text()}`));
    for (const lang of LANGS) {
      const tag = `${scheme} ${width}px ${lang}`;
      await page.goto(`${BASE}/${lang}/create`);
      await page.evaluate(() => localStorage.clear());
      await page.reload();
      await page.waitForSelector(".cr-templates");
      await audit(page, `${tag} start`);
      await page.click(".tpl-canton");
      await page.waitForSelector("#cr-step-title");
      await audit(page, `${tag} about`);
      await next(page);
      await page.locator("#cr-try-body input[type=text]").first().fill("1000");
      await page.selectOption("#cr-try-body select", "VD");
      await page.waitForSelector(".cr-try-big");
      await audit(page, `${tag} questions + try it`);
      await next(page);
      await audit(page, `${tag} values`);
      await next(page);
      for (const kind of ["calc", "condition", "brackets", "lookup", "date"]) {
        await page.click(".cr-add");
        await page.waitForSelector(".cr-kind-picker");
        if (kind === "calc") await audit(page, `${tag} step picker`);
        await page.click(`.cr-kind.kind-${kind}`);
        await page.waitForSelector(`.cr-card.kind-${kind}`);
      }
      await page.waitForLoadState("networkidle");
      await audit(page, `${tag} calculation (every kind)`);
      // the new date and lookup steps are left empty: remove them so the draft computes
      await page.click(".cr-card.kind-date .cr-move .danger");
      await page.click(".cr-flow > li:last-child .cr-move .danger");
      await page.waitForSelector(".cr-try-big");
      await next(page);
      await page.click(".cr-step .cr-add");
      await audit(page, `${tag} result`);
      await page.waitForLoadState("networkidle");
      await page.waitForSelector(".cr-try-big");
      await page.click("#cr-try-body button");
      await page.waitForSelector(".step-examples");
      await page.waitForLoadState("networkidle");
      await audit(page, `${tag} examples`);
      await next(page);
      await page.waitForLoadState("networkidle");
      await audit(page, `${tag} publish`);
    }
    await context.close();
  }
}
await browser.close();
if (errors.length) {
  console.log(`\n${errors.length} page error(s):`);
  for (const e of errors.slice(0, 20)) console.log(`  ${e}`);
}
if (failures || errors.length) {
  console.log(`\n${failures} accessibility violation(s), ${errors.length} page error(s).`);
  process.exit(1);
}
console.log("\nSkill Creator: no accessibility violation.");
