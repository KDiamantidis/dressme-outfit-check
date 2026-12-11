// Browser walkthrough: runs ONE real check + ONE follow-up in Chromium and saves screenshots.
//
//   node scripts/screenshots.mjs [baseUrl] [outDir]
//   REPLAY=docs/screenshots/replay-thessaloniki.json node scripts/screenshots.mjs   # no Gemini calls
//
// Needs the `playwright` npm package (e.g. from `npx playwright`), resolved via PLAYWRIGHT_PATH or normally.
// Live mode costs real Gemini calls (1 fast + 2-3 main for the check, 1-2 main for the follow-up) and
// records the server events to <outDir>/replay-last.json, so the screenshots can be re-taken for free.
// Replay mode serves recorded events instead of calling /api/check and /api/chat.

import { createRequire } from "node:module";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_PATH || "playwright");

const base = process.argv[2] || "http://localhost:8000";
const out = process.argv[3] || "docs/screenshots";
mkdirSync(out, { recursive: true });

const shot = async (page, name, opts = {}) => {
  await page.screenshot({ path: `${out}/${name}.png`, fullPage: true, ...opts });
  console.log("saved", name);
};

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: 1 });
const problems = [];
page.on("console", (m) => { if (m.type() === "error") problems.push(`console: ${m.text()}`); });
page.on("pageerror", (e) => problems.push(`pageerror: ${e.message}`));

const recorded = {};
if (process.env.REPLAY) {
  const fx = JSON.parse(readFileSync(process.env.REPLAY, "utf-8"));
  console.log("REPLAY mode:", fx.note);
  const serve = (body) => (route) => route.fulfill({ status: 200, contentType: "text/event-stream", body });
  await page.route("**/api/check", serve(fx.check));
  await page.route("**/api/chat", serve(fx.chat));
} else {
  page.on("response", async (r) => {
    const m = r.url().match(/\/api\/(check|chat)$/);
    if (m && r.ok()) recorded[m[1]] = await r.text().catch(() => "");
  });
}

await page.goto(base, { waitUntil: "networkidle" });
await page.waitForFunction(() => document.querySelectorAll("#wardrobe-list li").length > 0);
await shot(page, "01-start");

await page.fill("input[name=venue]", "Dentro sto Bar");
await page.fill("input[name=city]", "Thessaloniki");
await page.fill("input[name=date]", "2026-12-12");
await page.fill("input[name=start]", "23:00");
await page.fill("input[name=end]", "03:00");
await page.fill("textarea[name=outfit_text]", "black jeans, white sneakers, grey hoodie");
await shot(page, "02-inputs");

const t0 = Date.now();
await page.click("button[type=submit]");
await page.waitForFunction(() => document.querySelectorAll("#progress li.done").length >= 4, null, { timeout: 60000 });
await page.waitForTimeout(400); // let the fade-in finish
await shot(page, "03-live-steps");

await page.waitForSelector("#result:not([hidden])", { timeout: 240000 });
await page.waitForTimeout(800); // smooth scroll
console.log(`result after ${((Date.now() - t0) / 1000).toFixed(1)} s`);
await shot(page, "04-result");
const card = await page.$("#result");
await card.screenshot({ path: `${out}/05-result-card.png` });
console.log("saved 05-result-card");

await page.fill("#chat-form input[name=message]", "What if I wear the black Chelsea boots instead of the sneakers?");
await page.click("#chat-form button");
await page.waitForFunction(() => {
  const bots = document.querySelectorAll(".msg.bot");
  return bots.length && !bots[bots.length - 1].classList.contains("pending");
}, null, { timeout: 180000 });
await page.waitForTimeout(300);
const chat = await page.$("#chat");
await chat.scrollIntoViewIfNeeded();
await chat.screenshot({ path: `${out}/06-chat.png` });
console.log("saved 06-chat");

// Same page at phone width (no new check needed).
await page.setViewportSize({ width: 390, height: 844 });
await page.waitForTimeout(300);
await shot(page, "07-mobile");

const info = await page.evaluate(() => ({
  steps: [...document.querySelectorAll("#progress li")].map((li) => li.textContent),
  reply: document.querySelector(".msg.bot:last-of-type")?.textContent,
  nullText: document.querySelector("#result").innerText.includes("null"),
  stillPending: document.querySelectorAll("#progress li.pending").length,
  overflowX: document.documentElement.scrollWidth > window.innerWidth,
}));
console.log(JSON.stringify(info, null, 2));
if (problems.length) console.log("PROBLEMS:\n" + problems.join("\n"));
if (!process.env.REPLAY && recorded.check) {
  writeFileSync(`${out}/replay-last.json`, JSON.stringify({ note: `Recorded live run ${new Date().toISOString()}`, ...recorded }, null, 1));
  console.log("recorded events to replay-last.json");
}
await browser.close();
