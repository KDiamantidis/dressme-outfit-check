// Record the demo video from the demo replay (/?demo=1&blank=1): no AI or Google calls.
//
//   python scripts/tighten_voice.py                     # voice/NN.mp3 -> voice_tight/NN.wav (pauses <= 0.6 s)
//   node scripts/record_video.mjs [baseUrl]             # with the app running (uvicorn app.main:app)
//   python scripts/mix_voice.py                         # voice onto the take -> dressme-final.mp4
//
// VOICE FIRST: every scene lasts exactly its voice block + 0.4 s (0.2 s before and after the words); the moves in
// each scene are timed to the words of its block (times below are seconds from the scene start, measured on the
// tightened voice files). One continuous take of a 1536x864 window, scaled to 1920x1080 by ffmpeg. It starts from
// an empty form: the city, venue and starting point are typed letter by letter and picked from the suggestions
// (in demo replay they come from the recorded runs). A drawn cursor glides (eased, 400-600 ms) to each thing it
// clicks, with a soft ring on the click, and fades out when nothing is being clicked. Something moves on screen
// at all times (typing, the cursor, smooth scrolling, the research steps, the result appearing).
// Writes docs/submission/video/full-silent.mp4 and timings.json. Needs the `playwright` npm package
// (PLAYWRIGHT_PATH, a version with its browser downloaded) and ffmpeg on PATH.

import { createRequire } from "node:module";
import { mkdirSync, writeFileSync, rmSync } from "node:fs";
import { execFileSync } from "node:child_process";

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_PATH || "playwright");

const base = process.argv[2] || "http://localhost:8000";
const OUT = "docs/submission/video/";
const RAW = OUT + "raw/";
mkdirSync(RAW, { recursive: true });

// Scene -> voice file. The files keep the old block numbers: 03 = When + Getting there, 04 = About you.
const SCENES = [
  ["01", "hero", "01"], ["02", "where", "02"], ["03", "about-you", "04"], ["04", "when-and-trip", "03"],
  ["05", "outfit", "05"], ["06", "research", "06"], ["07", "looks", "07"], ["08", "weather-and-why", "08"],
  ["09", "compare", "09"], ["10", "closing", "10"],
];
const LEAD = 0.2, TAIL = 0.2;
const probe = (f) => +execFileSync("ffprobe", ["-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", f]).toString();
const PLAN = [];
{
  let t = 0;
  for (const [id, title, voice] of SCENES) {
    const v = probe(`${OUT}voice_tight/${voice}.wav`);
    PLAN.push({ id, title, voice, voice_s: +v.toFixed(3), start: +t.toFixed(3), end: +(t + LEAD + v + TAIL).toFixed(3) });
    t += LEAD + v + TAIL;
  }
}

