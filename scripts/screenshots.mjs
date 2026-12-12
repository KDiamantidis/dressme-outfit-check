// Final screenshots from the recorded real runs (demo replay): no Gemini or Google calls, no keys needed.
//
//   node scripts/screenshots.mjs [baseUrl] [outDir]      # with the app running (uvicorn app.main:app)
//
// Needs the `playwright` npm package (e.g. from `npx playwright`), resolved via PLAYWRIGHT_PATH or normally.
// Needs the Work-Work and VOG CLUB recordings in data/replays/ (scripts/record_replay.py).

import { createRequire } from "node:module";
import { mkdirSync } from "node:fs";

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_PATH || "playwright");

const base = process.argv[2] || "http://localhost:8000";
const out = (process.argv[3] || "docs/screenshots").replace(/\/?$/, "/");
mkdirSync(out, { recursive: true });

async function walkthrough(page) {
  // Final screenshots from the recorded real runs (demo replay: no AI calls). Run with one dev server on :8000.
  
  const log = [];
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const shot = async (name, opts = {}) => { await page.screenshot({ path: out + name + ".png", ...opts }); log.push(name); };
  const el = async (sel, name) => { await page.locator(sel).first().screenshot({ path: out + name + ".png" }); log.push(name); };

  await page.setViewportSize({ width: 1280, height: 860 });
  await page.goto(`${base}/?demo=1`);
  await page.waitForSelector("#wardrobe-list li");
  await page.waitForTimeout(1200);
  await shot("01-start");
  await page.click('button[data-demo="work-work"]');
  await page.waitForTimeout(2600);
  await el("#research", "03-live-steps");
  await page.waitForSelector("#result:not([hidden])", { timeout: 60000 });
  await page.waitForTimeout(2200);
  await el("#result .verdict-head", "04-result");
  await el("#result", "05-result-card");
  const bd = page.locator("#result .breakdown");
  if (await bd.count()) await el("#result .breakdown", "10-why-this-score");
  const bring = page.locator("#result .bring-list");
  if (await bring.count()) await el("#result .weather-block", "11-bring-tonight");
  await el("#result .hood", "12-under-the-hood");
  // second venue -> comparison
  await page.click(".next-demo");
  await page.waitForSelector("#compare:not([hidden])", { timeout: 60000 });
  await page.waitForTimeout(2200);
  const door = page.locator("#result .door");
  if (await door.count()) await el("#result .door", "13-at-the-door");
  await el("#compare", "14-compare");
  // chat
  const chip = page.locator("#chat-suggestions button").first();
  if (await chip.count()) {
    await chip.click();
    await page.waitForTimeout(6000);
    await el("#chat", "06-chat");
  }
  // share card (download)
  const dl = page.waitForEvent("download", { timeout: 10000 }).catch(() => null);
  await page.click('.share-row button:has-text("Save as image")');
  const d = await dl;
  if (d) { await d.saveAs(out + "15-share-card.png"); log.push("15-share-card"); }
  // women's wardrobe rail
  await page.check('input[name="wardrobe"][value="women"]', { force: true });
  await page.waitForTimeout(900);
  await el(".wardrobe, aside", "08-wardrobe-women");

  // phone
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`${base}/?demo=1`);
  await page.waitForSelector("#wardrobe-list li");
  await page.waitForTimeout(1000);
  await shot("07-mobile");
  await page.click('button[data-demo="vog-club"]');
  await page.waitForSelector("#result:not([hidden])", { timeout: 60000 });
  await page.waitForTimeout(2200);
  await el("#result", "16-mobile-result");
  await page.evaluate(() => document.querySelector("aside, .wardrobe").scrollIntoView());
  await shot("09-wardrobe-mobile");
  return { saved: log, errors };
}

const browser = await chromium.launch();
const page = await browser.newPage({ deviceScaleFactor: 1 });
const { saved, errors } = await walkthrough(page);
await browser.close();
console.log("saved:", saved.join(", "));
if (errors.length) { console.error("page errors:", errors); process.exit(1); }
