// dressme — Outfit Check (front end). Plain JS, no build step.
// All model text is inserted with textContent (never innerHTML).

const $ = (sel) => document.querySelector(sel);
const form = $("#check-form");
const submitBtn = $("#submit");
const research = $("#research");
const progress = $("#progress");
const clock = $("#research-clock");
const notice = $("#notice");
const resultEl = $("#result");
const chat = $("#chat");
const chatLog = $("#chat-log");
const chatForm = $("#chat-form");
const formError = $("#form-error");
const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

let demoMode = new URLSearchParams(location.search).has("demo");
let sessionId = null;
let wardrobe = {};
let replayList = [];
let lastRequest = null;
const pastChecks = []; // results seen on this page, newest first, one per venue
let running = false;

// One-click demos: the same outfit at two very different venues.
const DEMOS = {
  "work-work": { venue: "Work-Work", city: "Trondheim", wardrobe: "men",
    outfit_text: "black jeans, white sneakers, grey hoodie", start: "23:00", end: "03:00",
    travel_mode: "walk", origin_text: "Bakklandet" },
  "vog-club": { venue: "VOG CLUB Thessaloniki", city: "Thessaloniki", wardrobe: "women",
    outfit_text: "black jeans, white sneakers, grey hoodie", start: "23:00", end: "03:00" },
};

// ---------- helpers ----------
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else node.setAttribute(k, v);
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return node;
}

const isObj = (v) => v !== null && typeof v === "object" && !Array.isArray(v);
const str = (v) => (typeof v === "string" ? v.trim() : typeof v === "number" ? String(v) : "");
const strs = (v) => (Array.isArray(v) ? v : typeof v === "string" ? [v] : []).map(str).filter(Boolean);

function svg(markup) {
  const t = document.createElement("template");
  t.innerHTML = markup.trim(); // static markup only, never model text
  return t.content.firstChild;
}

const COLORS = {
  black: "#151515", white: "#f7f7f5", grey: "#9a9a96", gray: "#9a9a96", charcoal: "#3b3b3b", silver: "#c9c9c9",
  navy: "#1f2a44", blue: "#3d5a80", "dark blue": "#22304d", "light blue": "#9db7d1", denim: "#4a6a8a", indigo: "#2f3b63",
  brown: "#6b4a32", "dark brown": "#4a3222", beige: "#d9c9ad", camel: "#b98b55", tan: "#c4a07a",
  cream: "#efe6d2", olive: "#6b6b3a", green: "#3f6b4a", "dark green": "#2a4433", burgundy: "#6d1f2c",
  red: "#a3272f", pink: "#e3a3b0", yellow: "#e3c24a", orange: "#d9772f", purple: "#6a4a7a",
};
function swatch(color) {
  const c = (color || "").toLowerCase();
  const key = Object.keys(COLORS).sort((a, b) => b.length - a.length).find((k) => c.includes(k));
  return key ? COLORS[key] : "#cfc7ba";
}

const FORMALITY = ["", "Very casual", "Casual", "Smart casual", "Dressy", "Formal"];
const WARMTH = ["", "Light", "Light", "Mid-weight", "Warm", "Very warm"];

function piece(item, { meta = false, used = false } = {}) {
  if (!item) return null;
  const visual = item.image
    ? el("img", { src: item.image, alt: item.name, loading: "lazy", decoding: "async", width: "300", height: "375" })
    : el("span", { class: "swatch", style: `background:${swatch(item.color)}`, role: "img",
        "aria-label": item.name });
  return el("figure", { class: `piece-photo${used ? " used" : ""}` },
    el("div", { class: "frame" }, visual),
    el("figcaption", {},
      item.name,
      meta ? el("span", { class: "piece-meta", text: `${FORMALITY[item.formality] || ""} · ${WARMTH[item.warmth] || ""}` }) : null,
    ),
  );
}

const secs = (ms) => `${(ms / 1000).toFixed(ms < 10000 ? 1 : 0)} s`;

function prettyDate(iso) {
  if (!iso) return "";
  const d = new Date(`${iso}T12:00:00`);
  return d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
}

function todayISO(offsetDays = 0) {
  const d = new Date(Date.now() + offsetDays * 86400000);
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}

// ---------- SSE over fetch (POST) ----------
async function streamEvents(response, onEvent) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let idx;
    while ((idx = buffer.indexOf("\n\n")) >= 0) {
      const chunk = buffer.slice(0, idx);
      buffer = buffer.slice(idx + 2);
      for (const line of chunk.split("\n")) {
        if (line.startsWith("data: ")) {
          try { onEvent(JSON.parse(line.slice(6))); } catch { /* ignore a bad line */ }
        }
      }
    }
  }
}

async function errorOf(res) {
  try {
    const body = await res.json();
    return { text: body.error || "Something went wrong.", code: body.code || "error" };
  } catch {
    return { text: "Something went wrong. Please try again.", code: "error" };
  }
}

// ---------- demo mode ----------
function setDemoMode(on) {
  demoMode = on;
  const url = new URL(location.href);
  if (on) url.searchParams.set("demo", "1"); else url.searchParams.delete("demo");
  history.replaceState(null, "", url);
  updateWardrobeHint();
  // Recorded runs were made without an occasion: do not offer a choice that would be ignored.
  const occ = document.querySelector(".occasion");
  if (occ) {
    occ.querySelectorAll("input").forEach((i) => { i.disabled = on; });
    occ.classList.toggle("is-off", on);
  }
  // The same for the trip: a recorded run shows the trip it was recorded with.
  const trip = $("#trip");
  trip.querySelectorAll("input, button").forEach((i) => { i.disabled = on; });
  trip.classList.toggle("is-off", on);
}

async function loadReplays() {
  try {
    replayList = (await (await fetch("/api/demo/replays")).json()).replays || [];
  } catch { replayList = []; }
}

function replayFor(venue, wardrobeName) {
  const v = (venue || "").toLowerCase();
  const matches = replayList.filter((r) => (r.request.venue || "").toLowerCase().includes(v) && v);
  return matches.find((r) => r.request.wardrobe === wardrobeName) || matches[0] || null;
}

// ---------- form helpers ----------
// Which sample wardrobe (men/women): used for recorded runs, and for live checks when "My wardrobe" is empty.
function selectedWardrobe() {
  return (document.querySelector('input[name="sample"]:checked') || {}).value || "men";
}
function wardrobeSource() {
  return (document.querySelector('input[name="wardrobe_source"]:checked') || {}).value || "sample";
}
const usingMine = () => wardrobeSource() === "mine" && !demoMode;

function setWardrobe(name) {
  const radio = document.querySelector(`input[name="sample"][value="${name}"]`);
  let reload = false;
  if (radio && !radio.checked) { radio.checked = true; reload = true; }
  if (demoMode && wardrobeSource() !== "sample") { // recorded runs used a sample wardrobe: show that one
    document.querySelector('input[name="wardrobe_source"][value="sample"]').checked = true;
    reload = true;
  }
  if (reload) loadWardrobe();
  updateWardrobeHint();
}