// The drawn cursor, its click ring, and eased scrolling (page and wardrobe rail) that the script can time.
const PAGE_HELPERS = `
(() => {
  const make = () => {
    if (document.getElementById("__cur")) return;
    const c = document.createElement("div");
    c.id = "__cur";
    c.innerHTML = '<svg width="28" height="28" viewBox="0 0 24 24"><path d="M4 2.5l15.5 9.2-6.6 1.5 3.9 7.3-2.9 1.5-3.9-7.4-4.9 4.6z" fill="#141210" stroke="#fff" stroke-width="1.4" stroke-linejoin="round"/></svg>';
    Object.assign(c.style, { position: "fixed", left: "0", top: "0", zIndex: 2147483647, pointerEvents: "none",
      transform: "translate(-100px,-100px)", opacity: "0", transition: "opacity 220ms ease",
      filter: "drop-shadow(0 1px 2px rgba(0,0,0,.3))" });
    const ring = document.createElement("div");
    Object.assign(ring.style, { position: "fixed", left: "0", top: "0", width: "40px", height: "40px", marginLeft: "-20px",
      marginTop: "-20px", borderRadius: "50%", border: "2px solid rgba(20,18,16,.6)", background: "rgba(20,18,16,.08)",
      zIndex: 2147483646, pointerEvents: "none", opacity: "0" });
    document.documentElement.append(c, ring);
    addEventListener("mousemove", (e) => { c.style.transform = \`translate(\${e.clientX - 4}px,\${e.clientY - 3}px)\`; }, true);
    window.__ring = (x, y) => {
      ring.style.left = x + "px"; ring.style.top = y + "px";
      ring.animate([{ opacity: 1, transform: "scale(.35)" }, { opacity: 0, transform: "scale(1.25)" }],
        { duration: 480, easing: "cubic-bezier(.23,1,.32,1)" });
      c.animate([{ transform: c.style.transform + " scale(1)" }, { transform: c.style.transform + " scale(.82)" },
        { transform: c.style.transform + " scale(1)" }], { duration: 180 });
    };
    addEventListener("mousedown", (e) => window.__ring(e.clientX, e.clientY), true);
    window.__cursor = (on) => { c.style.opacity = on ? "1" : "0"; };
  };
  const ease = (t) => -(Math.cos(Math.PI * t) - 1) / 2; // ease in-out sine: no sudden starts or stops
  const glide = (get, set, to, ms) => new Promise((done) => {
    const from = get(), t0 = performance.now();
    const step = (now) => {
      const t = Math.min(1, (now - t0) / ms);
      set(from + (to - from) * ease(t));
      if (t < 1) requestAnimationFrame(step); else done();
    };
    requestAnimationFrame(step);
  });
  window.__scrollTo = (y, ms) => {
    y = Math.max(0, Math.min(y, document.documentElement.scrollHeight - innerHeight));
    return glide(() => scrollY, (v) => window.scrollTo({ top: v, behavior: "instant" }), y, ms);
  };
  window.__railTo = (sel, ms) => {
    const rail = document.querySelector("#wardrobe-list");
    const el = sel ? rail.querySelector(sel) : null;
    const top = el ? el.getBoundingClientRect().top - rail.getBoundingClientRect().top + rail.scrollTop - 60 : 0;
    return glide(() => rail.scrollTop, (v) => rail.scrollTo({ top: v, behavior: "instant" }), Math.max(0, top), ms);
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", make); else make();
})();`;

const browser = await chromium.launch();
const ctx = await browser.newContext({
  viewport: { width: 1536, height: 864 }, deviceScaleFactor: 1,
  recordVideo: { dir: RAW, size: { width: 1536, height: 864 } },
  reducedMotion: "no-preference",
});
await ctx.addInitScript(PAGE_HELPERS);
const page = await ctx.newPage();
const videoT0 = Date.now();
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));

