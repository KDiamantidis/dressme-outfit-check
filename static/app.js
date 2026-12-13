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
let mainEntry = null; // the last result, for "Compare with another place"
let running = false;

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

function piece(item, { meta = false, used = false, decorative = false } = {}) {
  if (!item) return null;
  const visual = item.image
    ? el("img", { src: item.image, alt: decorative ? "" : item.name, loading: "lazy", decoding: "async", width: "300", height: "375" })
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
  const occ = $("#occasion");
  occ.querySelectorAll("input, button").forEach((i) => { i.disabled = on; });
  occ.classList.toggle("is-off", on);
  if (typeof mainWhere !== "undefined") { mainWhere.syncVenue(); cmpWhere.syncVenue(); }
  // The same for the trip: a recorded run shows the trip it was recorded with. With an empty form (&blank=1, the
  // demo video) it can be typed in, and the recorded run's starting point is offered.
  const tripOff = on && !new URLSearchParams(location.search).has("blank");
  const trip = $("#trip");
  trip.querySelectorAll("input, button").forEach((i) => { i.disabled = tripOff; });
  trip.classList.toggle("is-off", tripOff);
}

async function loadReplays() {
  try {
    replayList = (await (await fetch("/api/demo/replays")).json()).replays || [];
  } catch { replayList = []; }
}

function replayFor(venue, wardrobeName) {
  const v = (venue || "").toLowerCase();
  const matches = replayList.filter((r) => (r.request.venue || "").toLowerCase().includes(v) && v);
  // prefer the recording of the same outfit (the same tapped pieces, or the same words)
  const ids = [...picked.keys()].sort().join(",");
  const text = (form.elements.outfit_text?.value || "").trim().toLowerCase();
  const same = (r) => ids ? (r.request.picked || []).map((x) => x.id).sort().join(",") === ids
    : !(r.request.picked || []).length && (r.request.outfit_text || "").trim().toLowerCase() === text;
  const mine = matches.filter((r) => r.request.wardrobe === wardrobeName);
  return mine.find(same) || mine[0] || matches[0] || null;
}

// ---------- form helpers ----------
// About you (optional, kept only in this browser): the style picks the sample wardrobe; no style = both.
const STYLE_SAMPLE = { menswear: "men", womenswear: "women", both: "both" };
const SAMPLE_STYLE = { men: "menswear", women: "womenswear", both: "both" };
const SAMPLE_NAMES = { men: "men's", women: "women's", both: "mixed" };
const checkedValue = (name) => (document.querySelector(`input[name="${name}"]:checked`) || {}).value || "";
const selectedStyle = () => checkedValue("style");
const selectedAge = () => checkedValue("age");
// Which sample wardrobe: used for recorded runs, and for live checks when "My wardrobe" is empty.
function selectedWardrobe() {
  return STYLE_SAMPLE[selectedStyle()] || "both";
}
function wardrobeSource() {
  return (document.querySelector('input[name="wardrobe_source"]:checked') || {}).value || "sample";
}
const usingMine = () => wardrobeSource() === "mine" && !demoMode;

// For a recorded run: show the sample wardrobe it used (not saved: only the visitor's own choice is saved).
function setWardrobe(name) {
  const radio = document.querySelector(`input[name="style"][value="${SAMPLE_STYLE[name]}"]`);
  let reload = false;
  if (radio && !radio.checked) { radio.checked = true; reload = true; syncAbout(); }
  if (demoMode && wardrobeSource() !== "sample") { // recorded runs used a sample wardrobe: show that one
    document.querySelector('input[name="wardrobe_source"][value="sample"]').checked = true;
    reload = true;
  }
  if (reload) loadWardrobe();
  updateWardrobeHint();
}

function updateWardrobeHint() {
  const sample = el("strong", { text: SAMPLE_NAMES[selectedWardrobe()] });
  const hint = $("#wardrobe-hint");
  if (demoMode) hint.replaceChildren(el("strong", { text: "Demo replay:" }), " plays a recorded real run, with no AI calls.");
  else if (!usingMine()) hint.replaceChildren("Using the ", sample, " sample wardrobe.");
  else if (myItems.length) hint.replaceChildren("Using ", el("strong", { text: "your wardrobe" }), ` (${myItems.length} piece${myItems.length === 1 ? "" : "s"}).`);
  else hint.replaceChildren("Your wardrobe is empty: using the ", sample, " sample wardrobe.");
}

function fillForm(d) {
  mainWhere.fill({ city: d.city, venue: d.venue });
  setDate(demoMode && d.date ? d.date : todayISO());
  setTime("start", d.start || "23:00");
  setTime("end", d.end || "03:00");
  form.elements.outfit_text.value = d.outfit_text || "";
  clearPhoto();
  setOccasion(d.occasion || "");
  clearLocation();
  form.elements.origin_text.value = d.origin_text || "";
  clearOriginPick();
  setTravelMode(d.travel_mode || "");
  if (SAMPLE_STYLE[d.wardrobe]) setWardrobe(d.wardrobe);
  if (demoMode) {
    // A recording made from tapped pieces shows them as tonight's outfit; its About you is shown, never saved.
    picked.clear();
    (Array.isArray(d.picked) ? d.picked : []).filter((x) => isObj(x) && str(x.id)).slice(0, MAX_PICKED)
      .forEach((x) => picked.set(x.id, { id: x.id, name: str(x.name), type: str(x.type), color: str(x.color), image: str(x.image) || null }));
    renderTonight();
    syncPicks();
    if (d.age) document.querySelectorAll('input[name="age"]').forEach((r) => { r.checked = r.value === d.age; });
  }
  hideFormError();
}

// ---------- date and time: our own pickers (always 24-hour, English labels, whatever the phone's language) ----------
const pad = (n) => String(n).padStart(2, "0");
const DAYS_AHEAD = 16;

function fillTimeSelects() {
  document.querySelectorAll("select[data-time]").forEach((s) => {
    const values = s.dataset.part === "h" ? [...Array(24).keys()] : [0, 15, 30, 45];
    s.replaceChildren(...values.map((v) => el("option", { value: pad(v), text: pad(v) })));
  });
}

// "HH:MM" -> both selects and the hidden field (minutes to the nearest quarter).
function setTime(name, hhmm) {
  const m = /^(\d{1,2}):(\d{2})/.exec(hhmm || "");
  let h = m ? Math.min(23, Number(m[1])) : 23;
  let mi = m ? Math.round(Number(m[2]) / 15) * 15 : 0;
  if (mi === 60) { mi = 0; h = (h + 1) % 24; }
  $(`#${name}-h`).value = pad(h);
  $(`#${name}-m`).value = pad(mi);
  form.elements[name].value = `${pad(h)}:${pad(mi)}`;
}


function dateLabel(iso, i) {
  const d = prettyDate(iso);
  return i === 0 ? `Today · ${d}` : i === 1 ? `Tomorrow · ${d}` : d;
}