function updateWardrobeHint() {
  const sample = el("strong", { text: selectedWardrobe() === "women" ? "women's" : "men's" });
  const hint = $("#wardrobe-hint");
  if (!usingMine()) hint.replaceChildren("Using the ", sample, " sample wardrobe.");
  else if (myItems.length) hint.replaceChildren("Using ", el("strong", { text: "your wardrobe" }), ` (${myItems.length} piece${myItems.length === 1 ? "" : "s"}).`);
  else hint.replaceChildren("Your wardrobe is empty: using the ", sample, " sample wardrobe.");
}

function fillForm(d) {
  form.elements.venue.value = d.venue;
  form.elements.city.value = d.city;
  form.elements.date.value = demoMode && d.date ? d.date : todayISO();
  form.elements.start.value = d.start || "23:00";
  form.elements.end.value = d.end || "03:00";
  form.elements.outfit_text.value = d.outfit_text || "";
  clearPhoto();
  const occ = form.querySelector(`input[name="occasion"][value="${d.occasion || ""}"]`);
  if (occ) occ.checked = true;
  clearLocation();
  form.elements.origin_text.value = d.origin_text || "";
  setTravelMode(d.travel_mode || "");
  if (document.querySelector(`input[name="sample"][value="${d.wardrobe}"]`)) setWardrobe(d.wardrobe);
  else if (!d.wardrobe) setWardrobe("men");
  hideFormError();
}

function showFormError(text, field) {
  formError.textContent = text;
  formError.hidden = false;
  form.querySelectorAll("[aria-invalid]").forEach((n) => n.removeAttribute("aria-invalid"));
  if (field && form.elements[field]) form.elements[field].setAttribute("aria-invalid", "true");
}
function hideFormError() {
  formError.hidden = true;
  form.querySelectorAll("[aria-invalid]").forEach((n) => n.removeAttribute("aria-invalid"));
}

function fieldFor(text) {
  const t = text.toLowerCase();
  if (t.includes("venue") || t.includes("city")) return form.elements.venue.value.trim() ? "city" : "venue";
  if (t.includes("time") || t.includes("same")) return "start";
  if (t.includes("date") || t.includes("past")) return "date";
  return null;
}

// ---------- research steps ----------
const MARK = `<svg class="step-mark" viewBox="0 0 16 16" aria-hidden="true">
  <circle cx="8" cy="8" r="7"/><path class="arc" d="M8 1 a7 7 0 0 1 7 7"/>
  <path class="tick" d="M4.6 8.3 L7 10.6 L11.6 5.6"/><path class="bang" d="M8 4.2 V9.2 M8 11.4 V11.6"/></svg>`;

const pending = new Map(); // tool -> <li>; steps run in parallel, so a "…" line is closed by ITS tool's done-line
let clockTimer = null;
let clockStart = 0;

function startClock() {
  clockStart = performance.now();
  clearInterval(clockTimer);
  clockTimer = setInterval(() => { clock.textContent = secs(performance.now() - clockStart); }, 100);
}
function stopClock() { clearInterval(clockTimer); clockTimer = null; }

function closeStep(li) { li.classList.remove("pending"); li.classList.add("done"); }

function addStep(ev) {
  const key = ev.tool || "_";
  if (ev.done || ev.warn) {
    if (pending.has(key)) { closeStep(pending.get(key)); pending.delete(key); }
  } else if (!ev.tool) {
    finishSteps(); // a general step starts a new phase
  }
  const state = ev.warn ? "warn" : ev.done ? "done" : "pending";
  const li = el("li", { class: `step ${state}` },
    svg(MARK),
    el("span", { class: "step-text", text: ev.text }),
    typeof ev.ms === "number" && ev.ms >= 50 ? el("span", { class: "step-time", text: secs(ev.ms) }) : el("span"),
  );
  progress.append(li);
  if (state === "pending") {
    if (pending.has(key)) closeStep(pending.get(key)); // same tool moved on to its next sub-step
    pending.set(key, li);
  }
}

function finishSteps() {
  for (const li of pending.values()) closeStep(li);
  pending.clear();
}

function timingLine(data) {
  const t = data.timing || {};
  return typeof t.total_ms === "number" ? `Done in ${secs(t.total_ms)}` : "";
}

// ---------- notices: error, quota, limit, demo ----------
function showNotice({ title, text, actions = [] }) {
  notice.replaceChildren(
    el("h2", { text: title }),
    el("p", { text }),
    actions.length ? el("div", { class: "actions" }, actions) : null,
  );
  notice.hidden = false;
  notice.focus({ preventScroll: true });
  notice.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "center" });
}

function replayButton(label = "Watch a recorded run instead") {
  const b = el("button", { type: "button", class: "primary", text: label });
  b.addEventListener("click", () => {
    setDemoMode(true);
    const venue = form.elements.venue.value;
    const r = replayFor(venue, selectedWardrobe()) || replayList[0];
    if (r && !replayFor(venue, selectedWardrobe())) fillForm({ ...r.request });
    runCheck();
  });
  return b;
}

function handleError(text, code) {
  if (code === "quota" || code === "limit") {
    showNotice({
      title: code === "quota" ? "Live checks are paused for now" : "That was today's last live check",
      text: `${text} Recorded runs show exactly what the agent does, step by step, with its recorded timing.`,
      actions: replayList.length ? [replayButton()] : [],
    });
  } else if (code === "demo") {
    const actions = replayList.map((r) => {
      const b = el("button", { type: "button", text: r.title });
      b.addEventListener("click", () => { fillForm({ ...r.request }); runCheck(); });
      return b;
    });
    showNotice({ title: "No recording for this venue", text, actions });
  } else {
    const retry = el("button", { type: "button", text: "Try again" });
    retry.addEventListener("click", () => runCheck());
    showNotice({ title: "This check did not finish", text, actions: [retry] });
  }
}

// ---------- the check ----------
function setBusy(on) {
  running = on;
  submitBtn.disabled = on;
  submitBtn.classList.toggle("busy", on);
  submitBtn.querySelector(".btn-label").textContent = on ? (demoMode ? "Replaying…" : "Researching…") : "Check my outfit";
  document.querySelectorAll(".try").forEach((b) => { b.disabled = on; });
}

function validate(fd) {
  if (!String(fd.get("venue") || "").trim()) return ["Please give the venue name.", "venue"];
  if (!String(fd.get("city") || "").trim()) return ["Please give the city.", "city"];
  if (!fd.get("date")) return ["Please pick a date.", "date"];
  if (demoMode) return null;
  const photo = fd.get("photo");
  if ((!photo || !photo.size) && !String(fd.get("outfit_text") || "").trim()) {
    return ["Please add a photo of your outfit, or describe it in a few words.", "outfit_text"];
  }
  if (photo && photo.size > 8 * 1024 * 1024) return ["The photo is too big. Please use a photo under 8 MB.", null];
  if (fd.get("start") && fd.get("start") === fd.get("end")) return ["The start and end time are the same.", "end"];
  return null;
}