// ---- moves ----
let cur = { x: 1300, y: 300 };
const ease = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
const sleep = (ms) => page.waitForTimeout(Math.max(0, ms));
// opts.scroll: the page drifts down by that many px meanwhile (about 1 px a frame while reading: a still page
// with only a cursor on it counts as a frozen picture); x, y are where the target is at the start, and the
// cursor follows the content, so it stays on its target.
async function moveTo(x, y, ms = null, { scroll = 0 } = {}) {
  const d = Math.hypot(x - cur.x, y - cur.y);
  const dur = ms ?? Math.max(400, Math.min(600, 380 + d * 0.3));
  const n = Math.max(8, Math.round(dur / 33)); // one step a frame (30 fps): mouse.move is slow, more would run late
  const t0 = Date.now();
  const s0 = scroll ? await page.evaluate(() => scrollY) : 0;
  let done = 0;
  for (let i = 1; i <= n; i++) {
    const t = ease(i / n);
    if (scroll) {
      const want = Math.round(scroll * (i / n));
      const got = await page.evaluate((y) => { window.scrollTo({ top: y, behavior: "instant" }); return scrollY; }, s0 + want);
      done = got - s0;
    }
    await page.mouse.move(cur.x + (x - cur.x) * t, cur.y + (y - cur.y) * t - done);
    await sleep(t0 + (dur * i) / n - Date.now());
  }
  cur = { x, y: y - done };
}
const drift = (px, ms) => moveTo(cur.x, cur.y, ms, { scroll: px }); // the page drifts, the cursor rides along
const cursor = (on) => page.evaluate((v) => window.__cursor(v), on);
async function center(loc, dx = 0.5) {
  const b = await loc.boundingBox();
  return { x: b.x + b.width * dx, y: b.y + b.height / 2 };
}
async function pointAt(loc, { dx = 0.5, ms = null } = {}) {
  const p = await center(loc, dx);
  await moveTo(p.x, p.y, ms);
  return p;
}
async function click(loc, opts = {}) {
  await cursor(true);
  const p = await pointAt(loc, opts);
  if (process.env.DEBUG) console.log("  click", (now() - S).toFixed(2), await page.evaluate(([x, y]) => { const e = document.elementFromPoint(x, y); return e ? `${e.tagName}#${e.id}.${e.className} "${(e.textContent || "").trim().slice(0, 30)}"` : "none"; }, [p.x, p.y]), "active:", await page.evaluate(() => document.activeElement && document.activeElement.id));
  await sleep(110);
  await page.mouse.down(); await sleep(70); await page.mouse.up();
}
// A select is not opened (its menu does not show in the recording): the ring, focus, then the arrow keys,
// so the hour visibly steps to the new value.
async function stepSelect(loc, presses, key = "ArrowDown") {
  await cursor(true);
  const p = await pointAt(loc, { dx: 0.35 });
  await sleep(90);
  await page.evaluate(([x, y]) => window.__ring(x, y), [p.x, p.y]);
  await loc.focus();
  const d = drift(Math.round(presses * 9), presses * 200 + 120);
  for (let i = 0; i < presses; i++) { await sleep(190); await page.keyboard.press(key); }
  await d;
}
let seed = 7;
const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
async function typeHuman(text, min = 120, max = 210) {
  for (const ch of text) { await page.keyboard.type(ch); await sleep(min + rnd() * (max - min)); }
}
const absY = (sel) => page.locator(sel).first().evaluate((e) => e.getBoundingClientRect().top + scrollY);
// wait until a scroll the page started itself (smooth scrollIntoView) has stopped
const settle = () => page.evaluate(() => new Promise((done) => {
  let last = -1, still = 0; const t0 = performance.now();
  const tick = () => { if (scrollY === last) still++; else still = 0; last = scrollY;
    if (still >= 3 || performance.now() - t0 > 1200) done(); else requestAnimationFrame(tick); };
  requestAnimationFrame(tick);
}));
const scrollTo = (y, ms) => page.evaluate(([y, ms]) => window.__scrollTo(y, ms), [y, ms]);
const railTo = (sel, ms) => page.evaluate(([s, ms]) => window.__railTo(s, ms), [sel, ms]);
// a scroll that runs while the script goes on (for moving the cursor during it)
const scrollBg = (y, ms) => { const p = scrollTo(y, ms); return p; };

// ---- setup (cut away): the empty demo form, the hour pickers set off the night, so the video picks them ----
await page.goto(`${base}/?demo=1&blank=1`);
await page.waitForSelector("#wardrobe-list li");
await page.evaluate(() => {
  const set = (id, v) => { const s = document.getElementById(id); s.value = v; s.dispatchEvent(new Event("change", { bubbles: true })); };
  set("start-h", "20"); set("end-h", "01");
  window.scrollTo(0, 0);
});
await page.mouse.move(cur.x, cur.y);
await sleep(1500);

