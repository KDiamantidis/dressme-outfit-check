// Render the submission images: cover.png (1600x900) and one PNG per slide (1920x1080).
//
//   python scripts/build_slides.py            # slides.html first
//   node scripts/render_docs.mjs [baseUrl]    # with the app running (the cover loads fonts and photos from it)
//   python scripts/build_slides.py --pdf      # slides/*.png -> slides.pdf
//
// Needs the `playwright` npm package, resolved via PLAYWRIGHT_PATH or normally. No AI or Google calls.

import { createRequire } from "node:module";
import { mkdirSync, readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { resolve } from "node:path";

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_PATH || "playwright");
const base = process.argv[2] || "http://localhost:8000";
const sub = resolve("docs/submission");
mkdirSync(`${sub}/slides`, { recursive: true });

const browser = await chromium.launch();
const page = await browser.newPage({ deviceScaleFactor: 1 });

// cover
await page.setViewportSize({ width: 1600, height: 900 });
// Served from the app's origin: fonts are only loaded same-origin.
await page.route(`${base}/__cover.html`, (r) => r.fulfill({ body: readFileSync(`${sub}/cover.html`, "utf8").replaceAll("http://localhost:8000", base), contentType: "text/html" }));
await page.goto(`${base}/__cover.html`);
await page.evaluate(async () => { await document.fonts.ready; });
await page.waitForTimeout(800);
await page.screenshot({ path: `${sub}/cover.png` });

// slides
await page.setViewportSize({ width: 1920, height: 1080 });
await page.goto(pathToFileURL(`${sub}/slides.html`).href);
await page.evaluate(async () => { await document.fonts.ready; });
await page.waitForTimeout(800);
const slides = page.locator(".slide");
const n = await slides.count();
for (let i = 0; i < n; i++) {
  await slides.nth(i).screenshot({ path: `${sub}/slides/${String(i + 1).padStart(2, "0")}.png` });
}
await browser.close();
console.log(`cover.png and ${n} slides written (base ${base})`);