async function runCheck() {
  if (running) return;
  const fd = new FormData(form);
  const problem = validate(fd);
  if (problem) { showFormError(...problem); return; }
  hideFormError();

  lastRequest = { venue: fd.get("venue"), city: fd.get("city"), date: fd.get("date"),
    start: fd.get("start"), end: fd.get("end"), wardrobe: selectedWardrobe() };
  progress.replaceChildren();
  pending.clear();
  notice.hidden = true;
  resultEl.hidden = true;
  resultEl.classList.remove("reveal");
  chat.hidden = true;
  chatLog.replaceChildren();
  sessionId = null;
  research.hidden = false;
  clock.textContent = "";
  setBusy(true);
  research.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });

  fd.set("wardrobe", usingMine() ? "mine" : selectedWardrobe());
  fd.set("sample", selectedWardrobe());
  if (usingMine()) fd.set("my_items", JSON.stringify(myItems.map(({ image, ...rest }) => rest))); // photos stay here
  let body = fd;
  let url = "/api/check";
  if (demoMode) {
    const r = replayFor(lastRequest.venue, lastRequest.wardrobe);
    body = new FormData();
    body.set("replay", r ? r.id : "");
    body.set("venue", lastRequest.venue);
    body.set("wardrobe", lastRequest.wardrobe);
    url = "/api/demo/check";
    if (r) {
      Object.assign(lastRequest, r.request);
      for (const k of ["venue", "city", "date"]) if (r.request[k]) form.elements[k].value = r.request[k];
      if (r.request.start) form.elements.start.value = r.request.start;
      if (r.request.end) form.elements.end.value = r.request.end;
    }
  }

  startClock();
  let gotResult = false;
  try {
    const res = await fetch(url, { method: "POST", body });
    if (!res.ok) {
      const err = await errorOf(res);
      research.hidden = true;
      if (err.code === "input") showFormError(err.text, fieldFor(err.text));
      else handleError(err.text, err.code);
      return;
    }
    await streamEvents(res, (ev) => {
      if (ev.type === "step") addStep(ev);
      else if (ev.type === "result") {
        gotResult = true;
        finishSteps();
        stopClock();
        sessionId = ev.data.session_id;
        progress.append(el("li", { class: "step summary", text: timingLine(ev.data) }));
        try {
          renderResult(ev.data);
          setupChat(ev.data);
        } catch (err) {
          console.error(err);
          resultEl.hidden = true;
          handleError("The answer arrived, but part of it could not be shown. Please try again.", "error");
        }
      } else if (ev.type === "error") {
        finishSteps();
        handleError(ev.text, ev.code);
      }
    });
    if (!gotResult && notice.hidden) handleError("The connection closed before the answer arrived. Please try again.", "error");
  } catch {
    handleError("Lost the connection. Please check your internet and try again.", "error");
  } finally {
    finishSteps();
    stopClock();
    setBusy(false);
  }
}

form.addEventListener("submit", (event) => { event.preventDefault(); runCheck(); });
form.addEventListener("input", (e) => { if (e.target.getAttribute("aria-invalid")) hideFormError(); });