process.on("uncaughtException", async (e) => { console.error(e); try { await page.screenshot({ path: RAW + "fail.png" }); } catch {} process.exit(1); });
// ---- the timeline ----
const t0 = Date.now();
const marks = [];
let S = 0; // current scene start, seconds from t0
const now = () => (Date.now() - t0) / 1000;
const late = [];
async function at(t) { // wait until t seconds into the scene
  const w = (S + t - now()) * 1000;
  if (w > 0) await sleep(w); else if (w < -150) late.push(`${marks.length + 1}@${t}: ${(-w / 1000).toFixed(2)} s late`);
}
const left = (t) => Math.max(300, (S + t - now()) * 1000); // ms from now until scene time t
async function scene(i, fn) {
  const p = PLAN[i];
  S = p.start;
  await at(0);
  const real = now();
  await fn(p.end - p.start);
  await at(p.end - p.start);
  const over = now() - p.end;
  marks.push({ id: p.id, title: p.title, voice: p.voice, start: +real.toFixed(2), end: +now().toFixed(2),
    planned: [p.start, p.end], over: +Math.max(0, over).toFixed(2) });
  console.log(`scene ${p.id} ${p.title}: ${real.toFixed(2)}–${now().toFixed(2)} s (plan ${p.start.toFixed(2)}–${p.end.toFixed(2)})${over > 0.1 ? `  OVER ${over.toFixed(2)} s` : ""}`);
}

// 01 hero: "A black hoodie, black jeans, white sneakers. Is that right for tonight? It depends on where you are going."
await scene(0, async (D) => {
  const y = (await absY("#city-input")) - 300;
  await scrollTo(y, (D - 0.25) * 1000);
});

// 02 where: "dressme is a stylist agent that any fashion, wardrobe or try-on app can plug in. It starts with the place.
//            I pick the city, then the venue: Work-Work, in Trondheim."
await scene(1, async () => {
  await at(0.25);
  await cursor(true);
  const rail = page.locator("#wardrobe-list");
  await pointAt(rail, { dx: 0.5 });
  await at(1.0);
  const railDown = railTo(".rail-group:nth-of-type(3)", 3600);
  await moveTo(cur.x - 40, cur.y + 120, 1800);
  await moveTo(cur.x + 30, cur.y + 40, 1600);
  await railDown;
  await at(4.9);
  const city = page.locator("#city-input");
  const back = railTo(null, 1400);
  await pointAt(city, { dx: 0.3, ms: 600 });
  await moveTo(cur.x + 18, cur.y, 450);
  await back;
  await at(6.25);
  await click(city, { dx: 0.35 });
  await typeHuman("Tron", 150, 230);
  await page.locator("#city-list li", { hasText: "Trondheim" }).first().waitFor();
  await at(7.85);
  await click(page.locator("#city-list li", { hasText: "Trondheim" }).first(), { dx: 0.3 });
  await at(9.0);
  const venue = page.locator("#venue-input");
  await click(venue, { dx: 0.35 });
  await typeHuman("Work", 140, 210);
  await page.locator("#venue-list li").first().waitFor();
  await at(10.45);
  await click(page.locator("#venue-list li").first(), { dx: 0.3 });
  await at(11.3);
  await cursor(false);
  await scrollTo((await absY("#style-label")) - 230, 1000);
});

// 03 about you: "A few words about me. This stays in my browser, and it only tunes the advice."
await scene(2, async (D) => {
  await at(0.1);
  await click(page.locator('label:has(input[name="style"][value="menswear"])'));
  await at(0.95);
  await click(page.locator('label:has(input[name="age"][value="25-34"])'));
  await at(1.9);
  const note = page.locator("#about .about-note");
  const b = await note.boundingBox();
  await moveTo(b.x + 20, b.y + b.height * 0.3, 500);
  await moveTo(b.x + b.width * 0.85, b.y + b.height * 0.3, 1500);
  await at(3.9);
  await cursor(false);
  await scrollTo((await absY("#start-h")) - 290, left(D - 0.6));
  await drift(25, left(D - 0.05));
});

