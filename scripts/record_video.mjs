// Record the demo video, scene by scene, from the demo replay (/?demo=1): no AI or Google calls.
//
//   node scripts/record_video.mjs [baseUrl] [replayId]     # with the app running (uvicorn app.main:app)
//
// One continuous take of a 1536x864 window, scaled to 1920x1080 by ffmpeg (so text is 1.25x and easy to read),
// paced to the scene timings below (the same as docs/submission/video_script.md and video/voiceover.txt).
// A soft cursor moves smoothly (no jumps); typing is letter by letter. Then ffmpeg cuts:
//   docs/submission/video/scene-01-....mp4 ... and full-silent.mp4 (all scenes, script timings), timings.json
// Needs the `playwright` npm package (PLAYWRIGHT_PATH) and ffmpeg on PATH (else WebM only).

import { createRequire } from "node:module";
import { mkdirSync, writeFileSync, renameSync, readdirSync, rmSync } from "node:fs";
import { execFileSync } from "node:child_process";

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_PATH || "playwright");

const base = process.argv[2] || "http://localhost:8000";
const replayId = process.argv[3] || "";
const OUT = "docs/submission/video/";
const RAW = OUT + "raw/";
mkdirSync(RAW, { recursive: true });

// Scene plan: [id, title, start s, end s]. Keep in step with video_script.md.
export const SCENES = [
  ["01", "hero", 0, 9],
  ["02", "where", 9, 24],
  ["03", "about-you", 24, 32],
  ["04", "when-and-trip", 32, 46],
  ["05", "outfit", 46, 62],
  ["06", "research", 62, 84],
  ["07", "looks", 84, 120],
  ["08", "weather-and-why", 120, 134],
  ["09", "compare", 134, 162],
  ["10", "closing", 162, 172],
];

const CURSOR = `
(() => {
  const make = () => {
    if (document.getElementById("__cur")) return;
    const c = document.createElement("div");
    c.id = "__cur";
    c.innerHTML = '<svg width="26" height="26" viewBox="0 0 24 24"><path d="M4 2.5l15.5 9.2-6.6 1.5 3.9 7.3-2.9 1.5-3.9-7.4-4.9 4.6z" fill="#141210" stroke="#fff" stroke-width="1.4" stroke-linejoin="round"/></svg>';
    Object.assign(c.style, { position: "fixed", left: "0", top: "0", zIndex: 2147483647, pointerEvents: "none",
      transform: "translate(-100px,-100px)", filter: "drop-shadow(0 1px 2px rgba(0,0,0,.25))" });
    const ring = document.createElement("div");
    ring.id = "__ring";
    Object.assign(ring.style, { position: "fixed", left: "0", top: "0", width: "34px", height: "34px", marginLeft: "-17px",
      marginTop: "-17px", borderRadius: "50%", border: "2px solid rgba(20,18,16,.55)", zIndex: 2147483646,
      pointerEvents: "none", opacity: "0", transform: "scale(.4)" });
    document.documentElement.append(c, ring);
    addEventListener("mousemove", (e) => { c.style.transform = \`translate(\${e.clientX - 3}px,\${e.clientY - 2}px)\`; }, true);
    addEventListener("mousedown", (e) => {
      ring.style.left = e.clientX + "px"; ring.style.top = e.clientY + "px";
      ring.animate([{ opacity: 0.9, transform: "scale(.4)" }, { opacity: 0, transform: "scale(1.3)" }],
        { duration: 450, easing: "cubic-bezier(.23,1,.32,1)" });
    }, true);
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", make); else make();
})();`;

const browser = await chromium.launch();
const ctx = await browser.newContext({
  viewport: { width: 1536, height: 864 }, deviceScaleFactor: 1,
  recordVideo: { dir: RAW, size: { width: 1536, height: 864 } },
  reducedMotion: "no-preference",
});
await ctx.addInitScript(CURSOR);
const page = await ctx.newPage();
const videoT0 = Date.now();
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));

let cur = { x: 768, y: 432 };
const ease = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
async function moveTo(x, y, ms = null) {
  const d = Math.hypot(x - cur.x, y - cur.y);
  const dur = ms ?? Math.max(350, Math.min(1100, d * 1.1));
  const n = Math.max(12, Math.round(dur / 16));
  for (let i = 1; i <= n; i++) {
    const t = ease(i / n);
    await page.mouse.move(cur.x + (x - cur.x) * t, cur.y + (y - cur.y) * t);
    await page.waitForTimeout(dur / n);
  }
  cur = { x, y };
}
async function scrollTo(loc, block = "center") {
  await loc.evaluate((e, b) => e.scrollIntoView({ behavior: "smooth", block: b }), block);
  await page.waitForTimeout(900);
}
async function scrollBy(dy, ms = 900) {
  await page.evaluate(([y]) => window.scrollBy({ top: y, behavior: "smooth" }), [dy]);
  await page.waitForTimeout(ms);
}
async function point(loc, { click = false, pause = 250, dx = 0.5 } = {}) {
  await loc.scrollIntoViewIfNeeded();
  const b = await loc.boundingBox();
  await moveTo(b.x + b.width * dx, b.y + b.height / 2);
  await page.waitForTimeout(pause);
  if (click) { await page.mouse.down(); await page.waitForTimeout(70); await page.mouse.up(); await page.waitForTimeout(200); }
}
async function type(loc, text, delay = 105) {
  await point(loc, { click: true });
  await loc.pressSequentially(text, { delay });
}