// ---------- result ----------
function countUp(node, target) {
  if (reduceMotion) { node.textContent = target; return; }
  const t0 = performance.now();
  const dur = 900;
  const tick = (now) => {
    const p = Math.min(1, (now - t0) / dur);
    node.textContent = Math.round(target * (1 - Math.pow(1 - p, 3)));
    if (p < 1) requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}

const OCCASION_TEXT = { date: "Date", birthday: "Birthday", "after-work": "After work", club: "Club night", dinner: "Dinner" };
const hhmm = (t) => (t || "").slice(11, 16);

// One short line: what the advice is based on, with up to 3 plain reasons behind a "Why?" toggle.
const JARGON = /\d\s*\/\s*5|\bformality\b|\b\d+ of \d+\b|\bscore\b|\bAPI\b|Gemini|Open-Meteo|Google|Places|\bconfidence\b/i;
function basedOn(data) {
  const p = data.profile || {};
  const req = lastRequest || {};
  const name = data.venue ? data.venue.name : req.venue || "this venue";
  const guests = Number.isInteger(p.photos_with_people) ? p.photos_with_people : 0;
  const crowd = p.crowd && !data.baseline_used && guests > 0
    ? `${guests} photo${guests === 1 ? "" : "s"} of guests at ${name}`
    : `what people usually wear at places like ${name}`;
  const w = data.weather;
  const forecast = w && w.available ? ` and ${req.date === todayISO() ? "tonight's" : "the"} forecast` : "";
  const why = [];
  const door = (p.dress_code_notes || []).find((n) => !JARGON.test(n));
  if (door && !data.venue_mismatch) why.push(`Reviews say: ${door.replace(/\.$/, "")}.`);
  for (const r of data.answer.reasons) if (!JARGON.test(r) && why.length < 3) why.push(r);
  const line = el("p", { class: "based-line", text: `Based on ${crowd}${forecast}.` });
  if (!why.length) return el("div", { class: "based" }, line);
  return el("details", { class: "based" },
    el("summary", {}, line, el("span", { class: "why-toggle", text: "Why?" })),
    el("ul", { class: "why-list" }, why.slice(0, 3).map((r) => el("li", { text: r }))));
}

// Numbers of the last check, shown on the /about page. Kept in this browser only.
function saveStats(data) {
  const p = data.profile || {};
  const c = data.llm_calls || {};
  const t = data.timing || {};
  const stats = {
    venue: data.venue ? data.venue.name : (lastRequest || {}).venue || "", replay: !!data.replay,
    total_ms: t.total_ms, tool_calls: data.tool_calls, photos_used: p.photos_used, photos_with_people: p.photos_with_people,
    reviews_checked: p.reviews_checked, fast: c.fast, main: c.main, from_cache: !!p.from_cache, place: !!p.place_id,
  };
  try { localStorage.setItem("dressme-last-stats", JSON.stringify(stats)); } catch { /* private mode */ }
}

// When the trip was counted, the coat follows the minutes outside (a taxi door to door needs none).
const TRIP_COAT = { 2: "A light layer", 3: "A jacket or warm layer", 4: "A warm coat", 5: "A warm winter coat" };

function tripLegs(t) { return [t.home, t.there].filter((x) => isObj(x) && Number.isFinite(x.minutes)); }

function bringList(w, travel) {
  if (!w || !w.available || !(w.hours || []).length) return [];
  const hours = w.hours;
  const first = (test) => { const h = hours.find((x) => typeof x.feels_like_c === "number" && test(x)); return h ? `from ${hhmm(h.time)}` : ""; };
  const items = [];
  const m = w.min_feels_like_c;
  const trip = travel && Number.isInteger(travel.outer_warmth) ? travel : null;
  const legs = trip ? tripLegs(trip) : [];
  if (trip) {
    const worst = legs.slice().sort((x, y) => (y.outer_warmth || 0) - (x.outer_warmth || 0) || y.minutes - x.minutes)[0];
    const when = worst && typeof worst.feels_like_c === "number"
      ? `${worst.minutes} min outside at ${worst.at}, feels like ${Math.round(worst.feels_like_c)}°` : "";
    if (TRIP_COAT[trip.outer_warmth]) items.push({ what: TRIP_COAT[trip.outer_warmth], when });
    if (trip.outer_warmth === 5) items.push({ what: "Hat and gloves", when: "for the time outside" });
  } else if (typeof m === "number") {
    if (m < -5) {
      items.push({ what: "A warm winter coat", when: `feels like ${Math.round(m)}° at ${hhmm(w.coldest_time)}` });
      items.push({ what: "Hat and gloves", when: first((h) => h.feels_like_c < -5) });
    } else if (m < 5) items.push({ what: "A warm coat", when: `feels like ${Math.round(m)}° at ${hhmm(w.coldest_time)}` });
    else if (m < 12) items.push({ what: "A jacket or warm layer", when: first((h) => h.feels_like_c < 12) });
  }
  const brief = legs.length && legs.every((x) => x.minutes <= 5); // a few minutes outside: no umbrella or windproof list
  const rainy = !brief && ((w.max_rain_probability || 0) >= 50 || (w.total_precipitation_mm || 0) >= 1);
  if (rainy) items.push({ what: "An umbrella or a water-resistant jacket", when: w.wettest_time && (w.max_rain_probability || 0) >= 50 ? `rain most likely at ${hhmm(w.wettest_time)} (${w.max_rain_probability}%)` : `about ${w.total_precipitation_mm} mm expected` });
  if (rainy && typeof m === "number" && m < 3) items.push({ what: "Shoes with grip", when: "wet and near freezing" });
  if (!brief && (w.max_wind_kmh || 0) >= 30) items.push({ what: "A windproof outer layer", when: `wind up to ${Math.round(w.max_wind_kmh)} km/h` });
  return items;
}

function bringBlock(w, fallback, travel) {
  const items = bringList(w, travel);
  if (!items.length) return fallback ? el("p", { class: "bring" }, el("strong", { text: "Bring: " }), fallback) : null;
  return el("div", { class: "bring-list" },
    el("p", { class: "bring-kicker", text: "Bring tonight" }),
    el("ul", {}, items.map((it, i) => el("li", {},
      el("input", { type: "checkbox", id: `bring-${i}` }),
      el("label", { for: `bring-${i}` }, el("span", { class: "bring-what", text: it.what }), el("span", { class: "bring-when", text: it.when }))))),
  );
}

// ---------- share card (drawn in the browser, nothing uploaded) ----------
function loadImg(src) {
  return new Promise((resolve) => {
    if (!src) return resolve(null);
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => resolve(null);
    img.src = src;
  });
}

function wrapText(ctx, text, x, y, maxW, lineH, maxLines) {
  const words = String(text || "").split(/\s+/);
  let line = "";
  let lines = 0;
  for (let i = 0; i < words.length; i++) {
    const test = line ? `${line} ${words[i]}` : words[i];
    if (ctx.measureText(test).width > maxW && line) {
      if (lines === maxLines - 1) { ctx.fillText(`${line}…`, x, y); return y + lineH; }
      ctx.fillText(line, x, y); y += lineH; lines++; line = words[i];
    } else line = test;
  }
  if (line) { ctx.fillText(line, x, y); y += lineH; }
  return y;
}

// The card's own copy of the heading font with lining figures (Cormorant's default figures are old-style).
let cardFontsReady = null;
function cardFonts() {
  const fonts = [["/static/fonts/cormorant-garamond.woff2", "normal"], ["/static/fonts/cormorant-garamond-italic.woff2", "italic"]];
  cardFontsReady = cardFontsReady || Promise.all([
    ...fonts.map(([url, style]) => new FontFace("Card Serif", `url(${url})`, { style, weight: "600 700", featureSettings: '"lnum" 1' })
      .load().then((f) => document.fonts.add(f))),
    ...["400 20px Jost", "500 20px Jost"].map((f) => document.fonts.load(f)),
  ]).catch(() => { cardFontsReady = null; });
  return cardFontsReady;
}

async function drawShareCard(data, items) {
  const a = data.answer;
  const req = lastRequest || {};
  const W = 1080, H = 1350, M = 84;
  const cv = document.createElement("canvas");
  cv.width = W; cv.height = H;
  const ctx = cv.getContext("2d");
  try { await cardFonts(); } catch { /* system fonts are fine */ }
  const serif = '"Card Serif", "Cormorant Garamond", Georgia, serif', sans = 'Jost, "Helvetica Neue", Arial, sans-serif';
  ctx.fillStyle = "#F3EEE6"; ctx.fillRect(0, 0, W, H);
  ctx.fillStyle = "#141210";
  ctx.font = `italic 600 44px ${serif}`; ctx.fillText("dressme", M, M + 26);
  ctx.font = `500 20px ${sans}`; ctx.textAlign = "right";
  ctx.fillText("OUTFIT CHECK", W - M, M + 22); ctx.textAlign = "left";
  ctx.fillRect(M, M + 56, W - 2 * M, 2);

  const venue = data.venue ? data.venue.name : req.venue || "";
  ctx.font = `500 22px ${sans}`; ctx.fillStyle = "#4d4841";
  ctx.fillText([req.city, req.date ? `${prettyDate(req.date)}, ${req.start}–${req.end}` : "", OCCASION_TEXT[data.occasion] || ""].filter(Boolean).join("  ·  ").toUpperCase(), M, M + 120);
  ctx.fillStyle = "#141210"; ctx.font = `600 72px ${serif}`;
  let y = wrapText(ctx, venue, M, M + 196, W - 2 * M, 80, 2);

  ctx.font = `600 200px ${serif}`; ctx.fillText(String(a.fit_score), M - 6, y + 165);
  const sw = ctx.measureText(String(a.fit_score)).width;
  ctx.font = `500 22px ${sans}`; ctx.fillStyle = "#4d4841";
  ctx.fillText("/ 100  VENUE FIT", M + sw + 18, y + 165);
  ctx.fillStyle = "#d3cabc"; ctx.fillRect(M, y + 194, W - 2 * M, 4);
  ctx.fillStyle = "#141210"; ctx.fillRect(M, y + 194, (W - 2 * M) * Math.max(0, Math.min(100, a.fit_score)) / 100, 4);
  ctx.font = `italic 600 52px ${serif}`;
  y = wrapText(ctx, a.verdict, M, y + 266, W - 2 * M, 60, 2);

  const item = Object.hasOwn(items, a.main_change.wardrobe_item_id) ? items[a.main_change.wardrobe_item_id] : null;
  const img = await loadImg(item && item.image);
  const top = y + 50;
  ctx.fillStyle = "#141210"; ctx.fillRect(M, top - 24, W - 2 * M, 1);
  ctx.font = `500 20px ${sans}`; ctx.fillStyle = "#4d4841"; ctx.fillText("THE ONE CHANGE", M, top + 14);
  let textX = M;
  const bw = 200, bh = 250;
  if (item) {
    ctx.fillStyle = "#ffffff"; ctx.fillRect(M, top + 40, bw, bh);
    if (img) {
      const s = Math.min(bw / img.width, bh / img.height);
      ctx.drawImage(img, M + (bw - img.width * s) / 2, top + 40 + (bh - img.height * s) / 2, img.width * s, img.height * s);
    } else {
      ctx.fillStyle = swatch(item.color);
      ctx.beginPath(); ctx.arc(M + bw / 2, top + 40 + bh / 2, bw * 0.29, 0, Math.PI * 2); ctx.fill();
    }
    textX = M + bw + 40;
  }
  ctx.fillStyle = "#141210"; ctx.font = `600 43px ${serif}`;
  let ty = wrapText(ctx, a.main_change.change, textX, top + 86, W - M - textX, 50, 4);
  if (item && str(item.name)) { ctx.font = `20px ${sans}`; ctx.fillStyle = "#4d4841"; ty = wrapText(ctx, item.name, textX, ty + 10, W - M - textX, 28, 2); }
  const wx = data.weather;
  if (wx && wx.available && typeof wx.min_feels_like_c === "number") {
    const wy = Math.max(top + 40 + (item ? bh : 0), ty) + 64;
    if (wy + 40 <= H - M - 70) {
    ctx.fillStyle = "#141210"; ctx.fillRect(M, wy - 44, W - 2 * M, 1);
    ctx.font = `500 20px ${sans}`; ctx.fillStyle = "#4d4841"; ctx.fillText("TONIGHT", M, wy - 6);
    ctx.fillStyle = "#141210";
    const bring = bringList(wx, data.travel).map((b) => b.what.replace(/^An? /, "").toLowerCase()).slice(0, 2).join(", ");
    ctx.font = `italic 600 34px ${serif}`;
    wrapText(ctx, `Feels like ${Math.round(wx.min_feels_like_c)}° at ${hhmm(wx.coldest_time)}${bring ? ` · bring ${bring}` : ""}`, M, wy + 38, W - 2 * M, 40, 1);
    }
  }

  ctx.fillStyle = "#141210"; ctx.fillRect(M, H - M - 40, W - 2 * M, 1);
  ctx.font = `20px ${sans}`; ctx.fillStyle = "#4d4841";
  if (data.replay) ctx.fillText("Demo", M, H - M);
  const credit = [data.places_used ? "Venue data: Google Maps" : "", data.weather && data.weather.available ? "Weather: Open-Meteo" : ""].filter(Boolean).join(" · ");
  ctx.textAlign = "right"; ctx.fillText(credit, W - M, H - M); ctx.textAlign = "left";
  return new Promise((resolve) => { try { cv.toBlob(resolve, "image/png"); } catch { resolve(null); } });
}

function shareRow(data, items) {
  const fileName = () => `dressme-${(data.venue ? data.venue.name : "check").toLowerCase().replace(/[^a-z0-9]+/gi, "-").replace(/^-|-$/g, "")}.png`;
  const status = el("span", { class: "share-status", role: "status" });
  // Draw once, a moment after the result appears, so Share can open the share sheet straight from the tap
  // (iOS needs the tap and the share call close together).
  let blobNow = null;
  let drawing = null;
  const draw = () => drawing || (drawing = drawShareCard(data, items).catch(() => null).then((b) => (blobNow = b)));
  setTimeout(draw, 1200);
  const save = el("button", { type: "button", class: "ghost" }, "Save as image");
  save.addEventListener("click", async () => {
    status.textContent = "Drawing the card…";
    const blob = await draw();
    if (!blob) { status.textContent = "Could not draw the image in this browser."; return; }
    const url = URL.createObjectURL(blob);
    const link = el("a", { href: url, download: fileName() });
    document.body.append(link); link.click(); link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 4000);
    status.textContent = "Saved. The card has no photo of you.";
  });
  const buttons = [save];
  if (navigator.canShare && navigator.share) {
    const share = el("button", { type: "button", class: "ghost" }, "Share");
    share.addEventListener("click", async () => {
      if (!blobNow) {
        status.textContent = "Getting the card ready…";
        const b = await draw();
        status.textContent = b ? "Ready: tap Share again." : "Could not draw the image in this browser.";
        return;
      }
      const file = new File([blobNow], fileName(), { type: "image/png" });
      if (!navigator.canShare({ files: [file] })) { status.textContent = "Sharing images is not supported here; use Save as image."; return; }
      try {
        await navigator.share({ files: [file], title: "dressme Outfit Check" });
        status.textContent = "";
      } catch (err) {
        if (err && err.name !== "AbortError") status.textContent = "Sharing did not work here; use Save as image.";
      }
    });
    buttons.push(share);
  }
  return el("div", { class: "share-row" }, buttons, status);
}