// Today and the next 15 days; a recorded run's own date is added when it is not in the list.
function setDate(iso) {
  const days = [...Array(DAYS_AHEAD).keys()].map((i) => todayISO(i));
  const options = days.map((d, i) => el("option", { value: d, text: dateLabel(d, i) }));
  if (iso && !days.includes(iso)) options.unshift(el("option", { value: iso, text: prettyDate(iso) }));
  form.elements.date.replaceChildren(...options);
  form.elements.date.value = iso || days[0];
}

document.querySelectorAll("select[data-time]").forEach((s) => s.addEventListener("change", () => {
  const name = s.dataset.time;
  form.elements[name].value = `${$(`#${name}-h`).value}:${$(`#${name}-m`).value}`;
  hideFormError();
}));

// ---------- about you (optional; only in this browser, never on our server) ----------
const ABOUT_KEY = "dressme-about";
function syncAbout() {
  $("#about-clear").hidden = !selectedStyle() && !selectedAge();
}
function saveAbout() {
  try { localStorage.setItem(ABOUT_KEY, JSON.stringify({ style: selectedStyle(), age: selectedAge() })); } catch { /* private mode */ }
}
document.querySelectorAll('input[name="style"], input[name="age"]').forEach((r) => r.addEventListener("change", () => {
  saveAbout();
  syncAbout();
  if (r.name === "style") { loadWardrobe(); updateWardrobeHint(); }
}));
$("#about-clear").addEventListener("click", () => {
  document.querySelectorAll('input[name="style"], input[name="age"]').forEach((r) => { r.checked = false; });
  try { localStorage.removeItem(ABOUT_KEY); } catch { /* private mode */ }
  syncAbout();
  loadWardrobe();
  updateWardrobeHint();
  $("#style-label").scrollIntoView({ block: "nearest" });
});

function showFormError(text, field) {
  formError.textContent = text;
  formError.hidden = false;
  form.querySelectorAll("[aria-invalid]").forEach((n) => n.removeAttribute("aria-invalid"));
  const target = field === "start" || field === "end" ? $(`#${field}-h`) : field ? form.elements[field] : null;
  if (target) target.setAttribute("aria-invalid", "true");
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

// While a live check runs: the general timing line, and after 30 s one calm "busy" line. Not in the demo (recorded runs are fast).
const BUSY_AFTER_MS = 30000;
let busyTimer = null;
function waitNotes(on) {
  clearTimeout(busyTimer);
  busyTimer = null;
  $("#research-note").hidden = !on || demoMode;
  $("#research-busy").hidden = true;
  if (on && !demoMode) busyTimer = setTimeout(() => { $("#research-busy").hidden = false; }, BUSY_AFTER_MS);
}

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
    const again = compareRunning ? { compare: true } : {};
    const retry = el("button", { type: "button", text: "Try again" });
    retry.addEventListener("click", () => runCheck(again));
    showNotice({ title: "This check did not finish", text, actions: [retry] });
  }
}

// ---------- the check ----------
function setBusy(on) {
  running = on;
  submitBtn.disabled = on;
  submitBtn.classList.toggle("busy", on);
  submitBtn.querySelector(".btn-label").textContent = on ? (demoMode ? "Replaying…" : "Researching…") : "Check my outfit";
  $("#compare-submit").disabled = on;
  $("#compare-submit").querySelector(".btn-label").textContent = on && compareRunning ? (demoMode ? "Replaying…" : "Researching…") : "Compare";
}

function validate(fd) {
  const where = mainWhere.problem();
  if (where) return [where[0], where[1].name];
  if (!fd.get("date")) return ["Please pick a date.", "date"];
  if (demoMode) return null;
  if (!photos.length && !String(fd.get("outfit_text") || "").trim() && !picked.size) {
    return ["Please add a photo of your outfit, describe it, or tap your pieces in the wardrobe.", "outfit_text"];
  }
  if (fd.get("start") && fd.get("start") === fd.get("end")) return ["The start and end time are the same.", "end"];
  return null;
}

// opts.compare: run one more check for another place (same outfit, same night) and show both side by side.
let compareRunning = false;
let compareRequest = null;