// ---- setup (cut away): load the replay and clear the tapped pieces, so the video can tap them itself ----
await page.goto(`${base}/?demo=1`);
await page.waitForSelector("#wardrobe-list li");
await page.waitForFunction(() => document.querySelector("#venue-input").value !== "");
const replays = (await (await page.request.get(`${base}/api/demo/replays`)).json()).replays;
const rep = replays.find((r) => r.id === replayId) || replays[0];
const req = rep.request;
await page.evaluate(() => document.querySelectorAll("#tonight-list .tonight-x").forEach((x) => x.click()));
await page.evaluate(() => { document.querySelectorAll('input[name="style"], input[name="age"]').forEach((r) => { r.checked = false; }); });
await page.evaluate(() => window.scrollTo(0, 0));
await page.mouse.move(cur.x, cur.y);
await page.waitForTimeout(1200);

const t0 = Date.now();
const marks = [];
const now = () => (Date.now() - t0) / 1000;
async function scene(i, fn) {
  const [id, title, start, end] = SCENES[i];
  if (now() < start) await page.waitForTimeout((start - now()) * 1000);
  const real = now();
  await fn();
  if (now() < end) await page.waitForTimeout((end - now()) * 1000);
  const late = now() - end;
  marks.push({ id, title, start: +real.toFixed(2), end: +now().toFixed(2), planned: [start, end], late: +Math.max(0, late).toFixed(2) });
  console.log(`scene ${id} ${title}: ${real.toFixed(1)}–${now().toFixed(1)} s${late > 0.3 ? `  (${late.toFixed(1)} s late)` : ""}`);
}

await scene(0, async () => {
  await moveTo(620, 470, 2500);
  await moveTo(1050, 420, 3000);
});

await scene(1, async () => {
  await scrollTo(page.locator(".form-intro, #check-form").first(), "start");
  const city = page.locator("#city-input");
  await point(city, { click: true });
  await city.fill("");
  await city.pressSequentially(req.city.slice(0, 5), { delay: 130 });
  await page.waitForTimeout(700);
  await point(page.locator("#city-list li", { hasText: req.city }).first(), { click: true, pause: 400 });
  await page.waitForTimeout(500);
  const venue = page.locator("#venue-input");
  await point(venue, { click: true });
  await venue.fill("");
  await venue.pressSequentially(req.venue.slice(0, 4), { delay: 130 });
  await page.waitForTimeout(700);
  await point(page.locator("#venue-list li").first(), { click: true, pause: 400 });
});

await scene(2, async () => {
  await scrollTo(page.locator("#style-label"));
  const style = req.style || (req.wardrobe === "women" ? "womenswear" : "menswear");
  await point(page.locator(`label:has(input[name="style"][value="${style}"])`), { click: true, pause: 500 });
  await point(page.locator(`label:has(input[name="age"][value="${req.age || "25-34"}"])`), { click: true, pause: 500 });
});

await scene(3, async () => {
  await scrollTo(page.locator("#start-h"));
  await point(page.locator("#start-h"), { pause: 900 });
  await point(page.locator("#end-h"), { pause: 900 });
  await scrollTo(page.locator("#trip"));
  await point(page.locator("#origin-text"), { pause: 1200, dx: 0.3 });
  await point(page.locator('#trip label:has(input:checked)').first(), { pause: 1200 });
});

await scene(4, async () => {
  const picks = Array.isArray(req.picked) ? req.picked : [];
  if (picks.length) {
    for (const p of picks.slice(0, 4)) {
      const card = page.locator(`#wardrobe-list [data-id="${p.id}"] .pick`).first();
      await scrollTo(card);
      await point(card, { click: true, pause: 350 });
      await page.waitForTimeout(450);
    }
    await scrollTo(page.locator("#tonight"));
    await page.waitForTimeout(1000);
  } else {
    const box = page.locator('textarea[name="outfit_text"]');
    await scrollTo(box);
    await box.fill("");
    await type(box, req.outfit_text || "black jeans, white sneakers, grey hoodie", 70);
  }
  await scrollTo(page.locator("#submit"));
});