function renderResult(data) {
  // The answer comes from a model: keep only well-formed parts, never show raw values.
  const raw = isObj(data.answer) ? data.answer : {};
  const mc = isObj(raw.main_change) ? raw.main_change : {};
  const wb = isObj(raw.weather) ? raw.weather : {};
  const a = {
    verdict: str(raw.verdict) || "Here is what we found",
    fit_score: Number.isFinite(raw.fit_score) ? Math.max(0, Math.min(100, Math.round(raw.fit_score))) : 0,
    confidence: ["high", "medium", "low"].includes(raw.confidence) ? raw.confidence : "low",
    main_change: { change: str(mc.change), why: str(mc.why), wardrobe_item_id: str(mc.wardrobe_item_id) },
    alternatives: (Array.isArray(raw.alternatives) ? raw.alternatives : []).filter(isObj)
      .map((x) => ({ title: str(x.title), why: str(x.why), wardrobe_item_ids: strs(x.wardrobe_item_ids) }))
      .filter((x) => x.title || x.wardrobe_item_ids.length),
    weather: { summary: str(wb.summary), bring: str(wb.bring) },
    reasons: strs(raw.reasons),
    evidence: strs(raw.evidence),
    fit_notes: str(raw.fit_notes),
  };
  const wIn = isObj(data.weather) ? data.weather : null;
  data = {
    ...data, answer: a,
    items: isObj(data.items) ? data.items : {},
    venue: isObj(data.venue) && str(data.venue.name) ? data.venue : null,
    venue_mismatch: isObj(data.venue_mismatch) && Number.isFinite(data.venue_mismatch.km) ? data.venue_mismatch : null,
    notes: strs(data.notes),
    profile: isObj(data.profile) ? { ...data.profile, dress_code_notes: strs(data.profile.dress_code_notes) } : {},
    outfit: isObj(data.outfit) ? data.outfit : {},
    weather: wIn ? { ...wIn, hours: (Array.isArray(wIn.hours) ? wIn.hours : []).filter((h) => isObj(h) && str(h.time)) } : null,
    travel: isObj(data.travel) && data.travel.available && str(data.travel.line) ? data.travel : null,
    score_guide: isObj(data.score_guide) && [data.score_guide.outfit_formality, data.score_guide.crowd_formality]
      .every((n) => Number.isInteger(n) && n >= 1 && n <= 5) ? data.score_guide : null,
  };
  const items = mergeItems(data.items);
  const req = lastRequest || {};
  const venue = data.venue;
  const profile = data.profile || {};
  if (!isObj(profile.crowd) || !str(profile.crowd.summary)) profile.crowd = null;

  const scoreNum = el("span", { class: "score-num", text: "0" });
  const gaugeFill = el("span");
  gaugeFill.style.setProperty("--fit", Math.max(0, Math.min(100, a.fit_score)) / 100);
  const score = el("div", { class: "score" },
    el("div", { role: "img", "aria-label": `Venue fit ${a.fit_score} out of 100` }, scoreNum,
      el("span", { class: "score-of", text: "out of 100 · venue fit" })),
    el("div", { class: "gauge" }, gaugeFill),
    data.replay ? el("span", { class: "badge demo", text: "Demo" }) : null);

  const warnings = [];
  if (data.venue_mismatch) {
    warnings.push(`The place found is about ${Math.round(data.venue_mismatch.km)} km from ${data.venue_mismatch.city}. If it is not the right one, check the venue name.`);
  }
  (data.notes || []).forEach((n) => warnings.push(n));

  const head = el("header", { class: "verdict-head" },
    score,
    el("div", {},
      el("h2", { class: "verdict-title", id: "verdict-title", text: a.verdict }),
      warnings.map((w) => el("p", { class: "warn-line", text: w })),
    ),
  );

  const mainItem = items[a.main_change.wardrobe_item_id];
  const main = el("section", { class: "block" },
    el("h3", { class: "block-title", text: "The one change" }),
    el("div", { class: "look" },
      mainItem ? piece(mainItem) : null,
      el("div", { class: "look-text" },
        el("p", { class: "change", text: a.main_change.change }),
        a.main_change.why ? el("p", { class: "why", text: a.main_change.why }) : null,
      ),
    ),
  );
  if (!mainItem) main.querySelector(".look").style.gridTemplateColumns = "1fr";

  const alts = a.alternatives.length ? el("section", { class: "block" },
    el("h3", { class: "block-title", text: "Or try" }),
    el("ol", { class: "alts", tabindex: "0", "aria-label": "Other options from your wardrobe" }, a.alternatives.map((alt) => el("li", { class: "alt" },
      alt.wardrobe_item_ids.length ? el("div", { class: "alt-pieces" }, alt.wardrobe_item_ids.map((id) => piece(items[id]))) : null,
      el("p", { class: "alt-title", text: alt.title }),
      alt.why ? el("p", { class: "alt-why", text: alt.why }) : null,
    ))),
  ) : null;

  const w = data.weather;
  let hours = null;
  if (w && w.available && w.hours && w.hours.length) {
    hours = el("ol", { class: "hours", tabindex: "0", "aria-label": "Feels-like temperature per hour" }, w.hours.map((h) => {
      const coldest = h.time === w.coldest_time;
      const temp = typeof h.feels_like_c === "number" ? `${Math.round(h.feels_like_c)}°` : "–";
      return el("li", { class: coldest ? "coldest" : "" },
        el("span", { class: "h-time", text: (h.time || "").slice(11, 16) }),
        el("span", { class: "h-temp", text: temp }),
        el("span", { class: "h-rain", text: Number.isFinite(h.rain_probability) && h.rain_probability > 0 ? `${Math.round(h.rain_probability)}% rain` : "dry" }),
        el("span", { class: "h-note", text: coldest ? "coldest" : "" }),
      );
    }));
  }
  const weather = el("section", { class: "block weather-block" },
    el("h3", { class: "block-title", text: "Tonight's weather" }),
    hours || (a.weather.summary ? el("p", { class: "weather-summary", text: a.weather.summary }) : null),
    data.travel ? el("p", { class: "trip-line", text: data.travel.line }) : null,
    bringBlock(w, a.weather.bring, data.travel),
  );

  resultEl.replaceChildren(...[head, main, alts, weather, basedOn(data), shareRow(data, items)].filter(Boolean));
  resultEl.hidden = false;
  void resultEl.offsetWidth; // restart the entrance
  resultEl.classList.add("reveal");
  countUp(scoreNum, a.fit_score);
  markUsed(data);
  remember(data, items);
  saveStats(data);
  const next = nextDemo(req.venue);
  if (next) resultEl.append(next);
  renderCompare();
  resultEl.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
  resultEl.focus({ preventScroll: true });
}

