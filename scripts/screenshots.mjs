// Final screenshots from the recorded real runs (demo replay): no Gemini or Google calls, no keys needed.
//
//   node scripts/screenshots.mjs [baseUrl] [outDir]      # with the app running (uvicorn app.main:app)
//
// Needs the `playwright` npm package (e.g. from `npx playwright`), resolved via PLAYWRIGHT_PATH or normally.
// Needs the Work-Work and VOG CLUB recordings in data/replays/ (scripts/record_replay.py).
// "My wardrobe" is shown with the upload answer mocked (the names come from the real run in
// evals/results/own_wardrobe_real.md), so this script makes no AI call at all.

import { createRequire } from "node:module";
import { mkdirSync, readFileSync } from "node:fs";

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
  const bring = page.locator("#result .bring-list");
  if (await bring.count()) await el("#result .weather-block", "11-bring-tonight");
  const why = page.locator("#result .why-toggle");
  if (await why.count()) { await why.click(); await page.waitForTimeout(300); }
  await el("#result .based", "10-based-on");
  // second venue -> comparison
  await page.click(".next-demo");
  await page.waitForSelector("#compare:not([hidden])", { timeout: 60000 });
  await page.waitForTimeout(2200);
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
  // women's sample wardrobe rail
  await page.check('input[name="sample"][value="women"]', { force: true });
  await page.waitForTimeout(900);
  await el(".wardrobe, aside", "08-wardrobe-women");
  // about page (numbers of the last check)
  await page.goto(`${base}/about`);
  await page.waitForTimeout(800);
  await shot("12-about", { fullPage: true });

  // my wardrobe: two photos added (upload answer mocked with the real run's descriptions)
  const mine = [["px-947395", "Black faux leather biker jacket", "outerwear", 2, 3],
    ["px-4792212", "Black embellished dress", "dress", 4, 2], ["px-2202191", "Brown leather boots", "shoes", 2, 4]];
  let n = 0;
  await page.route("**/api/wardrobe/item", async (r) => {
    const [file, name, type, formality, warmth] = mine[n++ % mine.length];
    const image = `data:image/jpeg;base64,${readFileSync(`data/wardrobes/photos/${file}.jpg`).toString("base64")}`;
    await r.fulfill({ json: { item: { id: `my-shot${String(n).padStart(8, "0")}`, name, type, color: "black", style: "", formality, warmth, image } } });
  });
  await page.goto(`${base}/`);
  await page.evaluate(() => localStorage.removeItem("dressme-my-wardrobe"));
  await page.reload();
  await page.check('input[name="wardrobe_source"][value="mine"]', { force: true });
  await page.setInputFiles("#my-upload", mine.map(([f]) => `data/wardrobes/photos/${f}.jpg`));
  await page.waitForFunction(() => document.querySelectorAll(".my-piece").length === 3, null, { timeout: 15000 });
  await page.waitForTimeout(600);
  await el(".wardrobe, aside", "17-my-wardrobe");
  await page.evaluate(() => { localStorage.removeItem("dressme-my-wardrobe"); localStorage.removeItem("dressme-wardrobe-source"); });
  await page.unroute("**/api/wardrobe/item");

  // getting there (optional): the form section, filled like the recorded Work-Work walk (nothing is sent)
  await page.goto(`${base}/`);
  await page.fill("#origin-text", "Bakklandet");
  await page.click('input[name="travel_mode"][value="walk"] + span');
  await page.waitForTimeout(300);
  await el("#trip", "18-getting-there");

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
  await page.evaluate(() => document.querySelector("aside, .wardrobe").scrollIntoView({ behavior: "instant" }));
  await page.waitForTimeout(600);
  await shot("09-wardrobe-mobile");
  // phone: the walk home in the result (recorded Work-Work run with a trip)
  await page.goto(`${base}/?demo=1`);
  await page.waitForSelector("#wardrobe-list li");
  await page.click('button[data-demo="work-work"]');
  await page.waitForSelector("#result:not([hidden])", { timeout: 60000 });
  await page.waitForTimeout(2200);
  await el("#result .weather-block", "19-mobile-trip");
  return { saved: log, errors };
}

const browser = await chromium.launch();
const page = await browser.newPage({ deviceScaleFactor: 1 });
const { saved, errors } = await walkthrough(page);
await browser.close();
console.log("saved:", saved.join(", "));
if (errors.length) { console.error("page errors:", errors); process.exit(1); }