// 04 when + getting there: "I'm out from eleven until three. I walk there from Bakklandet.
//                            So the walk home matters too, in the cold, at three in the morning."
await scene(3, async (D) => {
  await at(0.05);
  await stepSelect(page.locator("#start-h"), 3); // 20 -> 23
  await at(1.25);
  await stepSelect(page.locator("#end-h"), 2); // 01 -> 03
  await at(2.05);
  await cursor(false);
  await scrollTo((await absY("#origin-text")) - 470, 480);
  const origin = page.locator("#origin-text");
  await click(origin, { dx: 0.25 });
  await typeHuman("Bakk", 95, 140);
  await page.locator("#origin-list li").first().waitFor({ timeout: 4000 });
  await at(4.1);
  await click(page.locator("#origin-list li").first(), { dx: 0.25 });
  await at(4.7);
  await click(page.locator('label:has(input[name="travel_mode"][value="walk"])'));
  await at(5.6);
  // "in the cold, at three in the morning": back to the night's hours, the cursor rests on 03
  const up = scrollBg((await absY("#start-h")) - 200, 1300);
  await moveTo(cur.x + 200, cur.y - 120, 1200);
  await up;
  await at(7.1);
  await pointAt(page.locator("#end-h"), { dx: 0.3, ms: 600 });
  await moveTo(cur.x + 14, cur.y + 4, 700);
  await at(8.5);
  await cursor(false);
  await scrollTo((await absY("#submit")) - 640, left(D - 0.1));
});

// 05 outfit: "Now my outfit. I tap three pieces in my wardrobe. Each piece has a photo and real details:
//             material, sleeves, length, fit. I can also add photos, or just describe it."
const PIECES = ["top-black-graphic-hoodie", "bottom-black-jeans", "shoes-white-canvas-sneakers"];
await scene(4, async (D) => {
  const cards = PIECES.map((id) => page.locator(`#wardrobe-list [data-id="${id}"] .pick`).first());
  await at(0.1);
  await cursor(true);
  const r0 = railTo(`[data-id="${PIECES[0]}"]`, 1300);
  await moveTo(1180, 500, 600);
  await r0;
  await at(1.6);
  await click(cards[0]);
  for (const [i, when] of [[1, 2.15], [2, 3.15]]) {
    await at(when);
    const r = railTo(`[data-id="${PIECES[i]}"]`, 650);
    await moveTo(cur.x, cur.y + 30, 500);
    await r;
    await click(cards[i]);
  }
  // "Each piece has a photo and real details": over the photo and its label
  await at(4.4);
  const r3 = railTo(`[data-id="${PIECES[0]}"]`, 1100);
  await moveTo(cur.x - 60, cur.y - 40, 900);
  await r3;
  const fig = page.locator(`#wardrobe-list [data-id="${PIECES[0]}"] figure`).first();
  await pointAt(fig.locator(".frame"), { ms: 600 });
  await moveTo(cur.x + 30, cur.y + 60, 1300);
  await at(7.0);
  await pointAt(fig.locator("figcaption"), { dx: 0.3, ms: 500 });
  await moveTo(cur.x + 70, cur.y + 8, 900);
  await at(8.4);
  // the tapped pieces at the top of the form
  await cursor(false);
  await scrollTo((await absY("#tonight")) - 170, 900);
  await drift(30, left(10.9));
  // "I can also add photos, or just describe it."
  const down = scrollBg((await absY("#submit")) - 520, 1300);
  await at(11.3);
  await down;
  await cursor(true);
  await pointAt(page.locator("#drop"), { dx: 0.2 });
  await at(12.5);
  await pointAt(page.locator('textarea[name="outfit_text"]'), { dx: 0.2 });
  await at(D - 0.75);
  await pointAt(page.locator("#submit"), { ms: 450 });
});

// 06 research: "Now the agent does real research. It finds the venue. It looks at photos of guests and reads reviews,
//               to see how people really dress there. It checks the weather for every hour I'm out.
//               Then it compares my outfit with the crowd."
await scene(5, async (D) => {
  // slower replay: the steps come in while they are named
  await page.evaluate(() => { const u = new URL(location.href); u.searchParams.set("speed", "0.13"); history.replaceState(null, "", u); });
  await at(0.35);
  await click(page.locator("#submit"));
  await sleep(150);
  await cursor(false);
  await page.waitForTimeout(250); // the app starts its own scroll to the research
  await settle();
  await scrollTo((await absY("#research")) - 40, 700);
  // the page is at its end until more steps come in: it eases back a little first, then follows them down
  await drift(-70, 2600);
  while (!(await page.locator("#result:not([hidden])").count())) await drift(28, 1000);
  await sleep(250);
  await scrollTo((await absY("#result .verdict-head")) - 120, left(D - 0.1));
});