// ---------- same outfit, two rooms ----------
function outfitOf(req) {
  return (form.elements.outfit_text.value || "").trim().toLowerCase() || (req && req.outfit_text) || "";
}

function remember(data, items) {
  const a = data.answer;
  const req = lastRequest || {};
  const w = data.weather;
  const coldest = w && w.available && (w.hours || []).find((h) => h.time === w.coldest_time);
  const entry = {
    venue: data.venue ? data.venue.name : req.venue, city: req.city, score: a.fit_score, verdict: a.verdict,
    change: a.main_change.change, item: items[a.main_change.wardrobe_item_id] || null, confidence: a.confidence,
    crowd: data.profile && data.profile.crowd ? data.profile.crowd.formality : null,
    cold: coldest && typeof coldest.feels_like_c === "number" ? `${Math.round(coldest.feels_like_c)}° at ${(coldest.time || "").slice(11, 16)}` : null,
    outfit: outfitOf(req), replay: !!data.replay,
  };
  const i = pastChecks.findIndex((h) => h.venue === entry.venue);
  if (i >= 0) pastChecks.splice(i, 1);
  pastChecks.unshift(entry);
  pastChecks.length = Math.min(pastChecks.length, 2);
}

function nextDemo(venue) {
  const v = (venue || "").toLowerCase();
  const here = Object.entries(DEMOS).find(([, d]) => v && d.venue.toLowerCase().includes(v.split(" ")[0]));
  if (!here || pastChecks.length > 1) return null;
  const [, other] = Object.entries(DEMOS).find(([k]) => k !== here[0]);
  const b = el("button", { type: "button", class: "next-demo" },
    el("span", { class: "try-kicker", text: "Next" }), `Same outfit at ${other.venue.replace(" Thessaloniki", "")}, ${other.city}`);
  b.addEventListener("click", () => {
    const r = replayFor(other.venue, other.wardrobe);
    fillForm(demoMode && r ? { ...other, ...r.request } : { ...other, outfit_text: form.elements.outfit_text.value || other.outfit_text });
    runCheck();
  });
  return el("p", { class: "next-row" }, b);
}

function renderCompare() {
  const box = $("#compare");
  if (pastChecks.length < 2) { box.hidden = true; return; }
  const sameOutfit = pastChecks[0].outfit && pastChecks[0].outfit === pastChecks[1].outfit;
  const cols = [...pastChecks].reverse().map((h) => el("article", { class: "cmp" },
    el("p", { class: "cmp-venue" }, el("span", { text: h.venue }), el("span", { class: "cmp-city", text: h.city || "" })),
    el("p", { class: "cmp-score" }, el("span", { class: "cmp-num", text: String(h.score) }), el("span", { class: "cmp-of", text: "/ 100" })),
    el("div", { class: "gauge" }, (() => { const s = el("span"); s.style.setProperty("--fit", h.score / 100); return s; })()),
    el("p", { class: "cmp-verdict", text: h.verdict }),
    h.cold ? el("p", { class: "cmp-cold", text: `Coldest: feels like ${h.cold}` }) : null,
    el("div", { class: "cmp-change" },
      h.item ? piece(h.item) : null,
      el("p", {}, el("span", { class: "cmp-label", text: "The one change" }), h.change)),
  ));
  box.replaceChildren(
    el("h2", { class: "section-title", id: "compare-title", text: sameOutfit ? "Same outfit, two rooms" : "Your last two checks" }),
    sameOutfit ? el("p", { class: "cmp-outfit", text: `“${pastChecks[0].outfit}”` }) : null,
    el("div", { class: "cmp-grid" }, cols),
  );
  box.hidden = false;
}

function markUsed(data) {
  const a = data.answer;
  const used = new Set([a.main_change.wardrobe_item_id, ...a.alternatives.flatMap((x) => x.wardrobe_item_ids || [])]);
  document.querySelectorAll("#wardrobe-list [data-id]").forEach((n) => n.classList.toggle("used", used.has(n.dataset.id)));
}