await scene(5, async () => {
  await point(page.locator("#submit"), { click: true, pause: 300 });
  await page.waitForSelector("#result:not([hidden])", { timeout: 120000 });
  await page.waitForTimeout(600);
});

await scene(6, async () => {
  await scrollTo(page.locator("#result .verdict-head"), "start");
  await page.waitForTimeout(2500);
  await scrollTo(page.locator("#result .look-card").first(), "start");
  await page.waitForTimeout(1500);
  const pick = page.locator("#result .look-card").first().locator(".op-pick, .op-why").first();
  await point(pick, { pause: 2500 });
  const also = page.locator("#result .look-card").first().locator(".op-also").first();
  if (await also.count()) await point(also, { pause: 2200 });
  const others = page.locator("#result .look-card").first().locator(".look-others summary");
  if (await others.count()) {
    await point(others, { click: true, pause: 400 });
    await page.waitForTimeout(800);
    await scrollTo(page.locator("#result .look-card").first().locator(".lo-list"));
    await page.waitForTimeout(3500);
  }
  await scrollTo(page.locator("#result .look-card").nth(1), "start");
  await page.waitForTimeout(3000);
  if (await page.locator("#result .look-card").nth(2).count()) {
    await scrollTo(page.locator("#result .look-card").nth(2), "start");
    await page.waitForTimeout(2500);
  }
});

await scene(7, async () => {
  await scrollTo(page.locator("#result .weather-block"), "start");
  await page.waitForTimeout(2500);
  const trip = page.locator("#result .trip-line");
  if (await trip.count()) await point(trip, { pause: 2500, dx: 0.3 });
  const why = page.locator("#result .why-toggle");
  if (await why.count()) {
    await point(why, { click: true, pause: 300 });
    await page.waitForTimeout(800);
    await scrollTo(page.locator("#result .based"));
    await page.waitForTimeout(2500);
  }
});

await scene(8, async () => {
  const open = page.locator(".compare-open");
  await scrollTo(open);
  await point(open, { click: true, pause: 300 });
  await page.waitForTimeout(700);
  const other = replays.find((r) => r.request.venue !== req.venue && r.request.wardrobe === req.wardrobe)
    || replays.find((r) => r.request.venue !== req.venue);
  const city = page.locator("#cmp-city-input");
  await point(city, { click: true });
  await city.fill("");
  await city.pressSequentially(other.request.city.slice(0, 5), { delay: 120 });
  await page.waitForTimeout(600);
  await point(page.locator("#cmp-city-list li", { hasText: other.request.city }).first(), { click: true });
  const venue = page.locator("#cmp-venue-input");
  await point(venue, { click: true });
  await venue.pressSequentially(other.request.venue.slice(0, 3), { delay: 120 });
  await page.waitForTimeout(600);
  await point(page.locator("#cmp-venue-list li").first(), { click: true });
  await point(page.locator("#compare-form button[type=submit]"), { click: true });
  await page.waitForSelector(".compare", { timeout: 120000 });
  await page.waitForTimeout(800);
  await scrollTo(page.locator(".compare").first(), "start");
  await page.waitForTimeout(1500);
  await scrollBy(420, 1500);
});

await scene(9, async () => {
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: "smooth" }));
  await page.waitForTimeout(1800);
  await moveTo(768, 470, 2500);
});

const video = page.video();
await ctx.close();
await browser.close();
const rawPath = await video.path();
const offset = (t0 - videoT0) / 1000;
writeFileSync(OUT + "timings.json", JSON.stringify({ replay: rep.id, offset_s: +offset.toFixed(2), scenes: marks, errors }, null, 1));
console.log("raw video:", rawPath, "offset", offset.toFixed(2), "errors", errors.length);

// ---- cut with ffmpeg ----
let ff = true;
try { execFileSync("ffmpeg", ["-version"], { stdio: "ignore" }); } catch { ff = false; }
const enc = ["-vf", "scale=1920:1080:flags=lanczos", "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p", "-r", "30", "-an"];
if (ff) {
  for (const m of marks) {
    const name = `${OUT}scene-${m.id}-${m.title}.mp4`;
    execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-ss", String(offset + m.start), "-to", String(offset + m.end), "-i", rawPath, ...enc, name]);
  }
  const end = marks[marks.length - 1].end;
  execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-ss", String(offset), "-to", String(offset + end), "-i", rawPath, ...enc, `${OUT}full-silent.mp4`]);
  rmSync(RAW, { recursive: true, force: true });
  console.log("clips:", readdirSync(OUT).filter((f) => f.endsWith(".mp4")).join(", "));
} else {
  renameSync(rawPath, `${OUT}full-silent.webm`);
  console.log("ffmpeg not found: kept the WebM only");
}
