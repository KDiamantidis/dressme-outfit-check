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

// Pick a city, then a venue, from the suggestion lists (in demo replay they come from the recordings).
async function pickWhere(page, pre, city, venue) {
  await page.fill(`#${pre}city-input`, "");
  await page.locator(`#${pre}city-input`).pressSequentially(city.slice(0, 4), { delay: 40 });
  await page.locator(`#${pre}city-list li`, { hasText: city }).first().click();
  await page.locator(`#${pre}venue-input`).pressSequentially(venue.slice(0, 3), { delay: 40 });
  await page.locator(`#${pre}venue-list li`, { hasText: venue }).first().click();
}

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
  await page.waitForFunction(() => document.querySelector("#venue-input").value !== ""); // first recording, filled
  await page.click("#submit");
  await page.waitForTimeout(2600);
  await el("#research", "03-live-steps");
  await page.waitForSelector("#result:not([hidden])", { timeout: 60000 });
  await page.waitForTimeout(2200);
  await el("#result .verdict-head", "04-result");
  await el("#result", "05-result-card");
  const looks = page.locator("#result .looks-block");
  if (await looks.count()) await el("#result .looks-block", "27-looks");
  const bring = page.locator("#result .bring-list");
  if (await bring.count()) await el("#result .weather-block", "11-bring-tonight");
  const why = page.locator("#result .why-toggle");
  if (await why.count()) { await why.click(); await page.waitForTimeout(300); }
  await el("#result .based", "10-based-on");
  // opt-in comparison: "Compare with another place" -> second venue -> side by side
  await page.click(".compare-open");
  await pickWhere(page, "cmp-", "Thessaloniki", "VOG CLUB");
  await page.waitForTimeout(300);
  await el("#compare-pick", "13-compare-pick");
  await page.click("#compare-submit");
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
  // women's sample wardrobe rail (the style in About you picks it)
  await page.check('input[name="style"][value="womenswear"]', { force: true });
  await page.waitForTimeout(900);
  await el(".wardrobe, aside", "08-wardrobe-women");
  // about page (numbers of the last check)
  await page.goto(`${base}/about`);
  await page.waitForTimeout(800);
  await shot("12-about", { fullPage: true });

  // my wardrobe: two photos added (upload answer mocked with the real run's descriptions)
  const mine = [["px-947395", "Black faux leather biker jacket", "outerwear", 2, 3, "black"],
    ["px-4792212", "Black embellished dress", "dress", 4, 2, "black"], ["px-2202191", "Brown leather boots", "shoes", 2, 4, "brown"]];
  let n = 0;
  await page.route("**/api/wardrobe/item", async (r) => {
    const [file, name, type, formality, warmth, color] = mine[n++ % mine.length];
    const image = `data:image/jpeg;base64,${readFileSync(`data/wardrobes/photos/${file}.jpg`).toString("base64")}`;
    await r.fulfill({ json: { item: { id: `my-shot${String(n).padStart(8, "0")}`, name, type, color, style: "", formality, warmth, image } } });
  });
  await page.goto(`${base}/`);
  await page.evaluate(() => localStorage.removeItem("dressme-my-wardrobe"));
  await page.reload();
  await page.check('input[name="wardrobe_source"][value="mine"]', { force: true });
  await page.setInputFiles("#my-upload", mine.map(([f]) => `data/wardrobes/photos/${f}.jpg`));
  await page.waitForFunction(() => document.querySelectorAll(".my-piece").length === 3, null, { timeout: 15000 });
  await page.waitForTimeout(600);
  await el(".wardrobe, aside", "17-my-wardrobe");
  // a new name that clearly disagrees with the photo: the card asks Keep / Undo
  await page.fill(".my-piece .my-name >> nth=0", "White t-shirt");
  await page.locator(".my-piece .my-name").first().evaluate((x) => x.blur());
  await page.waitForSelector(".my-warn");
  await el(".my-piece:has(.my-warn)", "23-name-warning");
  await page.evaluate(() => { localStorage.removeItem("dressme-my-wardrobe"); localStorage.removeItem("dressme-wardrobe-source"); });
  await page.unroute("**/api/wardrobe/item");

  // 24-hour time pickers (the night crosses midnight), About you, and tonight's outfit from many pieces
  await page.goto(`${base}/`);
  await page.evaluate(() => localStorage.removeItem("dressme-about"));
  await page.reload();
  await page.waitForSelector("#wardrobe-list li");
  await page.selectOption("#start-h", "22");
  await page.selectOption("#start-m", "30");
  await page.selectOption("#end-h", "02");
  await el("#check-form fieldset:nth-of-type(2)", "24-time-picker");
  await page.check('input[name="style"][value="womenswear"]', { force: true });
  await page.check('input[name="age"][value="25-34"]', { force: true });
  await page.waitForTimeout(900);
  await el("#about", "25-about-you");
  for (const id of ["dress-black-lace", "shoes-black-pumps", "acc-red-silk-scarf"]) {
    await page.locator(`#wardrobe-list li[data-id="${id}"] .pick`).click();
  }
  await page.setInputFiles("#photo-input", ["data/wardrobes/photos/px-9488191.jpg"]);
  await page.fill('textarea[name="outfit_text"]', "Thin black tights");
  await page.waitForTimeout(400);
  await page.evaluate(() => document.querySelector("#form-title").scrollIntoView({ behavior: "instant" }));
  await el("#tonight", "26-tonight-outfit");
  await el("#check-form fieldset:nth-of-type(4)", "28-what-you-wear");
  await el(".wardrobe, aside", "29-wardrobe-picked");
  await page.evaluate(() => localStorage.removeItem("dressme-about"));

  // getting there (optional): the form section, filled like the recorded Work-Work walk (nothing is sent)
  // city first, then venue, with suggestions (venue answer mocked like a real one: no Places call)
  await page.route("**/api/suggest/venue**", (r) => r.fulfill({ json: { suggestions: [
    { place_id: "ChIJQ10xXZsxbUYRfU9OX7DetVU", name: "Work-Work", address: "Munkegata, Trondheim, Norway" },
    { place_id: "ChIJmockWorkshop01", name: "Workshop Bar", address: "Olav Tryggvasons gate, Trondheim, Norway" }] } }));
  await page.goto(`${base}/`);
  await page.locator("#city-input").pressSequentially("Trond", { delay: 60 });
  await page.waitForSelector("#city-list:not([hidden]) li", { timeout: 10000 });
  await page.waitForTimeout(300);
  await el("#where-main", "20-city-suggestions");
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  await page.locator("#venue-input").pressSequentially("Work", { delay: 60 });
  await page.waitForSelector("#venue-list:not([hidden]) li");
  await page.waitForTimeout(300);
  await page.evaluate(() => document.querySelector("#form-title").scrollIntoView({ behavior: "instant" }));
  await shot("21-venue-suggestions");
  await page.locator("#venue-list li").first().click();
  await page.click('.idea[data-occasion="Birthday"]');
  await page.fill("#occasion-input", "my friend's birthday at a cocktail bar");
  await el("#occasion", "22-occasion");
  await page.unroute("**/api/suggest/venue**");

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
  await page.check('input[name="style"][value="womenswear"]', { force: true });
  await pickWhere(page, "", "Thessaloniki", "VOG CLUB");
  await page.click("#submit");
  await page.waitForSelector("#result:not([hidden])", { timeout: 60000 });
  await page.waitForTimeout(2200);
  await el("#result", "16-mobile-result");
  await page.evaluate(() => document.querySelector("aside, .wardrobe").scrollIntoView({ behavior: "instant" }));
  await page.waitForTimeout(600);
  await shot("09-wardrobe-mobile");
  // phone: the walk home in the result (recorded Work-Work run with a trip)
  await page.goto(`${base}/?demo=1`);
  await page.waitForSelector("#wardrobe-list li");
  await page.check('input[name="style"][value="menswear"]', { force: true });
  await page.waitForFunction(() => document.querySelector("#venue-input").value !== "");
  await page.click("#submit");
  await page.waitForSelector("#result:not([hidden])", { timeout: 60000 });
  await page.waitForTimeout(2200);
  await el("#result .weather-block", "19-mobile-trip");
  const mlooks = page.locator("#result .looks-block");
  if (await mlooks.count()) await el("#result .looks-block", "30-mobile-looks");
  await page.evaluate(() => localStorage.removeItem("dressme-about"));
  return { saved: log, errors };
}

const browser = await chromium.launch();
const page = await browser.newPage({ deviceScaleFactor: 1 });
const { saved, errors } = await walkthrough(page);
await browser.close();
console.log("saved:", saved.join(", "));
if (errors.length) { console.error("page errors:", errors); process.exit(1); }