// ---------- follow-up chat ----------
async function setupChat(data) {
  chat.hidden = false;
  if (data.replay && !replayList.length) await loadReplays();
  const box = $("#chat-suggestions");
  let questions = [];
  if (data.replay) {
    const r = replayList.find((x) => `demo:${x.id}` === data.session_id);
    questions = r ? r.questions : [];
  } else {
    const items = mergeItems(data.items);
    const alts = isObj(data.answer) && Array.isArray(data.answer.alternatives) ? data.answer.alternatives : [];
    const alt = alts.find((x) => isObj(x) && Array.isArray(x.wardrobe_item_ids) && x.wardrobe_item_ids.length);
    const altItem = alt && items[alt.wardrobe_item_ids[0]];
    if (altItem && str(altItem.name)) questions.push(`What if I wear the ${str(altItem.name).toLowerCase()} instead?`);
    questions.push("Is it OK if I skip the change?");
  }
  box.replaceChildren(...questions.slice(0, 3).map((q) => {
    const b = el("button", { type: "button", class: "chip", text: q });
    b.addEventListener("click", () => { $("#chat-input").value = q; chatForm.requestSubmit(); });
    return b;
  }));
}

chatForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const input = chatForm.elements.message;
  const message = input.value.trim();
  if (!message || !sessionId) return;
  input.value = "";
  chatLog.append(el("p", { class: "msg me", text: message }));
  const thinking = el("p", { class: "msg bot pending", text: "Thinking…" });
  chatLog.append(thinking);
  const btn = chatForm.querySelector("button");
  btn.disabled = true;
  const demo = sessionId.startsWith("demo:");
  try {
    const res = await fetch(demo ? "/api/demo/chat" : "/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId, message }),
    });
    if (!res.ok) { thinking.textContent = (await errorOf(res)).text; return; }
    await streamEvents(res, (ev) => {
      if (ev.type === "step") thinking.textContent = ev.text;
      else if (ev.type === "reply") {
        const d = ev.data;
        const its = Object.values(mergeItems(d.items)).filter((it) => d.items && Object.hasOwn(d.items, it.id));
        thinking.replaceChildren(
          el("span", { text: d.reply }),
          d.updated_fit_score !== null && d.updated_fit_score !== undefined
            ? el("span", { class: "new-score", text: `New venue fit: ${d.updated_fit_score} / 100` }) : null,
          its.length ? el("span", { class: "alt-pieces" }, its.map((it) => piece(it))) : null,
        );
      } else if (ev.type === "error") {
        thinking.textContent = ev.text;
      }
    });
  } catch {
    thinking.textContent = "Lost the connection. Please try again.";
  } finally {
    thinking.classList.remove("pending");
    btn.disabled = false;
  }
});

// ---------- wardrobe rail ----------
const GROUPS = [
  ["outerwear", "Outerwear"], ["top", "Tops"], ["dress", "Dresses"], ["bottom", "Trousers & skirts"],
  ["shoes", "Shoes"], ["accessory", "Accessories"],
];

// Pieces from the server carry no photo when they are your own: the photo lives only in this browser.
function mergeItems(remote) {
  const out = { ...wardrobe };
  for (const [id, it] of Object.entries(isObj(remote) ? remote : {})) {
    if (!isObj(it)) continue;
    out[id] = { ...it, image: it.image || (wardrobe[id] && wardrobe[id].image) || null };
  }
  return out;
}

function renderGroups(list, items, card) {
  list.replaceChildren(...GROUPS.flatMap(([type, label]) => {
    const group = items.filter((i) => i.type === type);
    if (!group.length) return [];
    return [el("section", { class: "rail-group" }, el("h3", { text: label }), el("ul", {}, group.map(card)))];
  }));
}

async function loadWardrobe() {
  const list = $("#wardrobe-list");
  const mine = wardrobeSource() === "mine";
  $("#my-add").hidden = !mine;
  $("#sample-switch").hidden = mine && myItems.length > 0;
  if (mine) {
    wardrobe = Object.fromEntries(myItems.map((i) => [i.id, i]));
    $("#wardrobe-count").textContent = `${myItems.length} piece${myItems.length === 1 ? "" : "s"}`;
    renderGroups(list, myItems, myCard);
    updateWardrobeHint();
    return;
  }
  const set = selectedWardrobe();
  list.setAttribute("aria-busy", "true");
  try {
    const { items } = await (await fetch(`/api/wardrobe?set=${encodeURIComponent(set)}`)).json();
    if (set !== selectedWardrobe() || wardrobeSource() === "mine") return; // the user switched again meanwhile
    wardrobe = Object.fromEntries(items.map((i) => [i.id, i]));
    $("#wardrobe-count").textContent = `${items.length} pieces`;
    renderGroups(list, items, (item) => el("li", { "data-id": item.id }, piece(item, { meta: true })));
  } catch {
    $("#wardrobe-count").textContent = "Could not load the wardrobe.";
  } finally {
    list.removeAttribute("aria-busy");
  }
}

document.querySelectorAll('input[name="sample"], input[name="wardrobe_source"]').forEach((r) => r.addEventListener("change", () => {
  try {
    localStorage.setItem(r.name === "sample" ? "dressme-wardrobe" : "dressme-wardrobe-source", r.value);
  } catch { /* private mode */ }
  setStatus("");
  loadWardrobe();
  updateWardrobeHint();
}));

// ---------- my wardrobe: your own clothes, kept in this browser ----------
const MY_KEY = "dressme-my-wardrobe";
const TYPES = [["top", "Top"], ["bottom", "Trousers or skirt"], ["dress", "Dress"], ["shoes", "Shoes"],
  ["outerwear", "Outerwear"], ["accessory", "Accessory"]];

function readMyItems() {
  try {
    const list = JSON.parse(localStorage.getItem(MY_KEY) || "[]");
    return Array.isArray(list) ? list.filter((i) => isObj(i) && /^my-[a-z0-9]{6,16}$/.test(i.id) && str(i.name)) : [];
  } catch { return []; }
}
let myItems = readMyItems();

function saveMyItems() {
  try {
    localStorage.setItem(MY_KEY, JSON.stringify(myItems));
    return true;
  } catch {
    setStatus("This browser has no room left for more photos. Remove a piece first.");
    return false;
  }
}

function setStatus(text) {
  const s = $("#my-status");
  s.textContent = text;
  s.hidden = !text;
}

function myCard(item) {
  const name = el("input", { class: "my-name", value: item.name, maxlength: "60", "aria-label": "Name" });
  name.addEventListener("change", () => {
    const v = name.value.trim().slice(0, 60);
    if (!v) { name.value = item.name; return; }
    item.name = v;
    saveMyItems();
  });
  const type = el("select", { class: "my-type", "aria-label": `Type of ${item.name}` },
    TYPES.map(([v, label]) => el("option", { value: v, selected: v === item.type ? "" : null, text: label })));
  type.addEventListener("change", () => { item.type = type.value; saveMyItems(); loadWardrobe(); });
  const remove = el("button", { type: "button", class: "link-button my-remove", text: "Remove", "aria-label": `Remove ${item.name}` });
  remove.addEventListener("click", () => {
    myItems = myItems.filter((i) => i.id !== item.id);
    saveMyItems();
    loadWardrobe();
  });
  return el("li", { "data-id": item.id, class: "my-piece" },
    el("figure", { class: "piece-photo" }, el("div", { class: "frame" },
      item.image ? el("img", { src: item.image, alt: item.name, width: "300", height: "375" })
        : el("span", { class: "swatch", style: `background:${swatch(item.color)}`, role: "img", "aria-label": item.name }))),
    name, type, remove);
}