// 07 looks: "Seventy-two. The vibe is right, but the walk is cold. Then two looks for tonight, each with a fit score.
//            Look one keeps the hoodie and jeans. The one change: a warm puffer jacket, plus boots for the icy street.
//            Every piece says why. Also works: two other coats, with their scores. Other combinations show more ways
//            to wear it, never below sixty. Look two is a cozy knit look."
await scene(6, async (D) => {
  const look1 = page.locator("#result .look-card").first();
  const look2 = page.locator("#result .look-card").nth(1);
  const vh = await absY("#result .verdict-head");
  await scrollTo(vh - 80, 4300); // the 72 and the verdict, slowly
  await at(4.6);
  await scrollTo((await look1.evaluate((e) => e.getBoundingClientRect().top + scrollY)) - 330, 3300); // "two looks… each with a fit score"
  await at(8.3);
  // "Look one keeps the hoodie and jeans."
  await cursor(true);
  const keep = look1.locator("li.op").filter({ hasText: "Black graphic hoodie" }).first();
  await pointAt(keep.locator("img").first(), { ms: 600 });
  await pointAt(look1.locator("li.op").filter({ hasText: "Black jeans" }).first().locator("img").first(), { ms: 550 });
  await at(11.0);
  // "The one change: a warm puffer jacket, plus boots for the icy street."
  await pointAt(look1.locator("li.op").filter({ hasText: "Cream puffer jacket" }).first().locator("img").first(), { ms: 600 });
  await moveTo(cur.x + 10, cur.y + 50, 900, { scroll: 26 });
  await drift(Math.round(left(13.8) / 33), left(13.8));
  await pointAt(look1.locator("li.op").filter({ hasText: "lace-up boots" }).first().locator("img").first(), { ms: 600 });
  await moveTo(cur.x - 10, cur.y + 40, 800, { scroll: 24 });
  await drift(Math.round(left(15.8) / 33), left(15.8));
  // "Every piece says why."
  const down = scrollBg((await look1.evaluate((e) => e.getBoundingClientRect().top + scrollY)) - 160, 1200);
  await pointAt(look1.locator(".op-why").first(), { dx: 0.2, ms: 600 });
  await down;
  await moveTo(cur.x + 60, cur.y + 30, 900, { scroll: 30 });
  await drift(Math.round(left(18.1) / 33), left(18.1));
  // "Also works: two other coats, with their scores."
  await pointAt(look1.locator(".op-also").first(), { dx: 0.3, ms: 600 });
  await moveTo(cur.x + 40, cur.y + 20, 1200, { scroll: 36 });
  await drift(Math.round(left(21.4) / 33), left(21.4));
  // "Other combinations show more ways to wear it, never below sixty."
  await click(look1.locator(".look-others summary"), { dx: 0.2 });
  await sleep(300);
  await cursor(false);
  await scrollTo((await look1.locator(".look-others").evaluate((e) => e.getBoundingClientRect().top + scrollY)) - 300, 2400);
  await at(25.4);
  // "Look two is a cozy knit look."
  await scrollTo((await look2.evaluate((e) => e.getBoundingClientRect().top + scrollY)) - 120, left(D - 0.1));
});