async function runCheck(opts = {}) {
  if (running) return;
  const cmp = opts.compare || null;
  const fd = new FormData(form);
  (cmp ? cmpWhere : mainWhere).apply(fd);
  applyOrigin(fd);
  if (!cmp) {
    const problem = validate(fd);
    if (problem) { showFormError(...problem); return; }
    hideFormError();
  }

  const req = { venue: fd.get("venue"), city: fd.get("city"), date: fd.get("date"),
    start: fd.get("start"), end: fd.get("end"), wardrobe: selectedWardrobe() };
  if (cmp) compareRequest = req; else lastRequest = req;
  compareRunning = !!cmp;
  progress.replaceChildren();
  pending.clear();
  notice.hidden = true;
  $("#compare").hidden = true;
  if (cmp) {
    $("#compare-pick").hidden = true;
  } else {
    resultEl.hidden = true;
    resultEl.classList.remove("reveal");
    chat.hidden = true;
    chatLog.replaceChildren();
    sessionId = null;
    mainEntry = null;
    $("#compare-pick").hidden = true;
  }
  research.hidden = false;
  clock.textContent = "";
  setBusy(true);
  research.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });

  fd.set("wardrobe", usingMine() ? "mine" : selectedWardrobe());
  fd.set("sample", selectedWardrobe());
  if (usingMine()) fd.set("my_items", JSON.stringify(myItems.map(({ image, seen, prev, ok, ...rest }) => rest))); // photos stay here
  fd.delete("photo");
  if (!demoMode) {
    for (const f of photos) fd.append("photo", await shrink(f)); // all of them go into one analysis
    if (picked.size) fd.set("picked", pickedPayload());
  }
  let body = fd;
  let url = "/api/check";
  if (demoMode) {
    const r = replayFor(req.venue, req.wardrobe);
    body = new FormData();
    body.set("replay", r ? r.id : "");
    body.set("venue", req.venue);
    body.set("wardrobe", req.wardrobe);
    const speed = new URLSearchParams(location.search).get("speed"); // slower or faster replay, for the demo video
    if (speed) body.set("speed", speed);
    url = "/api/demo/check";
    if (r) {
      Object.assign(req, r.request);
      if (!cmp) {
        mainWhere.fill({ city: r.request.city, venue: r.request.venue });
        if (r.request.date) setDate(r.request.date);
        if (r.request.start) setTime("start", r.request.start);
        if (r.request.end) setTime("end", r.request.end);
      }
    }
  }

  startClock();
  waitNotes(true);
  let gotResult = false;
  try {
    const res = await fetch(url, { method: "POST", body });
    if (!res.ok) {
      const err = await errorOf(res);
      research.hidden = true;
      if (err.code === "input" && !cmp) showFormError(err.text, fieldFor(err.text));
      else if (err.code === "input") { showCompareForm(); $("#compare-error").textContent = err.text; $("#compare-error").hidden = false; }
      else handleError(err.text, err.code);
      return;
    }
    await streamEvents(res, (ev) => {
      if (ev.type === "step") addStep(ev);
      else if (ev.type === "result") {
        gotResult = true;
        finishSteps();
        stopClock();
        waitNotes(false);
        progress.append(el("li", { class: "step summary", text: timingLine(ev.data) }));
        try {
          if (cmp) renderCompare(mainEntry, entryOf(normalize(ev.data), req));
          else {
            sessionId = ev.data.session_id;
            renderResult(ev.data);
            setupChat(ev.data);
          }
        } catch (err) {
          console.error(err);
          if (!cmp) resultEl.hidden = true;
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
    waitNotes(false);
    (cmp ? cmpWhere : mainWhere).endSession();
    originSession = newToken(); // its Place Details call ended the typing session
    compareRunning = false;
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
function occasionLabel(v) {
  const t = str(v);
  if (OCCASION_TEXT[t]) return OCCASION_TEXT[t];
  return t.length > 32 ? `${t.slice(0, 31)}…` : t;
}
const hhmm = (t) => (t || "").slice(11, 16);

// One short line: what the advice is based on, with up to 3 plain reasons behind a "Why?" toggle.
const JARGON = /\d\s*\/\s*5|\bformality\b|\b\d+ of \d+\b|\bscore\b|\bAPI\b|Gemini|Open-Meteo|Google|Places|\bconfidence\b/i;
function basedOn(data) {
  const p = data.profile || {};
  const req = lastRequest || {};
  const name = data.venue ? data.venue.name : req.venue || "this venue";
  const guests = Number.isInteger(p.photos_with_people) ? p.photos_with_people : 0;
  const nb = data.nearby;
  const crowd = nb ? `photos of guests at ${nb.venues.length} similar places nearby`
    : p.crowd && !data.baseline_used && guests > 0
      ? `${guests} photo${guests === 1 ? "" : "s"} of guests at ${name}`
      : `what people usually wear at places like ${name}`;
  const w = data.weather;
  const forecast = w && w.available ? ` and ${req.date === todayISO() ? "tonight's" : "the"} forecast` : "";
  const why = nb ? [nb.line] : [];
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
  ctx.fillText([req.city, req.date ? `${prettyDate(req.date)}, ${req.start}–${req.end}` : "", occasionLabel(data.occasion)].filter(Boolean).join("  ·  ").toUpperCase(), M, M + 120);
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

// The answer comes from a model: keep only well-formed parts, never show raw values.
function normalize(data) {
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
  // Suggested score: only shown when it is a real number at or above the current score.
  a.suggested_score = Number.isFinite(raw.suggested_score) && raw.suggested_score >= a.fit_score
    ? Math.min(100, Math.round(raw.suggested_score)) : null;
  const SLOTS = ["outerwear", "dress", "top", "bottom", "shoes", "accessory"];
  const cleanPieces = (list) => (Array.isArray(list) ? list : []).filter((p) => isObj(p) && SLOTS.includes(p.slot) && str(p.name))
    .map((p) => ({ slot: p.slot, keep: p.keep === true, main: p.main === true, name: str(p.name), item_id: str(p.item_id),
      color: str(p.color), why: str(p.why), why_pick: str(p.why_pick), also_works: strs(p.also_works).slice(0, 2),
      also: (Array.isArray(p.also) ? p.also : []).filter((x) => isObj(x) && str(x.id) && Number.isFinite(x.score) && x.score >= 60)
        .map((x) => ({ id: str(x.id), score: Math.min(100, Math.round(x.score)) })).slice(0, 2) }));
  const plan = cleanPieces(data.outfit_plan);
  // Up to 3 complete looks; never one under 60 (the server already drops them: this is a second guard).
  let looks = (Array.isArray(data.looks) ? data.looks : []).filter(isObj).map((l) => ({
    intention: str(l.intention), pieces: cleanPieces(l.pieces),
    score: Number.isFinite(l.score) ? Math.max(0, Math.min(100, Math.round(l.score))) : -1,
    others: (Array.isArray(l.others) ? l.others : []).filter((o) => isObj(o) && Number.isFinite(o.score) && o.score >= 60)
      .map((o) => ({ score: Math.round(o.score), label: str(o.label),
        swaps: (Array.isArray(o.swaps) ? o.swaps : []).filter((x) => isObj(x) && str(x.item_id))
          .map((x) => ({ item_id: str(x.item_id), name: str(x.name), replaces: str(x.replaces) })) }))
      .filter((o) => o.swaps.length).slice(0, 3),
  })).filter((l) => l.pieces.length && l.score >= 60).slice(0, 3);
  looks.forEach((l) => { l.others = l.others.filter((o) => o.score < l.score); });
  if (!looks.length && plan.length && a.suggested_score !== null && a.suggested_score >= 60) {
    looks = [{ intention: "", pieces: plan, score: a.suggested_score }];
  }
  const wIn = isObj(data.weather) ? data.weather : null;
  data = {
    ...data, answer: a, outfit_plan: plan, looks,
    nearby: isObj(data.nearby) && str(data.nearby.line) ? { line: str(data.nearby.line), venues: strs(data.nearby.venues) } : null,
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
  return data;
}

function renderResult(input) {
  const data = normalize(input);
  const a = data.answer;
  const items = mergeItems(data.items);
  const req = lastRequest || {};
  const venue = data.venue;
  const profile = data.profile || {};
  if (!isObj(profile.crowd) || !str(profile.crowd.summary)) profile.crowd = null;

  const yours = fitBadge(a.fit_score, { size: "lg", label: `Your outfit: ${a.fit_score} out of 100 for this venue`, start: 0 });
  const scoreNum = yours.querySelector(".fit-num");
  const score = el("div", { class: "score" },
    yours,
    el("span", { class: "score-of", text: "Your outfit" }),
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
  const main = data.looks.length ? looksBlock(data, items) : el("section", { class: "block" },
    el("h3", { class: "block-title", text: "The one change" }),
    el("div", { class: "look" },
      mainItem ? piece(mainItem) : null,
      el("div", { class: "look-text" },
        el("p", { class: "change", text: a.main_change.change }),
        a.main_change.why ? el("p", { class: "why", text: a.main_change.why }) : null,
      ),
    ),
  );
  if (!mainItem && main.querySelector(".look")) main.querySelector(".look").style.gridTemplateColumns = "1fr";

  // With the full outfit, "Also works" under each piece replaces the separate "Or try" list.
  const alts = a.alternatives.length && !data.looks.length ? el("section", { class: "block" },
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
  requestAnimationFrame(() => resultEl.querySelectorAll(".fit-badge").forEach((b) => b.classList.add("on")));
  markUsed(data);
  mainEntry = entryOf(data, req);
  saveStats(data);
  resultEl.append(compareButton());
  resultEl.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
  resultEl.focus({ preventScroll: true });
}

// Fit badge: the number in a small circle; the ring fills to the score, its colour on a smooth scale
// red (0) -> yellow (50) -> green (100). The same badge for "Your outfit" and for each look.
function fitColor(score) {
  const t = Math.max(0, Math.min(100, score));
  return `hsl(${Math.round(t * 1.2)} 70% ${t > 30 && t < 75 ? 36 : 40}%)`;
}
function fitBadge(score, { size = "sm", label = "", start = null } = {}) {
  const r = 27;
  const c = +(2 * Math.PI * r).toFixed(2);
  const ring = svg(`<svg class="fit-ring" viewBox="0 0 64 64" aria-hidden="true"><circle class="track" cx="32" cy="32" r="${r}"/><circle class="arc" cx="32" cy="32" r="${r}" stroke-dasharray="${c}" stroke-dashoffset="${c}"/></svg>`);
  const arc = ring.querySelector(".arc");
  arc.style.stroke = fitColor(score);
  arc.style.setProperty("--off", (c * (1 - score / 100)).toFixed(2));
  return el("span", { class: `fit-badge ${size}`, role: "img", "aria-label": label || `Fit ${score} out of 100` },
    ring, el("span", { class: "fit-num", "aria-hidden": "true", text: String(start === null ? score : start) }));
}

function thumb(it) {
  return el("span", { class: "op-thumb" },
    it.image ? el("img", { src: it.image, alt: it.name, loading: "lazy", width: "60", height: "75" })
      : el("span", { class: "swatch", style: `background:${swatch(it.color)}`, role: "img", "aria-label": it.name }));
}

// Up to 3 complete looks, piece by piece: keep or new, one short reason per piece, the ONE main change marked
// in look 1, and "Also works" with thumbnails there.
function looksBlock(data, items) {
  const a = data.answer;
  const keyOf = (p) => p.item_id || `keep:${p.name.toLowerCase()}`;
  const inFirst = new Set((data.looks[0] ? data.looks[0].pieces : []).map(keyOf));
  const cards = data.looks.map((look, n) => {
    const pieces = look.pieces.map((p0) => {
      // Looks 2-3: a piece already in look 1 says so in three words instead of repeating its reasons.
      const same = n > 0 && inFirst.has(keyOf(p0));
      const p = same ? { ...p0, why: "Same as in look 1.", why_pick: "", also: [], also_works: [] } : p0;
      const known = p.item_id && items[p.item_id];
      const item = known ? { ...known, name: p.name } : { name: p.name, color: p.color };
      const tag = p.main ? "The one change" : p.keep ? "Keep" : "New";
      // "Also works": other pieces of the same type, each with its own fit % (older payloads: ids only).
      const also = (p.also.length ? p.also : (n === 0 ? p.also_works.map((id) => ({ id, score: null })) : []))
        .map((x) => ({ ...x, it: items[x.id] })).filter((x) => x.it);
      return el("li", { class: `op${p.main ? " is-main" : ""}${p.keep ? " is-keep" : ""}${same ? " is-same" : ""}${item.image ? " has-photo" : ""}` },
        piece(item),
        el("p", { class: "op-tag", text: tag }),
        p.why ? el("p", { class: "op-why", text: p.why }) : null,
        p.why_pick ? el("p", { class: "op-pick", text: p.why_pick }) : null,
        also.length ? el("div", { class: "op-also" },
          el("p", { class: "op-also-label", text: "Also works" }),
          el("div", { class: "op-also-row" }, also.map((x) => el("span", { class: "op-alt", title: x.it.name },
            thumb(x.it),
            x.score !== null ? el("span", { class: "op-pct", style: `--fit:${fitColor(x.score)}`, "aria-label": `${x.it.name}: about ${x.score}%`, text: `${x.score}%` }) : null)))) : null,
      );
    });
    const others = look.others.length ? el("details", { class: "look-others" },
      el("summary", {}, el("span", { text: "Other combinations" }), el("span", { class: "lo-count", text: String(look.others.length) })),
      el("ul", { class: "lo-list" }, look.others.map((o) => el("li", { class: "lo-row" },
        fitBadge(o.score, { size: "xs", label: `About ${o.score} out of 100, estimated` }),
        el("span", { class: "lo-thumbs" }, o.swaps.map((x) => items[x.item_id] ? thumb(items[x.item_id]) : null)),
        el("span", { class: "lo-text" },
          el("span", { class: "lo-label", text: o.label }),
          el("span", { class: "lo-swap", text: o.swaps.map((x) => x.replaces ? `${x.name} instead of ${lowerFirst(x.replaces)}` : x.name).join(" · ") })))))) : null;
    return el("li", { class: `look-card${n === 0 ? " is-best" : ""}` },
      el("div", { class: "look-head" },
        fitBadge(look.score, { label: `Look ${n + 1}: about ${look.score} out of 100, estimated` }),
        el("div", { class: "look-head-text" },
          el("p", { class: "look-n", text: n === 0 ? "Look 1 · Best fit" : `Look ${n + 1}` }),
          look.intention ? el("p", { class: "look-intent", text: look.intention }) : null)),
      el("ol", { class: "outfit-pieces", tabindex: "0", "aria-label": `Look ${n + 1}, piece by piece` }, pieces),
      others);
  });
  return el("section", { class: "block looks-block" },
    el("h3", { class: "block-title", text: data.looks.length === 1 ? "Your look for tonight" : `${data.looks.length} looks for tonight` }),
    el("div", { class: "look-text" },
      el("p", { class: "change", text: a.main_change.change }),
      a.main_change.why ? el("p", { class: "why", text: a.main_change.why }) : null),
    el("p", { class: "looks-est", text: "Look scores are estimated." }),
    el("ol", { class: "looks", "aria-label": "Complete looks" }, cards),
  );
}

// ---------- compare with another place (opt-in: one more check) ----------
function entryOf(data, req) {
  const a = data.answer;
  const items = mergeItems(data.items);
  const w = data.weather;
  const coldest = w && w.available && (w.hours || []).find((h) => h.time === w.coldest_time);
  return {
    venue: data.venue ? data.venue.name : req.venue, city: req.city, score: a.fit_score, verdict: a.verdict,
    change: a.main_change.change, item: items[a.main_change.wardrobe_item_id] || null,
    cold: coldest && typeof coldest.feels_like_c === "number" ? `${Math.round(coldest.feels_like_c)}° at ${(coldest.time || "").slice(11, 16)}` : null,
    replay: !!data.replay,
  };
}

function compareButton() {
  const b = el("button", { type: "button", class: "ghost compare-open" }, "Compare with another place");
  b.addEventListener("click", showCompareForm);
  return el("p", { class: "next-row" }, b);
}

function showCompareForm() {
  const box = $("#compare-pick");
  if (box.hidden) {
    const m = mainWhere.snapshot();
    cmpWhere.fill({ city: m.city, lat: m.lat, lng: m.lng });
    cmpWhere.setCityNote(m.note);
    $("#compare-error").hidden = true;
  }
  box.hidden = false;
  box.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
  cmpWhere.focus();
}

$("#compare-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const err = $("#compare-error");
  const problem = cmpWhere.problem();
  if (problem) { err.textContent = problem[0]; err.hidden = false; problem[1].setAttribute("aria-invalid", "true"); problem[1].focus(); return; }
  err.hidden = true;
  if (!mainEntry) { err.textContent = "Run a check first."; err.hidden = false; return; }
  runCheck({ compare: true });
});
$("#compare-cancel").addEventListener("click", () => { $("#compare-pick").hidden = true; });

const lowerFirst = (t) => (t ? t.charAt(0).toLowerCase() + t.slice(1) : t);
const escapeRe = (t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
// "VOG CLUB Thessaloniki" in Thessaloniki reads better as "VOG CLUB".
const shortVenue = (e) => (e.city ? e.venue.replace(new RegExp(`\\s+${escapeRe(e.city)}$`, "i"), "") : e.venue) || e.venue;

// One line on top: which place fits better, and the one change for the other.
function compareSummary(a, b) {
  if (a.venue === b.venue) return "Both checks are for the same place.";
  const close = Math.abs(a.score - b.score) < 5;
  const [win, lose] = a.score >= b.score ? [a, b] : [b, a];
  let line = close ? `Your outfit fits ${shortVenue(a)} and ${shortVenue(b)} about the same.` : `Your outfit fits ${shortVenue(win)} better.`;
  if (lose.change) line += ` For ${shortVenue(lose)}, ${lowerFirst(lose.change.replace(/[.!\s]+$/, ""))}.`;
  return line;
}

function renderCompare(a, b) {
  const box = $("#compare");
  if (!a || !b) { box.hidden = true; return; }
  const best = a.score === b.score ? null : (a.score > b.score ? a : b);
  const cols = [a, b].map((h) => el("article", { class: `cmp${h === best ? " best" : ""}` },
    el("p", { class: "cmp-venue" }, el("span", { text: h.venue }), el("span", { class: "cmp-city", text: h.city || "" })),
    el("p", { class: "cmp-score" }, el("span", { class: "cmp-num", text: String(h.score) }), el("span", { class: "cmp-of", text: "/ 100" }),
      h === best ? el("span", { class: "badge", text: "Better fit" }) : null),
    el("div", { class: "gauge" }, (() => { const s = el("span"); s.style.setProperty("--fit", h.score / 100); return s; })()),
    el("p", { class: "cmp-verdict", text: h.verdict }),
    h.cold ? el("p", { class: "cmp-cold", text: `Coldest: feels like ${h.cold}` }) : null,
    el("div", { class: "cmp-change" },
      h.item ? piece(h.item) : null,
      el("p", {}, el("span", { class: "cmp-label", text: "The one change" }), h.change)),
  ));
  const again = el("button", { type: "button", class: "link-button" }, "Compare with another place");
  again.addEventListener("click", showCompareForm);
  box.replaceChildren(
    el("h2", { class: "section-title", id: "compare-title", text: "Which place fits your outfit better?" }),
    el("p", { class: "cmp-summary", text: compareSummary(a, b) }),
    el("div", { class: "cmp-grid" }, cols),
    el("p", { class: "cmp-again" }, again, (a.replay || b.replay) ? el("span", { class: "badge demo", text: "Demo" }) : null),
  );
  box.hidden = false;
  box.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
}

function markUsed(data) {
  const a = data.answer;
  const used = new Set([a.main_change.wardrobe_item_id, ...a.alternatives.flatMap((x) => x.wardrobe_item_ids || []),
    ...(data.looks || []).flatMap((l) => l.pieces.filter((p) => !p.keep).map((p) => p.item_id))]);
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

// ---------- tonight's outfit: pieces tapped in the wardrobe (my or sample), any number up to 8 ----------
const MAX_PICKED = 8;
const picked = new Map(); // id -> item
const CHECK = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3.5 8.4l3 3 6-6.6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>';

function thumbOf(it) {
  return el("span", { class: "op-thumb" }, it.image
    ? el("img", { src: it.image, alt: "", loading: "lazy", width: "60", height: "75" })
    : el("span", { class: "swatch", style: `background:${swatch(it.color)}` }));
}

function togglePick(item) {
  if (picked.has(item.id)) picked.delete(item.id);
  else if (picked.size >= MAX_PICKED) { setStatus(`You can pick up to ${MAX_PICKED} pieces.`); return; }
  else picked.set(item.id, item);
  setStatus("");
  renderTonight();
  syncPicks();
  hideFormError();
}

function syncPicks() {
  document.querySelectorAll("#wardrobe-list [data-id]").forEach((n) => {
    const on = picked.has(n.dataset.id);
    n.classList.toggle("picked", on);
    const b = n.querySelector(".pick");
    if (b) b.setAttribute("aria-pressed", String(on));
  });
}

function renderTonight() {
  $("#tonight").hidden = !picked.size;
  $("#tonight-list").replaceChildren(...[...picked.values()].map((it) => {
    const x = el("button", { type: "button", class: "tonight-x", "aria-label": `Remove ${it.name} from tonight's outfit`, text: "×" });
    x.addEventListener("click", () => {
      const all = [...$("#tonight-list").querySelectorAll(".tonight-x")];
      const at = all.indexOf(x);
      togglePick(it);
      const next = $("#tonight-list").querySelectorAll(".tonight-x")[Math.max(0, at - 1)];
      (next || $("#go-wardrobe")).focus();
    });
    return el("li", { class: "tonight-item" }, thumbOf(it), el("span", { class: "tonight-name", text: it.name }), x);
  }));
}

// Sample pieces go as their id (the server takes them from its own files); own pieces with their words, never the photo.
function pickedPayload() {
  return JSON.stringify([...picked.values()].map(({ image, seen, prev, ok, ...rest }) => (rest.id.startsWith("my-") ? rest : { id: rest.id })));
}

function pickButton(item, inner) {
  const b = el("button", { type: "button", class: "pick", "aria-pressed": String(picked.has(item.id)) },
    inner, el("span", { class: "pick-check" }, svg(CHECK)));
  b.addEventListener("click", () => togglePick(item));
  return b;
}

$("#go-wardrobe").addEventListener("click", () => {
  const rail = $("#wardrobe-list");
  rail.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
  (rail.querySelector(".pick") || rail).focus({ preventScroll: true });
});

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
  if (mine) {
    wardrobe = Object.fromEntries(myItems.map((i) => [i.id, i]));
    $("#wardrobe-count").textContent = `${myItems.length} piece${myItems.length === 1 ? "" : "s"}`;
    renderGroups(list, myItems, myCard);
    syncPicks();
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
    renderGroups(list, items, (item) => el("li", { "data-id": item.id },
      pickButton(item, piece(item, { meta: true, decorative: true }))));
    syncPicks();
  } catch {
    $("#wardrobe-count").textContent = "Could not load the wardrobe.";
  } finally {
    list.removeAttribute("aria-busy");
  }
}

document.querySelectorAll('input[name="wardrobe_source"]').forEach((r) => r.addEventListener("change", () => {
  try {
    localStorage.setItem("dressme-wardrobe-source", r.value);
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

const withArticle = (t) => (/^(a|an|the|some)\s/i.test(t) || /(jeans|trousers|shorts|pants|boots|shoes|sneakers|heels|trainers|loafers|sandals)$/i.test(t)
  ? t : `${/^[aeiou]/i.test(t) ? "an" : "a"} ${t}`);

// A rename or retype that clearly disagrees with the photo (another kind of garment, another colour):
// a small warning on the card with Keep / Undo. "seen" is what the analysis saw when the piece was added.
function conflictOf(item) {
  if (!isObj(item.seen) || !window.dressmeConflict) return "";
  if (isObj(item.ok) && item.ok.name === item.name && item.ok.type === item.type) return ""; // kept on purpose
  return window.dressmeConflict.photoConflict(item.seen, item.name, item.type);
}
function conflictWarning(item) {
  const kind = conflictOf(item);
  if (!kind) return null;
  const seenName = str(item.seen.name).toLowerCase() || `${str(item.seen.color)} ${item.seen.type}`.trim();
  const keep = el("button", { type: "button", class: "link-button", text: "Keep" });
  const undo = el("button", { type: "button", class: "link-button", text: "Undo" });
  keep.addEventListener("click", () => { item.ok = { name: item.name, type: item.type }; saveMyItems(); loadWardrobe(); });
  undo.addEventListener("click", () => {
    const back = isObj(item.prev) ? item.prev : item.seen;
    item.name = str(back.name) || item.name;
    item.type = TYPES.some(([v]) => v === back.type) ? back.type : item.type;
    delete item.prev;
    saveMyItems();
    loadWardrobe();
  });
  return el("p", { class: "my-warn", role: "status" },
    `The photo looks like ${withArticle(seenName)}. ${kind === "type" ? "Keep this type?" : "Keep your name?"} `, keep, " ", undo);
}

function myCard(item) {
  const name = el("input", { class: "my-name", value: item.name, maxlength: "60", "aria-label": "Name" });
  name.addEventListener("change", () => {
    const v = name.value.trim().slice(0, 60);
    if (!v) { name.value = item.name; return; }
    if (v !== item.name) item.prev = { name: item.name, type: item.type };
    item.name = v;
    saveMyItems();
    loadWardrobe();
  });
  const type = el("select", { class: "my-type", "aria-label": `Type of ${item.name}` },
    TYPES.map(([v, label]) => el("option", { value: v, selected: v === item.type ? "" : null, text: label })));
  type.addEventListener("change", () => {
    item.prev = { name: item.name, type: item.type };
    item.type = type.value;
    saveMyItems();
    loadWardrobe();
  });
  const remove = el("button", { type: "button", class: "link-button my-remove", text: "Remove", "aria-label": `Remove ${item.name}` });
  remove.addEventListener("click", () => {
    myItems = myItems.filter((i) => i.id !== item.id);
    if (picked.delete(item.id)) renderTonight();
    saveMyItems();
    loadWardrobe();
  });
  const photo = el("figure", { class: "piece-photo" }, el("div", { class: "frame" },
    item.image ? el("img", { src: item.image, alt: "", width: "300", height: "375" })
      : el("span", { class: "swatch", style: `background:${swatch(item.color)}` })),
    el("figcaption", { class: "visually-hidden", text: `Wear tonight: ${item.name}` }));
  return el("li", { "data-id": item.id, class: "my-piece" },
    pickButton(item, photo), name, type, remove, conflictWarning(item));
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
      item.seen = { name: item.name, type: item.type, color: item.color }; // what the photo showed, for later edits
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

// ---------- outfit photos: up to 10 (worn or laid flat, accessories too), all in one analysis ----------
const MAX_PHOTOS = 10;
let photos = [];
const photoInput = $("#photo-input");
const photoList = $("#photo-list");
const drop = $("#drop");

function addOutfitPhotos(files) {
  const images = files.filter((f) => !f.type || f.type.startsWith("image/"));
  const room = MAX_PHOTOS - photos.length;
  photos.push(...images.slice(0, Math.max(0, room)));
  renderPhotos(images.length > room ? `Only ${MAX_PHOTOS} photos fit: the rest were left out.` : "");
  hideFormError();
}

function renderPhotos(extra = "") {
  photoList.querySelectorAll("img").forEach((i) => URL.revokeObjectURL(i.src));
  photoList.replaceChildren(...photos.map((f, i) => {
    const remove = el("button", { type: "button", class: "photo-x", "aria-label": `Remove photo ${i + 1}`, text: "×" });
    remove.addEventListener("click", () => {
      photos.splice(i, 1);
      renderPhotos();
      const next = photoList.querySelectorAll(".photo-x")[Math.min(i, photos.length - 1)];
      (next || photoInput).focus();
    });
    return el("li", { class: "photo-item" },
      el("img", { src: URL.createObjectURL(f), alt: `Outfit photo ${i + 1}`, width: "72", height: "90" }), remove);
  }));
  photoList.hidden = !photos.length;
  const full = photos.length >= MAX_PHOTOS;
  photoInput.disabled = full;
  drop.classList.toggle("is-full", full);
  $(".drop-title").textContent = full ? `${MAX_PHOTOS} photos added` : photos.length ? "Add another photo" : "Add photos";
  $("#photo-count").textContent = (photos.length ? `${photos.length} of ${MAX_PHOTOS}. ` : "")
    + "Worn, or laid out flat." + (extra ? ` ${extra}` : "");
}
function clearPhoto() { photos = []; renderPhotos(); }

photoInput.addEventListener("change", () => { addOutfitPhotos([...photoInput.files]); photoInput.value = ""; });
["dragenter", "dragover"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add("dragging"); }));
["dragleave", "drop"].forEach((t) => drop.addEventListener(t, () => drop.classList.remove("dragging")));
drop.addEventListener("drop", (e) => {
  e.preventDefault();
  addOutfitPhotos([...e.dataTransfer.files]);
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
    clearOriginPick();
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

// ---------- city and venue suggestions (combobox) ----------
// City first (Open-Meteo geocoder, through our API), then the venue (Places Autocomplete, through our API:
// the Places key never reaches the browser). In demo replay both lists come from the recorded runs.
const fold = (s) => String(s || "").normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase().trim();
const newToken = () => (crypto.randomUUID ? crypto.randomUUID() : `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 12)}`);
let comboCount = 0;

function combo({ input, list, note, fetcher, label, onPick, onType, minChars = 2, delay = 300 }) {
  let items = [];
  let active = -1;
  let timer = null;
  let seq = 0;
  let last = { q: null, items: [], ok: true };
  const prefix = `opt${++comboCount}-`;

  const open = (on) => { list.hidden = !on; input.setAttribute("aria-expanded", on ? "true" : "false"); };
  const setActive = (i) => {
    active = i;
    [...list.children].forEach((li, n) => li.setAttribute("aria-selected", n === i ? "true" : "false"));
    if (i >= 0 && list.children[i]) {
      input.setAttribute("aria-activedescendant", list.children[i].id);
      list.children[i].scrollIntoView({ block: "nearest" });
    } else input.removeAttribute("aria-activedescendant");
  };
  const close = () => { open(false); setActive(-1); };
  const render = () => {
    list.replaceChildren(...items.map((it, n) => {
      const { main, sub } = label(it);
      const li = el("li", { role: "option", id: `${prefix}${n}`, "aria-selected": "false", class: "suggest-item" },
        el("span", { class: "s-main", text: main }), sub ? el("span", { class: "s-sub", text: sub }) : null);
      li.addEventListener("pointerdown", (e) => e.preventDefault()); // keep focus in the field
      li.addEventListener("click", () => pick(n));
      return li;
    }));
    open(items.length > 0 && document.activeElement === input);
    setActive(-1);
  };
  const pick = (n) => {
    const it = items[n];
    if (!it) return;
    close();
    onPick(it);
  };
  const run = async () => {
    const q = input.value.trim();
    if (q.length < minChars) { items = []; render(); last = { q, items: [], ok: true }; return; }
    const mine = ++seq;
    let got;
    let ok = true;
    try { got = await fetcher(q); } catch (err) { got = []; ok = false; if (err && err.message) note.textContent = err.message; }
    if (mine !== seq) return; // an older answer arrived late
    items = Array.isArray(got) ? got : [];
    last = { q, items, ok };
    render();
    if (onType) onType({ q, items, ok, settled: true });
  };

  input.addEventListener("input", () => {
    clearTimeout(timer);
    if (onType) onType({ q: input.value.trim(), items: [], ok: true, settled: false });
    timer = setTimeout(run, demoMode ? 60 : delay); // demo replay: the suggestions are local, no call to save
  });
  input.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      if (list.hidden && items.length) open(true);
      setActive(Math.min(items.length - 1, active + 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive(Math.max(-1, active - 1));
    } else if (e.key === "Enter") {
      if (!list.hidden && active >= 0) { e.preventDefault(); pick(active); }
      else if (!list.hidden && items.length === 1) { e.preventDefault(); pick(0); }
    } else if (e.key === "Escape") {
      if (!list.hidden) { e.preventDefault(); close(); }
    } else if (e.key === "Tab") close();
  });
  input.addEventListener("focus", () => { if (items.length && input.value.trim() === last.q) open(true); });
  input.addEventListener("blur", () => setTimeout(close, 120));
  return {
    last: () => last,
    reset: () => { clearTimeout(timer); seq++; items = []; last = { q: null, items: [], ok: true }; list.replaceChildren(); close(); },
  };
}

// One "where" picker: a city field and a venue field that opens once a city is picked.
function wherePicker({ cityInput, cityList, cityNote, venueInput, venueList, venueNote }) {
  const state = { city: null, cityLoose: false, venue: null, session: newToken() };

  const venueReady = () => !!state.city || state.cityLoose || demoMode;
  const syncVenue = () => {
    const ready = venueReady();
    venueInput.disabled = !ready;
    venueInput.placeholder = ready ? "Start typing the place's name" : "Pick a city first";
  };
  const setCityNote = (text) => { cityNote.textContent = text || ""; };
  const setVenueNote = (text) => { venueNote.textContent = text || ""; };

  const fetchCities = async (q) => {
    if (demoMode) {
      const seen = new Map();
      for (const r of replayList) {
        const c = r.request.city || "";
        if (c && fold(c).startsWith(fold(q)) && !seen.has(c)) seen.set(c, { name: c, region: "", country: r.country || "", demo: true });
      }
      return [...seen.values()];
    }
    const res = await fetch(`/api/suggest/city?q=${encodeURIComponent(q)}`);
    if (!res.ok) throw new Error((await errorOf(res)).text);
    return (await res.json()).suggestions || [];
  };
  const fetchVenues = async (q) => {
    if (demoMode) {
      const city = fold(cityInput.value);
      const seen = new Map();
      for (const r of replayList) {
        const name = r.venue_name || r.request.venue || "";
        if ((!city || fold(r.request.city) === city) && fold(name).includes(fold(q)) && !seen.has(name)) {
          seen.set(name, { name, address: r.address || "", place_id: "", demo: true });
        }
      }
      return [...seen.values()];
    }
    if (!state.city) return []; // typed a city we could not place: no suggestions, the text search runs
    const p = new URLSearchParams({ q, lat: state.city.lat, lng: state.city.lng, session: state.session });
    const res = await fetch(`/api/suggest/venue?${p}`);
    if (!res.ok) throw new Error((await errorOf(res)).text);
    return (await res.json()).suggestions || [];
  };

  const cityCombo = combo({
    input: cityInput, list: cityList, note: cityNote, fetcher: fetchCities,
    label: (c) => ({ main: c.name, sub: c.demo ? `${c.country ? `${c.country} · ` : ""}recorded demo` : [c.region, c.country].filter(Boolean).join(", ") }),
    onPick: (c) => setCity(c),
    onType: ({ q, items, ok, settled }) => {
      if (!settled) {
        if (state.city && cityInput.value !== state.city.name) {
          state.city = null; state.session = newToken();
          if (state.venue) { state.venue = null; setVenueNote(""); }
        }
        state.cityLoose = false;
        setCityNote("");
      } else if (!state.city && q.length >= 2 && (!ok || !items.length)) {
        // The geocoder is down, or does not know this place: go on with the city as typed.
        state.cityLoose = true;
        if (ok) setCityNote("Not in the list: using the city as you typed it.");
      }
      syncVenue();
    },
  });
  const venueCombo = combo({
    input: venueInput, list: venueList, note: venueNote, fetcher: fetchVenues,
    label: (v) => ({ main: v.name, sub: v.demo ? `${v.address ? `${v.address} · ` : ""}recorded demo` : v.address }),
    onPick: (v) => setVenue(v),
    onType: ({ settled }) => {
      if (!settled && state.venue && venueInput.value !== state.venue.name) { state.venue = null; setVenueNote(""); }
    },
  });

  // Typed a city in full and moved on without picking: take the list's exact match, if there is one.
  cityInput.addEventListener("change", () => {
    if (state.city) return;
    const hit = cityCombo.last().items.find((c) => fold(c.name) === fold(cityInput.value));
    if (hit) setCity(hit);
  });

  function setCity(c, { focusVenue = true } = {}) {
    const changed = !state.city || state.city.name !== c.name || state.city.lat !== c.lat;
    state.city = c.lat !== undefined && c.lat !== null && c.lat !== "" ? { name: c.name, lat: c.lat, lng: c.lng } : null;
    state.cityLoose = !state.city;
    cityInput.value = c.name;
    setCityNote([c.region, c.country].filter(Boolean).join(", "));
    if (changed) {
      state.session = newToken();
      venueCombo.reset();
      state.venue = null; venueInput.value = ""; setVenueNote(""); // a venue from the old city no longer fits
    }
    cityInput.removeAttribute("aria-invalid");
    syncVenue();
    if (focusVenue && !venueInput.value) venueInput.focus();
  }
  function setVenue(v) {
    state.venue = v.place_id ? { name: v.name, place_id: v.place_id, address: v.address || "" } : null;
    venueInput.value = v.name;
    setVenueNote(v.address || "");
    venueInput.removeAttribute("aria-invalid");
  }
  function fill({ city = "", venue = "", lat = null, lng = null, region = "", country = "" } = {}) {
    cityCombo.reset(); venueCombo.reset();
    state.city = null; state.venue = null; state.session = newToken();
    if (city) setCity({ name: city, lat, lng, region, country }, { focusVenue: false });
    else { cityInput.value = ""; setCityNote(""); state.cityLoose = false; }
    venueInput.value = venue;
    setVenueNote("");
    syncVenue();
  }
  // Fields for the check request: the picked place skips the text search; the point skips a city lookup.
  function apply(fd) {
    fd.set("city", cityInput.value.trim());
    fd.set("venue", venueInput.value.trim());
    if (state.city) { fd.set("city_lat", state.city.lat); fd.set("city_lng", state.city.lng); }
    if (state.venue && state.venue.name === venueInput.value) {
      fd.set("place_id", state.venue.place_id);
      fd.set("place_session", state.session);
    }
  }
  // Problem with the fields, as [message, input] or null.
  function problem() {
    if (!cityInput.value.trim()) return ["Please type your city and pick it from the list.", cityInput];
    if (!venueReady()) return ["Please pick your city from the list.", cityInput];
    if (!venueInput.value.trim()) return ["Please give the venue name.", venueInput];
    return null;
  }
  // After a check: the Places session ended with its Place Details call, so start a new one.
  const endSession = () => { state.session = newToken(); };
  const snapshot = () => ({ city: cityInput.value.trim(), venue: venueInput.value.trim(),
    lat: state.city ? state.city.lat : null, lng: state.city ? state.city.lng : null, note: cityNote.textContent });
  syncVenue();
  return { state, fill, apply, problem, endSession, snapshot, syncVenue,
    cityInput, venueInput, setCityNote, focus: () => (venueReady() ? venueInput : cityInput).focus() };
}

// ---------- occasion: free text, ideas fill the field ----------
const occasionInput = $("#occasion-input");
function setOccasion(text) {
  occasionInput.value = text;
  document.querySelectorAll(".idea").forEach((b) => b.setAttribute("aria-pressed", b.dataset.occasion === text ? "true" : "false"));
}
document.querySelectorAll(".idea").forEach((b) => b.addEventListener("click", () => {
  setOccasion(occasionInput.value === b.dataset.occasion ? "" : b.dataset.occasion); // tap again to clear
  occasionInput.focus({ preventScroll: true });
}));
occasionInput.addEventListener("input", () => setOccasion(occasionInput.value));

// ---------- where: city first, then the venue ----------
const pickerOf = (pre) => wherePicker({
  cityInput: $(`#${pre}city-input`), cityList: $(`#${pre}city-list`), cityNote: $(`#${pre}city-note`),
  venueInput: $(`#${pre}venue-input`), venueList: $(`#${pre}venue-list`), venueNote: $(`#${pre}venue-note`),
});
const mainWhere = pickerOf("");

// ---------- where you start: addresses, areas and places (Places Autocomplete, through our API) ----------
// Biased to the venue's city, nearest first. Sent as POST so the letters (maybe a home address) never sit in
// a URL. A picked place goes with the check as its id: the server asks Google for its point only, rounds it
// to ~200 m and drops it. Typed words without a pick still work (free geocoder on the server).
const originNote = $("#origin-note");
let originPick = null;
let originSession = newToken();
function clearOriginPick() { originPick = null; originNote.textContent = ""; if (originCombo) originCombo.reset(); }
const originCombo = combo({
  input: originText, list: $("#origin-list"), note: originNote,
  fetcher: async (q) => {
    const city = mainWhere.state.city;
    if (demoMode) { // the starting points of the recorded runs in this city (no Google call)
      const c = fold(mainWhere.cityInput.value);
      const seen = new Map();
      for (const r of replayList) {
        const name = r.origin || "";
        if (name && (!c || fold(r.request.city) === c) && fold(name).includes(fold(q)) && !seen.has(name)) {
          seen.set(name, { name, address: `${r.request.city} · recorded demo`, place_id: "" });
        }
      }
      return [...seen.values()];
    }
    if (!city) return []; // no city point: the typed words are looked up on the server
    const res = await fetch("/api/suggest/start", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ q, lat: city.lat, lng: city.lng, session: originSession }) });
    if (!res.ok) throw new Error((await errorOf(res)).text);
    return (await res.json()).suggestions || [];
  },
  label: (p) => ({ main: p.name, sub: p.address }),
  onPick: (p) => {
    originPick = { place_id: p.place_id, name: p.name };
    originText.value = p.name;
    originNote.textContent = p.address || "";
  },
  onType: ({ settled }) => {
    if (!settled) {
      if (originPick && originText.value !== originPick.name) originPick = null;
      if (!originPick) originNote.textContent = "";
    }
  },
});
function applyOrigin(fd) {
  if (originPick && originPick.place_id && originPick.name === originText.value && !form.elements.origin_lat.value) {
    fd.set("origin_place_id", originPick.place_id);
    fd.set("origin_session", originSession);
  }
}
const cmpWhere = pickerOf("cmp-");

// ---------- start ----------
try {
  const about = JSON.parse(localStorage.getItem(ABOUT_KEY) || "{}");
  for (const name of ["style", "age"]) {
    const radio = about && typeof about[name] === "string" && document.querySelector(`input[name="${name}"][value="${CSS.escape(about[name])}"]`);
    if (radio) radio.checked = true;
  }
  localStorage.removeItem("dressme-wardrobe"); // the old men/women switch: the style in About you replaces it
  const source = localStorage.getItem("dressme-wardrobe-source");
  const src = source && document.querySelector(`input[name="wardrobe_source"][value="${source}"]`);
  if (src) src.checked = true;
} catch { /* private mode */ }

fillTimeSelects();
setDate(todayISO());
setTime("start", "23:00");
setTime("end", "03:00");
syncAbout();
renderPhotos();
setDemoMode(demoMode);
loadWardrobe();
// Demo replay (/?demo=1): the form starts filled with the first recorded run, so one tap plays it
// (&blank=1: it starts empty, as for a new visitor; the demo video fills it in on screen).
loadReplays().then(() => {
  const blank = new URLSearchParams(location.search).has("blank");
  if (demoMode && !blank && replayList.length && !mainWhere.venueInput.value) fillForm({ ...replayList[0].request });
});

// Install as an app (PWA). Network first, so it never serves an old version when online.
if ("serviceWorker" in navigator && (location.protocol === "https:" || location.hostname === "localhost")) {
  window.addEventListener("load", () => navigator.serviceWorker.register("/sw.js").catch(() => {}));
}