// Shrink a phone photo before upload (faster on mobile data); the server shrinks it again anyway.
async function shrink(file) {
  try {
    const bmp = await createImageBitmap(file, { imageOrientation: "from-image" });
    const k = Math.min(1, 1600 / Math.max(bmp.width, bmp.height));
    const c = document.createElement("canvas");
    c.width = Math.round(bmp.width * k);
    c.height = Math.round(bmp.height * k);
    c.getContext("2d").drawImage(bmp, 0, 0, c.width, c.height);
    if (bmp.close) bmp.close();
    const blob = await new Promise((resolve) => c.toBlob(resolve, "image/jpeg", 0.88));
    return blob ? new File([blob], "photo.jpg", { type: "image/jpeg" }) : file;
  } catch { return file; }
}

let adding = false;
async function addPhotos(files) {
  if (adding || !files.length) return;
  adding = true;
  document.querySelectorAll(".add-btn input").forEach((i) => { i.disabled = true; });
  let added = 0;
  try {
    for (let n = 0; n < files.length; n++) {
      setStatus(files.length > 1 ? `Reading photo ${n + 1} of ${files.length}…` : "Reading your photo…");
      const body = new FormData();
      body.set("photo", await shrink(files[n]));
      let res;
      try {
        res = await fetch("/api/wardrobe/item", { method: "POST", body });
      } catch {
        setStatus("Lost the connection. Please try again.");
        return;
      }
      if (!res.ok) {
        const err = await errorOf(res);
        setStatus(err.text);
        if (err.code === "limit" || err.code === "quota") return;
        continue;
      }
      const { item } = await res.json();
      if (!isObj(item) || !/^my-[a-z0-9]{6,16}$/.test(item.id)) continue;
      myItems.push(item);
      if (!saveMyItems()) { myItems.pop(); return; }
      added++;
      loadWardrobe();
    }
    setStatus(added ? `Added ${added} piece${added === 1 ? "" : "s"}. Check the name and type.` : $("#my-status").textContent);
  } finally {
    adding = false;
    document.querySelectorAll(".add-btn input").forEach((i) => { i.disabled = false; i.value = ""; });
    loadWardrobe();
  }
}

["#my-upload", "#my-camera"].forEach((sel) => $(sel).addEventListener("change", (e) => addPhotos([...e.target.files])));

// ---------- photo input ----------
const photoInput = form.elements.photo;
const preview = $("#photo-preview");
const drop = $("#drop");

function showPhoto(file) {
  if (preview.src) URL.revokeObjectURL(preview.src);
  if (file) {
    preview.src = URL.createObjectURL(file);
    preview.hidden = false;
    $(".drop-title").textContent = file.name.length > 40 ? `${file.name.slice(0, 37)}…` : file.name;
    $("#photo-clear").hidden = false;
  } else {
    preview.hidden = true;
    preview.removeAttribute("src");
    $(".drop-title").textContent = "Add a photo";
    $("#photo-clear").hidden = true;
  }
}
function clearPhoto() { photoInput.value = ""; showPhoto(null); }

photoInput.addEventListener("change", () => { showPhoto(photoInput.files[0]); hideFormError(); });
$("#photo-clear").addEventListener("click", clearPhoto);
["dragenter", "dragover"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add("dragging"); }));
["dragleave", "drop"].forEach((t) => drop.addEventListener(t, () => drop.classList.remove("dragging")));
drop.addEventListener("drop", (e) => {
  e.preventDefault();
  const file = e.dataTransfer.files[0];
  if (!file) return;
  const dt = new DataTransfer();
  dt.items.add(file);
  photoInput.files = dt.files;
  showPhoto(file);
});

// ---------- getting there (optional) ----------
// The location is rounded here to a ~200 m grid before it leaves the browser, and is never saved.
const originText = $("#origin-text");
const originStatus = $("#origin-status");
let lastMode = "";

function roundPoint(lat, lng) {
  const stepLat = 200 / 111320;
  const snappedLat = Math.round(lat / stepLat) * stepLat;
  const stepLng = stepLat / Math.max(0.2, Math.cos((snappedLat * Math.PI) / 180));
  return [snappedLat.toFixed(5), (Math.round(lng / stepLng) * stepLng).toFixed(5)];
}

function clearLocation() {
  form.elements.origin_lat.value = "";
  form.elements.origin_lng.value = "";
  originStatus.hidden = true;
  originStatus.replaceChildren();
}

function setTravelMode(value) {
  form.querySelectorAll('input[name="travel_mode"]').forEach((r) => { r.checked = r.value === value; });
  lastMode = value;
}

$("#use-location").addEventListener("click", () => {
  const say = (...parts) => { originStatus.replaceChildren(...parts); originStatus.hidden = false; };
  if (!navigator.geolocation) { say("This browser cannot share your location. Type an area instead."); return; }
  say("Asking for your location…");
  navigator.geolocation.getCurrentPosition((pos) => {
    const [lat, lng] = roundPoint(pos.coords.latitude, pos.coords.longitude);
    form.elements.origin_lat.value = lat;
    form.elements.origin_lng.value = lng;
    originText.value = "";
    const clear = el("button", { type: "button", class: "link-button", text: "Clear" });
    clear.addEventListener("click", clearLocation);
    say("Using your location, rounded to about 200 m. It is not saved.", clear);
  }, () => say("Location not shared. You can type an area instead."),
  { enableHighAccuracy: false, timeout: 10000, maximumAge: 600000 });
});
originText.addEventListener("input", () => { if (form.elements.origin_lat.value) clearLocation(); });
// A second tap on the chosen way clears it (the trip is optional).
form.querySelectorAll('input[name="travel_mode"]').forEach((r) => r.addEventListener("click", () => {
  if (r.value === lastMode) { r.checked = false; lastMode = ""; } else lastMode = r.value;
}));

// ---------- demo buttons ----------
document.querySelectorAll(".try").forEach((b) => b.addEventListener("click", () => {
  const d = DEMOS[b.dataset.demo];
  const r = replayFor(d.venue, d.wardrobe);
  fillForm(demoMode && r ? { ...d, ...r.request } : d);
  if (demoMode) { runCheck(); return; }
  document.querySelector("#form-title").scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
  submitBtn.focus({ preventScroll: true });
}));


// ---------- start ----------
try {
  const saved = localStorage.getItem("dressme-wardrobe");
  const radio = saved && document.querySelector(`input[name="sample"][value="${saved}"]`);
  if (radio) radio.checked = true;
  const source = localStorage.getItem("dressme-wardrobe-source");
  const src = source && document.querySelector(`input[name="wardrobe_source"][value="${source}"]`);
  if (src) src.checked = true;
} catch { /* private mode */ }

form.elements.date.value = todayISO();
form.elements.date.min = todayISO(-1);
form.elements.date.max = todayISO(365);
setDemoMode(demoMode);
loadWardrobe();
loadReplays();

// Install as an app (PWA). Network first, so it never serves an old version when online.
if ("serviceWorker" in navigator && (location.protocol === "https:" || location.hostname === "localhost")) {
  window.addEventListener("load", () => navigator.serviceWorker.register("/sw.js").catch(() => {}));
}