// 08 weather + why: "The weather, hour by hour. Eleven minutes walking home at three, feeling like minus eleven.
//                    So: bring the coat. And Why? shows the reasons, in plain words."
await scene(7, async (D) => {
  await scrollTo((await absY("#result .weather-block")) - 140, 1700);
  await cursor(true);
  await at(1.75);
  const hours = page.locator("#result .weather-block");
  const hb = await hours.boundingBox();
  await moveTo(hb.x + 60, hb.y + 120, 500);
  await moveTo(hb.x + hb.width - 60, hb.y + 120, 1100);
  await at(2.75);
  const trip = page.locator("#result .trip-line");
  await pointAt(trip, { dx: 0.05, ms: 500 });
  await moveTo(cur.x + 380, cur.y, 3300, { scroll: 100 }); // along the line, while it is read
  await drift(Math.round(left(7.1) / 33), left(7.1));
  await moveTo(cur.x + 140, cur.y, 900, { scroll: 28 }); // "bring the coat"
  await drift(Math.round(left(8.6) / 33), left(8.6));
  await click(page.locator("#result .why-toggle"));
  await sleep(200);
  await scrollTo((await absY(".compare-open")) - 330, left(D - 1.1)); // the reasons, and the next button
  // the cursor heads for "Compare with another place" while the reasons are read
  const cb = await center(page.locator(".compare-open"), 0.3);
  await moveTo(cb.x + 60, cb.y - 40, left(D - 0.05), { scroll: 20 });
});

// 09 compare: "What if I go somewhere else? I compare with VOG CLUB in Thessaloniki. Same outfit, one more check.
//              Seventy-two against forty. At VOG CLUB the crowd dresses up, so the one change there is a black
//              V-neck sweater instead of the hoodie."
await scene(8, async (D) => {
  await page.evaluate(() => { const u = new URL(location.href); u.searchParams.set("speed", "4"); history.replaceState(null, "", u); });
  await click(page.locator(".compare-open"), { ms: 400 });
  await page.locator("#cmp-city-input").waitFor({ state: "visible" });
  await settle();
  const city = page.locator("#cmp-city-input");
  await click(city, { dx: 0.35, ms: 400 });
  await page.keyboard.press("Control+A");
  await typeHuman("Thes", 65, 85);
  const th = page.locator("#cmp-city-list li", { hasText: "Thessaloniki" }).first();
  await th.waitFor();
  await click(th, { dx: 0.3, ms: 400 });
  const venue = page.locator("#cmp-venue-input");
  await click(venue, { dx: 0.35, ms: 400 });
  await page.keyboard.press("Control+A");
  await typeHuman("VO", 80, 100);
  const vog = page.locator("#cmp-venue-list li").first();
  await vog.waitFor(); // "VOG CLUB" on screen as it is said
  if (process.env.DEBUG) console.log("  VOG CLUB on screen at", (now() - S).toFixed(2));
  await sleep(250);
  await click(vog, { dx: 0.3 });
  await at(4.5);
  await click(page.locator("#compare-form button[type=submit]"));
  await sleep(150);
  await cursor(false);
  await page.waitForSelector("#compare:not([hidden])", { timeout: 60000 });
  await sleep(150);
  const y = await absY("#compare");
  await scrollTo(y - 40, left(6.95)); // 72 vs 40 by "Seventy-two against forty"
  // "At VOG CLUB the crowd dresses up, so the one change there is a black V-neck sweater instead of the hoodie."
  // The page drifts down slowly; the V-neck change stays in view.
  await drift(Math.round(left(D - 0.1) / 40), left(D - 0.1));
});

// 10 closing: "dressme. A stylist agent any fashion app can plug in. Does it fit tonight?"
await scene(9, async (D) => {
  await scrollTo(0, left(D - 0.1));
});

const video = page.video();
await ctx.close();
await browser.close();
const rawPath = await video.path();
const offset = (t0 - videoT0) / 1000;
const total = PLAN[PLAN.length - 1].end;
writeFileSync(OUT + "timings.json", JSON.stringify({ offset_s: +offset.toFixed(2), lead_s: LEAD, total_s: +total.toFixed(3),
  scenes: marks, late, errors }, null, 1));
console.log("raw video:", rawPath, "offset", offset.toFixed(2), "errors", errors.length, "late", late.length);
for (const l of late) console.log("  late:", l);

execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-ss", String(offset), "-t", String(total), "-i", rawPath,
  "-vf", "scale=1920:1080:flags=lanczos,fps=30", "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p",
  "-an", `${OUT}full-silent.mp4`]);
if (!process.env.KEEP_RAW) rmSync(RAW, { recursive: true, force: true });
console.log("wrote", `${OUT}full-silent.mp4`, total.toFixed(2), "s");
