"use strict";

/* ClipMint — front end.
   Sections: helpers · chrome · setup · source · layout · run · results
             · player · trim · mini player */

const $ = (id) => document.getElementById(id);
const body = document.body;

const EXAMPLES = [
  "30 seconds only",
  "between 20 and 40 seconds",
  "only the funny rage moments",
  "hooks that ask a question",
  "webcam at the top",
  "my webcam is bottom right",
  "gameplay only, no webcam",
  "follow my face",
  "just 5 clips",
  "cut 14:45 to 15:30",
];

const STEPS = [
  ["download", "Fetching"],
  ["transcribe", "Transcribing"],
  ["rank", "Ranking"],
  ["render", "Rendering"],
  ["edit", "Captions"],
];

let source = null;       // { source, name }
let specTimer = null;
let es = null;           // EventSource
let jobId = null;
let runs = [];           // every run still on disk, newest first
let clips = [];          // those runs' clips, flattened in display order
let cur = -1;            // index of the clip in the player
let shown = [];          // indices into `clips` currently on screen, in order
let libQ = "";           // library search text
let libWhen = "all";     // library date window: all | 1 | 7 | 30
let libSort = "rank";    // order inside each run: rank | hook | energy | short
let libTimer = null;
let trim = null;         // { lo, hi, start, end }
let confirmFn = null;

// A clip knows which run it came from, so the player's buttons keep working
// on clips made in an earlier session rather than only the newest one.
const jobOf = (c) => (c && c.job_id) || jobId;

// ---------------------------------------------------------------- helpers

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function clock(sec) {
  const t = Math.max(0, Math.round(sec || 0));
  const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), s = t % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`
           : `${m}:${String(s).padStart(2, "0")}`;
}

// Accepts "1:02:03", "14:45", or bare seconds — whatever the user types.
function parseClock(text) {
  const raw = String(text || "").trim();
  if (!raw) return NaN;
  if (!raw.includes(":")) return parseFloat(raw);
  return raw.split(":").reduce((acc, part) => acc * 60 + (parseFloat(part) || 0), 0);
}

function fmtDur(sec) {
  if (!sec) return "";
  const m = Math.floor(sec / 60), s = Math.floor(sec % 60);
  return m >= 60 ? `${Math.floor(m / 60)}h ${m % 60}m` : `${m}:${String(s).padStart(2, "0")}`;
}

function fmtSize(b) {
  if (b > 1e9) return (b / 1e9).toFixed(1) + " GB";
  if (b > 1e6) return Math.round(b / 1e6) + " MB";
  return Math.round(b / 1e3) + " KB";
}

let toastTimer = null;
function toast(msg, bad) {
  const t = $("toast");
  t.textContent = window.I18N ? I18N.t(String(msg ?? "")) : msg;
  t.classList.toggle("bad", !!bad);
  t.classList.add("on");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove("on"), bad ? 5200 : 3000);
}

async function api(url, opts) {
  const r = await fetch(url, opts);
  const d = await r.json().catch(() => ({}));
  if (!r.ok) {
    const err = new Error(d.detail || `Request failed (${r.status})`);
    err.status = r.status;     // so a caller can act on what kind of no it was
    throw err;
  }
  return d;
}

// The server answers 428 when a run needs an API key and none is set (see
// NO_KEY_STATUS in server.py). Instead of an error by the source box, take the
// user to the box where the key goes.
const NO_KEY = 428;

function needKey() {
  $("setup").classList.remove("hidden");
  $("setMsg").innerHTML =
    `<div class="err">Add a free API key first. Picking the best moments needs one, ` +
    `so without it the run would stop after the download.</div>`;
  $("setup").scrollIntoView({ behavior: "smooth", block: "center" });
  $("setKey").focus({ preventScroll: true });
}

function json(method, payload) {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) };
}

function loadbar(frac) {
  const el = $("loadbar");
  if (frac === null) { el.classList.remove("on"); el.firstElementChild.style.transform = "scaleX(0)"; return; }
  el.classList.add("on");
  el.firstElementChild.style.transform = `scaleX(${Math.max(0, Math.min(1, frac))})`;
}

function ask(title, text, onYes) {
  $("cTitle").textContent = title;
  $("cText").textContent = text;
  confirmFn = onYes;
  $("confirm").classList.remove("hidden");
  body.classList.add("confirm-on");
}

function closeAsk() {
  $("confirm").classList.add("hidden");
  body.classList.remove("confirm-on");
  confirmFn = null;
}

// ---------------------------------------------------------------- chrome

$("menuBtn").onclick = () => {
  // Wide screens hide the rail; narrow ones reveal it over the content.
  if (window.innerWidth > 1000) body.classList.toggle("guide-off");
  else body.classList.toggle("guide-on");
};

document.querySelectorAll(".g-item[data-go]").forEach((item) => {
  item.onclick = () => {
    const el = $(item.dataset.go);
    if (!el || el.classList.contains("hidden")) return;
    el.scrollIntoView({ behavior: "smooth", block: "start" });
    if (window.innerWidth <= 1000) body.classList.remove("guide-on");
  };
});

// Highlight whichever section is on screen, the way a guide rail should.
const spy = new IntersectionObserver((entries) => {
  entries.forEach((e) => {
    if (!e.isIntersecting) return;
    document.querySelectorAll(".g-item[data-go]").forEach((i) =>
      i.classList.toggle("active", i.dataset.go === e.target.id));
  });
}, { rootMargin: "-15% 0px -70% 0px" });
["secCreate", "secLayout", "results", "secHelp"].forEach((id) => {
  const el = $(id);
  if (el) spy.observe(el);
});

/* ---------------------------------------------------------------- theme --
   The theme itself is set in a snippet in <head>, before the first paint.
   This is only the switch: it flips the attribute everything is keyed off,
   remembers the choice, and keeps the button honest about what it does.

   Remembered per machine, in localStorage rather than in settings.json,
   because it is a property of the screen you are looking at — someone with
   the app on a laptop and a bright desktop wants different answers, and a
   setting that syncs would give them one. */
const THEME_KEY = "clipmint.theme";
// What the key was called before the rename. Read, never written, so an
// existing install keeps the theme it chose; see the snippet in <head>.
const LEGACY_THEME_KEY = "sts.theme";

function storedTheme() {
  try {
    return localStorage.getItem(THEME_KEY) || localStorage.getItem(LEGACY_THEME_KEY);
  } catch (e) {
    return null;                              // private mode, or storage blocked
  }
}

function applyTheme(theme) {
  document.documentElement.setAttribute("data-theme", theme);
  const btn = $("themeBtn");
  if (!btn) return;
  const toLight = theme === "dark";           // what the button would do next
  btn.setAttribute("aria-pressed", theme === "light" ? "true" : "false");
  // enTitle is where the translator keeps the English a node was born with.
  // Setting title alone would work until someone changed language, at which
  // point the tooltip would revert to whatever it said when the page loaded.
  btn.dataset.enTitle = toLight ? "Switch to light mode" : "Switch to dark mode";
  btn.title = I18N.t(btn.dataset.enTitle);
}

function currentTheme() {
  return document.documentElement.getAttribute("data-theme") === "light"
    ? "light" : "dark";
}

$("themeBtn").onclick = () => {
  const next = currentTheme() === "dark" ? "light" : "dark";
  applyTheme(next);
  try { localStorage.setItem(THEME_KEY, next); } catch (e) { /* not fatal */ }
};

// A machine that has never been told which theme to use follows the system,
// and keeps following it — so switching macOS or Windows to light at sunset
// takes the app with it. Once the button is pressed, that choice wins and
// this stops applying.
try {
  matchMedia("(prefers-color-scheme: light)").addEventListener("change", (e) => {
    const saved = storedTheme();
    if (saved !== "light" && saved !== "dark") applyTheme(e.matches ? "light" : "dark");
  });
} catch (e) { /* older webview: the theme just stays where it is */ }

applyTheme(currentTheme());

function openDrawer() {
  body.classList.add("drawer-on");
  loadBrand();
  loadLocations();
  loadCleanup();
  loadYtAccess(false);
  loadYtu();
}
$("settingsBtn").onclick = openDrawer;
$("gSettings").onclick = openDrawer;
$("drawerClose").onclick = () => body.classList.remove("drawer-on");
$("scrim").onclick = () => {
  body.classList.remove("drawer-on");
  if (confirmFn) closeAsk();
};

$("createBtn").onclick = () => {
  $("secCreate").scrollIntoView({ behavior: "smooth", block: "start" });
  $("url").focus();
};

$("cNo").onclick = closeAsk;
$("cYes").onclick = () => { const f = confirmFn; closeAsk(); if (f) f(); };

// ---------------------------------------------------------------- settings

// The anonymous launch count (shorts_generator/ping.py). Asked once, never
// before setup is done and never on top of another card. Nothing is shown at
// all until a receiving address is set, so an unconfigured build asks nothing.
async function checkCount() {
  try {
    const s = await api("/api/ping");
    $("pingRow").hidden = !s.live;
    $("pingToggle").checked = !!s.allowed;
    if (!s.live || s.asked) return;
    if (!$("feedback").classList.contains("hidden") || body.classList.contains("welcome-on")) return;
    if (!$("countCard").classList.contains("hidden")) return;
    $("countCard").classList.remove("hidden");
    body.classList.add("confirm-on");
    $("countYes").focus();
  } catch (_) { /* a missing answer just means no question this time */ }
}

async function answerCount(allow) {
  $("countCard").classList.add("hidden");
  body.classList.remove("confirm-on");
  $("pingToggle").checked = allow;
  try {
    await api("/api/ping", json("POST", { allow }));
  } catch (_) { /* the next launch asks again */ }
}
$("countYes").onclick = () => answerCount(true);
$("countNo").onclick = () => answerCount(false);
$("pingToggle").onchange = () => answerCount($("pingToggle").checked);

async function checkSetup() {
  try {
    const d = await api("/api/settings");
    if (!d.has_key) $("setup").classList.remove("hidden");
    if (d.provider) {
      $("setProvider").value = d.provider;
      $("setProvider2").value = d.provider;
      keyLinkFor(d.provider);
      keyField2For(d.provider);
    }
    // The address and model of a custom provider are shown back, so Settings
    // says what is in use. The key never is.
    if (d.provider === "custom") {
      $("setBase2").value = d.custom_base_url || "";
      $("setCustomModel2").value = d.model || "";
    }
    keysOnFile = d.keys || {};
    if (d.has_key) checkCount();
    pexelsReady = !!keysOnFile.pexels;
    pixabayReady = !!keysOnFile.pixabay;
    drawPexels();
    providerPinned = !!d.provider_pinned;
    drawModels(d);
    if (d.daily_limits) $("capOpenai").value = d.daily_limits.openai || "";
    drawSwitcher(d.provider);
    // Ollama has no key to report; where its server is says more.
    const keyRow = d.provider === "ollama"
      ? `<div><span>Server</span><b>${esc(d.ollama_host || "this computer")}</b></div>`
      : `<div><span>Key</span><b>${d.has_key ? "set — from " + esc(d.source) : "not set"}</b></div>`;
    $("setInfo").innerHTML = `
      ${keyRow}
      <div><span>Model</span><b>${esc(d.model || "—")}</b></div>
      <div><span>ffmpeg</span><b>${d.ffmpeg ? "found" : "missing"}</b></div>`;
    if (!d.ffmpeg) {
      $("srcErr").innerHTML = `<div class="err">ffmpeg isn't on your PATH — clips can't be rendered without it. `
        + `Install it from ffmpeg.org, then restart this app.</div>`;
    }
  } catch (_) { /* an offline settings check is not worth blocking startup */ }
}

// ---------------------------------------------------------------- chunking

async function loadChunking() {
  try {
    const d = await api("/api/chunking");
    $("chunkMin").value = d.minutes;
    $("chunkOv").value = d.overlap;
    $("chunkMin").disabled = $("chunkOv").disabled = $("chunkSave").disabled = !!d.pinned;
    if (d.pinned) {
      $("chunkHint").textContent = "Set by the CHUNK_MINUTES / CHUNK_OVERLAP_SECONDS environment variables, which outrank this.";
    }
  } catch (_) { /* settings still work without it */ }
}

$("chunkSave").onclick = async () => {
  $("chunkMsg").innerHTML = "";
  try {
    await api("/api/chunking", json("POST", {
      minutes: parseInt($("chunkMin").value, 10),
      overlap: parseInt($("chunkOv").value, 10),
    }));
    await loadChunking();
    toast("Saved — applies to the next run.");
  } catch (e) {
    $("chunkMsg").innerHTML = `<div class="err">${esc(e.message)}</div>`;
  }
};
loadChunking();

// ---------------------------------------------------------------- profiles
//
// One app, several channels. The server decides which profile is active; the
// page only mirrors it, and reloads on a switch so every panel -- the YouTube
// sign-in, the logo, the edit choices -- is read again for the new channel.

let profState = { profiles: [], active: "main" };

async function loadProfiles() {
  try {
    profState = await api("/api/profiles");
  } catch (_) { return; }
  if (profState.active !== PROFILE_ID
      && sessionStorage.getItem("clipmint.followed") !== profState.active) {
    // Switched somewhere else (or in an older page): follow the server, once
    // -- storage that will not keep the value must not mean reloading forever.
    sessionStorage.setItem("clipmint.followed", profState.active);
    localStorage.setItem("clipmint.profile", profState.active);
    location.reload();
    return;
  }
  const sel = $("profSel");
  sel.innerHTML = profState.profiles.map((p) =>
    `<option value="${esc(p.id)}">${esc(p.name)}</option>`).join("");
  sel.value = profState.active;
  $("profDel").classList.toggle("hidden", profState.active === "main");
  // The profile on, in the masthead, once there is a choice of them: which
  // channel a clip is about to go to should not take a trip to Settings.
  const on = profState.profiles.find((p) => p.id === profState.active) || {};
  $("profChipName").textContent = on.name || "";
  $("profChip").classList.toggle("hidden", profState.profiles.length < 2);
}

$("profChip").onclick = () => {
  openDrawer();
  $("profSel").scrollIntoView({ block: "nearest" });
  $("profSel").focus();
};

function profileDone(state, msg) {
  localStorage.setItem("clipmint.profile", state.active);
  toast(msg);
  setTimeout(() => location.reload(), 500);
}

$("profSel").onchange = async () => {
  const id = $("profSel").value;
  $("profMsg").innerHTML = "";
  try {
    const d = await api(`/api/profiles/${encodeURIComponent(id)}/switch`, json("POST", {}));
    const p = d.profiles.find((x) => x.id === d.active) || {};
    profileDone(d, `Switched to ${p.name || "that profile"}.`);
  } catch (e) {
    $("profSel").value = profState.active;
    $("profMsg").innerHTML = `<div class="err">${esc(e.message)}</div>`;
  }
};

$("profAdd").onclick = async () => {
  const name = $("profName").value.trim();
  $("profMsg").innerHTML = "";
  if (!name) { $("profMsg").innerHTML = `<div class="err">Give it a name first.</div>`; return; }
  try {
    const d = await api("/api/profiles", json("POST", { name }));
    profileDone(d, `Made ${name}. Connect its channel and add its logo below.`);
  } catch (e) {
    $("profMsg").innerHTML = `<div class="err">${esc(e.message)}</div>`;
  }
};

$("profRename").onclick = async () => {
  const name = $("profName").value.trim();
  $("profMsg").innerHTML = "";
  if (!name) { $("profMsg").innerHTML = `<div class="err">Type the new name in the box first.</div>`; return; }
  try {
    profState = await api(`/api/profiles/${encodeURIComponent(profState.active)}`,
                          json("PUT", { name }));
    $("profName").value = "";
    await loadProfiles();
    toast("Renamed.");
  } catch (e) {
    $("profMsg").innerHTML = `<div class="err">${esc(e.message)}</div>`;
  }
};

$("profDel").onclick = () => {
  const p = profState.profiles.find((x) => x.id === profState.active) || {};
  ask(`Remove ${p.name || "this profile"}?`,
      "Its YouTube sign-in is withdrawn and its logo deleted. Your clips stay. The app goes back to Main.",
      async () => {
        try {
          const d = await api(`/api/profiles/${encodeURIComponent(profState.active)}`,
                              { method: "DELETE" });
          localStorage.removeItem(`clipmint.edit.${profState.active}`);
          profileDone(d, "Removed.");
        } catch (e) {
          $("profMsg").innerHTML = `<div class="err">${esc(e.message)}</div>`;
        }
      });
};

// ---------------------------------------------------------------- processor

// What does the heavy work, and why. Shown under the live preview, asked once
// when the page opens and again after every run: the answer is found by
// trying things (a one-second test encode), and a run can change it -- an
// encoder that fails mid-run is dropped for that run.
async function loadProcessor(recheck = false) {
  const info = $("procInfo");
  try {
    const d = await api(`/api/processor${recheck ? "?recheck=true" : ""}`);
    $("procMode").value = d.mode || "auto";
    $("procMode").disabled = !!d.pinned;
    const lim = d.limits;
    $("procPower").value = lim.power;
    $("procPower").disabled = lim.power_pinned;
    $("procMemory").value = lim.memory;
    $("procMemory").disabled = lim.memory_pinned;
    const video = d.video_label
      || (d.checked ? "CPU (x264)" : "checked once the run is resumed");
    const talk = d.transcribe_device === "cuda" ? "NVIDIA GPU (CUDA)" : "CPU";
    info.innerHTML = `
      <div><span>Video encoding</span><b>${esc(video)}</b></div>
      <div><span>Transcription</span><b>${esc(talk)}</b></div>`;
    $("procHint").textContent = d.pinned
      ? "Set by the PROCESSOR environment variable, which outranks this setting."
      : d.transcribe_device === "cuda" ? "" : `Transcription uses the CPU: ${d.transcribe_reason}.`;
  } catch (e) {
    info.innerHTML = `<div class="err">${esc(e.message)}</div>`;
  }
}

async function saveProcessor(change) {
  $("procMsg").innerHTML = "";
  try {
    await api("/api/processor", json("POST", change));
    await loadProcessor();
    toast("Saved — applies from the next clip.");
  } catch (e) {
    $("procMsg").innerHTML = `<div class="err">${esc(e.message)}</div>`;
  }
}

$("procMode").onchange = () => saveProcessor({ mode: $("procMode").value });
$("procPower").onchange = () => saveProcessor({ power: $("procPower").value });
$("procMemory").onchange = () => saveProcessor({ memory: $("procMemory").value });

$("procCheck").onclick = async () => {
  $("procCheck").disabled = true;
  await loadProcessor(true);
  $("procCheck").disabled = false;
};

// Which Gemini model you are on decides how many free runs a day you get —
// 20 on one, hundreds on another. That number belongs next to the choice,
// not in a docs page you would have to go looking for.
function drawModels(d) {
  const fld = $("modelFld"), sel = $("setModel"), hint = $("modelHint");
  // Groq gets a picker too. Its models differ by size rather than by daily
  // allowance, so they carry a written note instead of a number — hiding the
  // control entirely, as this used to, left no way to choose one at all.
  // OpenRouter's are written notes too, and it also takes any model ID typed
  // in, since its catalogue is hundreds long and changes every month.
  // Claude's notes are prices: it has no free allowance to show a number for.
  // Ollama's are whatever has been pulled on this computer, with their size.
  const noted = ["groq", "openrouter", "anthropic", "ollama"].includes(d.provider);
  const models = { gemini: d.gemini_models, groq: d.groq_models,
                   openrouter: d.openrouter_models,
                   anthropic: d.anthropic_models,
                   ollama: d.ollama_models }[d.provider] || [];
  drawSpares(d);
  $("modelOtherFld").hidden = d.provider !== "openrouter" || !!d.model_pinned;
  if (!models.length) {
    fld.hidden = true;
    // An empty Ollama list means the server is not answering, which is worth
    // saying: otherwise the next run is where they find out.
    // The server sends null for "not answering" and [] for "nothing pulled".
    hint.textContent = d.provider !== "ollama" ? ""
      : d.ollama_models === null
        ? "Ollama isn't answering, so its models can't be listed. Start the Ollama "
          + "app, then reopen Settings."
        : "Ollama has no models yet. In a terminal, run: ollama pull qwen3:8b";
    return;
  }

  fld.hidden = false;
  $("modelLabel").textContent = I18N.t({
    gemini: "Gemini model — free requests per day differ a lot",
    groq: "Groq model",
    openrouter: "OpenRouter model",
    anthropic: "Claude model. Prices are per million tokens",
    ollama: "Ollama model, pulled on this computer",
  }[d.provider]);
  // A model we have no confirmed number for says so, rather than showing a
  // guess with the same confidence as a checked one.
  sel.innerHTML = models.map((m) => {
    const note = noted ? m.note
                       : (m.daily_free ? `${m.daily_free}/day free` : "limit unknown");
    return `<option value="${esc(m.value)}">${esc(m.value)} — ${esc(note)}</option>`;
  }).join("");
  if (models.some((m) => m.value === d.model)) sel.value = d.model;
  else sel.insertAdjacentHTML("afterbegin",
    `<option value="${esc(d.model)}" selected>${esc(d.model)} — ${noted ? "your choice" : "limit unknown"}</option>`);

  if (d.model_pinned) {
    sel.disabled = true;
    hint.textContent = `${d.provider.toUpperCase()}_MODEL in your `
      + "environment is deciding this one.";
    return;
  }
  sel.disabled = false;
  hint.textContent = {
    groq: "Groq's free tier is the same for every model here — 30 a minute, 1000 a "
      + "day, 8k tokens a minute — so this is a straight quality-for-speed "
      + "trade, not an allowance one.",
    openrouter: "Models ending in :free cost nothing, with a daily cap set by OpenRouter. "
      + "Any other model is billed to your OpenRouter credit.",
    anthropic: "Claude has no free tier: every request is billed to your Anthropic "
      + "account. A long video costs roughly one request per 20 minutes, plus two.",
    ollama: "Runs on this computer: free, offline, nothing uploaded. A model that fits "
      + "an 8 GB GPU picks clips less well than the cloud ones and takes longer. One "
      + "that can see frames also checks each clip's opening shot.",
  }[d.provider] || ("This list comes from your key, so retired models can't appear. "
      + "Daily limits are the published free-tier numbers where known — the app "
      + "trusts a real quota error over them.");
  sel.onchange = () => saveModel(sel.value, d.provider);
}

$("modelOtherSave").onclick = () => {
  const model = $("modelOther").value.trim();
  if (!model) return;
  $("modelOther").value = "";
  saveModel(model, "openrouter");
};

// Spare Gemini keys. Never shown back -- only how many there are -- so saving
// replaces the list, and an empty box with Save removes them.
function drawSpares(d) {
  const box = $("sparesBox");
  box.hidden = d.provider !== "gemini" || !keysOnFile.gemini;
  if (box.hidden) return;
  const n = d.gemini_spare_keys || 0;
  $("sparesKeys").disabled = $("sparesSave").disabled = !!d.gemini_spares_pinned;
  $("sparesHint").textContent = d.gemini_spares_pinned
    ? "GEMINI_EXTRA_KEYS in your environment is deciding these."
    : n ? `${n} spare key${n === 1 ? "" : "s"} saved. Saving replaces them; save an empty box to remove them.`
        : "Each Google project gets its own free daily allowance, so a key from a second project is a second day's worth of runs.";
}

$("sparesSave").onclick = async () => {
  const msg = $("sparesMsg"), btn = $("sparesSave");
  msg.innerHTML = "";
  btn.disabled = true;
  try {
    const r = await api("/api/settings/gemini-spares",
                        json("POST", { keys: $("sparesKeys").value }));
    $("sparesKeys").value = "";
    await checkSetup();
    toast(r.spares ? `${r.spares} spare key${r.spares === 1 ? "" : "s"} saved.`
                   : "Spare keys removed.");
  } catch (e) {
    msg.innerHTML = `<div class="err">${esc(e.message)}</div>`;
  } finally {
    btn.disabled = false;
  }
};

async function saveModel(model, provider) {
  const hint = $("modelHint");
  try {
    // as_fallback: change the model, not which provider is active. The
    // provider has to be passed rather than hardcoded, or picking a Groq
    // model files it under GEMINI_MODEL and nothing appears to change.
    await api("/api/settings", json("POST", {
      provider: provider || "gemini", model, as_fallback: true,
    }));
    await checkSetup();
    refreshUsage();
    toast(`Now using ${model}.`);
  } catch (e) {
    hint.textContent = e.message || "Could not change the model.";
    toast(e.message || "Could not change the model.", true);
  }
}

// Which providers already have a key on disk, so the switcher can offer a
// flip instead of demanding a secret that was saved hours ago.
let keysOnFile = {};
let providerPinned = false;

const PROVIDER_NAMES = { gemini: "Gemini", groq: "Groq", openrouter: "OpenRouter",
                         openai: "OpenAI", anthropic: "Claude", ollama: "Ollama",
                         custom: "Custom" };

function drawSwitcher(active) {
  // The first other provider that already has a key, in the order the
  // fallback ladder tries them.
  const other = ["gemini", "groq", "openrouter", "ollama", "custom", "openai", "anthropic"]
    .find((p) => p !== active && keysOnFile[p]);
  const label = PROVIDER_NAMES[other] || "";
  const el = $("switcher");
  if (!other) { el.hidden = true; return; }
  el.hidden = false;

  // An LLM_PROVIDER env var wins over the settings file, so saving here would
  // change nothing visible. Better to say that than to offer a dead button.
  if (providerPinned) {
    $("switchNote").textContent =
      `${label} is set up, but LLM_PROVIDER in your environment is deciding.`;
    $("switchBtn").hidden = true;
    return;
  }
  $("switchBtn").hidden = false;
  $("switchNote").textContent = `${label} is set up too.`;
  $("switchBtn").textContent = `Use ${label}`;
  $("switchBtn").onclick = () => switchProvider(other);
}

async function switchProvider(provider) {
  const btn = $("switchBtn");
  btn.disabled = true;
  const was = btn.textContent;
  btn.textContent = "Switching…";
  try {
    // No api_key: the server falls back to the stored one for this provider.
    await api("/api/settings", json("POST", { provider }));
    await checkSetup();
    refreshUsage();
    toast(`Now using ${PROVIDER_NAMES[provider] || provider}.`);
  } catch (e) {
    toast(e.message || "Could not switch provider.", true);
    btn.textContent = was;
  } finally {
    btn.disabled = false;
  }
}

function fmtSpan(sec) {
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60);
  return h ? `${h}h ${m}m` : `${m}m`;
}

// One bar per provider that has a number worth filling. Gemini's comes from
// the free tier; OpenAI has no daily cap of its own, so its bar only appears
// once the user sets one — a meter against an invented limit would be worse
// than no meter at all.
function meterHtml(name, p) {
  if (!p || !p.limit) return "";
  const frac = Math.min(1, p.used / p.limit);
  const cls = frac >= 1 ? "spent" : (frac >= 0.7 ? "warn" : "");
  const label = p.exhausted ? `${name} — spent` : `${name} requests`;
  return `<div class="meter">
    <div class="meter-top"><span>${esc(label)}</span><b>${p.used} / ${p.limit}</b></div>
    <div class="meter-track">
      <div class="meter-fill ${cls}" style="width:${Math.round(frac * 100)}%"></div>
    </div>
  </div>`;
}

// A long video costs roughly one request per 20 minutes plus two, so ten left
// is a comfortable run and two is not. Sitting above the render button, this
// is the last thing seen before committing to a download and a transcription.
function drawBudget(g, u) {
  const el = $("budget");
  if (!g || !g.limit) { el.classList.add("hidden"); return; }

  const frac = Math.min(1, g.used / g.limit);
  const fill = $("budgetFill");
  fill.style.width = `${Math.round(frac * 100)}%`;
  fill.classList.toggle("warn", frac >= 0.7 && frac < 1);
  fill.classList.toggle("spent", frac >= 1);

  el.classList.remove("hidden", "low", "out");
  if (g.exhausted) {
    el.classList.add("out");
    $("budgetText").textContent = u.fallback_ready
      ? `Gemini spent for today — this run will continue on ${u.fallback_to || "OpenAI"}`
      : `Gemini spent for today — back in ${fmtSpan(u.resets_in_seconds)}`;
  } else {
    if (frac >= 0.7) el.classList.add("low");
    $("budgetText").textContent =
      `${g.remaining} of ${g.limit} API requests left today`;
  }
}

// The free tier caps requests per *day*, so the number that matters is how
// much of today is left — shown before a run, not discovered three chunks in.
async function refreshUsage() {
  try {
    const u = await api("/api/usage");
    const g = u.providers.gemini || null;
    const o = u.providers.openai || null;

    // The bar only means something against a known cap. OpenAI has no daily
    // limit to fill, so it stays a number and the bar stays hidden.
    $("meters").innerHTML = [
      meterHtml("Gemini", g),
      meterHtml("OpenAI", o),
    ].filter(Boolean).join("");

    drawBudget(g, u);

    const rows = [];
    // Anything without a cap has no bar, so it still needs a plain count.
    if (g && !g.limit) rows.push(`<div><span>Gemini</span><b>${g.used} used</b></div>`);
    if (o && !o.limit) rows.push(`<div><span>OpenAI</span><b>${o.used} used</b></div>`);
    // Claude is billed per request, so the count is the thing worth seeing.
    const c = u.providers.anthropic || null;
    if (c) rows.push(`<div><span>Claude</span><b>${c.used} used</b></div>`);
    if (!g && !o && !c) rows.push(`<div><span>Requests</span><b>none yet today</b></div>`);
    rows.push(`<div><span>Resets in</span><b>${fmtSpan(u.resets_in_seconds)}</b></div>`);
    $("usageInfo").innerHTML = rows.join("");

    let hint;
    if (g && g.exhausted && u.fallback_ready) {
      hint = `Gemini is out for today — runs will continue on ${u.fallback_to || "OpenAI"} automatically.`;
    } else if (g && g.exhausted) {
      hint = "Gemini is out for today. Add a spare Gemini key, or a free Groq or OpenRouter "
           + "key, under Settings to keep going, or come back after the reset — a "
           + "part-finished run picks up where it stopped.";
    } else if (u.fallback_ready) {
      hint = `If Gemini runs out mid-run, ${u.fallback_to || "OpenAI"} takes over automatically.`;
    } else {
      hint = "A long video costs roughly one request per 20 minutes, plus two.";
    }
    $("usageHint").textContent = hint;
  } catch (_) { /* the app still works without a usage panel */ }
}

// A table, not a ternary: with three providers "gemini or else openai" sends
// Groq users to OpenAI's signup page, which is a dead end they have to work
// out for themselves.
const KEY_LINKS = {
  gemini: ["Get a free Gemini key →", "https://aistudio.google.com/apikey"],
  groq:   ["Get a free Groq key →",   "https://console.groq.com/keys"],
  openrouter: ["Get an OpenRouter key →", "https://openrouter.ai/keys"],
  openai: ["Get an OpenAI key →",     "https://platform.openai.com/api-keys"],
  anthropic: ["Get a Claude API key →", "https://platform.claude.com/settings/keys"],
  ollama: ["Get Ollama →", "https://ollama.com/download"],
  // Any service: there is no one page to send them to, so no link is shown.
  custom: ["Your provider's API key", ""],
};

// Ollama has no key. The same box takes its server address instead, and
// empty means this computer, which is where nearly everyone runs it.
function keyFieldFor(provider, keyEl) {
  const local = provider === "ollama";
  keyEl.type = local ? "text" : "password";
  keyEl.placeholder = local ? "Leave empty if Ollama runs on this computer"
                            : keyEl.dataset.keyHint;
}

function keyLinkFor(provider) {
  const [label, href] = KEY_LINKS[provider] || KEY_LINKS.gemini;
  $("keyLink").textContent = label;
  $("keyLink").href = href;
  $("keyLink").hidden = !href;
  $("setCustomFld").hidden = provider !== "custom";
  keyFieldFor(provider, $("setKey"));
  const lbl = $("keyLink").previousSibling;
  if (lbl && lbl.nodeType === 3)
    lbl.nodeValue = provider === "ollama" ? "Ollama server (optional) " : "API key ";
}
$("setKey").dataset.keyHint = $("setKey").placeholder;
$("setKey2").dataset.keyHint = $("setKey2").placeholder;
$("setProvider").onchange = () => keyLinkFor($("setProvider").value);
function keyField2For(p) {
  keyFieldFor(p, $("setKey2"));
  $("setCustomFld2").hidden = p !== "custom";
  $("setKey2Label").textContent = p === "ollama" ? "Ollama server (optional)" : "Replace API key";
  $("setSave2").textContent = p === "ollama" ? "Use Ollama" : "Save key";
}
$("setProvider2").onchange = () => keyField2For($("setProvider2").value);

// `suffix` picks which pair of custom-provider boxes to read: "" for first-run
// setup, "2" for Settings.
async function saveKey(providerEl, keyEl, btn, msgEl, onDone, suffix = "") {
  const key = keyEl.value.trim();
  const provider = providerEl.value;
  const local = provider === "ollama";
  const custom = provider === "custom";
  if (!key && !local) { msgEl.innerHTML = `<div class="err">Paste a key first.</div>`; return; }
  const label = btn.textContent;
  btn.disabled = true;
  btn.textContent = local ? "Checking Ollama…" : custom ? "Checking…" : "Saving…";
  try {
    const body = local ? { provider, host: key || undefined }
      : custom ? { provider, api_key: key,
                   base_url: $("setBase" + suffix).value.trim(),
                   model: $("setCustomModel" + suffix).value.trim() }
      : { provider, api_key: key };
    const r = await api("/api/settings", json("POST", body));
    msgEl.innerHTML = local
      ? `<div class="ok-box">Using ${esc(r.model)} on Ollama. You're ready to go.</div>`
      : `<div class="ok-box">Saved. You're ready to go.</div>`;
    keyEl.value = "";
    checkSetup();
    if (onDone) setTimeout(onDone, 1100);
  } catch (e) {
    msgEl.innerHTML = `<div class="err">${esc(e.message)}</div>`;
  } finally {
    btn.disabled = false;
    btn.textContent = label;
  }
}

$("setSave").onclick = () =>
  saveKey($("setProvider"), $("setKey"), $("setSave"), $("setMsg"),
          () => $("setup").classList.add("hidden"), "");

$("setSave2").onclick = () =>
  saveKey($("setProvider2"), $("setKey2"), $("setSave2"), $("setMsg2"), null, "2");

// ------------------------------------------------------------ YouTube sign-in
//
// The fallback for YouTube's "confirm you're not a bot" gate. The app climbs a
// ladder of its own before it ever gets here -- see shorts_generator/local/
// yt_access.py -- so this panel exists for the case where none of that worked
// and somebody needs to hand over real cookies.
//
// The point of the panel is that it answers before it is asked: it says which
// browsers on this PC can actually supply cookies, and why the others can't,
// because "use --cookies-from-browser" is useless advice next to a Chrome that
// encrypts its cookies against everything but itself.

let ytAccess = null;

function ytaRows(a) {
  const rows = [];
  const modes = {
    auto: "Work it out", browser: "Cookies from a browser",
    file: "A cookies.txt file", off: "Never use cookies",
  };
  rows.push(`<div><span>Fallback</span><b>${esc(modes[a.mode] || a.mode)}</b></div>`);

  const usable = (a.browsers || []).filter(b => b.ok);
  const signedIn = usable.filter(b => b.signed_in);
  let ready;
  if (a.mode === "off") ready = "Off";
  else if (signedIn.length) ready = signedIn.map(b => titleCase(b.browser)).join(", ");
  else if (usable.length) ready = usable.map(b => titleCase(b.browser)).join(", ") + " (not signed in)";
  else if (a.file || a.discovered) ready = "A cookies.txt file";
  else ready = "Nothing yet";
  rows.push(`<div><span>Can sign in with</span><b>${esc(ready)}</b></div>`);

  if (a.discovered && !a.file) {
    rows.push(`<div><span>Found on disk</span><b>${esc(a.discovered)}</b></div>`);
  }
  return rows.join("");
}

function titleCase(s) { return (s || "").charAt(0).toUpperCase() + (s || "").slice(1); }

function ytaFillBrowsers(a) {
  const sel = $("ytaBrowser");
  sel.innerHTML = "";
  for (const b of a.browsers || []) {
    const o = document.createElement("option");
    o.value = b.browser;
    // The reason lives in the option itself. A dropdown that lists Chrome and
    // then rejects it on Save is a worse experience than one that says up front
    // which entries are going to work.
    o.textContent = titleCase(b.browser) + I18N.t(
      b.signed_in ? " — signed in"
      : b.ok ? " — has cookies, not signed in"
      : " — can't be read");
    o.disabled = !b.ok;
    sel.appendChild(o);
  }
  if (!sel.options.length) {
    const o = document.createElement("option");
    o.textContent = "No browser on this PC can hand over cookies";
    o.disabled = true;
    sel.appendChild(o);
  }
  if (a.browser) sel.value = a.browser;
}

function ytaSyncFields() {
  const mode = $("ytaMode").value;
  $("ytaBrowserFld").hidden = mode !== "browser";
  $("ytaFileFld").hidden = mode !== "file";

  const a = ytAccess || {};
  let hint;
  if (mode === "off") {
    hint = "The app will still try the tricks that need no sign-in, but when YouTube "
         + "insists on an account the download stops with an explanation.";
  } else if (mode === "browser") {
    const bad = (a.browsers || []).filter(b => !b.ok);
    hint = "Only used when YouTube refuses the download. "
         + (bad.length ? bad[0].reason : "Sign the browser in to YouTube first.");
  } else if (mode === "file") {
    hint = "Export one with a \"Get cookies.txt\" browser extension, with youtube.com open "
         + "and signed in. This is the way round Chrome and Edge locking their own cookies. "
         + "The app copies it and works from the copy, so your export is left alone."
         + (a.drop_folder ? ` A file saved into ${a.drop_folder} is picked up without setting anything here.` : "");
  } else {
    hint = "Tries the download several ways first, and only reaches for cookies if YouTube "
         + "still refuses. Nothing leaves this PC — the cookies go to YouTube, which is "
         + "where they came from. YouTube does get to see which account the downloads "
         + "belong to, so use a spare account if that matters.";
  }
  $("ytaHint").textContent = I18N.t(hint);
}

async function loadYtAccess(recheck) {
  const info = $("ytaInfo");
  info.innerHTML = `<div><span>Checking this PC…</span><b></b></div>`;
  try {
    ytAccess = await api("/api/youtube-access" + (recheck ? "?recheck=true" : ""));
  } catch (_) {
    info.innerHTML = `<div><span>Couldn't check</span><b></b></div>`;
    return;
  }
  info.innerHTML = ytaRows(ytAccess);
  $("ytaMode").value = ytAccess.mode;
  $("ytaFile").value = ytAccess.file || "";
  ytaFillBrowsers(ytAccess);
  ytaSyncFields();

  if (ytAccess.pinned) {
    $("ytaMsg").innerHTML = `<div class="warn-box">A YTDLP_COOKIES environment variable is set, `
      + `and it wins over anything chosen here.</div>`;
  } else if (ytAccess.file_check && !ytAccess.file_check.ok) {
    $("ytaMsg").innerHTML = `<div class="err">${esc(ytAccess.file_check.reason)}</div>`;
  }
}

$("ytaMode").onchange = ytaSyncFields;

$("ytaRecheck").onclick = async () => {
  $("ytaRecheck").disabled = true;
  $("ytaMsg").innerHTML = "";
  try { await loadYtAccess(true); } finally { $("ytaRecheck").disabled = false; }
};

$("ytaSave").onclick = async () => {
  const mode = $("ytaMode").value;
  $("ytaSave").disabled = true;
  $("ytaMsg").innerHTML = "";
  try {
    ytAccess = await api("/api/youtube-access", json("POST", {
      mode,
      browser: $("ytaBrowser").value || "",
      file: $("ytaFile").value.trim(),
    }));
    $("ytaInfo").innerHTML = ytaRows(ytAccess);
    ytaFillBrowsers(ytAccess);
    ytaSyncFields();
    const check = ytAccess.file_check;
    $("ytaMsg").innerHTML = check && check.reason
      ? `<div class="warn-box">Saved. ${esc(check.reason)}</div>`
      : `<div class="ok-box">Saved.</div>`;
  } catch (e) {
    $("ytaMsg").innerHTML = `<div class="err">${esc(e.message)}</div>`;
  } finally {
    $("ytaSave").disabled = false;
  }
};

// ------------------------------------------------------------ post to YouTube
//
// Signing in happens in the user's real browser, on Google's page; this only
// starts it and then watches for it to finish. See webapp/youtube_upload.py.

let ytu = null;
let ytuWatch = null;

function ytuRows(s) {
  const rows = [];
  if (!s.connected) {
    const who = s.connect_state === "waiting" ? "Waiting for you to sign in…" : "Not connected";
    rows.push(`<div><span>Channel</span><b>${esc(I18N.t(who))}</b></div>`);
  } else if (s.connect_state === "waiting") {
    rows.push(`<div><span>Adding a channel</span><b>${esc(I18N.t("Waiting for you to sign in…"))}</b></div>`);
  }
  const client = s.client === "yours" ? "Your own"
    : s.client === "builtin" ? "ClipMint's" : "None set up yet";
  rows.push(`<div><span>Google client</span><b>${esc(I18N.t(client))}</b></div>`);
  return rows.join("");
}

// ---- connected channels, each shown with its picture so two never get mixed up

function ytAccounts() { return (ytu && ytu.accounts) || []; }

function ytAccount(id) {
  const all = ytAccounts();
  return all.find((a) => a.id === id) || all.find((a) => a.default) || all[0] || null;
}

function ytName(a) { return (a && a.channel_title) || I18N.t("your channel"); }

// The channel's picture, or its first letter on a colour of its own when
// YouTube gave none, so even two pictureless channels look different.
function ytAvatar(a, cls = "") {
  if (a && a.avatar) return `<img class="yt-av ${cls}" src="${esc(a.avatar)}" alt="">`;
  const name = ytName(a);
  let h = 0;
  for (const ch of (a && a.id) || name) h = (h * 31 + ch.charCodeAt(0)) % 360;
  return `<span class="yt-av blank ${cls}" style="--h:${h}" aria-hidden="true">${
    esc((name.trim()[0] || "?").toUpperCase())}</span>`;
}

// The channel this session last picked to upload to: the next upload starts
// there, so a run of clips for a second channel needn't be re-picked each time.
// Not kept across launches -- a fresh start goes back to the default.
let ytPicked = "";

function ytPickedAccount() {
  const a = ytAccounts().find((x) => x.id === ytPicked);
  return a || ytAccount("");
}

// A row of channels to pick one from. `name` is the radio group's name.
function ytPicker(name, selected) {
  const all = ytAccounts();
  return `<div class="yt-pick" role="radiogroup" aria-label="${esc(I18N.t("Channel"))}">${all.map((a) => `
    <label class="yt-chan" title="${esc(ytName(a))}">
      <input type="radio" name="${esc(name)}" value="${esc(a.id)}" ${a.id === selected ? "checked" : ""}>
      ${ytAvatar(a)}
      <span class="yt-chan-txt"><b>${esc(ytName(a))}</b>${
        a.channel_handle ? `<small>${esc(a.channel_handle)}</small>` : ""}</span>
    </label>`).join("")}</div>`;
}

function ytPickerValue(name) {
  const el = document.querySelector(`input[name="${name}"]:checked`);
  return el ? el.value : (ytAccount("") || {}).id || "";
}

function paintYtuAccounts(s) {
  const list = $("ytuAccounts");
  const all = s.accounts || [];
  list.hidden = !all.length;
  list.innerHTML = all.map((a) => `
    <div class="ytu-acct">
      ${ytAvatar(a)}
      <div class="ytu-acct-txt"><b>${esc(ytName(a))}</b>
        <small>${esc(a.channel_handle || "")}${a.channel_handle && a.default ? " · " : ""}${
          a.default ? esc(I18N.t("Default")) : ""}</small></div>
      ${a.default || all.length < 2 ? ""
        : `<button class="qbtn" data-ytdefault="${esc(a.id)}">${esc(I18N.t("Make default"))}</button>`}
      <button class="qbtn" data-ytdrop="${esc(a.id)}">${esc(I18N.t("Disconnect"))}</button>
    </div>`).join("");
  list.querySelectorAll("[data-ytdefault]").forEach((b) => {
    b.onclick = async () => {
      try {
        ytu = await api("/api/youtube/default", json("POST", { account: b.dataset.ytdefault }));
        paintYtu();
      } catch (e) { toast(e.message, true); }
    };
  });
  list.querySelectorAll("[data-ytdrop]").forEach((b) => {
    b.onclick = () => disconnectYouTube(b.dataset.ytdrop);
  });
}

// Google closed the verification request in December 2026: it won't verify an
// app that also clips YouTube links. So sign-in opens on a "Google hasn't
// verified this app" screen. Say so first, or it reads as a scam warning.
function unverifiedNote(s) {
  const whose = s.client === "yours"
    ? "your own Google client isn't verified by Google"
    : "Google doesn't verify apps that can also make clips from YouTube links";
  return I18N.t(`Google will show a “Google hasn't verified this app” warning. That's because `
    + `${whose}, not because anything is wrong. Click Advanced, then Go to ClipMint (unsafe), `
    + `to carry on. The app can upload videos and see your channel, but not delete or change anything.`);
}

function paintYtu() {
  const s = ytu;
  if (!s) return;
  $("ytuInfo").innerHTML = ytuRows(s);
  paintYtuAccounts(s);
  $("ytuUnverified").hidden = s.connected || !s.client;
  $("ytuUnverified").textContent = unverifiedNote(s);
  const full = (s.accounts || []).length >= (s.max_accounts || 10);
  $("ytuConnect").hidden = full;
  $("ytuConnectLabel").textContent = I18N.t(s.connected ? "Connect another channel" : "Connect YouTube");
  $("ytuDisconnect").hidden = (s.accounts || []).length < 2;
  $("ytuClientClear").hidden = s.client !== "yours";
  if (!s.client) $("ytuOwn").open = true;

  let hint;
  if (!s.client) {
    hint = "This build has no Google client of its own yet. Make a free one in Google Cloud "
         + "and paste it below — docs/youtube-upload.md walks through it in about ten minutes.";
  } else if (s.connected) {
    hint = "Open any clip, press Boost, and the YouTube tab has an Upload button where you "
         + "pick the channel. To add another channel, connect again and choose its account "
         + "on Google's page. You can withdraw access any time at myaccount.google.com/permissions.";
  } else {
    hint = "Your browser opens Google's sign-in. Pick the channel the clips should go to.";
  }
  $("ytuHint").textContent = I18N.t(hint);

  if (s.pinned) {
    $("ytuMsg").innerHTML = `<div class="warn-box">A YOUTUBE_CLIENT_ID environment variable is `
      + `set, and it wins over a client pasted here.</div>`;
  } else if (s.connect_state === "error" && s.connect_error) {
    $("ytuMsg").innerHTML = `<div class="err">${esc(s.connect_error)}</div>`;
  }
}

async function loadYtu() {
  try {
    ytu = await api("/api/youtube");
    paintYtu();
  } catch (_) { /* the rest of the drawer works without it */ }
  return ytu;
}

// Sign-in finishes in another window, so the only way to know is to ask.
function watchConnect() {
  clearInterval(ytuWatch);
  const until = Date.now() + 5 * 60 * 1000;
  ytuWatch = setInterval(async () => {
    const s = await loadYtu();
    if (!s || s.connect_state !== "waiting" || Date.now() > until) {
      clearInterval(ytuWatch);
      if (s && s.connect_state === "connected") {
        toast(`Connected to ${s.connected_title || "YouTube"}.`);
        if ($("player").classList.contains("seo-on")) renderUploadBox();
      }
    }
  }, 2000);
}

async function connectYouTube() {
  $("ytuMsg").innerHTML = "";
  try {
    ytu = await api("/api/youtube/connect", json("POST", {}));
    paintYtu();
    toast("Finish signing in in your browser.");
    watchConnect();
  } catch (e) {
    $("ytuMsg").innerHTML = `<div class="err">${esc(e.message)}</div>`;
    toast(e.message, true);
  }
}
$("ytuConnect").onclick = connectYouTube;

// One channel by its account id, or every channel with none.
function disconnectYouTube(account) {
  const a = account ? ytAccounts().find((x) => x.id === account) : null;
  ask(a ? `Disconnect ${ytName(a)}?` : "Disconnect every channel?",
      "ClipMint gives its upload permission back to Google. Videos already uploaded stay "
      + "exactly where they are.",
      async () => {
        try {
          ytu = await api("/api/youtube/disconnect", json("POST", { account: account || "" }));
          if (ytPicked === account) ytPicked = "";
          $("ytuMsg").innerHTML = "";
          paintYtu();
          toast(a ? `${ytName(a)} disconnected.` : "YouTube disconnected.");
          if ($("player").classList.contains("seo-on")) renderUploadBox();
        } catch (e) {
          toast(e.message, true);
        }
      });
}
$("ytuDisconnect").onclick = () => disconnectYouTube("");

async function saveYtuClient(text) {
  $("ytuMsg").innerHTML = "";
  try {
    ytu = await api("/api/youtube/client", json("POST", { client: text }));
    $("ytuClient").value = "";
    paintYtu();
    $("ytuMsg").innerHTML = `<div class="ok-box">${esc(I18N.t(
      text ? "Saved. Now press Connect YouTube." : "Back to the built-in client."))}</div>`;
  } catch (e) {
    $("ytuMsg").innerHTML = `<div class="err">${esc(e.message)}</div>`;
  }
}
$("ytuClientSave").onclick = () => {
  const text = $("ytuClient").value.trim();
  if (!text) { $("ytuMsg").innerHTML = `<div class="err">Paste the client JSON first.</div>`; return; }
  saveYtuClient(text);
};
$("ytuClientClear").onclick = () => saveYtuClient("");

// ---- the Upload box, under the YouTube boxes in Boost

const YU_PREF = "clipmint.ytupload";
const ytUploads = {};          // "job/file" -> upload id, while one is running

function yuPrefs() {
  try { return JSON.parse(localStorage.getItem(YU_PREF) || "{}") || {}; }
  catch (_) { return {}; }
}
function yuRemember(p) {
  try { localStorage.setItem(YU_PREF, JSON.stringify(p)); } catch (_) { /* a nicety */ }
}

// The next whole hour at least half an hour away, as a datetime-local value.
function yuDefaultWhen() {
  const d = new Date(Date.now() + 30 * 60 * 1000);
  d.setMinutes(0, 0, 0);
  d.setHours(d.getHours() + 1);
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function uploadBox() {
  return `<div class="yu-box" id="yuBox"></div>`;
}

function renderUploadBox() {
  const box = $("yuBox");
  const c = clips[cur];
  if (!box || !c) return;
  const s = ytu;
  const prefs = yuPrefs();
  const key = `${jobOf(c)}/${c.file}`;
  const done = c.youtube;

  const head = `<h4><svg><use href="#i-yt"/></svg>${esc(I18N.t("Post it to your channel"))}</h4>`;

  if (!s || !s.connected) {
    box.innerHTML = head + `
      <p class="seo-why">${esc(I18N.t(
        "Connect your channel once and clips go straight to YouTube with these words, now or on a schedule."))}</p>
      ${s && s.client ? `<div class="warn-box" style="margin-bottom:12px">${esc(unverifiedNote(s))}</div>` : ""}
      <button class="btn yt" id="yuConnect"><svg><use href="#i-yt"/></svg><span>${esc(I18N.t("Connect YouTube"))}</span></button>
      <div id="yuMsg"></div>`;
    $("yuConnect").onclick = async () => {
      if (!s || !s.client) { openDrawer(); return; }
      await connectYouTube();
    };
    return;
  }

  const when = done && done.publish_at ? new Date(done.publish_at) : null;
  // Which channel it went to, with that channel's picture when it is still connected.
  const doneOn = done && (ytAccounts().find((a) => a.channel_id && a.channel_id === done.channel_id)
                          || (done.channel_title ? { channel_title: done.channel_title, id: done.channel_id } : null));
  const doneLine = done ? `
    <div class="yu-done">
      ${doneOn ? `<span class="yu-done-chan">${ytAvatar(doneOn, "sm")}<b>${esc(ytName(doneOn))}</b></span>` : ""}
      <span class="seo-why" style="margin:0">${esc(
        done.kept_private ? I18N.t("Uploaded, but YouTube kept it private.")
        : when ? `${I18N.t("Scheduled for")} ${when.toLocaleString()}.`
        : `${I18N.t("On YouTube")} (${I18N.t(done.privacy || "public")}).`)}</span>
      <button class="qbtn" data-yuopen="studio">${esc(I18N.t("Open in Studio"))}</button>
      <button class="qbtn" data-yuopen="watch">${esc(I18N.t("Watch"))}</button>
    </div>` : "";

  const cats = (s.categories || []).map(([id, name]) =>
    `<option value="${esc(id)}">${esc(I18N.t(name))}</option>`).join("");

  const picked = ytPickedAccount();
  box.innerHTML = head + doneLine + `
    <div class="fld"><span>${esc(I18N.t(ytAccounts().length > 1 ? "Channel — pick where it goes" : "Channel"))}</span>
      ${ytPicker("yuAcct", picked && picked.id)}</div>
    <p class="seo-why">${esc(I18N.t(
      "Goes up with the title, description and tags above, exactly as they are in the boxes."))}</p>
    <label class="fld"><span>${esc(I18N.t("Who can see it"))}</span>
      <select id="yuPrivacy">
        <option value="public">${esc(I18N.t("Public — now"))}</option>
        <option value="schedule">${esc(I18N.t("Scheduled — goes public at a time you pick"))}</option>
        <option value="unlisted">${esc(I18N.t("Unlisted — only people with the link"))}</option>
        <option value="private">${esc(I18N.t("Private — only you"))}</option>
      </select></label>
    <label class="fld" id="yuWhenFld" hidden><span>${esc(I18N.t("Goes public at (your time)"))}</span>
      <input type="datetime-local" id="yuWhen"></label>
    <label class="fld"><span>${esc(I18N.t("Category"))}</span><select id="yuCat">${cats}</select></label>
    <label class="check"><input type="checkbox" id="yuKids"><span>${esc(I18N.t(
      "Made for kids — YouTube's legal question, answer it honestly"))}</span></label>
    <p class="sf-hint" style="margin:-4px 0 12px">${esc(I18N.t(
      "Only upload what you have the rights to. A clip of someone else's video can get a copyright strike."))}</p>
    <button class="btn yt" id="yuGo"><svg><use href="#i-yt"/></svg><span id="yuGoLabel"></span></button>
    <div class="yu-prog" id="yuProg" hidden><div class="bar"><i id="yuBar"></i></div><p id="yuProgText"></p></div>
    <div id="yuMsg"></div>`;

  $("yuPrivacy").value = prefs.privacy || "public";
  $("yuCat").value = (s.categories || []).some(([id]) => id === prefs.category)
    ? prefs.category : "22";
  $("yuKids").checked = !!prefs.kids;
  $("yuWhen").value = yuDefaultWhen();
  const syncWhen = () => { $("yuWhenFld").hidden = $("yuPrivacy").value !== "schedule"; };
  $("yuPrivacy").onchange = syncWhen;
  syncWhen();

  // The button names the channel, so the last thing read before pressing it
  // is where the clip is going.
  const syncGo = () => {
    const a = ytAccount(ytPickerValue("yuAcct"));
    const verb = $("yuPrivacy").value === "schedule" ? "Schedule on" : done ? "Upload again to" : "Upload to";
    $("yuGoLabel").textContent = `${I18N.t(verb)} ${ytName(a)}`;
  };
  box.querySelectorAll('input[name="yuAcct"]').forEach((r) => {
    r.onchange = () => { ytPicked = r.value; syncGo(); };
  });
  $("yuPrivacy").addEventListener("change", syncGo);
  syncGo();

  box.querySelectorAll("[data-yuopen]").forEach((b) => {
    b.onclick = () => api("/api/youtube/open",
      json("POST", { video_id: done.video_id, where: b.dataset.yuopen })).catch((e) => toast(e.message, true));
  });

  $("yuGo").onclick = () => startYouTubeUpload(c);

  if (ytUploads[key]) followUpload(key, ytUploads[key]);
}

// True when the title in the box is still the one written from the clip's own
// first spoken line because the model never wrote one. Those went to YouTube
// as "Holy shit | Dying Light" and reached nobody, so they are not uploaded
// without a person having changed them.
function unwrittenTitle(c, title) {
  return !!(c && c.seo && c.seo.generated === false
            && (title || "").trim() === (c.seo.title || "").trim());
}

async function startYouTubeUpload(c) {
  if (unwrittenTitle(c, $("sfTitle").value)) {
    $("yuMsg").innerHTML = `<div class="err">${esc(I18N.t(
      "This title is just the clip's first spoken line - the model never wrote one. Hit Rewrite, or write your own, then upload."))}</div>`;
    return;
  }
  const privacy = $("yuPrivacy").value;
  let publishAt = null;
  if (privacy === "schedule") {
    const v = $("yuWhen").value;
    const t = v ? new Date(v) : null;
    if (!t || isNaN(t)) { $("yuMsg").innerHTML = `<div class="err">Pick when it should go public.</div>`; return; }
    publishAt = t.toISOString();
  }
  const prefs = { privacy, category: $("yuCat").value, kids: $("yuKids").checked };
  yuRemember(prefs);
  const account = ytPickerValue("yuAcct");
  ytPicked = account;

  const key = `${jobOf(c)}/${c.file}`;
  $("yuMsg").innerHTML = "";
  $("yuGo").disabled = true;
  try {
    const st = await api(
      `/api/jobs/${encodeURIComponent(jobOf(c))}/clips/${encodeURIComponent(c.file)}/youtube`,
      json("POST", {
        title: $("sfTitle").value,
        description: $("sfDesc").value,
        tags: $("sfTags").value,
        privacy: privacy === "schedule" ? "private" : privacy,
        publish_at: publishAt,
        made_for_kids: prefs.kids,
        category: prefs.category,
        account,
      }));
    ytUploads[key] = st.id;
    followUpload(key, st.id);
  } catch (e) {
    $("yuGo").disabled = false;
    $("yuMsg").innerHTML = `<div class="err">${esc(e.message)}</div>`;
  }
}

// One watcher per upload. It keeps going when the panel closes or another clip
// opens, and only paints the box while that box is showing its clip.
const yuFollowing = new Set();
function followUpload(key, id) {
  const showing = () => {
    const c = clips[cur];
    return c && `${jobOf(c)}/${c.file}` === key && $("yuBox") ? c : null;
  };
  const paint = (st) => {
    if (!showing()) return;
    const pct = st.size ? Math.floor((st.sent / st.size) * 100) : 0;
    $("yuGo").disabled = true;
    $("yuProg").hidden = false;
    $("yuBar").style.transform = `scaleX(${st.size ? st.sent / st.size : 0})`;
    const label = st.state === "checking" ? "Checking what YouTube did with it…"
      : st.state === "uploading" ? `${I18N.t("Uploading")} ${pct}%`
      : "Starting the upload…";
    $("yuProgText").textContent = st.note || I18N.t(label);
  };
  if (yuFollowing.has(id)) return;
  yuFollowing.add(id);

  const tick = async () => {
    let st;
    try { st = await api(`/api/youtube/uploads/${encodeURIComponent(id)}`); }
    catch (_) { yuFollowing.delete(id); delete ytUploads[key]; return; }

    if (st.state === "done" || st.state === "error") {
      yuFollowing.delete(id);
      delete ytUploads[key];
      if (st.state === "done") {
        const r = st.result;
        const i = clips.findIndex((x) => `${jobOf(x)}/${x.file}` === key);
        if (i >= 0) clips[i].youtube = r;
        const where = r.channel_title ? ` to ${r.channel_title}` : "";
        toast(r.kept_private ? "Uploaded, but YouTube kept it private."
              : r.publish_at ? `Scheduled${where}.` : `Uploaded${where}.`, r.kept_private);
        if (showing()) {
          renderUploadBox();
          if (r.kept_private) {
            $("yuMsg").innerHTML = `<div class="warn-box">${esc(I18N.t(
              "YouTube locks uploads from a Google project that hasn't passed its API audit to private, and drops any schedule. You can make it public in Studio. The setup guide explains the audit."))}</div>`;
          }
        }
      } else {
        toast(st.error, true);
        if (showing()) {
          $("yuProg").hidden = true;
          $("yuGo").disabled = false;
          $("yuMsg").innerHTML = `<div class="err">${esc(st.error)}</div>`;
        }
        if (st.reconnect) loadYtu();
      }
      return;
    }
    paint(st);
    setTimeout(tick, 1000);
  };
  tick();
}

// ---- Upload all: a whole run, reviewed first, then queued one by one
//
// Every clip is listed with the words it will go up with, and nothing is sent
// until the button is pressed. That review is the point, not a formality:
// YouTube's API policies ask that uploads be the person's own specific choice,
// with their say over what gets published (III.C.3, III.I.2).

let bulk = null;        // { runId, rows: [{key, job, file, i, ...}], running, ids }

function clipKey(c) { return `${jobOf(c)}/${c.file}`; }

function bulkRows() { return bulk ? bulk.rows : []; }

// The chosen publish time for the n-th ticked clip, or null when not scheduling.
function bulkWhen(n) {
  if ($("bkPrivacy").value !== "schedule") return null;
  const first = new Date($("bkWhen").value);
  if (isNaN(first)) return null;
  return new Date(first.getTime() + n * (+$("bkGap").value) * 3600 * 1000);
}

function bulkWhenText(d) {
  return d.toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short",
                                       hour: "numeric", minute: "2-digit" });
}

function paintBulkPlan() {
  const scheduling = $("bkPrivacy").value === "schedule";
  $("bkWhenFld").hidden = !scheduling;
  $("bkGapFld").hidden = !scheduling;
  let n = 0;
  for (const r of bulkRows()) {
    const row = $("bkList").querySelector(`[data-bk="${r.idx}"]`);
    if (!row) continue;
    const on = row.querySelector("input[type=checkbox]").checked;
    row.classList.toggle("off", !on);
    const when = row.querySelector(".bk-when");
    if (on && scheduling) {
      const d = bulkWhen(n);
      when.textContent = d ? bulkWhenText(d) : "";
    } else {
      when.textContent = "";
    }
    if (on) n++;
  }
  if (!bulk.running) {
    const to = ytName(ytAccount(ytPickerValue("bkAcct")));
    $("bkGoLabel").textContent = n === 1 ? `Upload 1 clip to ${to}` : `Upload ${n} clips to ${to}`;
    $("bkGo").disabled = n === 0;
  }
}

async function openBulk(runId) {
  if (bulk && bulk.running) {
    $("bulk").classList.remove("hidden");
    return;
  }
  const run = runs.find((r) => r.id === runId);
  if (!run) return;
  if (!ytu) await loadYtu();
  if (!ytu || !ytu.connected) {
    toast("Connect your YouTube channel first — Settings, Post to your channel.", true);
    openDrawer();
    setTimeout(() => {
      const h = $("ytuInfo");
      if (h) h.closest(".d-sec").scrollIntoView({ block: "start", behavior: "smooth" });
    }, 300);
    return;
  }

  const prefs = yuPrefs();
  bulk = {
    runId, running: false, ids: {},
    rows: run.clips.map((c, idx) => ({
      idx, key: clipKey(c), job: jobOf(c), file: c.file, i: c._i,
      title: (c.seo && c.seo.title) || c.title || "",
      description: (c.seo && c.seo.description) || "",
      tags: ((c.seo && c.seo.tags) || []).join(", "),
      hasSeo: !!c.seo, done: c.youtube || null, rank: c.rank || c.index || idx + 1,
      unwritten: !!(c.seo && c.seo.generated === false), clip: c,
      url: c.url,
    })),
  };

  // The channel goes first and stays in view: twenty clips scheduled onto the
  // wrong channel is the mistake this dialog most needs to prevent.
  const paintBkChannel = () => {
    const a = ytAccount(ytPickerValue("bkAcct"));
    $("bkSub").textContent = `${run.source_title || "Clips from an earlier run"} · `
      + `${I18N.t("going to")} ${ytName(a)}`;
  };
  $("bkChannel").innerHTML = ytPicker("bkAcct", (ytPickedAccount() || {}).id);
  $("bkChannel").querySelectorAll('input[name="bkAcct"]').forEach((r) => {
    r.onchange = () => { ytPicked = r.value; paintBkChannel(); paintBulkPlan(); };
  });
  paintBkChannel();
  $("bkCat").innerHTML = (ytu.categories || []).map(([id, name]) =>
    `<option value="${esc(id)}">${esc(I18N.t(name))}</option>`).join("");
  $("bkCat").value = (ytu.categories || []).some(([id]) => id === prefs.category)
    ? prefs.category : "20";
  $("bkKids").checked = !!prefs.kids;
  $("bkPrivacy").value = "schedule";
  $("bkGap").value = "24";
  $("bkWhen").value = yuDefaultWhen();
  $("bkMsg").innerHTML = "";
  // A finished batch leaves this button saying "Close"; a fresh one starts
  // with something to cancel again.
  $("bkCancel").textContent = I18N.t("Cancel");
  [$("bkPrivacy"), $("bkWhen"), $("bkGap"), $("bkCat"), $("bkKids")].forEach((el) => {
    el.disabled = false;
  });
  $("bkChannel").querySelectorAll("input").forEach((el) => { el.disabled = false; });

  $("bkList").innerHTML = bulk.rows.map((r) => `
    <div class="bk-row" data-bk="${r.idx}">
      <input type="checkbox" ${r.done || r.unwritten ? "" : "checked"} aria-label="Include this clip">
      <video class="bk-thumb" src="${esc(r.url)}#t=0.5" preload="metadata" muted playsinline></video>
      <div class="bk-fields">
        <div class="bk-top"><b>#${esc(r.rank)}</b><span class="bk-when"></span>
          <span class="bk-count"></span><span class="bk-state"></span></div>
        <input type="text" class="bk-title" spellcheck="false" aria-label="Title">
        <details>
          <summary>Description and tags</summary>
          <textarea class="bk-desc" rows="4" spellcheck="false" aria-label="Description"></textarea>
          <textarea class="bk-tags" rows="2" spellcheck="false" aria-label="Tags, comma-separated"></textarea>
        </details>
        ${r.done ? `<p class="bk-note">Already on YouTube — ticking it uploads it again.</p>` : ""}
        ${!r.hasSeo ? `<p class="bk-note">No title written for this one yet. Check it, or use Rewrite titles first.</p>` : ""}
        ${r.unwritten ? `<p class="bk-note">${esc(I18N.t("This title is just the clip's first spoken line - the model never wrote one. Rewrite titles first, or write your own."))}</p>` : ""}
        <div class="bar bk-bar" hidden><i></i></div>
      </div>
    </div>`).join("");

  // Filled as values, not markup, so a quote in a title can't break the page.
  for (const r of bulk.rows) {
    const row = $("bkList").querySelector(`[data-bk="${r.idx}"]`);
    const title = row.querySelector(".bk-title");
    title.value = r.title;
    row.querySelector(".bk-desc").value = r.description;
    row.querySelector(".bk-tags").value = r.tags;
    const count = row.querySelector(".bk-count");
    const paint = () => {
      count.textContent = `${title.value.trim().length}/100`;
      count.classList.toggle("over", title.value.trim().length > 100 || !title.value.trim());
    };
    title.addEventListener("input", paint);
    paint();
    row.querySelector("input[type=checkbox]").onchange = paintBulkPlan;
  }

  paintBulkPlan();
  $("bulk").classList.remove("hidden");
}

["bkPrivacy", "bkWhen", "bkGap"].forEach((id) => $(id).addEventListener("change", paintBulkPlan));

function closeBulk() {
  $("bulk").classList.add("hidden");
  if (bulk && !bulk.running) {
    // Keep the edits on screen from being mistaken for saved ones next time.
    $("bkList").querySelectorAll("video").forEach((v) => v.removeAttribute("src"));
    bulk = null;
  }
}
$("bkClose").onclick = closeBulk;
$("bkCancel").onclick = closeBulk;
$("bulk").addEventListener("click", (e) => { if (e.target === $("bulk")) closeBulk(); });
$("bulk").addEventListener("keydown", (e) => { if (e.key === "Escape") closeBulk(); });

function bulkState(r, text, kind) {
  const row = $("bkList").querySelector(`[data-bk="${r.idx}"]`);
  if (!row) return;
  const st = row.querySelector(".bk-state");
  st.textContent = text;
  st.className = "bk-state" + (kind ? ` ${kind}` : "");
}

$("bkGo").onclick = async () => {
  if (!bulk || bulk.running) return;
  const privacy = $("bkPrivacy").value;
  if (privacy === "schedule") {
    const first = bulkWhen(0);
    if (!first || first.getTime() < Date.now() + 10 * 60 * 1000) {
      $("bkMsg").innerHTML = `<div class="err">Pick a first publish time at least 10 minutes from now.</div>`;
      return;
    }
  }

  const chosen = [];
  for (const r of bulk.rows) {
    const row = $("bkList").querySelector(`[data-bk="${r.idx}"]`);
    if (!row.querySelector("input[type=checkbox]").checked) continue;
    const title = row.querySelector(".bk-title").value.trim();
    if (!title || title.length > 100) {
      $("bkMsg").innerHTML = `<div class="err">Clip #${esc(r.rank)} needs a title of 1 to 100 characters.</div>`;
      row.querySelector(".bk-title").focus();
      return;
    }
    if (r.unwritten && unwrittenTitle(r.clip, title)) {
      $("bkMsg").innerHTML = `<div class="err">${esc(I18N.t("Clip"))} #${esc(r.rank)}: ${esc(I18N.t(
        "This title is just the clip's first spoken line - the model never wrote one. Rewrite titles first, or write your own."))}</div>`;
      row.querySelector(".bk-title").focus();
      return;
    }
    chosen.push({ r, row, title,
                  description: row.querySelector(".bk-desc").value,
                  tags: row.querySelector(".bk-tags").value });
  }
  if (!chosen.length) return;

  const kids = $("bkKids").checked;
  const category = $("bkCat").value;
  const account = ytPickerValue("bkAcct");
  ytPicked = account;
  yuRemember({ ...yuPrefs(), category, kids });

  bulk.running = true;
  $("bkMsg").innerHTML = "";
  $("bkGo").disabled = true;
  $("bkGoLabel").textContent = "Uploading…";
  $("bkCancel").textContent = "Close";
  [$("bkPrivacy"), $("bkWhen"), $("bkGap"), $("bkCat"), $("bkKids")].forEach((el) => { el.disabled = true; });
  $("bkChannel").querySelectorAll("input").forEach((el) => { el.disabled = true; });
  $("bkList").querySelectorAll("input, textarea").forEach((el) => { el.disabled = true; });

  // Queue them in order. Each one's words are saved to the clip first when
  // they changed, since saving a title renames the file the upload reads.
  let n = 0;
  for (const item of chosen) {
    const { r } = item;
    const when = bulkWhen(n++);
    try {
      if (!r.hasSeo || item.title !== r.title || item.description !== r.description
          || item.tags !== r.tags) {
        bulkState(r, "Saving…");
        const d = await api(
          `/api/jobs/${encodeURIComponent(r.job)}/clips/${encodeURIComponent(r.file)}/seo`,
          json("PUT", { title: item.title, description: item.description, tags: item.tags }));
        const c = clips.find((x) => clipKey(x) === r.key);
        if (c) Object.assign(c, { seo: d.seo, file: d.file, url: d.url });
        if (d.file) { r.file = d.file; r.key = `${r.job}/${d.file}`; }
      }
      const st = await api(
        `/api/jobs/${encodeURIComponent(r.job)}/clips/${encodeURIComponent(r.file)}/youtube`,
        json("POST", {
          title: item.title, description: item.description, tags: item.tags,
          privacy: privacy === "schedule" ? "private" : privacy,
          publish_at: when ? when.toISOString() : null,
          made_for_kids: kids, category, account,
        }));
      bulk.ids[r.idx] = st.id;
      ytUploads[r.key] = st.id;       // so an open Boost panel follows it too
      bulkState(r, "Waiting its turn");
    } catch (e) {
      bulkState(r, e.message, "bad");
      if (/isn't connected|Connect it|connect it again/i.test(e.message)) {
        $("bkMsg").innerHTML = `<div class="err">${esc(e.message)}</div>`;
        break;
      }
    }
  }
  followBulk();
};

async function followBulk() {
  if (!bulk) return;
  const b = bulk;
  const pending = b.rows.filter((r) => b.ids[r.idx]);
  if (!pending.length) {
    b.running = false;
    $("bkGoLabel").textContent = "Nothing was queued";
    return;
  }

  let open = pending.length, uploaded = 0, kept = 0, failed = 0;
  const finished = new Set();
  while (open > 0) {
    for (const r of pending) {
      if (finished.has(r.idx)) continue;
      let st;
      try { st = await api(`/api/youtube/uploads/${encodeURIComponent(b.ids[r.idx])}`); }
      catch (_) { finished.add(r.idx); open--; failed++; bulkState(r, "Lost track of this upload", "bad"); continue; }

      const row = $("bkList").querySelector(`[data-bk="${r.idx}"]`);
      const bar = row && row.querySelector(".bk-bar");
      if (st.state === "done") {
        finished.add(r.idx); open--; delete ytUploads[r.key];
        const res = st.result;
        const c = clips.find((x) => clipKey(x) === r.key);
        if (c) c.youtube = res;
        if (bar) bar.hidden = true;
        if (res.kept_private) { kept++; bulkState(r, "Uploaded — YouTube kept it private", "warn"); }
        else {
          uploaded++;
          bulkState(r, res.publish_at ? `Scheduled · ${bulkWhenText(new Date(res.publish_at))}`
                                      : `On YouTube · ${res.privacy}`, "ok");
        }
      } else if (st.state === "error") {
        finished.add(r.idx); open--; failed++; delete ytUploads[r.key];
        if (bar) bar.hidden = true;
        bulkState(r, st.error, "bad");
      } else if (st.state === "queued") {
        bulkState(r, st.ahead ? `Waiting — ${st.ahead} ahead` : "Next up");
      } else {
        const pct = st.size ? Math.floor((st.sent / st.size) * 100) : 0;
        if (bar) { bar.hidden = false; bar.firstElementChild.style.transform = `scaleX(${pct / 100})`; }
        bulkState(r, st.state === "checking" ? "Checking…" : `Uploading ${pct}%`);
      }
    }
    if (open > 0) await new Promise((res) => setTimeout(res, 1500));
  }

  b.running = false;
  renderClips();
  const parts = [];
  if (uploaded) parts.push(`${uploaded} uploaded`);
  if (kept) parts.push(`${kept} kept private by YouTube`);
  if (failed) parts.push(`${failed} failed`);
  toast(`YouTube: ${parts.join(", ")}.`, failed > 0 || kept > 0);
  if (bulk === b) {
    $("bkGoLabel").textContent = failed ? "Finished — see the list" : "All done";
    if (kept) {
      $("bkMsg").innerHTML = `<div class="warn-box">${esc(I18N.t(
        "YouTube locks uploads from a Google project that hasn't passed its API audit to private, and drops any schedule. You can make them public in Studio."))}</div>`;
    }
  }
}

// ---------------------------------------------------------------- locations

let locations = null;

async function loadLocations() {
  try {
    locations = await api("/api/locations");
    if (!$("locPath").value) $("locPath").value = locations.root;
  } catch (_) { /* the drawer still works without it */ }
}

$("locSave").onclick = async () => {
  const path = $("locPath").value.trim();
  if (!path) { $("locMsg").innerHTML = `<div class="err">Enter a folder first.</div>`; return; }
  $("locSave").disabled = true;
  try {
    locations = await api("/api/locations", json("POST", { path }));
    $("locPath").value = locations.root;
    $("locMsg").innerHTML = `<div class="ok-box">Saved. New clips land in ${esc(locations.shorts)}</div>`;
  } catch (e) {
    $("locMsg").innerHTML = `<div class="err">${esc(e.message)}</div>`;
  } finally {
    $("locSave").disabled = false;
  }
};

let cleanup = null;

function humanBytes(n) {
  if (!n) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let i = 0, v = n;
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
  return `${i === 0 ? v : v.toFixed(v < 10 ? 1 : 0)} ${units[i]}`;
}

async function loadCleanup() {
  const info = $("cleanInfo"), btn = $("cleanBtn");
  try {
    cleanup = await api("/api/cleanup");
  } catch (_) {
    info.innerHTML = `<div><span>Couldn't check the folder</span></div>`;
    btn.disabled = true;
    return;
  }
  if (!cleanup.count) {
    info.innerHTML = `<div><span>Nothing to clear</span><b>0 B</b></div>`;
    btn.disabled = true;
    return;
  }
  const partials = cleanup.items.filter(i => i.kind === "partial").length;
  const broll = cleanup.items.filter(i => i.kind === "broll").length;
  const sources = cleanup.count - partials - broll;
  const rows = [`<div><span>Source videos</span><b>${sources}</b></div>`];
  if (partials) rows.push(`<div><span>Unfinished downloads</span><b>${partials}</b></div>`);
  if (broll) rows.push(`<div><span>B-roll footage</span><b>${broll}</b></div>`);
  rows.push(`<div><span>Frees up</span><b>${humanBytes(cleanup.bytes)}</b></div>`);
  info.innerHTML = rows.join("");
  btn.disabled = false;
}

$("cleanBtn").onclick = () => {
  if (!cleanup || !cleanup.count) return;
  ask(
    "Clear space?",
    `${cleanup.count} file${cleanup.count === 1 ? "" : "s"} will be deleted, freeing ${humanBytes(cleanup.bytes)}. `
      + `Your clips stay where they are. Making more shorts from the same video will download it again.`,
    async () => {
      $("cleanBtn").disabled = true;
      $("cleanMsg").innerHTML = "";
      try {
        const r = await api("/api/cleanup", json("POST", {}));
        toast(`Freed ${humanBytes(r.freed)}`);
        if (r.failed.length) {
          $("cleanMsg").innerHTML = `<div class="err">${esc(r.failed.join("; "))}</div>`;
        }
      } catch (e) {
        $("cleanMsg").innerHTML = `<div class="err">${esc(e.message)}</div>`;
      } finally {
        await loadCleanup();
      }
    }
  );
};

async function openFolder(path) {
  try {
    if (!locations) await loadLocations();
    await api("/api/reveal",
              json("POST", { path: typeof path === "string" && path ? path : locations.shorts }));
  } catch (e) {
    toast(e.message, true);
  }
}
$("folderBtn").onclick = () => openFolder();
$("folderBtn2").onclick = () => openFolder();
$("gFolder").onclick = () => openFolder();

async function openYouTubeUpload() {
  try {
    await api("/api/open-upload", json("POST", {}));
    toast("YouTube's upload page is open in your browser.");
  } catch (e) {
    toast(e.message, true);
  }
}
$("uploadBtn").onclick = openYouTubeUpload;
$("gUpload").onclick = openYouTubeUpload;

// The author's own links. Opened by name through the same allowlist as the
// upload page -- the page never hands the server a URL to launch.
async function openExternal(what) {
  try {
    await api(`/api/open-upload?what=${encodeURIComponent(what)}`, json("POST", {}));
  } catch (e) {
    toast(e.message, true);
  }
}
$("creditSite").onclick = (e) => { e.preventDefault(); openExternal("site"); };
$("creditYt").onclick = (e) => { e.preventDefault(); openExternal("author-youtube"); };
$("creditGh").onclick = (e) => { e.preventDefault(); openExternal("author-github"); };
$("creditLi").onclick = (e) => { e.preventDefault(); openExternal("author-linkedin"); };
$("creditDc").onclick = (e) => { e.preventDefault(); openExternal("author-discord"); };
$("creditDonate").onclick = (e) => { e.preventDefault(); openExternal("donate"); };

// ---------------------------------------------------------------- festive
//
// A greeting on the launch card for a festival, on its dates only, by the
// user's own clock. Dated by year because Diwali moves every year: a rule like
// "early November" would be wrong more often than right. Diwali 2026 is the
// 8th, so it runs the eve and the day. ?festive=diwali shows it on any date,
// for screenshots.

const FESTIVE = { diwali: ["2026-11-07", "2026-11-08"] };

function festiveToday() {
  try {
    const f = new URLSearchParams(location.search).get("festive");
    if (f && FESTIVE[f]) return f;
  } catch (_) { /* fall through to the date */ }
  const d = new Date();
  const ymd = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  return Object.keys(FESTIVE).find((k) => FESTIVE[k].includes(ymd)) || null;
}

// A clay lamp: glow, flame, bowl. One gradient set is shared by every lamp.
const DIYA_SVG = `<svg viewBox="0 0 40 40">
  <circle class="wf-glow" cx="20" cy="14" r="13" fill="url(#wfGlow)"/>
  <g class="wf-flame">
    <path d="M20 2.5C24.5 9.5 26 14 20 21 14 14 15.5 9.5 20 2.5Z" fill="url(#wfFlame)"/>
    <path d="M20 10.5c2 3 2.4 6 0 9.5-2.4-3.5-2-6.5 0-9.5Z" fill="#fff6cf"/>
  </g>
  <path d="M19.4 19.5h1.2v3.4h-1.2z" fill="#3a2410"/>
  <path d="M4 23h32c-1 8-7.5 12.5-16 12.5S5 31 4 23Z" fill="url(#wfClay)"/>
  <ellipse cx="20" cy="23" rx="16" ry="2.8" fill="#f08a45"/>
  <ellipse cx="20" cy="23.2" rx="12.5" ry="1.6" fill="#7a2f12"/>
  <circle cx="11" cy="29" r="1.3" fill="#ffd27a"/><circle cx="20" cy="31.5" r="1.3" fill="#ffd27a"/><circle cx="29" cy="29" r="1.3" fill="#ffd27a"/>
  <circle cx="15.5" cy="30.6" r=".8" fill="#fff0c2"/><circle cx="24.5" cy="30.6" r=".8" fill="#fff0c2"/>
</svg>`;

const DIYA_DEFS = `<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>
  <radialGradient id="wfGlow"><stop offset="0" stop-color="#ffcc55" stop-opacity=".85"/><stop offset="1" stop-color="#ff8a00" stop-opacity="0"/></radialGradient>
  <linearGradient id="wfFlame" x1="0" y1="1" x2="0" y2="0"><stop offset="0" stop-color="#ff5a00"/><stop offset=".55" stop-color="#ffb300"/><stop offset="1" stop-color="#ffe680"/></linearGradient>
  <linearGradient id="wfClay" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#d2602c"/><stop offset="1" stop-color="#8e3414"/></linearGradient>
</defs></svg>`;

// A marigold toran: four swags of flowers, a mango leaf at each low point.
function drawToran(svg) {
  const W = 460, swags = 4, per = 10, sag = 15;
  const flowers = ["#ff7a00", "#ffb300", "#ff9100", "#ffc83d"];
  let out = `<path d="M0 3H${W}" stroke="#7a4a1a" stroke-width="1.2"/>`;
  for (let s = 0; s < swags; s++) {
    const x0 = (s * W) / swags, x1 = ((s + 1) * W) / swags;
    const xm = (x0 + x1) / 2, ym = 4 + sag;
    out += `<path d="M${xm} ${ym + 3}c5 6 4 11 0 15-4-4-5-9 0-15Z" fill="#2f9e4f"/>`
         + `<path d="M${xm} ${ym + 4}v12" stroke="#1d6b33" stroke-width=".7"/>`;
    for (let i = 0; i <= per; i++) {
      const t = i / per;
      const x = x0 + (x1 - x0) * t;
      const y = 4 + sag * Math.sin(Math.PI * t);
      const c = flowers[(s + i) % flowers.length];
      out += `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="5.4" fill="${c}"/>`
           + `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="2" fill="#c24e00" opacity=".55"/>`;
    }
  }
  svg.innerHTML = out;
}

function setupFestive() {
  const fest = festiveToday();
  if (fest !== "diwali") return;
  const diyas = $("wfDiyas");
  diyas.innerHTML = DIYA_DEFS + Array.from({ length: 5 },
    () => `<span class="wf-diya">${DIYA_SVG}</span>`).join("");
  drawToran($("wfToran"));
  // Sparks start spread out in time, so the first second already has some.
  $("wfSparks").innerHTML = Array.from({ length: 14 }, (_, i) => {
    const left = 6 + Math.random() * 88;
    const dx = Math.round((Math.random() - .5) * 60);
    const dur = (3.2 + Math.random() * 2.4).toFixed(2);
    const delay = (-(i / 14) * 5).toFixed(2);
    return `<i style="left:${left.toFixed(1)}%;--dx:${dx}px;animation-duration:${dur}s;animation-delay:${delay}s"></i>`;
  }).join("");
  $("wFest").classList.remove("hidden");
  $("wfToran").classList.remove("hidden");
  $("welcome").classList.add("fest");
}
setupFestive();

// ---------------------------------------------------------------- welcome
//
// Shown at every launch. Nothing is remembered between launches: the app
// introduces itself once per session, and the sidebar credit opens it again.
// A reload is not a launch -- switching profile reloads the page, and the
// card coming back on every switch read as a bug -- so the session keeps a
// note that it has been shown.
// It is a plain overlay rather than a native dialog because the packaged app
// runs inside a WebView2 window -- there is nothing else on screen to be
// modal against, and <dialog>'s own backdrop cannot take the page's blur.

let welcomeReturn = null;   // what to focus once it closes

function openWelcome() {
  const w = $("welcome");
  welcomeReturn = document.activeElement;
  w.hidden = false;
  // Force layout between unhiding and the class, or the transition has no
  // starting point and the card just appears. A rAF would do the same, but a
  // window that is occluded at launch never runs one -- and the failure there
  // is a fully opaque overlay stuck at zero opacity, blocking a page the user
  // can still see through it.
  void w.offsetWidth;
  w.classList.add("on");
  body.classList.add("welcome-on");
  $("wStart").focus();
}

function closeWelcome() {
  const w = $("welcome");
  if (w.hidden) return;
  w.classList.remove("on");
  body.classList.remove("welcome-on");
  // Hide only once it has faded, so the card is not yanked off screen.
  setTimeout(() => { w.hidden = true; }, 280);
  if (welcomeReturn && welcomeReturn.focus) welcomeReturn.focus();
  welcomeReturn = null;
  // The launch-count question waited for this screen to be out of the way.
  checkCount();
}

$("wClose").onclick = closeWelcome;
$("wStart").onclick = closeWelcome;
$("wBack").onclick = closeWelcome;
$("gAbout").onclick = openWelcome;

// Same allowlist as the masthead icons -- the button carries a name, not a URL.
// Any element carrying data-open, not just the launch card's tiles.
document.querySelectorAll("[data-open]").forEach((b) => {
  b.onclick = () => openExternal(b.dataset.open);
});
$("wDonate").onclick = () => openExternal("donate");

// ---------------------------------------------------------------- feedback
//
// Two ways in: a Google Form for anyone, and GitHub's issue chooser for people
// with an account. The app sends nothing itself -- both open in the browser,
// and only when the user picks one.
//
// It asks on its own, too, because almost nobody goes looking for a feedback
// link. The moment is right after a run that made clips, when the user closes
// the player: they have just watched what it made, so the answer is about
// something real. It asks after the 1st, 4th and 10th such runs, and stops for
// good the first time the user picks any way to answer.
//
// The card above the clips is separate, and comes back after every run: a run
// that went wrong is news even from someone who has answered before. Their own
// words go into the form's matching question. A run that failed outright has
// no clips to sit above, so the same card moves under the error instead.
//
// The stars are the shortest path there is: one tap opens the form with that
// rating and this OS already chosen, so the person only has to press Submit.

const FB_KEY = "clipmint.feedback";
const FB_ASK_AT = [1, 4, 10];            // runs that made clips
let feedbackDue = false;

function fbState() {
  try { return JSON.parse(localStorage.getItem(FB_KEY) || "{}") || {}; }
  catch (_) { return {}; }
}
function fbSave(s) {
  try { localStorage.setItem(FB_KEY, JSON.stringify(s)); } catch (_) { /* a nicety */ }
}

function openFeedback(prompted) {
  closeWelcome();
  closeSubscribe();
  $("fbTitle").textContent = I18N.t(prompted ? "How were your clips?" : "Send feedback");
  $("feedback").classList.remove("hidden");
  body.classList.add("confirm-on");
  // Not on a star: a focused star looks already chosen, and Enter would
  // send a 1 nobody meant.
  $("fbClose").focus();
}
function closeFeedback() {
  if ($("feedback").classList.contains("hidden")) return;
  $("feedback").classList.add("hidden");
  body.classList.remove("confirm-on");
}

// Any way of answering counts: the app never learns whether the form was
// submitted, and asking again someone who just tried would be the fastest way
// to lose them.
function feedbackGiven() {
  const s = fbState();
  s.done = true;
  fbSave(s);
  feedbackDue = false;
  closeFeedback();
  showFeedbackStrip();
  toast(I18N.t("Opened in your browser. Thank you!"));
}

async function openFeedbackForm(rating, kind, text) {
  try {
    const d = await api(`/api/open-feedback?rating=${rating || 0}`,
      json("POST", { kind: kind || "", text: text || "" }));
    askHide();
    feedbackGiven();
    // A browser address only holds so much. Nothing they typed is dropped
    // without saying so.
    if (d.shortened) copy(d.text, "Too long to fill in whole. All of it is copied, so you can paste it in.");
  } catch (e) {
    toast(e.message, true);
  }
}

// `hidden` lasts until the next run. Someone who answered on an older version
// has only `done`, which means the same until then.
function showFeedbackStrip() {
  const s = fbState();
  const hidden = s.hidden === undefined ? !!s.done : s.hidden;
  const on = ((s.runs || 0) >= 1 || s.had) && !hidden;
  if ($("fbStrip").parentNode === $("fbHome")) $("fbStrip").classList.toggle("hidden", !on);
}

let askKind = "";
function askPick(kind) {
  askKind = kind;
  $("fbStrip").querySelectorAll("[data-kind]").forEach((b) => {
    b.classList.toggle("on", b.dataset.kind === kind);
    b.setAttribute("aria-pressed", String(b.dataset.kind === kind));
  });
  $("fbWrite").classList.toggle("hidden", !kind);
}
function askPlace(failed) {
  $(failed ? "fbFail" : "fbHome").appendChild($("fbStrip"));
  $("fbStrip").classList.toggle("failed", failed);
  $("fbAskTitle").textContent = I18N.t(failed ? "This run went wrong. Tell me about it?" : "How did these come out?");
  $("fbAskSub").textContent = I18N.t(failed
    ? "The error is filled in below. Add what you were doing, and change anything you like."
    : "Did anything crash, look off or annoy you? Got an idea? Tell me, I read every one.");
  $("fbText").value = "";
  askPick("");
}
function askHide() {
  const s = fbState();
  s.hidden = true;
  fbSave(s);
  askPlace(false);
  showFeedbackStrip();
}
// The account name in a Windows, Mac or Linux path is nobody's business.
function withoutUserName(text) {
  return String(text || "").replace(/([\\/](?:Users|home)[\\/]+)[^\\/\r\n]+/gi, "$1…");
}
function askAboutFailure(error) {
  askPlace(true);
  $("fbText").value = withoutUserName(error).slice(0, 400);
  askPick("wrong");
  $("fbStrip").classList.remove("hidden");
}

function feedbackHadClips() {
  const s = fbState();
  if (s.had) return;
  s.had = true;
  fbSave(s);
  showFeedbackStrip();
}

// Called once per run that made clips.
function feedbackCountRun() {
  const s = fbState();
  s.runs = (s.runs || 0) + 1;
  if (!s.done && FB_ASK_AT.includes(s.runs)) feedbackDue = true;
  s.hidden = false;       // new clips, new question
  fbSave(s);
  askPlace(false);
  showFeedbackStrip();
  showFollowStrip();
}
// Called when the player closes: the moment to ask, if it is due.
function feedbackMaybeAsk() {
  if (!feedbackDue) return;
  feedbackDue = false;
  if (fbState().done) return;
  setTimeout(() => openFeedback(true), 400);
}

$("gFeedback").onclick = () => { body.classList.remove("drawer-on"); openFeedback(false); };
$("gSupport").onclick = () => { body.classList.remove("drawer-on"); openExternal("donate"); };
$("wFeedback").onclick = () => openFeedback(false);
$("fbClose").onclick = closeFeedback;
$("feedback").addEventListener("click", (e) => { if (e.target === $("feedback")) closeFeedback(); });
$("fbRate").querySelectorAll("[data-rate]").forEach((b) => {
  b.onclick = () => openFeedbackForm(Number(b.dataset.rate));
});
$("fbForm").onclick = () => openFeedbackForm(0);
// The GitHub row opens through the [data-open] handler above; this only
// records the answer and closes the card behind it.
$("feedback").querySelectorAll("[data-open]").forEach((b) => {
  b.addEventListener("click", feedbackGiven);
});
$("fbStrip").querySelectorAll("[data-kind]").forEach((b) => {
  b.onclick = () => {
    askPick(askKind === b.dataset.kind ? "" : b.dataset.kind);
    if (askKind) $("fbText").focus();
  };
});
$("fbSend").onclick = () => openFeedbackForm(0, askKind, $("fbText").value.trim());
$("fbCoffee").onclick = () => openExternal("donate");
$("fbStripX").onclick = askHide;
showFeedbackStrip();

// ---------------------------------------------------------------- follow
//
// Thousands of downloads, a couple of dozen followers: the links lived in the
// masthead, where nobody looks while clips are coming out. This asks in the
// one place people are already happy, above clips they just made, from the
// first run that made clips, so it never greets someone the app has not yet
// worked for. Any follow button ends it for good; the x hides it for a month.
// It never touches the clips or what gets uploaded.

const FOLLOW_KEY = "clipmint.follow";
const FOLLOW_AFTER_RUNS = 1;
const FOLLOW_SNOOZE_MS = 30 * 24 * 3600e3;

function followState() {
  try { return JSON.parse(localStorage.getItem(FOLLOW_KEY) || "{}") || {}; }
  catch (_) { return {}; }
}
function followSave(s) {
  try { localStorage.setItem(FOLLOW_KEY, JSON.stringify(s)); } catch (_) { /* a nicety */ }
}
function showFollowStrip() {
  const s = followState();
  const ran = fbState().runs || 0;
  const on = (ran >= FOLLOW_AFTER_RUNS || fbState().had) && !s.done
    && !(s.snoozed && Date.now() - s.snoozed < FOLLOW_SNOOZE_MS);
  $("followStrip").classList.toggle("hidden", !on);
}
$("followStrip").querySelectorAll("[data-follow]").forEach((b) => {
  b.addEventListener("click", () => {
    const s = followState();
    s.done = true;
    followSave(s);
    showFollowStrip();
    toast(I18N.t("Opened in your browser. Thank you!"));
  });
});
document.querySelectorAll('.w-links [data-open^="author-"]').forEach((b) => {
  if (b.dataset.open === "author-discord") return;
  b.addEventListener("click", () => {
    const s = followState();
    s.done = true;
    followSave(s);
    showFollowStrip();
  });
});
// The strip above is easy to scroll past, so every run that makes clips also
// asks with a card of its own. It stops for good once Subscribe is pressed (the
// app cannot see whether they went through with it, and asking someone who
// just did would only annoy them); "Not now" only waits for the next run. Like
// the strip, it never touches the clips: everything works whatever they pick.

const SUB_KEY = "clipmint.subscribe";

function subState() {
  try { return JSON.parse(localStorage.getItem(SUB_KEY) || "{}") || {}; }
  catch (_) { return {}; }
}
function openSubscribe() {
  if (subState().done) return;
  // Never on top of another card: the feedback one has the moment, this waits.
  if (!$("feedback").classList.contains("hidden") || body.classList.contains("welcome-on")) return;
  $("subscribe").classList.remove("hidden");
  body.classList.add("confirm-on");
  $("subClose").focus();
}
function closeSubscribe() {
  if ($("subscribe").classList.contains("hidden")) return;
  $("subscribe").classList.add("hidden");
  body.classList.remove("confirm-on");
}
$("subGo").onclick = () => {
  openExternal("author-subscribe");
  try { localStorage.setItem(SUB_KEY, JSON.stringify({ done: true })); } catch (_) { /* a nicety */ }
  const f = followState();
  f.done = true;
  followSave(f);
  showFollowStrip();
  closeSubscribe();
  toast(I18N.t("Opened in your browser. Thank you!"));
};
// A coffee is not a subscription, so this leaves both asks as they were.
$("subCoffee").onclick = () => {
  openExternal("donate");
  closeSubscribe();
  toast(I18N.t("Opened in your browser. Thank you!"));
};
$("subClose").onclick = closeSubscribe;
$("subscribe").addEventListener("click", (e) => { if (e.target === $("subscribe")) closeSubscribe(); });

$("followStripX").onclick = () => {
  const s = followState();
  s.snoozed = Date.now();
  followSave(s);
  showFollowStrip();
};
showFollowStrip();

// Copied rather than handed to a mail client: plenty of Windows installs have
// no default mail app, and a mailto: that opens nothing looks like a dead
// button. The clipboard works everywhere and says so.
$("wMail").onclick = () => copy("parthbhadana57@gmail.com", "Email address copied");

// Tab has to come back round inside the card while it is open, or focus walks
// off into a page the user cannot see.
$("welcome").addEventListener("keydown", (e) => {
  if (e.key === "Escape") { closeWelcome(); return; }
  if (e.key !== "Tab") return;
  const stops = $("welcome").querySelectorAll("button");
  const first = stops[0], last = stops[stops.length - 1];
  if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
  else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
});

// ---------------------------------------------------------------- updates
//
// The app is a single .exe people download once, so without this a fix ships
// and never reaches them. The check is one request to GitHub at launch; it
// stays silent unless there is something to say, and silent if it fails --
// an app that cannot reach GitHub is still a working app.
//
// The page never handles a download URL. It asks the server to install "the
// update" and the server resolves which file that is from the repository
// compiled into the build.

let updateState = null;
let updatePoll = null;
let announcedVersion = null;   // the version we have already mentioned
let lastCheckAt = 0;

// Shown from a local endpoint rather than waiting on the update check, so the
// build number is there with no network and is the first thing to hand when
// someone reports a bug.
async function showVersion() {
  try {
    const d = await api("/api/version");
    $("wVer").textContent = "v" + d.version;
    $("gVer").textContent = "Version " + d.version;
    $("topVer").textContent = "v" + d.version;
    $("verMark").textContent = "ClipMint v" + d.version + (d.platform ? " · " + d.platform : "");
  } catch (e) { /* the number is not worth an error */ }
}
showVersion();

function fmtMB(bytes) {
  return bytes ? Math.round(bytes / 1e6) + " MB" : "";
}

function showUpdate(title, sub, { bar = false, actions = true } = {}) {
  $("wUpdate").classList.remove("hidden");
  $("wuTitle").textContent = title;
  $("wuSub").textContent = sub || "";
  $("wuBar").classList.toggle("hidden", !bar);
  $("wuActions").classList.toggle("hidden", !actions);
}

async function checkUpdate(loud) {
  try {
    const d = await api("/api/update/check");
    updateState = d;
    renderVersionRow(d);

    const waiting = d.status === "update";
    $("updateDot").classList.toggle("hidden", !waiting);
    $("gUpdateBadge").classList.toggle("hidden", !waiting);

    // Someone who leaves the app open all day would otherwise only ever learn
    // about a release by restarting. Announced once per version, so a long
    // session does not get nagged every half hour about the same build.
    if (waiting && d.latest && d.latest !== announcedVersion) {
      announcedVersion = d.latest;
      if (!loud) toast(`Version ${d.latest} is out — click the update button to install it.`);
    }

    if (waiting || d.status === "ahead") {
      const ahead = d.status === "ahead";
      const verb = ahead ? "Install" : "Version";
      showUpdate(ahead ? `${verb} ${d.latest}?`
                       : `${verb} ${d.latest} is available`,
                 ahead ? `You are on ${d.current}, which is newer. ${fmtMB(d.size)} download.`
                       : `You have ${d.current}. ${fmtMB(d.size)} download.`);
      $("wuGo").textContent = ahead ? `Go back to ${d.latest}` : "Update now";
      $("wuGo").disabled = !d.can_install;
      if (!d.can_install && d.reason) $("wuSub").textContent = d.reason;
    } else if (d.status === "unavailable" && d.newer) {
      // Only when there is genuinely something newer. This build being ahead
      // of the last release is not news worth a banner.
      showUpdate(`Version ${d.latest} is available`, d.reason);
      $("wuGo").textContent = "Open the releases page";
      $("wuGo").disabled = false;
      $("wuGo").onclick = () => openExternal("releases");
      $("wuNotes").classList.add("hidden");
      if (loud) openWelcome();
    } else if (loud) {
      toast(d.status === "current"
        ? `You are on the latest version (${d.current}).`
        : (d.reason || "Could not check for updates."));
    }
  } catch (e) {
    if (loud) toast(e.message, true);
  }
}

function renderVersionRow(d) {
  const el = $("verInfo");
  if (!el) return;
  const rows = [["Installed", d.current]];
  if (d.latest) rows.push(["Newest release", d.latest]);
  if (d.reason) rows.push(["Note", d.reason]);
  el.innerHTML = rows.map(([k, v]) => `<div><span>${esc(k)}</span><b>${esc(v)}</b></div>`).join("");
}

function stopUpdatePoll() {
  if (updatePoll) { clearInterval(updatePoll); updatePoll = null; }
}

async function pollUpdate() {
  let p;
  try {
    p = await api("/api/update/progress");
  } catch (e) {
    return;                     // a dropped poll is not a failed download
  }
  if (p.state === "downloading") {
    showUpdate("Downloading the update…",
               `${fmtMB(p.done)} of ${fmtMB(p.total)}`, { bar: true, actions: false });
    $("wuFill").style.width = p.percent + "%";
  } else if (p.state === "verifying") {
    showUpdate("Checking the download…", "Making sure it arrived intact.",
               { bar: true, actions: false });
    $("wuFill").style.width = "100%";
  } else if (p.state === "ready") {
    stopUpdatePoll();
    showUpdate("Ready to install",
               "The app will close and reopen on the new version.");
    $("wuGo").disabled = false;
    $("wuGo").textContent = "Restart now";
    $("wuGo").onclick = applyUpdate;
  } else if (p.state === "failed") {
    stopUpdatePoll();
    showUpdate("The update could not be downloaded", p.error || "");
    $("wuGo").disabled = false;
    $("wuGo").textContent = "Try again";
    $("wuGo").onclick = startUpdate;
  }
}

async function startUpdate() {
  $("wuGo").disabled = true;
  try {
    await api("/api/update/install", json("POST", {}));
    showUpdate("Starting the download…", "", { bar: true, actions: false });
    stopUpdatePoll();
    updatePoll = setInterval(pollUpdate, 600);
  } catch (e) {
    $("wuGo").disabled = false;
    showUpdate("The update could not be started", e.message);
  }
}

async function applyUpdate() {
  $("wuGo").disabled = true;
  showUpdate("Restarting…", "The window will close and come back.",
             { bar: false, actions: false });
  try {
    await api("/api/update/apply", json("POST", {}));
  } catch (e) {
    showUpdate("Could not install the update", e.message);
    $("wuGo").disabled = false;
  }
}

$("wuGo").onclick = startUpdate;
$("wuNotes").onclick = () => openExternal("releases");

if ($("verCheck")) {
  $("verCheck").onclick = () => checkUpdate(true);
}

// Asking from the masthead or the sidebar re-checks, then puts the answer
// where the answer lives -- on the launch card, next to the button that acts
// on it -- rather than leaving the user to find it.
async function checkUpdateAndShow() {
  toast("Checking for updates…");
  await checkUpdate(true);
  // "ahead" is the build being newer than the latest release, where the card
  // offers the way back. This used to test for "rollback", a status the
  // updater has never sent, so on such a build the button answered nothing.
  if (updateState && (updateState.status === "update" || updateState.status === "ahead")) {
    openWelcome();
    $("wUpdate").scrollIntoView({ behavior: "smooth", block: "nearest" });
  }
}
$("updateBtn").onclick = checkUpdateAndShow;
$("gUpdate").onclick = checkUpdateAndShow;

function checkUpdateQuietly() {
  // GitHub allows 60 unauthenticated calls an hour and this is one app on one
  // PC, so half-hourly is nowhere near the limit -- but the guard keeps a
  // window that is focused and blurred repeatedly from turning into a stream
  // of requests.
  const now = Date.now();
  if (now - lastCheckAt < 10 * 60 * 1000) return;
  lastCheckAt = now;
  checkUpdate(false);
}

lastCheckAt = Date.now();
checkUpdate(false);

// While the app is open: every half hour, and whenever the window is looked
// at again after being away. A release published at noon reaches someone who
// opened the app at nine without them restarting it.
setInterval(checkUpdateQuietly, 30 * 60 * 1000);
window.addEventListener("focus", checkUpdateQuietly);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) checkUpdateQuietly();
});

// ------------------------------------------------------------- attention
//
// Tell the server whether anyone is actually looking at this, so a run that
// finishes while nobody is raises a desktop notification and one that
// finishes in front of you does not.
//
// Sent as a heartbeat rather than once per change, because the interesting
// case is the window that went away without saying anything — closed, or a
// browser tab shut mid-render. Silence is the signal there, and only a
// heartbeat has any.
function reportAttention() {
  const watching = !document.hidden && document.hasFocus();
  fetch("/api/attention", json("POST", { watching })).catch(() => {});
}

document.addEventListener("visibilitychange", reportAttention);
window.addEventListener("focus", reportAttention);
window.addEventListener("blur", reportAttention);
setInterval(reportAttention, 20 * 1000);
reportAttention();

function welcomeOnLaunch() {
  try {
    if (sessionStorage.getItem("clipmint.welcomed")) return;
    sessionStorage.setItem("clipmint.welcomed", "1");
  } catch (_) { /* no storage: show it, as before */ }
  openWelcome();
}
welcomeOnLaunch();

// ---------------------------------------------------------------- source

// ---------------------------------------------------------------- pause
//
// Rendering is heavy, and a machine that has gone unusable is
// the most common reason someone kills a run half way. Pausing suspends the
// ffmpeg processes rather than waiting for the current clip to finish, so the
// CPU comes back immediately.

let paused = false;

function renderPauseState(on) {
  paused = !!on;
  body.classList.toggle("job-paused", paused);
  $("pauseLabel").textContent = I18N.t(paused ? "Resume" : "Pause");
  $("pauseBtn").querySelector("use")
    .setAttribute("href", paused ? "#i-play" : "#i-pause");
  $("pauseHint").textContent = I18N.t(paused
    ? "Stopped. Your CPU is free — nothing is lost, the run picks up where it left off."
    : "Pause frees the computer right away. To use less of it on every run, choose Light under Processor.");
}

$("pauseBtn").onclick = async () => {
  if (!jobId) return;
  const btn = $("pauseBtn");
  btn.disabled = true;
  try {
    const d = await api(`/api/jobs/${jobId}/${paused ? "resume" : "pause"}`, json("POST", {}));
    renderPauseState(d.paused);
  } catch (e) {
    toast(e.message, true);
  } finally {
    btn.disabled = false;
  }
};

// Stop: end the run now. What it made is kept, and the "didn't finish" bar
// then offers to carry on or to delete it with its files.
$("stopBtn").onclick = () => {
  if (!jobId) return;
  const id = jobId;
  ask("Stop this run?",
      "It ends now. The clips it already made and the download are kept, so you can carry on later — or delete the run and its files.",
      async () => {
        $("stopBtn").disabled = true;
        try {
          await api(`/api/jobs/${encodeURIComponent(id)}/stop`, json("POST", {}));
          toast("Stopping…");
        } catch (e) {
          toast(e.message, true);
        } finally {
          $("stopBtn").disabled = false;
        }
      });
};

// Shut down when done: the server holds the choice for this session of the
// app, and is the one that knows whether a shutdown is counting down now.
function renderPower(d) {
  if (!d) return;
  $("powerOff").checked = !!d.when_done;
  $("powerKeep").classList.toggle("hidden", !d.pending);
  $("powerHint").textContent = d.pending
    ? `Shutting down within ${d.grace} seconds.`
    : d.when_done ? "Saves everything first. You get a one-minute warning." : "";
}

async function loadPower() {
  try { renderPower(await api("/api/power-off")); } catch (e) { /* not fatal */ }
}

$("powerOff").onchange = async () => {
  try {
    renderPower(await api("/api/power-off", json("POST", { on: $("powerOff").checked })));
  } catch (e) {
    toast(e.message, true);
    loadPower();
  }
};

$("powerKeep").onclick = async () => {
  try {
    renderPower(await api("/api/power-off/cancel", json("POST", {})));
    toast("Shutdown cancelled - the computer stays on.");
  } catch (e) {
    toast(e.message, true);
  }
};

loadPower();

let lastLive = false;
let stoppedId = null;
function stopped(s) {
  if (stoppedId === s.id) return;
  stoppedId = s.id;
  if (es) { es.close(); es = null; }
  $("go").disabled = !source;
  $("go").textContent = "Generate shorts";
  $("progress").classList.add("hidden");
  setTimeout(() => loadbar(null), 600);
  toast("Stopped.");
  checkInterrupted();
  loadLibrary();
}

// Delete a whole run and the files it left: clips, folder and the download.
function deleteRun(id, what, after) {
  ask("Delete this run and its files?",
      `${what ? what + ": " : ""}its clips, its folder and the video it downloaded are deleted from this PC. A video you picked from your own files is left alone. This can't be undone.`,
      async () => {
        try {
          const d = await api(`/api/jobs/${encodeURIComponent(id)}`, { method: "DELETE" });
          const mb = Math.round((d.freed_bytes || 0) / 1e6);
          toast(mb ? `Deleted. ${mb >= 1000 ? (mb / 1000).toFixed(1) + " GB" : mb + " MB"} freed.` : "Deleted.");
          if (after) after();
          loadLibrary();
          if (typeof loadCleanup === "function") loadCleanup();
        } catch (e) {
          toast(e.message, true);
        }
      });
}

function setSource(src, name) {
  source = { source: src, name: name || src };
  $("srcName").textContent = source.name;
  $("srcTag").classList.remove("hidden");
  $("go").disabled = false;
  $("go").textContent = "Generate shorts";
  showSrt(null);
}

function clearSource() {
  source = null;
  showSrt(null);
  $("srcTag").classList.add("hidden");
  $("chanWrap").classList.add("hidden");
  $("go").disabled = true;
  $("go").textContent = "Add a source first";
  $("url").value = "";
  $("urlClear").classList.add("hidden");
}

function showErr(msg) {
  $("srcErr").innerHTML = msg ? `<div class="err">${esc(msg)}</div>` : "";
}

async function loadUrl() {
  const url = $("url").value.trim();
  if (!url) return;
  showErr("");
  $("load").disabled = true;
  loadbar(0.4);
  try {
    const d = await api("/api/resolve", json("POST", { url }));
    if (d.type === "video") {
      $("chanWrap").classList.add("hidden");
      setSource(d.source, url);
    } else {
      renderChannel(d.videos);
    }
    $("secCreate").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (e) {
    showErr(e.message);
  } finally {
    $("load").disabled = false;
    loadbar(1);
    setTimeout(() => loadbar(null), 400);
  }
}

function renderChannel(videos) {
  $("chanWrap").classList.remove("hidden");
  $("vids").innerHTML = videos.map((v, i) => `
    <div class="vid" data-i="${i}">
      ${v.thumbnail
        ? `<img src="${esc(v.thumbnail)}" alt="" loading="lazy">`
        : `<div class="vthumb-none"><svg><use href="#i-film"/></svg></div>`}
      <div class="vt">${esc(v.title)}</div>
      <div class="vd">${fmtDur(v.duration)}</div>
    </div>`).join("");

  [...$("vids").children].forEach((el) => {
    el.onclick = () => {
      [...$("vids").children].forEach((o) => o.classList.remove("sel"));
      el.classList.add("sel");
      const v = videos[+el.dataset.i];
      setSource(v.url, v.title);
    };
  });
}

// The subtitles going with the chosen video, or null for the offer to add some.
function showSrt(d) {
  $("srtRow").classList.toggle("hidden", !(source && source.file) || !!d);
  $("srtTag").classList.toggle("hidden", !d);
  $("srtWarn").classList.toggle("hidden", !(d && d.warning));
  $("srtName").textContent = d ? d.name : "";
  $("srtWarn").textContent = d && d.warning ? I18N.t(d.warning) : "";
}

async function uploadSrt(file) {
  showErr("");
  if (!source || !source.file) { showErr(I18N.t("Add the video file first, then its .srt.")); return; }
  const video = source;
  const fd = new FormData();
  fd.append("source", video.source);
  fd.append("file", file);
  $("srtPick").disabled = true;
  try {
    const d = await api("/api/upload-srt", { method: "POST", body: fd });
    if (source === video) showSrt(d);
  } catch (e) {
    showErr(I18N.t(e.message));
  } finally {
    $("srtPick").disabled = false;
  }
}

async function removeSrt() {
  if (!source) return;
  try {
    await api(`/api/upload-srt?source=${encodeURIComponent(source.source)}`, { method: "DELETE" });
    showSrt(null);
  } catch (e) {
    showErr(I18N.t(e.message));
  }
}

// A video, its subtitles, or both at once.
async function takeFiles(list) {
  const files = [...list];
  const srt = files.find((f) => /\.srt$/i.test(f.name));
  const video = files.find((f) => f !== srt);
  if (video && !(await uploadFile(video))) return;
  if (srt) await uploadSrt(srt);
}

// The video where it already is. Only the app's own window can say where that
// is, so anywhere else this is null and the video is copied in.
async function inPlace(file) {
  const page = window.pywebview && window.pywebview.api;
  const view = window.chrome && window.chrome.webview;
  if (!page || !page.use_in_place || !view || !view.postMessageWithAdditionalObjects) return null;
  try {
    view.postMessageWithAdditionalObjects("FilesDropped", [file]);
    return await page.use_in_place(file.name, file.size);
  } catch (e) {
    return null;
  }
}

// Always in a form. WebView2 loads a bare file whole into memory before sending
// it, so a long video killed the app's window and left it white.
async function sendVideo(file) {
  const here = await inPlace(file);
  if (here) return here;
  const fd = new FormData();
  fd.append("file", file);
  return api(`/api/upload?name=${encodeURIComponent(file.name)}`, { method: "POST", body: fd });
}

async function uploadFile(file) {
  showErr("");
  const drop = $("drop");
  const big = drop.querySelector(".big");
  drop.classList.add("busy");
  big.textContent = `Copying ${file.name}…`;
  try {
    const d = await sendVideo(file);
    setSource(d.source, `${d.name} · ${fmtSize(d.size)}`);
    source.file = true;
    showSrt(null);
    $("chanWrap").classList.add("hidden");
    return true;
  } catch (e) {
    showErr(e.message);
    return false;
  } finally {
    drop.classList.remove("busy");
    big.textContent = "Drag a video here";
  }
}

$("drop").onclick = () => $("file").click();
$("pickFile").onclick = () => $("file").click();
// Emptied after each pick, or choosing the same file again does nothing.
$("file").onchange = (e) => { const files = [...e.target.files]; e.target.value = ""; takeFiles(files); };
$("srtPick").onclick = () => $("srtFile").click();
$("srtFile").onchange = (e) => { const f = e.target.files[0]; e.target.value = ""; if (f) uploadSrt(f); };
$("srtClear").onclick = removeSrt;

["dragenter", "dragover"].forEach((ev) =>
  $("drop").addEventListener(ev, (e) => { e.preventDefault(); $("drop").classList.add("over"); }));
["dragleave", "drop"].forEach((ev) =>
  $("drop").addEventListener(ev, (e) => { e.preventDefault(); $("drop").classList.remove("over"); }));
$("drop").addEventListener("drop", (e) => {
  takeFiles(e.dataTransfer.files);
});

$("load").onclick = loadUrl;
$("url").addEventListener("keydown", (e) => { if (e.key === "Enter") loadUrl(); });
$("url").addEventListener("input", () =>
  $("urlClear").classList.toggle("hidden", !$("url").value));
$("urlClear").onclick = () => {
  $("url").value = "";
  $("urlClear").classList.add("hidden");
  $("url").focus();
};
$("srcClear").onclick = clearSource;

// ---------------------------------------------------------------- layout

// A wide clip is only split when the webcam was marked by hand
// (framing.can_split): neither panel would be tall enough for a face.
function splitsInTwo(spec) {
  return spec.layout === "stacked" && (spec.width <= spec.height || !!spec.cam_mark);
}

function drawPreview(spec, summary, notes, warning) {
  const maxH = 300, maxW = 250;
  const ratio = spec.width / spec.height;
  let h = maxH, w = h * ratio;
  if (w > maxW) { w = maxW; h = w / ratio; }

  const frame = $("frame");
  frame.style.width = Math.round(w) + "px";
  frame.style.height = Math.round(h) + "px";

  const stacked = splitsInTwo(spec);
  const cam = $("pvCam");
  cam.style.display = stacked ? "flex" : "none";
  if (stacked) cam.style.height = Math.round(h * spec.cam_panel_fraction) + "px";

  $("pvGame").textContent =
    spec.layout === "facetrack" ? "face-tracked crop"
    : spec.layout === "center" ? "centre crop"
    : stacked ? "gameplay" : "whole picture";

  drawCaptionSample(spec, w, h);

  $("dims").textContent = `${spec.width} × ${spec.height}`;
  $("summary").textContent = summary;
  $("notes").innerHTML = (notes || []).map((n) => `<li>${esc(n)}</li>`).join("");
  $("warn").innerHTML = warning ? `<div class="warn-box">${esc(warning)}</div>` : "";

  const ranges = spec.time_ranges || [];
  $("exact").innerHTML = ranges.length
    ? `<div class="exact-box"><b>Exact cuts — no AI ranking</b>${
        ranges.map((r) => `<div>${clock(r[0])} → ${clock(r[1])} <span>(${Math.round(r[1] - r[0])}s)</span></div>`).join("")
      }</div>`
    : "";
}

// "" means the prompt decides, which is how this behaved before the toggle.
let aspectChoice = "";
// The spec the last preview came back with, for controls that need to know
// what the words decided.
let lastSpec = null;
// Same for the kind of video: "" leaves it to the words, then to the ranker.
let kindChoice = "";

// The prompt is read twice. While someone types, by the keyword pass alone,
// which is instant and free. Once they stop, by the model, which reads it
// the way a person would and answers under the box like a chat reply. A
// model reading is cached by the server, so the controls asking again cost
// nothing, and a slow one comes back as `reading` and is asked for again.
let promptSeq = 0;        // bumped on every change to the prompt's text
let modelSeq = -1;        // the change the model's reading on screen is for
// Bumped on every preview request. Each click on a caption chip asks again,
// and while the model reads the prompt an answer can take 15 seconds, so an
// older answer can land after a newer click and put the old choice back on
// screen: the section looked frozen (form #86). Only the newest answer counts.
let previewSeq = 0;
let readTimer = null;
const READ_AFTER_MS = 1300;

async function refreshPreview(useModel = true, tries = 0) {
  const seq = promptSeq;
  const ask = ++previewSeq;
  const said = $("prompt").value.trim();
  if (useModel && said && modelSeq !== seq) drawReply("reading");
  if (!said) drawReply("");
  try {
    const d = await api("/api/layout/preview", json("POST", {
      prompt: $("prompt").value, use_llm: useModel, aspect_ratio: aspectChoice || null,
      content_kind: kindChoice || null, ...editChoice, ...countBody(),
    }));
    // A newer prompt, or the model's reading of this one, is already on its way.
    if (seq !== promptSeq || (!useModel && modelSeq === seq)) return;
    // A newer request went out after this one, with the controls as they are now.
    if (ask !== previewSeq) return;
    // Whatever the words decided wins, and the controls show it.
    editSaid = d.spec.edit_from_words || [];
    if (d.spec.quality) editSaid = [...editSaid, "quality"];
    lastSpec = d.spec;
    drawEdit(d.spec);
    drawCount(d.spec);
    drawQuality(d.spec);
    drawPreview(d.spec, d.summary, d.notes, d.warning);
    if (!useModel || !said) return;
    if (d.reading && tries < 6) {
      clearTimeout(readTimer);
      readTimer = setTimeout(() => refreshPreview(true, tries + 1), 4000);
      return;
    }
    modelSeq = seq;
    drawReply(d.reply || "");
  } catch (_) {
    // The preview is cosmetic — never block on it.
    if (useModel && seq === promptSeq && ask === previewSeq) drawReply("");
  }
}

function drawReply(text) {
  const box = $("reply");
  box.classList.toggle("hidden", !text);
  box.classList.toggle("reading", text === "reading");
  $("replyText").textContent = text === "reading" ? I18N.t("Reading what you asked for") : text;
}

function promptChanged() {
  promptSeq++;
  clearTimeout(specTimer);
  clearTimeout(readTimer);
  specTimer = setTimeout(() => refreshPreview(false), 350);
  readTimer = setTimeout(() => refreshPreview(true), READ_AFTER_MS);
}

// Source quality: the user's own pick, unless the words name one ("720 is
// fine"), in which case the control shows the words' answer and says so.
let formatChoice = $("format").value;
function drawQuality(spec) {
  $("format").value = spec.quality || formatChoice;
}
$("format").onchange = () => {
  if (wordsHold("quality")) return;
  formatChoice = $("format").value;
};

// ---------------------------------------------------------------- edit
//
// Captions and the auto-edit switches under Render. Remembered per machine:
// a caption style is a channel's look, not a choice anyone wants to make on
// every run. Where the prompt's own words set one ("comic captions", "keep
// the pauses") the words win, for as long as they are in the prompt, and a
// tag beside the control says so.

// Kept per channel profile (see profiles.py): each channel has its own look.
// Main keeps the key it always had, so nothing set before profiles is lost.
const PROFILE_ID = localStorage.getItem("clipmint.profile") || "main";
const EDIT_KEY = PROFILE_ID === "main" ? "clipmint.edit" : `clipmint.edit.${PROFILE_ID}`;
const EDIT_DEFAULT = { captions: "bold", caption_font: "", caption_color: "",
                       caption_text_color: "", caption_position: "auto", caption_size: "m", caption_box: true,
                       cut_pauses: true, punch_ins: true,
                       emoji: false, broll: false, logo: true, title_on_screen: false,
                       hook_line: true, music: false, music_level: "medium", voice_boost: "off", action_zooms: false, sfx: false,
                       reactions: false };
const EDIT_BOXES = { cut_pauses: "edPauses", punch_ins: "edPunch",
                     emoji: "edEmoji", broll: "edBroll", logo: "edLogo",
                     title_on_screen: "edTitle", hook_line: "edHook", caption_box: "edBox",
                     music: "edMusic", sfx: "edSfx", reactions: "edReact",
                     action_zooms: "edAction" };
let editChoice = loadEditChoice();   // what the controls were set to
let editSaid = [];                   // the fields the prompt's words decided
let pexelsReady = false;             // whether a Pexels key is on file
let pixabayReady = false;            // whether a Pixabay key (the fallback) is

function loadEditChoice() {
  try {
    const saved = JSON.parse(localStorage.getItem(EDIT_KEY) || "{}") || {};
    const out = { ...EDIT_DEFAULT };
    for (const k of Object.keys(EDIT_DEFAULT)) {
      if (typeof saved[k] === typeof EDIT_DEFAULT[k]) out[k] = saved[k];
    }
    return out;
  } catch (_) { return { ...EDIT_DEFAULT }; }
}

function saveEditChoice() {
  try { localStorage.setItem(EDIT_KEY, JSON.stringify(editChoice)); } catch (_) { /* a nicety */ }
}

// `shown` is what the run will actually do: the controls, overruled by the
// words wherever the words said something.
function drawEdit(shown) {
  const e = shown || editChoice;
  for (const b of $("capBar").querySelectorAll("[data-cap]")) {
    b.classList.toggle("on", b.dataset.cap === e.captions);
  }
  $("capMore").classList.toggle("hidden", !e.captions || e.captions === "off");
  for (const b of $("capFontBar").querySelectorAll("[data-font]")) {
    b.classList.toggle("on", b.dataset.font === (e.caption_font || ""));
  }
  for (const b of $("capPosBar").querySelectorAll("[data-pos]")) {
    b.classList.toggle("on", b.dataset.pos === (e.caption_position || "auto"));
  }
  for (const b of $("capSizeBar").querySelectorAll("[data-size]")) {
    b.classList.toggle("on", b.dataset.size === (e.caption_size || "m"));
  }
  for (const bar of [$("capHiBar"), $("capTextBar")]) {
    const chosen = (e[bar.dataset.field] || "").toUpperCase();
    let matched = false;
    for (const b of bar.querySelectorAll("[data-colour]")) {
      const on = b.dataset.colour === chosen;
      b.classList.toggle("on", on);
      matched = matched || on;
    }
    // A colour from the picker lights the picker, in that colour.
    const pick = bar.querySelector(".pick");
    if (pick) {
      pick.classList.toggle("on", !!chosen && !matched);
      pick.style.background = chosen && !matched ? `#${chosen}` : "";
    }
  }
  for (const [k, id] of Object.entries(EDIT_BOXES)) $(id).checked = !!e[k];
  for (const b of $("musicLevelBar").querySelectorAll("[data-level]")) {
    b.classList.toggle("on", b.dataset.level === (e.music_level || "medium"));
  }
  for (const b of $("voiceBoostBar").querySelectorAll("[data-boost]")) {
    b.classList.toggle("on", b.dataset.boost === (e.voice_boost || "off"));
  }
  $("musicMore").classList.toggle("hidden", !e.music);
  $("sfxMore").classList.toggle("hidden", !e.sfx);
  $("reactMore").classList.toggle("hidden", !e.reactions);
  document.querySelectorAll("[data-said]").forEach((el) =>
    el.classList.toggle("hidden", !editSaid.includes(el.dataset.said)));
  drawBrollHint();
  $("pvLogo").classList.toggle("hidden", !brandState.logo || !e.logo);
}

function drawBrollHint() {
  $("brollHint").classList.toggle("hidden", !$("edBroll").checked || pexelsReady || pixabayReady);
}

// A control the words have already decided can't be overruled by a click --
// the next preview would only put the words' answer back. Say so instead.
function wordsHold(field) {
  if (!editSaid.includes(field)) return false;
  toast("Your prompt sets this. Change the words to change it.");
  drawEdit();
  refreshPreview();
  return true;
}

$("capBar").onclick = (ev) => {
  const btn = ev.target.closest("[data-cap]");
  if (!btn || wordsHold("captions")) return;
  editChoice.captions = btn.dataset.cap;
  saveEditChoice();
  drawEdit();
  refreshPreview();
};

function setCaptionLook(field, value) {
  if (wordsHold(field)) return;
  editChoice[field] = value;
  saveEditChoice();
  drawEdit();
  refreshPreview();
}

$("capFontBar").onclick = (ev) => {
  const btn = ev.target.closest("[data-font]");
  if (btn) setCaptionLook("caption_font", btn.dataset.font);
};
$("capPosBar").onclick = (ev) => {
  const btn = ev.target.closest("[data-pos]");
  if (btn) setCaptionLook("caption_position", btn.dataset.pos);
};
$("capSizeBar").onclick = (ev) => {
  const btn = ev.target.closest("[data-size]");
  if (btn) setCaptionLook("caption_size", btn.dataset.size);
};
for (const bar of [$("capHiBar"), $("capTextBar")]) {
  bar.onclick = (ev) => {
    const btn = ev.target.closest("[data-colour]");
    if (btn) setCaptionLook(bar.dataset.field, btn.dataset.colour);
  };
  // `change`, not `input`: the native picker fires input on every drag step,
  // and each one would be a preview request.
  bar.onchange = (ev) => {
    if (ev.target.type === "color") {
      setCaptionLook(bar.dataset.field, ev.target.value.replace("#", "").toUpperCase());
    }
  };
}

// The faces a style can be swapped to, and the swatches, come from the
// server, so the list lives in one place (captions.FONTS). Each face is
// loaded from the same file ffmpeg draws with and each chip is set in it.
let captionFonts = {};
const COLOUR_NAMES = { FFE14D: "Yellow", "4DFF7C": "Green", FF4D4D: "Red", "4DD2FF": "Blue",
                       FF5CC8: "Pink", FF9A3C: "Orange", FFFFFF: "White", "000000": "Black" };

async function loadCaptionLooks() {
  let o;
  try { o = await api("/api/options"); } catch (_) { return; }
  const faces = o.caption_fonts || [];
  captionFonts = Object.fromEntries(faces.map((f) => [f.value, f]));
  const css = document.createElement("style");
  css.textContent = faces.map((f) =>
    `@font-face { font-family: "CMF ${f.value}"; src: url("/api/fonts/${f.file}") format("truetype"); font-display: swap; }`
  ).join(" ");
  document.head.appendChild(css);
  $("capFontBar").insertAdjacentHTML("beforeend", faces.map((f) =>
    `<button class="chip" data-font="${esc(f.value)}" style="font-family:'CMF ${esc(f.value)}',sans-serif"><span>${esc(f.label)}</span></button>`
  ).join(""));
  const swatches = (list) => `<button class="swatch auto" data-colour="">Style</button>`
    + list.map((c) => `<button class="swatch" data-colour="${esc(c)}" style="background:#${esc(c)}" title="${esc(COLOUR_NAMES[c] || "#" + c)}"></button>`).join("")
    + `<label class="swatch pick" title="Pick any colour"><input type="color" aria-label="Pick any colour"></label>`;
  $("capHiBar").innerHTML = swatches(o.caption_highlights || []);
  $("capTextBar").innerHTML = swatches(o.caption_text_colours || []);
  I18N.apply($("capMore"));
  drawEdit();
  refreshPreview();
}
loadCaptionLooks();

for (const [field, id] of Object.entries(EDIT_BOXES)) {
  $(id).onchange = () => {
    if (wordsHold(field)) return;
    editChoice[field] = $(id).checked;
    saveEditChoice();
    drawEdit();
    refreshPreview();
  };
}

// ---------------------------------------------------------------- looks
//
// "Give it an example video to copy": the server watches one and answers
// with edit settings (style_match.py). They go straight onto the controls
// above -- the same switches a person would flip -- and a look worth keeping
// is saved by name, per channel profile, and put back with one click.

const LOOKS_KEY = PROFILE_ID === "main" ? "clipmint.looks" : `clipmint.looks.${PROFILE_ID}`;
let lookFound = null;       // the last example's answer

const LOOK_NAMES = {
  captions: (v) => v === "off" ? "No captions" : `${v[0].toUpperCase()}${v.slice(1)} captions`,
  caption_font: (v) => v ? `${(captionFonts[v] || {}).label || v} font` : "",
  caption_color: (v) => v ? `Spoken word in #${v}` : "",
  caption_text_color: (v) => v ? `Other words in #${v}` : "",
  caption_position: (v) => `Captions at the ${v}`,
  caption_size: (v) => ({ s: "Small captions", m: "Medium captions", l: "Large captions", xl: "Huge captions" })[v] || "",
  punch_ins: (v) => v ? "Punch-ins on" : "No punch-ins",
  cut_pauses: (v) => v ? "Pauses cut" : "Pauses kept",
  emoji: (v) => v ? "Emoji on" : "No emoji",
  title_on_screen: (v) => v ? "Title across the top" : "No title on top",
};

function loadLooks() {
  try { return JSON.parse(localStorage.getItem(LOOKS_KEY) || "[]") || []; } catch (_) { return []; }
}

function saveLooks(list) {
  try { localStorage.setItem(LOOKS_KEY, JSON.stringify(list)); } catch (_) { /* a nicety */ }
}

function applyLook(settings) {
  const skipped = [];
  for (const [k, v] of Object.entries(settings || {})) {
    if (!(k in EDIT_DEFAULT) || typeof v !== typeof EDIT_DEFAULT[k]) continue;
    if (editSaid.includes(k)) { skipped.push(k); continue; }
    editChoice[k] = v;
  }
  saveEditChoice();
  drawEdit();
  refreshPreview();
  return skipped;
}

function drawLooks() {
  const list = loadLooks();
  const bar = $("lookSaved");
  bar.classList.toggle("hidden", !list.length);
  bar.innerHTML = list.map((l, i) =>
    `<button class="chip" data-look="${i}" title="${esc(l.summary || "")}">${esc(l.name)}<span class="x" data-drop="${i}" title="Remove">&times;</span></button>`
  ).join("");
}

$("lookSaved").onclick = (ev) => {
  const list = loadLooks();
  const drop = ev.target.closest("[data-drop]");
  if (drop) {
    list.splice(Number(drop.dataset.drop), 1);
    saveLooks(list);
    drawLooks();
    return;
  }
  const chip = ev.target.closest("[data-look]");
  if (!chip) return;
  const look = list[Number(chip.dataset.look)];
  if (!look) return;
  applyLook(look.settings);
  if (look.clip_seconds) setLength(look.clip_seconds, false);
  toast(`${look.name} is on`);
};

function setLength(seconds, say = true) {
  const p = $("prompt");
  // The prompt already names a length: that is the person's call.
  if (/\b\d+\s*(?:s|sec|secs|seconds?)\b/i.test(p.value)) {
    if (say) toast("Your prompt already sets a length.");
    return;
  }
  p.value = `${p.value.trim()}${p.value.trim() ? ", " : ""}around ${seconds} seconds each`;
  p.dispatchEvent(new Event("input", { bubbles: true }));
}

async function matchLook(source) {
  $("lookGo").disabled = true;
  $("lookResult").classList.add("hidden");
  const msg = $("lookMsg");
  msg.textContent = I18N.t("Watching it. This takes a minute or two: a link downloads first, then a model looks at it.");
  msg.classList.remove("hidden");
  try {
    lookFound = await api("/api/style/match", json("POST", { source }));
  } catch (e) {
    msg.textContent = e.message || "Could not watch that video.";
    $("lookGo").disabled = false;
    return;
  }
  $("lookGo").disabled = false;
  const skipped = applyLook(lookFound.settings);
  msg.textContent = lookFound.looked
    ? I18N.t("Copied. The switches below now match it.")
    : `Copied its pace and length. Its captions could not be read: ${lookFound.why_not || "no model that can see images is set up"}.`;
  $("lookSummary").textContent = lookFound.summary || "";
  $("lookList").innerHTML = Object.entries(lookFound.settings || {})
    .map(([k, v]) => {
      const name = LOOK_NAMES[k] ? LOOK_NAMES[k](v) : "";
      if (!name) return "";
      return `<li>${esc(name)}${skipped.includes(k) ? ` <em class="said">your words win</em>` : ""}</li>`;
    }).join("");
  const secs = lookFound.clip_seconds;
  $("lookLength").classList.toggle("hidden", !secs);
  $("lookLength").textContent = secs ? `Make my clips about ${secs}s too` : "";
  $("lookName").value = "";
  $("lookResult").classList.remove("hidden");
}

$("lookGo").onclick = () => {
  const src = $("lookSrc").value.trim();
  if (!src) { $("lookSrc").focus(); return; }
  matchLook(src);
};
$("lookSrc").onkeydown = (ev) => { if (ev.key === "Enter") $("lookGo").click(); };
$("lookFile").onclick = () => $("lookFileInput").click();
$("lookFileInput").onchange = async () => {
  const file = $("lookFileInput").files[0];
  $("lookFileInput").value = "";
  if (!file) return;
  $("lookMsg").textContent = I18N.t("Reading the file…");
  $("lookMsg").classList.remove("hidden");
  try {
    const d = await sendVideo(file);
    $("lookSrc").value = file.name;
    matchLook(d.source);
  } catch (e) {
    $("lookMsg").textContent = e.message || "Could not read that file.";
  }
};
$("lookLength").onclick = () => { if (lookFound && lookFound.clip_seconds) setLength(lookFound.clip_seconds); };
$("lookSave").onclick = () => {
  if (!lookFound) return;
  const name = $("lookName").value.trim() || `Look ${loadLooks().length + 1}`;
  const list = loadLooks().filter((l) => l.name !== name);
  list.push({ name, settings: lookFound.settings, summary: lookFound.summary,
              clip_seconds: lookFound.clip_seconds || null });
  saveLooks(list);
  drawLooks();
  toast(`Saved as ${name}`);
};
drawLooks();

$("voiceBoostBar").onclick = (ev) => {
  const btn = ev.target.closest("[data-boost]");
  if (btn) setCaptionLook("voice_boost", btn.dataset.boost);
};
$("musicLevelBar").onclick = (ev) => {
  const btn = ev.target.closest("[data-level]");
  if (btn) setCaptionLook("music_level", btn.dataset.level);
};

// What is in the music and sounds folders. Read again whenever the window
// comes back into focus: the files are added in Explorer or Finder, outside
// the app, and the count should be right when the person returns.
let soundState = { music: [], sounds: [] };

function drawSound() {
  $("musicCount").textContent = String((soundState.music || []).length);
  $("sfxCount").textContent = String((soundState.sounds || []).length);
  $("musicCount").title = (soundState.music || []).join("\n");
  $("sfxCount").title = (soundState.sounds || []).join("\n");
}

async function loadSound() {
  try { soundState = await api("/api/sound"); } catch (_) { return; }
  drawSound();
}

async function openSoundFolder(which) {
  try {
    soundState = await api("/api/sound/open", json("POST", { which }));
    drawSound();
  } catch (e) { toast(e.message || "Could not open the folder."); }
}

$("musicOpen").onclick = () => openSoundFolder("music");
$("sfxOpen").onclick = () => openSoundFolder("sounds");
window.addEventListener("focus", loadSound);
loadSound();

// The reaction library (reactions.py): one subfolder per mood.
let reactionState = { tags: [], count: 0 };

async function loadReactions() {
  try { reactionState = await api("/api/reactions"); } catch (_) { return reactionState; }
  $("reactCount").textContent = String(reactionState.count || 0);
  $("reactCount").title = (reactionState.tags || []).map((t) => `${t.tag}: ${t.files.length}`).join("\n");
  return reactionState;
}

async function openReactions() {
  try {
    reactionState = await api("/api/reactions/open", json("POST", {}));
    $("reactCount").textContent = String(reactionState.count || 0);
  } catch (e) { toast(e.message || "Could not open the folder."); }
}

$("reactOpen").onclick = openReactions;
window.addEventListener("focus", loadReactions);
loadReactions();

$("brollKey").onclick = () => {
  openDrawer();
  setTimeout(() => $("pexelsKey").focus(), 300);
};

// The caption sample on the live preview: the real typeface, at the size and
// the height the burned-in captions will have on this layout.
// `face` is the style's own typeface measured the way captions.FONTS
// measures every face, so a swap is sized as the render sizes it (fit()),
// and `em` turns libass's size into the CSS font-size that draws the same.
const CAPTION_SAMPLE = {
  bold: { size: 0.084, face: { width: [11.26, 9.51], cap: 0.47, em: 0.639 },
          html: "THIS IS <b>INSANE</b>" },
  punch: { size: 0.112, face: { width: [6.50, 6.37], cap: 0.51, em: 0.578 },
           html: "IS <b>INSANE</b>" },
  clean: { size: 0.056, face: { width: [11.12, 9.31], cap: 0.47, em: 0.639 }, lower: true,
           html: "this is <b>insane</b>" },
  comic: { size: 0.104, face: { width: [5.80, 5.79], cap: 0.44, em: 0.568 },
           html: "THIS IS <b>INSANE</b>" },
};

// captions.fit(), for the preview.
function captionFit(own, face, upper) {
  const side = upper ? 0 : 1;
  const wide = own.width[side] / face.width[side];
  const tall = 1.3 * own.cap / face.cap;
  return Math.max(0.75, Math.min(wide, tall, 2.0));
}

function isDark(hex) {
  const n = parseInt(hex, 16);
  return 0.2126 * (n >> 16) + 0.7152 * ((n >> 8) & 255) + 0.0722 * (n & 255) < 90;
}

function captionHeight(spec) {
  if (spec.caption_position === "top") return 0.27;
  if (spec.caption_position === "middle") return 0.5;
  if (splitsInTwo(spec) && spec.caption_position !== "bottom") {
    return Math.max(0.2, Math.min(0.8, spec.cam_panel_fraction));
  }
  if (spec.aspect_ratio === "16:9") return 0.82;
  if (spec.aspect_ratio === "1:1" || spec.aspect_ratio === "4:5") return 0.78;
  return 0.70;
}

// The channel's logo, when one is stored: shown on the preview in its corner,
// offered under Render, managed in Settings.
let brandState = { logo: false, corner: "top-right" };
let brandVersion = Date.now();     // cache-bust the thumbnail after an upload

async function loadBrand() {
  try {
    brandState = await api("/api/brand");
  } catch (_) { /* no logo is the safe reading */ }
  drawBrand();
}

function drawBrand() {
  const has = !!brandState.logo;
  const src = `/api/brand/logo?v=${brandVersion}`;
  $("brandThumb").innerHTML = has ? `<img src="${src}" alt="Your logo">` : "<span>No logo</span>";
  $("brandRemove").classList.toggle("hidden", !has);
  $("brandCorner").value = brandState.corner || "top-right";
  $("edLogoRow").classList.toggle("hidden", !has);
  const pv = $("pvLogo");
  pv.dataset.corner = brandState.corner || "top-right";
  if (has) pv.src = src;
  pv.classList.toggle("hidden", !has || !$("edLogo").checked);
}

$("brandFile").onchange = async () => {
  const f = $("brandFile").files[0];
  if (!f) return;
  const msg = $("brandMsg");
  const form = new FormData();
  form.append("file", f);
  try {
    brandState = await api("/api/brand/logo", { method: "POST", body: form });
    brandVersion = Date.now();
    msg.innerHTML = `<div class="ok-box">Saved. It goes on every clip from the next run.</div>`;
    drawBrand();
    refreshPreview();
  } catch (e) {
    msg.innerHTML = `<div class="err">${esc(e.message)}</div>`;
  } finally {
    $("brandFile").value = "";
  }
};

$("brandRemove").onclick = async () => {
  try {
    brandState = await api("/api/brand/logo", { method: "DELETE" });
    $("brandMsg").innerHTML = `<div class="ok-box">Removed.</div>`;
    drawBrand();
    refreshPreview();
  } catch (e) {
    $("brandMsg").innerHTML = `<div class="err">${esc(e.message)}</div>`;
  }
};

$("brandCorner").onchange = async () => {
  try {
    brandState = await api("/api/brand/corner", json("POST", { corner: $("brandCorner").value }));
    drawBrand();
  } catch (e) {
    $("brandMsg").innerHTML = `<div class="err">${esc(e.message)}</div>`;
  }
};

function drawCaptionSample(spec, w, h) {
  $("pvLogo").classList.toggle("hidden", !brandState.logo || !spec.logo);
  const cap = $("pvCap");
  const sample = CAPTION_SAMPLE[spec.captions];
  cap.className = `pv-cap cap-${spec.captions || "off"}${sample ? "" : " hidden"}`;
  if (!sample) return;
  cap.classList.toggle("no-box", spec.caption_box === false);
  cap.innerHTML = sample.html;
  cap.style.top = `${captionHeight(spec) * 100}%`;
  const face = captionFonts[spec.caption_font];
  // captions.SIZES, over the style's own size.
  const scale = { s: 0.8, m: 1.0, l: 1.2, xl: 1.4 }[spec.caption_size] || 1.0;
  const size = scale * (face ? sample.size * captionFit(sample.face, face, !sample.lower) * face.em
    : sample.size * sample.face.em);
  cap.style.fontFamily = face ? `"CMF ${spec.caption_font}", sans-serif` : "";
  cap.style.fontSize = `${Math.max(7, Math.round(Math.min(w, h) * size))}px`;
  cap.style.color = spec.caption_text_color ? `#${spec.caption_text_color}` : "";
  cap.querySelector("b").style.color = spec.caption_color ? `#${spec.caption_color}` : "";
  cap.classList.toggle("dark-text", !!spec.caption_text_color && isDark(spec.caption_text_color));
}

function drawPexels() {
  $("pexelsInfo").innerHTML =
    `<div><span>Pexels key</span><b>${pexelsReady ? "saved" : "not set"}</b></div>` +
    `<div><span>Pixabay key</span><b>${pixabayReady ? "saved" : "not set"}</b></div>`;
  drawBrollHint();
}

// One handler per library: same save, same "empty removes it".
function stockKeySaver(id, name) {
  return async () => {
    const key = $(id + "Key").value.trim();
    const msg = $(id + "Msg"), btn = $(id + "Save");
    const had = id === "pexels" ? pexelsReady : pixabayReady;
    if (!key && !had) {
      msg.innerHTML = `<div class="err">Paste a ${name} key first.</div>`;
      return;
    }
    btn.disabled = true;
    try {
      const d = await api(`/api/settings/${id}`, json("POST", { api_key: key }));
      if (id === "pexels") pexelsReady = !!d.pexels; else pixabayReady = !!d.pixabay;
      const now = id === "pexels" ? pexelsReady : pixabayReady;
      $(id + "Key").value = "";
      msg.innerHTML = `<div class="ok-box">${now
        ? "Saved. Tick B-roll under Render to use it."
        : (pexelsReady || pixabayReady)
          ? "Removed. B-roll uses the other key."
          : "Removed. B-roll is off until a key is added again."}</div>`;
      drawPexels();
    } catch (e) {
      msg.innerHTML = `<div class="err">${esc(e.message)}</div>`;
    } finally {
      btn.disabled = false;
    }
  };
}
$("pexelsSave").onclick = stockKeySaver("pexels", "Pexels");
$("pixabaySave").onclick = stockKeySaver("pixabay", "Pixabay");

drawEdit();
loadBrand();

$("arBar").onclick = (e) => {
  const btn = e.target.closest("[data-ar]");
  if (!btn) return;
  aspectChoice = btn.dataset.ar;
  for (const b of $("arBar").querySelectorAll(".chip")) b.classList.toggle("on", b === btn);
  refreshPreview();   // the preview is the only proof the pick landed
};

// A vlog or a podcast moves the preview onto the face, so this redraws too.
$("kindBar").onclick = (e) => {
  const btn = e.target.closest("[data-kind]");
  if (!btn) return;
  kindChoice = btn.dataset.kind;
  for (const b of $("kindBar").querySelectorAll(".chip")) b.classList.toggle("on", b === btn);
  refreshPreview();
};

// How many clips: "auto", or a number 1-100. Remembered per machine, like
// the edit: someone who posts three a day wants the same count every run.
const COUNT_KEY = "clipmint.count";
let countChoice = (() => {
  try {
    const v = localStorage.getItem(COUNT_KEY);
    if (v === "auto") return "auto";
    const n = parseInt(v, 10);
    return n >= 1 && n <= 100 ? n : 10;
  } catch (_) { return 10; }
})();

function countBody() {
  return countChoice === "auto" ? { auto_clips: true } : { num_clips: countChoice, auto_clips: false };
}

function drawCount(spec) {
  const fromWords = !!(spec && spec.count_from_words);
  const shown = fromWords ? spec.num_clips : countChoice;
  let matched = false;
  for (const b of $("countBar").querySelectorAll("[data-count]")) {
    const on = String(shown) === b.dataset.count;
    b.classList.toggle("on", on);
    matched = matched || on;
  }
  const box = $("countNum");
  box.classList.toggle("on", !matched);
  if (!matched && document.activeElement !== box) box.value = shown;
  if (matched && document.activeElement !== box) box.value = "";
  document.querySelectorAll('[data-said="num_clips"]').forEach((el) =>
    el.classList.toggle("hidden", !fromWords));
}

function setCount(value) {
  if (lastSpec && lastSpec.count_from_words) {
    toast("Your prompt sets how many. Change the words to change it.");
    drawCount(lastSpec);
    return;
  }
  countChoice = value;
  try { localStorage.setItem(COUNT_KEY, String(value)); } catch (_) { /* a nicety */ }
  drawCount();
  refreshPreview();
}

$("countBar").onclick = (e) => {
  const btn = e.target.closest("[data-count]");
  if (!btn) return;
  setCount(btn.dataset.count === "auto" ? "auto" : parseInt(btn.dataset.count, 10));
};
$("countNum").onchange = () => {
  const n = Math.round(Number($("countNum").value));
  if (n >= 1) setCount(Math.min(100, n));
};
drawCount();

$("chips").innerHTML = EXAMPLES.map((e) =>
  `<button class="chip" data-t="${esc(e)}">${esc(e)}</button>`).join("");

function syncChips() {
  const text = $("prompt").value.toLowerCase();
  [...$("chips").children].forEach((c) =>
    c.classList.toggle("on", text.includes(c.dataset.t.toLowerCase())));
}

[...$("chips").children].forEach((c) => {
  c.onclick = () => {
    const t = $("prompt");
    const phrase = c.dataset.t;
    const has = t.value.toLowerCase().includes(phrase.toLowerCase());
    if (has) {
      // Toggling off should not leave a stray comma behind.
      t.value = t.value.replace(new RegExp(`\\s*,?\\s*${phrase.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}`, "i"), "")
                       .replace(/^\s*,\s*/, "").trim();
    } else {
      t.value = t.value.trim() ? `${t.value.trim()}, ${phrase}` : phrase;
    }
    syncChips();
    promptChanged();
  };
});

$("prompt").addEventListener("input", () => {
  syncChips();
  promptChanged();
  drawPrompts();
});

// ---------------------------------------------------------------- saved prompts
//
// A prompt that worked is worth typing once (issue #39). Kept on this machine
// per channel profile, newest first, and put back in the box with one click.

const PROMPTS_KEY = PROFILE_ID === "main" ? "clipmint.prompts" : `clipmint.prompts.${PROFILE_ID}`;
const PROMPTS_MAX = 12;

// Shown until the first prompt is saved, so an empty box has somewhere to
// start (issue #45). Each one uses only phrases the prompt reader is known to
// understand (docs/captions-and-editing.md, section 6).
const PROMPT_EXAMPLES = [
  "5 funny moments, about 30 seconds each, comic captions",
  "the clutch plays and big reactions, add sound effects",
  "the best story moments, keep the pauses, no emoji",
  "3 clips around 45 seconds, follow my face, title at the top",
  "yellow captions at the top in bebas, add my logo, no music",
];

function loadPrompts() {
  try {
    const list = JSON.parse(localStorage.getItem(PROMPTS_KEY) || "[]");
    return Array.isArray(list) ? list.filter((p) => typeof p === "string" && p.trim()) : [];
  } catch (_) { return []; }
}

function savePrompts(list) {
  try { localStorage.setItem(PROMPTS_KEY, JSON.stringify(list)); } catch (_) { /* a nicety */ }
}

function drawPrompts() {
  const list = loadPrompts();
  const now = $("prompt").value.trim();
  const bar = $("promptSaved");
  if (!list.length) {
    bar.classList.remove("hidden");
    bar.innerHTML = `<span class="try">${esc(I18N.t("Try one:"))}</span>`
      + PROMPT_EXAMPLES.map((p, i) =>
        `<button class="chip ex${p === now ? " on" : ""}" data-example="${i}" title="${esc(p)}">${esc(p)}</button>`).join("");
  } else bar.innerHTML = list.map((p, i) => {
    const short = p.length > 42 ? `${p.slice(0, 40).trim()}…` : p;
    return `<button class="chip${p === now ? " on" : ""}" data-prompt="${i}" title="${esc(p)}">${esc(short)}<span class="x" data-drop="${i}" title="${esc(I18N.t("Remove"))}">&times;</span></button>`;
  }).join("");
  const save = $("promptSave");
  save.disabled = !now || list.includes(now);
  save.textContent = I18N.t(now && list.includes(now) ? "Saved" : "Save this prompt");
}

$("promptSave").onclick = () => {
  const now = $("prompt").value.trim();
  if (!now) return;
  const list = [now, ...loadPrompts().filter((p) => p !== now)].slice(0, PROMPTS_MAX);
  savePrompts(list);
  drawPrompts();
  toast("Prompt saved. It's under the box next time.");
};

$("promptSaved").onclick = (ev) => {
  const list = loadPrompts();
  const drop = ev.target.closest("[data-drop]");
  if (drop) {
    list.splice(Number(drop.dataset.drop), 1);
    savePrompts(list);
    drawPrompts();
    return;
  }
  const ex = ev.target.closest("[data-example]");
  const chip = ev.target.closest("[data-prompt]");
  const text = ex ? PROMPT_EXAMPLES[Number(ex.dataset.example)]
    : chip && list[Number(chip.dataset.prompt)];
  if (!text) return;
  const p = $("prompt");
  p.value = text;
  p.dispatchEvent(new Event("input", { bubbles: true }));
};

drawPrompts();

// ---------------------------------------------------------------- run

async function run() {
  if (!source) return;
  $("go").disabled = true;
  $("go").textContent = "Working…";
  // The clips already on disk stay on screen while the new run works.
  $("log").textContent = "";
  $("progress").classList.remove("hidden");
  $("progress").scrollIntoView({ behavior: "smooth", block: "center" });
  showErr("");
  closeMini();

  let job;
  try {
    job = await api("/api/jobs", json("POST", {
      source: source.source,
      prompt: $("prompt").value,
      download_format: $("format").value,
      language: $("spokenLang").value,
      aspect_ratio: aspectChoice || null,
      content_kind: kindChoice || null,
      hook_replay: $("hookReplay").checked,
      captions_only: $("capOnly").checked,
      ...editChoice,
      ...countBody(),
    }));
  } catch (e) {
    $("go").disabled = false;
    $("go").textContent = "Generate shorts";
    // Nothing started, so there is no progress to show: left up, the panel
    // sat there saying "Queued 0%" under an error about a run that never was.
    $("progress").classList.add("hidden");
    if (e.status === NO_KEY) {
      needKey();
    } else {
      showErr(e.message);
      $("srcErr").scrollIntoView({ behavior: "smooth", block: "center" });
    }
    return;
  }

  follow(job.id);
}
$("go").onclick = run;

// Watch a job to the end: a new run, or an old one sent round again.
function follow(id) {
  jobId = id;
  finished = null;
  $("retryRow").classList.add("hidden");
  if ($("fbStrip").parentNode === $("fbFail")) { askPlace(false); showFeedbackStrip(); }
  listen(id, 0);
}

// The stream drops when the job ends, and one direct read picks up the last
// word. It also drops when the PC sleeps or the connection blips, with the
// run still going -- and a page that stopped listening there sat on a frozen
// bar for the rest of a render that was working fine. So a run the direct
// read says is still live is listened to again.
function listen(id, misses) {
  if (es) es.close();
  const stream = new EventSource(`/api/jobs/${id}/stream`);
  es = stream;
  // finish() and stopped() null `es`, and a newer run replaces it, so
  // `es === stream` is "nobody has moved on from this run yet".
  const again = (n, wait) => setTimeout(() => { if (es === stream) listen(id, n); }, wait);
  stream.onmessage = (ev) => { misses = 0; onUpdate(JSON.parse(ev.data)); };
  stream.onerror = () => {
    stream.close();
    fetch(`/api/jobs/${id}`)
      .then((r) => (r.ok ? r.json() : null))
      .then((s) => {
        if (!s || es !== stream) return;
        onUpdate(s);
        if (["running", "queued"].includes(s.status)) again(0, 2000);
      })
      // The server itself did not answer. Worth a few more tries -- it may be
      // waking up with the PC -- but not forever against one that has gone.
      .catch(() => { if (misses < 30) again(misses + 1, 4000); });
  };
}

// A run that failed, or finished with clips missing, says so and offers to go
// again. Every stage has already retried itself by the time this shows, so
// what is left is usually something that needed fixing first -- and the
// caches mean the second go starts where the first stopped.
function offerRetry(s, made) {
  const failed = s.failed || 0;
  let mode = null;
  if (s.status === "error" && !made) mode = "run";
  else if (failed && s.source_on_disk) mode = "clips";
  $("retryRow").classList.toggle("hidden", !mode);
  if (!mode) return;
  $("retryLabel").textContent = mode === "run" ? "Try again" : "Retry failed clips";
  $("retryHint").textContent = mode === "run"
    ? "Starts where it stopped: nothing already downloaded, transcribed or ranked is done twice."
    : `${failed} clip${failed > 1 ? "s" : ""} did not render. Only ${
        failed > 1 ? "those are" : "that one is"} rendered again.`;
  $("retryBtn").onclick = () => retryRun(s.id, mode === "clips");
  // A run stopped by a spent quota, an empty balance, or a refused or missing
  // key: the fix is another key, so the box for one is right here rather than
  // three screens into Settings.
  const keyTrouble = mode === "run" && KEY_TROUBLE.test(String(s.error || ""));
  $("keyFix").classList.toggle("hidden", !keyTrouble);
  $("keyFixMsg").textContent = "";
  $("keyFixGo").onclick = () => addKeyAndRetry(s.id);
}

// Paid services say "credit balance is too low" or "Insufficient Balance" (402)
// rather than quota, and a missing key is named the way settings spell it:
// GEMINI_API_KEY.
const KEY_TROUBLE = /quota|per day|rate.?limit|resource.?exhausted|429|api[ _-]key|ran out|credit balance|insufficient.(?:balance|credit|funds)|(?:code: |\()402\b/i;

async function addKeyAndRetry(id) {
  const key = $("keyFixInput").value.trim();
  if (!key) { $("keyFixInput").focus(); return; }
  $("keyFixGo").disabled = true;
  try {
    const d = await api("/api/settings/any-key", json("POST", { key }));
    $("keyFixInput").value = "";
    const said = {
      main: `Saved as your ${d.label} key.`,
      spare: `Added as a spare ${d.label} key. ${d.spares} spare${d.spares === 1 ? "" : "s"} now.`,
      fallback: `Saved your ${d.label} key. It takes over when the others run out.`,
      replaced: `Replaced your ${d.label} key.`,
      already: `That ${d.label} key is already saved. Trying again anyway.`,
    }[d.role] || "Saved.";
    $("keyFixMsg").textContent = said;
    $("keyFix").classList.add("hidden");
    toast(said);
    await retryRun(id, false);
  } catch (e) {
    $("keyFixMsg").textContent = e.message;
  } finally {
    $("keyFixGo").disabled = false;
  }
}

async function retryRun(id, clipsOnly) {
  $("retryBtn").disabled = true;
  showErr("");
  try {
    await api(`/api/jobs/${encodeURIComponent(id)}/retry${clipsOnly ? "?clips_only=true" : ""}`,
              { method: "POST" });
    $("go").disabled = true;
    $("go").textContent = "Working…";
    $("progress").classList.remove("hidden");
    follow(id);
  } catch (e) {
    if (e.status === NO_KEY) needKey();
    else showErr(e.message);
  } finally {
    $("retryBtn").disabled = false;
  }
}

function onUpdate(s) {
  // The server is the authority on this: a pause survives a page reload, and
  // the button has to agree with what the worker is actually doing.
  if (s.paused !== undefined && s.paused !== paused) renderPauseState(s.paused);
  $("pauseBtn").classList.toggle("hidden", s.status !== "running");
  $("stopBtn").classList.toggle("hidden", !["running", "queued"].includes(s.status));
  // A run that has just ended may have started the shutdown countdown.
  const live = ["running", "queued"].includes(s.status);
  if (lastLive && !live) setTimeout(loadPower, 800);
  lastLive = live;
  // The spinner says "still working". Once the run has ended -- done, failed
  // or stopped -- it has to stop with it, or "3 clip(s) ready" at 100% reads
  // as a run that is somehow still going.
  $("progress").classList.toggle("ended", !["running", "queued"].includes(s.status));
  $("stageLabel").textContent = s.message || s.stage_label;
  $("pct").textContent = Math.round(s.progress * 100) + "%";
  $("barFill").style.transform = `scaleX(${Math.max(0, Math.min(1, s.progress))})`;
  loadbar(s.progress);

  const at = STEPS.findIndex(([k]) => k === s.stage);
  $("steps").innerHTML = STEPS.map(([k, label], i) => {
    const cls = s.status === "done" || (at > -1 && i < at) ? "done" : (i === at ? "now" : "");
    // The stage name carries its own animation while it is the live one —
    // four long stages with one identical dot between them is what made a
    // run feel stuck even when it was moving.
    return `<span class="st st-${k} ${cls}">${label}</span>`;
  }).join("");

  // A clock and a guess, so a quiet stage still shows something changing.
  clockFrom(s);

  if (s.log && s.log.length) {
    const el = $("log");
    const stuck = el.scrollTop + el.clientHeight >= el.scrollHeight - 30;
    el.textContent = s.log.join("\n");
    if (stuck) el.scrollTop = el.scrollHeight;
  }
  if (s.status === "done" || s.status === "error") { renderPauseState(false); finish(s); }
  if (s.status === "interrupted") { renderPauseState(false); stopped(s); }
}

// ---------------------------------------------------------------- the clock

// Elapsed time and a guess at what is left. The server sends both, but only
// when something changes — which during transcription can be seconds apart —
// so the clock ticks locally from the last figure it was given.
let clockAt = 0, clockElapsed = 0, clockEta = null, clockRunning = false, clockTimer = null;

function humanTime(sec) {
  sec = Math.max(0, Math.round(sec));
  if (sec < 60) return `${sec}s`;
  const m = Math.floor(sec / 60), s = sec % 60;
  if (m < 60) return s ? `${m}m ${s}s` : `${m}m`;
  return `${Math.floor(m / 60)}h ${m % 60}m`;
}

// Round the estimate to something honest: "about 7 min", not "6m 51s", which
// claims a precision a guess does not have.
function humanEta(sec) {
  if (sec < 45) return "under a minute left";
  if (sec < 90) return "about a minute left";
  if (sec < 3600) return `about ${Math.round(sec / 60)} min left`;
  const h = Math.floor(sec / 3600), m = Math.round((sec % 3600) / 60);
  return `about ${h}h ${m}m left`;
}

function clockFrom(s) {
  clockAt = Date.now();
  clockElapsed = s.elapsed || 0;
  clockEta = s.eta_seconds != null ? s.eta_seconds : null;
  clockRunning = s.status === "running";
  paintClock();
  if (!clockTimer) clockTimer = setInterval(paintClock, 1000);
  if (!clockRunning) { clearInterval(clockTimer); clockTimer = null; }
}

function paintClock() {
  const since = (Date.now() - clockAt) / 1000;
  const elapsed = clockElapsed + (clockRunning ? since : 0);
  const eta = clockEta == null ? null : Math.max(0, clockEta - since);
  const parts = [];
  if (elapsed > 0) parts.push(`${humanTime(elapsed)} so far`);
  if (clockRunning && eta != null) parts.push(humanEta(eta));
  $("pTime").textContent = parts.join(" · ");
}

// ---------------------------------------------------------------- carrying on

// A run that was going when the app closed. Everything it had already done is
// on disk, so it is offered back rather than lost.
async function checkInterrupted() {
  try {
    const d = await api("/api/jobs");
    const stuck = (d.jobs || []).filter((j) => j.resumable);
    const bar = $("resumeBar");
    if (!stuck.length) { bar.classList.add("hidden"); return; }
    const j = stuck[0];
    // A local run has no video title, and a full path is unreadable in a
    // sentence — the file's own name is what someone recognises.
    const what = j.source_title || (j.source || "").split(/[\\/]/).pop() || "your video";
    bar.innerHTML = `
      <div class="rb-text">
        <b>A run didn't finish.</b>
        ${esc(what)} — it stopped while ${esc((j.stage_label || "working").toLowerCase())}.
        Carrying on skips everything it already did.
      </div>
      <div class="rb-act">
        <button class="btn primary sm" id="rbGo">Resume</button>
        <button class="btn ghost sm" id="rbDel"><svg><use href="#i-trash"/></svg>Delete it</button>
        <button class="btn ghost sm" id="rbNo">Dismiss</button>
      </div>`;
    bar.classList.remove("hidden");
    $("rbNo").onclick = () => bar.classList.add("hidden");
    $("rbDel").onclick = () => deleteRun(j.id, what, () => checkInterrupted());
    $("rbGo").onclick = async () => {
      $("rbGo").disabled = true;
      try {
        await api(`/api/jobs/${encodeURIComponent(j.id)}/continue`, { method: "POST" });
        bar.classList.add("hidden");
        $("go").disabled = true;
        $("go").textContent = "Working…";
        $("progress").classList.remove("hidden");
        $("progress").scrollIntoView({ behavior: "smooth", block: "center" });
        follow(j.id);
      } catch (e) {
        if (e.status === NO_KEY) needKey();
        else showErr(e.message);
        $("rbGo").disabled = false;
      }
    };
  } catch (_) { /* an offline check is not worth blocking the page for */ }
}

let finished = null;

async function finish(s) {
  // The stream's last message and the fallback read can both land here.
  if (finished === s.id) return;
  finished = s.id;
  if (es) { es.close(); es = null; }
  $("go").disabled = false;
  $("go").textContent = "Generate shorts";
  setTimeout(() => loadbar(null), 600);
  // The run just spent requests — including the failed ones, which is exactly
  // when knowing what is left matters most.
  refreshUsage();
  // And it may have changed what the heavy work runs on: an encoder that
  // failed mid-run is dropped for that run, and the panel should say so.
  loadProcessor();

  const made = (s.clips || []).filter((c) => c.url).length;
  offerRetry(s, made);
  if (s.error && !made) {
    showErr(s.error);
    askAboutFailure(s.error);
    return;
  }

  // Reload the whole library rather than showing this run alone, so the new
  // clips land at the top of everything already made.
  await loadLibrary();
  if (!made) return;
  feedbackCountRun();

  $("results").scrollIntoView({ behavior: "smooth", block: "start" });
  // The whole point of the wait: show the best clip playing, straight away.
  const first = clips.findIndex((c) => c.job_id === s.id);
  if (first > -1) setTimeout(() => openMini(first), 700);
  toast(`${made} clip${made > 1 ? "s" : ""} ready, ranked best first — open one for its title and tags.`);
  // After the mini player is up, so the first thing they see is their clip.
  setTimeout(openSubscribe, 1800);
}

// ---------------------------------------------------------------- results

// Everything ever rendered that is still on disk — not just this session's run.
//
// A read that fails leaves the list as it was and tries again by itself. It
// used to empty the list, and every clip was gone until the app was reopened.
let libAsked = 0, libDrawn = 0, libRetry = null;

async function loadLibrary(tries = 0) {
  const mine = ++libAsked;
  clearTimeout(libRetry);
  try {
    const d = await api("/api/library");
    // Two reads can overlap; an older answer must not replace a newer one.
    if (mine < libDrawn) return clips.length;
    libDrawn = mine;
    runs = d.runs || [];
    // Clips made before this version count as having used the app, so the
    // strip shows for people who installed long before it existed.
    if (runs.length) feedbackHadClips();
  } catch (_) {
    if (mine === libAsked && tries < 10) {
      libRetry = setTimeout(() => loadLibrary(tries + 1), Math.min(1000 * 2 ** tries, 15000));
    }
    return clips.length;
  }
  clips = [];
  runs.forEach((r) => r.clips.forEach((c) => {
    c.job_id = c.job_id || r.id;
    // The full path on disk, for the "Show file" tooltip.
    if (r.shorts_dir && c.file) {
      c.path = r.shorts_dir + (r.shorts_dir.includes("\\") ? "\\" : "/") + c.file;
    }
    c._hay = haystack(c, r);
    clips.push(c);
  }));
  reindex();
  renderClips();
  loadPerformance();
  return clips.length;
}

// Order inside a run. "Ranked" is the order the run was ranked in, which is
// already best first; the others sort on one part of the scorecard, so a run
// can be read for its best opening line or its loudest moment instead.
function scorePart(c, key) {
  const p = ((c.scorecard || {}).parts || []).find((x) => x.key === key);
  return p ? p.value : -1;
}

function sortClips(list) {
  const by = {
    hook: (a, b) => scorePart(b, "hook") - scorePart(a, "hook"),
    energy: (a, b) => scorePart(b, "energy") - scorePart(a, "energy"),
    short: (a, b) => (a.duration ?? Infinity) - (b.duration ?? Infinity),
    views: (a, b) => ((b.performance || {}).views ?? -1) - ((a.performance || {}).views ?? -1),
  }[libSort];
  return by ? [...list].sort(by) : list;
}

// Every card carries its own position in `clips`, so filtering the grid can
// never make a card open the wrong clip. Anything that reorders or removes
// from `clips` has to call this.
function reindex() {
  clips.forEach((c, i) => { c._i = i; });
}

// Everything a clip could be remembered by. You rarely recall which field the
// phrase you are searching for actually lives in, so they all match.
function haystack(c, r) {
  const seo = c.seo || {};
  return [
    c.title, seo.title, seo.description, seo.hook_text,
    c.hook_sentence, c.first_line, c.virality_reason,
    (seo.about || {}).subject, (seo.about || {}).genre, c.subject_override,
    (c.scene || {}).scene,
    (seo.tags || []).join(" "), (seo.hashtags || []).join(" "),
    c.file, r && r.source_title,
  ].filter(Boolean).join(" ").toLowerCase();
}

// Was this run made inside the selected window? "Today" is the calendar day,
// not the last 24 hours — a clip made last night is not one you made today.
function inWindow(ts) {
  if (libWhen === "all") return true;
  if (!ts) return false;
  const made = new Date(ts * 1000);
  const days = Number(libWhen);
  if (days === 1) return made.toDateString() === new Date().toDateString();
  return Date.now() - made.getTime() <= days * 86400000;
}

function whenMade(ts) {
  if (!ts) return "";
  const d = new Date(ts * 1000);
  const days = Math.floor((Date.now() - d.getTime()) / 86400000);
  if (days <= 0) return "today";
  if (days === 1) return "yesterday";
  if (days < 7) return `${days} days ago`;
  return d.toLocaleDateString();
}

// The four parts a clip's score is made of, as bars, each titled with what it
// measures. Only the parts that were actually measured are drawn.
function scoreBars(card, cls = "sc-bars", numbers = false) {
  return `<div class="${cls}">${card.parts.map((p) => `
    <span class="scb" title="${esc(p.label)} ${p.value}/100 · ${esc(p.why)}">
      <em>${esc(p.label)}${numbers ? `<small>${esc(p.value)}</small>` : ""}</em>
      <i><b style="width:${p.value}%"></b></i>
    </span>`).join("")}</div>`;
}

// What the edit did, as a few words for the card's flags.
function editFlags(c) {
  const e = c.edit || {};
  const out = [];
  if (e.captions && e.captions !== "off") out.push("captions");
  if (e.removed_seconds) out.push(`−${Number(e.removed_seconds).toFixed(1)}s`);
  if ((e.broll || []).length) out.push("B-roll");
  return out;
}

// The chips along the bottom of a card, most important first. They share one
// row with the duration, and any that don't fit drop off the end whole, so
// the order is the priority: what needs fixing, how it did, what it's filed
// under, then what the edit did. Hovering the row lists all of them.
function cardFlags(c, seo, filed) {
  const f = [];
  if (!seo) f.push({ text: "no title yet", cls: "need" });
  if (c.performance) {
    f.push({ text: `${fmtViews(c.performance.views)} ${I18N.t("views")}`, cls: "views" });
  } else if (c.youtube) {
    f.push({ text: "on YouTube" });
  }
  if (filed) f.push({ text: filed, cls: "subj" });
  if (c.muted) f.push({ text: "muted" });
  if (c.edited) f.push({ text: "trimmed" });
  editFlags(c).forEach((text) => f.push({ text }));
  if (c.saved_to) f.push({ text: "saved" });
  if (!f.length) return "";
  return `<div class="flag" title="${esc(f.map((x) => x.text).join(" · "))}">${
    f.map((x) => `<span${x.cls ? ` class="${x.cls}"` : ""}>${esc(x.text)}</span>`).join("")}</div>`;
}

function clipCard(c) {
  const i = c._i;
  const seo = c.seo || null;
  const card = c.scorecard || null;
  const title = (seo && seo.title) || c.title || "Untitled";
  const sub = (seo && seo.hook_text) || c.hook_sentence
    || (c.start_time != null ? `${clock(c.start_time)} → ${clock(c.end_time)}` : "");
  const rank = c.rank || c.index;
  // What the clip is filed under, on the card itself, so a clip labelled with
  // the wrong game is visible at a glance instead of only after upload.
  const filed = c.subject_override || (seo && seo.about && seo.about.subject) || "";
  return `
    <div class="clip${rank === 1 ? " first" : ""}" data-i="${i}" style="animation-delay:${Math.min(i, 12) * 45}ms">
      <div class="thumb">
        <input type="checkbox" class="pick" data-pick="${i}" aria-label="${esc(title)}">
        <video src="${esc(clipSrc(c))}#t=0.5" preload="metadata" muted playsinline data-i="${i}"></video>
        <div class="veil"><span class="pbtn"><svg><use href="#i-play"/></svg></span></div>
        <span class="rank">${rank ? `#${esc(rank)}` : ""}${
          c.score != null ? `<i class="${card ? `g-${esc(card.grade.key)}` : ""}"
            title="${card ? esc(card.grade.label) : ""}">★ ${esc(c.score)}</i>` : ""}</span>
        <div class="tbar">
          ${cardFlags(c, seo, filed)}
          <span class="dur">${c.duration != null ? clock(c.duration) : ""}</span>
        </div>
      </div>
      <div class="ct">${esc(title)}</div>
      <div class="cm">${esc(sub)}</div>
      ${card && card.parts.length ? `<div class="sc">${scoreBars(card)}${
        card.reason ? `<p class="sc-why" title="${esc(card.reason)}">${esc(card.reason)}</p>` : ""}</div>` : ""}
      <div class="cq">
        ${seo ? `<button class="qbtn" data-copy="title" data-i="${i}">Copy title</button>
        <button class="qbtn" data-copy="tags" data-i="${i}">Copy tags</button>` : ""}
        ${seo && seo.description ? `<button class="qbtn" data-copy="description" data-i="${i}">Copy description</button>` : ""}
        <button class="qbtn" data-show="${i}"
          title="${esc(c.path || c.file || "")}">Show file</button>
      </div>
    </div>`;
}

function renderClips() {
  const count = clips.length;
  $("gCount").textContent = count;
  $("gCount").classList.toggle("hidden", !count);
  $("results").classList.toggle("hidden", !count);

  const terms = libQ.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const filtering = terms.length > 0 || libWhen !== "all";
  shown = [];

  $("clips").innerHTML = runs.map((r) => {
    // The date belongs to the run — every clip in it was made at once — while
    // the search is per clip, so a run can survive on just one of its clips.
    const keep = sortClips(inWindow(r.created_at)
      ? r.clips.filter((c) => terms.every((t) => c._hay.includes(t)))
      : []);
    if (!keep.length) return "";

    const cards = keep.map((c) => { shown.push(c._i); return clipCard(c); }).join("");
    // Counted across the whole run, not the filtered view: the button rewrites
    // every clip in the run, so it must not promise less than it does.
    const missing = r.clips.filter((c) => !c.seo).length;
    return `
      <section class="run" data-run="${esc(r.id)}">
        <div class="run-head">
          <div class="run-id">
            <h3>${esc(r.source_title || "Clips from an earlier run")}</h3>
            <span>${keep.length < r.clips.length
                ? `${keep.length} of ${r.clips.length} clips`
                : `${r.clips.length} clip${r.clips.length > 1 ? "s" : ""}`}
              · ${esc(whenMade(r.created_at))}</span>
          </div>
          <div class="run-actions">
            <button class="btn yt sm" data-ytrun="${esc(r.id)}"
              title="Review every clip's title, tags and schedule, then upload them one by one">
              <svg><use href="#i-yt"/></svg>Upload all</button>
            <button class="btn ghost sm" data-seorun="${esc(r.id)}"
              data-missing="${missing}">
              <svg><use href="#i-spark"/></svg>${missing ? "Write titles &amp; tags" : "Rewrite titles"}</button>
            <button class="btn ghost sm" data-openrun="${esc(r.id)}"
              title="${esc(r.shorts_dir || "")}">
              <svg><use href="#i-folder"/></svg>Folder</button>
            ${["running", "queued"].includes(r.status) ? "" : `
            <button class="btn ghost sm" data-pickrun="${esc(r.id)}"
              title="${esc(I18N.t("Pick several clips to delete at once"))}">
              <svg><use href="#i-check"/></svg>${esc(I18N.t("Select"))}</button>
            <button class="btn ghost sm" data-delrun="${esc(r.id)}"
              title="Delete this run: its clips, its folder and the video it downloaded">
              <svg><use href="#i-trash"/></svg>Delete</button>`}
          </div>
          <div class="pick-bar">
            <span class="pick-n" role="status"></span>
            <button class="btn ghost sm" data-pickall>${esc(I18N.t("Select all"))}</button>
            <button class="btn danger sm" data-pickdel>
              <svg><use href="#i-trash"/></svg>${esc(I18N.t("Delete selected"))}</button>
            <button class="btn ghost sm" data-pickoff>${esc(I18N.t("Cancel"))}</button>
          </div>
        </div>
        <div class="clips">${cards}</div>
      </section>`;
  }).join("");

  $("libEmpty").classList.toggle("hidden", !count || shown.length > 0);
  $("libCount").classList.toggle("hidden", !filtering || !shown.length);
  $("libCount").textContent =
    `${shown.length} of ${count} clip${count === 1 ? "" : "s"}`;
  $("libQClear").classList.toggle("hidden", !libQ);

  $("clips").querySelectorAll(".clip").forEach((el) => {
    el.onclick = () => {
      if (el.closest(".run").dataset.run === pickRun) togglePick(clips[+el.dataset.i]);
      else openPlayer(+el.dataset.i);
    };
  });
  $("clips").querySelectorAll("[data-pick]").forEach((b) => {
    b.onclick = (e) => { e.stopPropagation(); togglePick(clips[+b.dataset.pick]); };
  });
  $("clips").querySelectorAll("[data-pickrun]").forEach((b) => {
    b.onclick = () => { pickRun = b.dataset.pickrun; picked.clear(); drawPicks(); };
  });
  $("clips").querySelectorAll("[data-pickall]").forEach((b) => { b.onclick = pickAll; });
  $("clips").querySelectorAll("[data-pickdel]").forEach((b) => { b.onclick = deletePicked; });
  $("clips").querySelectorAll("[data-pickoff]").forEach((b) => { b.onclick = pickOff; });
  // Only what is on screen stays picked, so a search can never leave a clip
  // out of sight and about to be deleted.
  const visible = new Set(shown.map((i) => clips[i]).filter((c) => jobOf(c) === pickRun)
    .map((c) => c.file));
  [...picked].forEach((f) => { if (!visible.has(f)) picked.delete(f); });
  if (!visible.size) pickRun = null;
  drawPicks();
  // Clips restored from an older folder have no recorded length; the file
  // itself knows, so fill it in as soon as the browser reads the header.
  $("clips").querySelectorAll(".thumb video").forEach((v) => {
    v.addEventListener("loadedmetadata", () => {
      const c = clips[+v.dataset.i];
      if (!c || c.duration != null || !isFinite(v.duration)) return;
      c.duration = Math.round(v.duration * 10) / 10;
      const tag = v.closest(".thumb").querySelector(".dur");
      if (tag) tag.textContent = clock(c.duration);
    }, { once: true });
  });
  $("clips").querySelectorAll("[data-copy]").forEach((b) => {
    b.onclick = (e) => {
      e.stopPropagation();
      const c = clips[+b.dataset.i];
      const seo = (c && c.seo) || {};
      const what = b.dataset.copy;
      if (what === "title") copy(seo.title, "Title copied");
      else if (what === "description") copy(seo.description, "Description copied");
      else copy((seo.tags || []).join(", "), "Tags copied");
    };
  });
  $("clips").querySelectorAll("[data-show]").forEach((b) => {
    b.onclick = (e) => { e.stopPropagation(); showClipFile(clips[+b.dataset.show]); };
  });
  $("clips").querySelectorAll("[data-ytrun]").forEach((b) => {
    b.onclick = () => openBulk(b.dataset.ytrun);
  });
  $("clips").querySelectorAll("[data-seorun]").forEach((b) => {
    b.onclick = () => writeSeoForRun(b.dataset.seorun, b, +b.dataset.missing === 0);
  });
  $("clips").querySelectorAll("[data-delrun]").forEach((b) => {
    const r = runs.find((x) => x.id === b.dataset.delrun) || {};
    b.onclick = () => deleteRun(b.dataset.delrun, r.source_title || "");
  });
  $("clips").querySelectorAll("[data-openrun]").forEach((b) => {
    b.onclick = async () => {
      try {
        await api(`/api/jobs/${encodeURIComponent(b.dataset.openrun)}/reveal`,
                  json("POST", {}));
      } catch (e) {
        toast(e.message, true);
      }
    };
  });
}

// Picking several clips of one run to delete together. A long stream leaves
// dozens, and one at a time through the player was the only way to thin them.
// Kept by file name: a clip's position shifts whenever another one goes.
let pickRun = null;
const picked = new Set();

function pickRunClips() {
  return shown.map((i) => clips[i]).filter((c) => c && jobOf(c) === pickRun);
}
function togglePick(c) {
  if (!c) return;
  if (!picked.delete(c.file)) picked.add(c.file);
  drawPicks();
}
function pickAll() {
  const all = pickRunClips();
  const every = all.every((c) => picked.has(c.file));
  picked.clear();
  if (!every) all.forEach((c) => picked.add(c.file));
  drawPicks();
}
function pickOff() {
  pickRun = null;
  picked.clear();
  drawPicks();
}
// Classes only, never a redraw: that would load every thumbnail again on
// every tick of a box.
function drawPicks() {
  $("clips").querySelectorAll(".run").forEach((run) => {
    const on = pickRun !== null && run.dataset.run === pickRun;
    run.classList.toggle("picking", on);
    run.querySelectorAll(".clip").forEach((el) => {
      const c = clips[+el.dataset.i];
      const sel = on && !!c && picked.has(c.file);
      el.classList.toggle("picked", sel);
      el.querySelector(".pick").checked = sel;
    });
    if (!on) return;
    run.querySelector(".pick-n").textContent = `${I18N.t("Selected:")} ${picked.size}`;
    run.querySelector("[data-pickdel]").disabled = !picked.size;
  });
}

// Windows will not delete a video the page still has open.
function letGoOf(c) {
  // A thumbnail adds "#t=", a clip cut again "?v=".
  const mine = (v) => {
    const src = v.getAttribute("src") || "";
    return src === c.url || src.startsWith(`${c.url}#t=`) || src.startsWith(`${c.url}?v=`);
  };
  if (mine(mvid)) closeMini();
  [vid, ...document.querySelectorAll("#clips .thumb video")].filter(mine).forEach((v) => {
    v.pause();
    v.removeAttribute("src");
    v.load();
  });
}
async function deleteClipFile(c) {
  letGoOf(c);
  await api(`/api/jobs/${encodeURIComponent(jobOf(c))}/clips/${encodeURIComponent(c.file)}`,
            { method: "DELETE" });
}

function deletePicked() {
  const going = pickRunClips().filter((c) => picked.has(c.file));
  if (!going.length) return;
  ask(I18N.t("Delete the selected clips?"),
    `${I18N.t("Selected:")} ${going.length}. ${
      I18N.t("Their files are removed from your PC. This cannot be undone.")}`,
    async () => {
      let gone = 0, why = "";
      for (const c of going) {
        try { await deleteClipFile(c); gone++; } catch (e) { why = e.message; }
      }
      pickOff();
      await loadLibrary();
      const left = going.length - gone;
      if (left) toast(`${I18N.t("Clips deleted:")} ${gone}. ${I18N.t("Not deleted:")} ${left}. ${why}`, true);
      else toast(`${I18N.t("Clips deleted:")} ${gone}`);
    });
}

// Open the file manager with the clip's own file selected, so "where is this
// on my PC" is one click rather than a hunt through folders.
async function showClipFile(c) {
  if (!c) return;
  try {
    const d = await api(`/api/jobs/${encodeURIComponent(jobOf(c))}/reveal`,
                        json("POST", { file: c.file }));
    toast(d.opened || "Opened in your files.");
  } catch (e) {
    toast(e.message, true);
  }
}

async function copy(text, okMsg) {
  const value = String(text ?? "").trim();
  if (!value) { toast("Nothing to copy yet."); return false; }
  try {
    await navigator.clipboard.writeText(value);
  } catch (_) {
    // Clipboard API needs a secure context; a hidden textarea always works.
    const ta = document.createElement("textarea");
    ta.value = value;
    ta.style.cssText = "position:fixed;opacity:0";
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand("copy"); } catch (_) { /* nothing left to try */ }
    ta.remove();
  }
  toast(okMsg || "Copied");
  return true;
}

// Writing metadata costs an LLM call, and for clips with no transcript on
// record a short transcription too — so it runs on request, not on load.
async function writeSeoForRun(runId, btn, force) {
  const label = btn ? btn.innerHTML : "";
  if (btn) { btn.disabled = true; btn.textContent = "Writing…"; }
  try {
    await api(`/api/jobs/${encodeURIComponent(runId)}/seo${force ? "?force=true" : ""}`,
              { method: "POST" });
    const at = cur;
    await loadLibrary();
    if (at > -1 && clips[at]) renderSeo();
    toast("Titles, descriptions and tags are ready — copy them from any clip.");
  } catch (e) {
    // Flagged as an error so it reads as one and stays up longer — this is
    // the message that explains why the titles did not change.
    toast(e.message || "Could not write the metadata.", true);
  } finally {
    if (btn) { btn.disabled = false; btn.innerHTML = label; }
  }
}

// ---------------------------------------------------------------- player

const vid = $("pVideo");

function openPlayer(i) {
  const c = clips[i];
  if (!c) return;
  cur = i;
  closeMini();

  vid.src = clipSrc(c);
  vid.muted = false;
  vid.currentTime = 0;
  $("pTitle").textContent = (c.seo && c.seo.title) || c.title || "Untitled";
  $("pMeta").textContent = [
    c.rank ? `#${c.rank} of this run` : "",
    c.start_time != null ? `${clock(c.start_time)} → ${clock(c.end_time)}` : "",
    c.duration != null ? `${c.duration}s` : "",
    c.score != null ? (c.scorecard ? `${c.scorecard.grade.label} · score ${c.score}`
                                   : `score ${c.score}`) : "",
    c.muted ? "muted" : "",
    c.performance ? `${Number(c.performance.views).toLocaleString()} views on YouTube` : "",
  ].filter(Boolean).join(" · ");
  renderWhy(c);
  $("pDownload").href = c.url;
  $("pDownload").setAttribute("download", c.file || "short.mp4");

  body.classList.add("player-on");
  $("player").classList.remove("trim-on", "cap-on");
  closeFrame();
  $("pCapBtn").classList.toggle("hidden", !canFixCaptions(c));
  $("pFrameBtn").classList.toggle("hidden", !canFrame(c));
  $("pTextBtn").classList.toggle("hidden", !canFrame(c));
  $("pReactBtn").classList.toggle("hidden", !canFrame(c));
  $("pZoomBtn").classList.toggle("hidden", !canFrame(c));
  $("player").classList.remove("text-on", "react-on", "zoom-on");
  drawBusy();
  renderSeo();
  setMuteIcon();
  vid.play().catch(() => {});
}

// Why this clip ranked where it did, at the top of Boost: the grade, the
// model's own sentence, the four parts, and what the edit did to it.
function renderWhy(c) {
  const el = $("pWhy");
  const card = c && c.scorecard;
  const edit = editSummary(c);
  if (!card && !edit) { el.innerHTML = ""; return; }
  el.innerHTML = (card ? `
    <div class="why-head">
      <span class="why-score g-${esc(card.grade.key)}">${esc(card.score)}</span>
      <div><b>${esc(card.grade.label)}</b><span><span>Why it ranked</span>${c.rank ? ` #${esc(c.rank)}` : ""}</span></div>
    </div>
    ${card.reason ? `<p class="why-reason">${esc(card.reason)}</p>` : ""}
    ${card.parts.length ? scoreBars(card, "why-bars", true) : ""}
    ${card.notes.length ? `<ul class="why-notes">${
      card.notes.map((n) => `<li>${esc(n)}</li>`).join("")}</ul>` : ""}` : "")
    + (edit ? `<p class="why-edit"><b>Edited</b> ${esc(edit)}</p>` : "");
}

function editSummary(c) {
  const e = (c && c.edit) || null;
  if (!e) return "";
  const bits = [];
  if (e.captions && e.captions !== "off") bits.push(`${e.captions} captions`);
  if (e.cuts) bits.push(`${e.cuts} pause${e.cuts > 1 ? "s" : ""} cut (${Number(e.removed_seconds || 0).toFixed(1)}s)`);
  if (e.punch_ins) bits.push(`${e.punch_ins} punch-in${e.punch_ins > 1 ? "s" : ""}`);
  if ((e.emoji || []).length) bits.push(`${e.emoji.length} emoji`);
  if ((e.broll || []).length) bits.push(`B-roll: ${e.broll.join(", ")}`);
  return bits.join(" · ");
}

function closePlayer() {
  body.classList.remove("player-on");
  $("player").classList.remove("trim-on", "seo-on", "cap-on", "text-on", "react-on", "zoom-on");
  closeFrame();
  vid.pause();
  feedbackMaybeAsk();
}
$("pClose").onclick = closePlayer;
$("player").addEventListener("click", (e) => { if (e.target === $("player")) closePlayer(); });

function setPlayIcon() {
  const on = !vid.paused;
  $("pPlay").querySelector("use").setAttribute("href", on ? "#i-pause" : "#i-play");
  $("pPlay").querySelector("span").textContent = on ? "Pause" : "Play";
  $("player").classList.toggle("paused", vid.paused);
}

function togglePlay() {
  if (vid.paused) vid.play().catch(() => {}); else vid.pause();
}
$("pPlay").onclick = togglePlay;
$("pTap").onclick = togglePlay;
vid.addEventListener("play", setPlayIcon);
vid.addEventListener("pause", setPlayIcon);

function setMuteIcon() {
  $("pMute").querySelector("use").setAttribute("href", vid.muted ? "#i-mute" : "#i-vol");
  $("pMute").querySelector("span").textContent = vid.muted ? "Muted" : "Sound";
  $("pMute").classList.toggle("on", vid.muted);
}
$("pMute").onclick = () => { vid.muted = !vid.muted; setMuteIcon(); };
$("pShow").onclick = () => showClipFile(clips[cur]);

vid.addEventListener("timeupdate", () => {
  const f = vid.duration ? vid.currentTime / vid.duration : 0;
  $("pScrubFill").style.width = `${f * 100}%`;
  $("pScrubKnob").style.left = `${f * 100}%`;
  $("pNow").textContent = clock(vid.currentTime);
});
vid.addEventListener("loadedmetadata", () => { $("pDur").textContent = clock(vid.duration); });
vid.addEventListener("ended", () => { vid.currentTime = 0; vid.play().catch(() => {}); });

function scrubTo(e) {
  const r = $("pScrub").getBoundingClientRect();
  const f = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width));
  if (vid.duration) vid.currentTime = f * vid.duration;
}
$("pScrub").addEventListener("pointerdown", (e) => {
  scrubTo(e);
  const move = (ev) => scrubTo(ev);
  const up = () => {
    window.removeEventListener("pointermove", move);
    window.removeEventListener("pointerup", up);
  };
  window.addEventListener("pointermove", move);
  window.addEventListener("pointerup", up);
});

document.addEventListener("keydown", (e) => {
  if (/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) return;
  // A question on screen is answered before anything behind it hears a key:
  // Esc on "Delete this clip?" used to close the player and leave the
  // question hanging over the page, and T or C opened panels underneath it.
  if (!$("confirm").classList.contains("hidden")) {
    if (e.key === "Escape") closeAsk();
    return;
  }
  if (!$("bulk").classList.contains("hidden")) {
    if (e.key === "Escape") closeBulk();
    return;
  }
  if (!$("feedback").classList.contains("hidden")) {
    if (e.key === "Escape") closeFeedback();
    return;
  }
  if (!$("subscribe").classList.contains("hidden")) {
    if (e.key === "Escape") closeSubscribe();
    return;
  }
  if (body.classList.contains("welcome-on")) {
    if (e.key === "Escape") closeWelcome();
    return;
  }
  if (!body.classList.contains("player-on")) {
    if (e.key === "Escape" && body.classList.contains("drawer-on")) body.classList.remove("drawer-on");
    else if (e.key === "Escape" && pickRun !== null) pickOff();
    return;
  }
  const k = e.key.toLowerCase();
  if (e.key === "Escape") { closePlayer(); }
  else if (e.key === " ") { e.preventDefault(); togglePlay(); }
  else if (k === "m") { vid.muted = !vid.muted; setMuteIcon(); }
  else if (k === "t") { toggleTrim(); }
  else if (k === "c") { toggleCaptions(); }
  else if (k === "r") { toggleFrame(); }
  else if (k === "w") { toggleText(); }
  else if (k === "e") { toggleReaction(); }
  else if (k === "z") { toggleZoom(); }
  else if (k === "b") { toggleSeo(); }
  else if (k === "f") { showClipFile(clips[cur]); }
  else if (e.key === "ArrowRight") { vid.currentTime = Math.min(vid.duration || 0, vid.currentTime + 2); }
  else if (e.key === "ArrowLeft") { vid.currentTime = Math.max(0, vid.currentTime - 2); }
  // Step through what is actually on screen. With a filter applied, the clip
  // after this one is the next visible card, not the next array entry.
  else if (e.key === "ArrowDown") { stepClip(1); }
  else if (e.key === "ArrowUp") { stepClip(-1); }
});

// ---------------------------------------------------------------- upload metadata

function seoField(label, id, value, opts = {}) {
  const tag = opts.multiline ? "textarea" : "input";
  const attrs = opts.multiline ? `rows="${opts.rows || 7}"` : `type="text"`;
  return `
    <div class="sf">
      <div class="sf-top">
        <span>${esc(label)}</span>
        ${opts.count ? `<i class="sf-count">${String(value || "").length}/${opts.count}</i>` : ""}
        <button class="qbtn" data-seocopy="${id}">Copy</button>
      </div>
      <${tag} id="${id}" ${attrs} spellcheck="false">${
        opts.multiline ? esc(value || "") : ""}</${tag}>
    </div>`;
}

// Which app the Boost panel is packaging for. Remembered across clips, since
// someone posting a batch to Instagram posts all of it to Instagram.
let seoPlatform = "yt";
const SEO_PLATFORMS = [["yt", "YouTube Shorts"], ["ig", "Instagram Reels"], ["tt", "TikTok"]];

// A ranked list of options -- titles, descriptions, captions -- that fill a
// box when tapped. The score leads, so the order reads at a glance.
function optionList(label, key, options, current, field) {
  if (options.length < 2) return "";
  return `
    <div class="sf">
      <div class="sf-top"><span>${esc(label)}</span></div>
      <div class="topts">${options.map((o, k) => `
        <button class="topt${o[field] === current ? " on" : ""}" data-${key}="${k}"
          title="${esc(scoreNote(o))}">
          <b>${esc(o.score)}</b><span class="topt-text">${esc(o[field])}</span><i>${esc(o.angle || "")}</i>
        </button>`).join("")}</div>
    </div>`;
}

// ---------------------------------------------------------------- posting
//
// TikTok and Instagram cannot be posted to from here (webapp/post_plan.py says
// why), so the app does everything but the last click: the caption copied,
// the file shown, the upload page opened -- and, for later, a reminder.

const POST_FIELDS = { instagram: ["sfIgCaption", "sfIgTags"], tiktok: ["sfTtCaption", "sfTtTags"] };
const POST_NAMES = { instagram: "Instagram", tiktok: "TikTok" };

function postKit(platform) {
  const name = POST_NAMES[platform];
  const later = platform === "tiktok"
    ? "TikTok's own upload page can also schedule a post up to 10 days ahead."
    : "";
  return `<div class="postkit" data-kit="${platform}">
      <div class="postkit-row">
        <button class="btn primary" data-postnow="${platform}">Post it on ${esc(name)}</button>
        <span class="sf-hint">Copies the caption and hashtags, shows the file, and opens ${esc(name)}. Drag the file in and paste.</span>
      </div>
      <div class="postkit-row">
        <input type="datetime-local" data-planwhen="${platform}" aria-label="When to post it">
        <button class="btn" data-plan="${platform}">Remind me then</button>
      </div>
      <p class="sf-hint">A desktop reminder at that time, while ClipMint is open. ${esc(later)}${
        platform === "instagram" ? ` <button class="linkish" data-metaplanner>Schedule it in Meta Business Suite instead</button>` : ""}</p>
      <ul class="plan-list" data-planlist="${platform}"></ul>
    </div>`;
}

function postText(platform) {
  const [capId, tagId] = POST_FIELDS[platform];
  const caption = ($(capId) && $(capId).value || "").trim();
  const tags = ($(tagId) && $(tagId).value || "").trim();
  // A caption that already carries its hashtags does not get them twice.
  const missing = tags.split(/\s+/).filter((t) => t && !caption.includes(t)).join(" ");
  return missing ? `${caption}\n\n${missing}` : caption;
}

function drawPlans(box, items) {
  for (const platform of Object.keys(POST_NAMES)) {
    const ul = box.querySelector(`[data-planlist="${platform}"]`);
    if (!ul) continue;
    const mine = items.filter((i) => i.platform === platform);
    ul.innerHTML = mine.map((i) => {
      const when = new Date(i.at);
      const past = when < new Date();
      return `<li class="${past ? "past" : ""}">${esc(when.toLocaleString([], { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }))}${past ? ` <em>${esc(I18N.t("due"))}</em>` : ""} <button class="linkish" data-unplan="${esc(i.id)}">${esc(I18N.t("Remove"))}</button></li>`;
    }).join("");
  }
}

function wirePostKits(box, c) {
  const job = jobOf(c);
  const plans = () => api(`/api/post-plan?job=${encodeURIComponent(job)}&file=${encodeURIComponent(c.file)}`)
    .then((d) => drawPlans(box, d.items || [])).catch(() => {});
  plans();
  box.querySelectorAll("[data-postnow]").forEach((b) => {
    b.onclick = async () => {
      const platform = b.dataset.postnow;
      await copy(postText(platform), `Caption copied. Opening ${POST_NAMES[platform]}…`);
      try {
        await api(`/api/jobs/${encodeURIComponent(job)}/post-kit`,
                  json("POST", { file: c.file, platform }));
      } catch (e) { toast(e.message, true); }
    };
  });
  box.querySelectorAll("[data-plan]").forEach((b) => {
    const platform = b.dataset.plan;
    const input = box.querySelector(`[data-planwhen="${platform}"]`);
    if (input && !input.value) {
      // Tomorrow at six in the evening, a common time to post.
      const t = new Date(); t.setDate(t.getDate() + 1); t.setHours(18, 0, 0, 0);
      input.value = new Date(t - t.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
    }
    b.onclick = async () => {
      const at = input && input.value ? new Date(input.value) : null;
      if (!at || isNaN(at)) { toast("Pick a time first."); return; }
      try {
        const d = await api(`/api/jobs/${encodeURIComponent(job)}/post-plan`,
                            json("POST", { file: c.file, platform, at: at.toISOString() }));
        drawPlans(box, d.items || []);
        toast(`I'll remind you to post it on ${POST_NAMES[platform]}.`);
      } catch (e) { toast(e.message, true); }
    };
  });
  box.querySelectorAll("[data-planlist]").forEach((ul) => {
    ul.onclick = async (ev) => {
      const btn = ev.target.closest("[data-unplan]");
      if (!btn) return;
      try { await api(`/api/post-plan/${encodeURIComponent(btn.dataset.unplan)}`, { method: "DELETE" }); }
      catch (_) { /* already gone */ }
      plans();
    };
  });
  const meta = box.querySelector("[data-metaplanner]");
  if (meta) {
    meta.onclick = async () => {
      await copy(postText("instagram"), "Caption copied. Opening Meta Business Suite…");
      try { await api("/api/open-upload?what=meta-planner", { method: "POST" }); } catch (_) { /* a nicety */ }
    };
  }
}

function renderSeo() {
  const c = clips[cur];
  const box = $("seoBody");
  if (!c) { box.innerHTML = ""; return; }

  const seo = c.seo;
  $("seoRedo").textContent = seo ? "Rewrite" : "Write it now";
  $("seoCopyAll").disabled = !seo;
  $("seoMsg").innerHTML = "";

  if (!seo) {
    box.innerHTML = `
      <p class="seo-empty">This clip has no upload metadata yet — it was made before
        the app started writing it, or the write failed.<br><br>
        <b>Write it now</b> listens to this clip and writes a title, a description,
        tags, an on-screen hook, and captions for Instagram Reels and TikTok, from
        what is actually said in it.</p>`;
    return;
  }

  const options = seo.title_options || [];
  const descOptions = seo.description_options || [];
  const tagOptions = seo.tag_options || [];
  const reels = seo.reels || null;
  const tiktok = seo.tiktok || null;
  const capOptions = (reels && reels.caption_options) || [];
  const madeFromYoutube = (reels && reels.generated === false) || (tiktok && tiktok.generated === false);
  const socialNote = !reels && !tiktok
    ? `<p class="seo-why warnish">This clip was packaged before the app wrote Instagram and TikTok
         captions. Hit Rewrite to have them written for each app.</p>`
    : madeFromYoutube && seo.generated !== false
      ? `<p class="seo-why warnish">Made from the YouTube text, because writing these
           didn't work this time. Hit Rewrite to have them written for this app.</p>`
      : "";

  box.innerHTML =
    aboutField(c, seo)
    + `<div class="ptabs" role="tablist">${SEO_PLATFORMS.map(([k, name]) => `
        <button class="ptab${k === seoPlatform ? " on" : ""}" role="tab" data-plat="${k}"
          aria-selected="${k === seoPlatform}">${esc(name)}</button>`).join("")}</div>`

    // ---- YouTube Shorts
    + `<div class="pbody" data-pbody="yt"${seoPlatform === "yt" ? "" : " hidden"}>`
    + seoField("Title — paste into YouTube's title box", "sfTitle", seo.title, { count: 100 })
    + optionList("Title options, best first — tap one to use it", "topt", options, seo.title, "title")
    + seoField("Description", "sfDesc", seo.description, { multiline: true, rows: 8 })
    + optionList("Description options, best first — tap one to use it", "dopt", descOptions,
                 seo.description, "description")
    + seoField("Tags — paste into the tags box", "sfTags", (seo.tags || []).join(", "),
               { multiline: true, rows: 3 })
    + (tagOptions.length ? `
      <div class="sf">
        <div class="sf-top"><span>More tags, best first — tap to add or remove</span>
          <i class="sf-count" id="sfTagCount"></i></div>
        <div class="tchips">${tagOptions.map((o, k) => `
          <button class="tchip" data-tchip="${k}"
            title="${esc([o.kind, o.score != null ? `score ${o.score}` : ""].filter(Boolean).join(" · "))}">${
            esc(o.tag)}${o.score != null ? `<small>${esc(o.score)}</small>` : ""}</button>`
        ).join("")}</div>
      </div>` : "")
    + seoField("On-screen hook for the first 2 seconds", "sfHook", seo.hook_text)
    + (seo.search_phrase
        ? `<p class="seo-why"><b>Ranks for:</b> ${esc(seo.search_phrase)}</p>` : "")
    + (seo.why_it_works
        ? `<p class="seo-why"><b>Why this one travels:</b> ${esc(seo.why_it_works)}</p>` : "")
    + uploadBox()
    + `</div>`

    // ---- Instagram Reels
    + `<div class="pbody" data-pbody="ig"${seoPlatform === "ig" ? "" : " hidden"}>`
    + seoField("Caption — paste into Instagram", "sfIgCaption", reels ? reels.caption : "",
               { multiline: true, rows: 6, count: 2200 })
    + `<p class="sf-hint">The first 125 characters show before “more”, so the hook and the search words go there.</p>`
    + optionList("Caption options, best first — tap one to use it", "copt", capOptions,
                 reels ? reels.caption : "", "caption")
    + seoField("Hashtags", "sfIgTags", reels ? (reels.hashtags || []).join(" ") : "")
    + seoField("Cover text — 2 to 5 words, kept in the middle for the 3:4 grid", "sfIgCover",
               reels ? reels.cover_text : "", { count: 40 })
    + seoField("Alt text — Advanced settings, Accessibility", "sfIgAlt",
               reels ? reels.alt_text : "", { count: 100 })
    + postKit("instagram")
    + `</div>`

    // ---- TikTok
    + `<div class="pbody" data-pbody="tt"${seoPlatform === "tt" ? "" : " hidden"}>`
    + seoField("Caption — paste into TikTok", "sfTtCaption", tiktok ? tiktok.caption : "",
               { multiline: true, rows: 6, count: 4000 })
    + seoField("Hashtags", "sfTtTags", tiktok ? (tiktok.hashtags || []).join(" ") : "")
    + postKit("tiktok")
    + `</div>`

    + socialNote
    + (seo.generated === false
        ? `<p class="seo-why warnish">Written from the clip's own hook line — the model
             wasn't reachable. Hit Rewrite to have it written properly.</p>` : "");

  // Single-line boxes are filled here rather than in the markup, so a quote
  // or an angle bracket in a title can never break out of an attribute.
  $("sfTitle").value = seo.title || "";
  $("sfHook").value = seo.hook_text || "";
  $("sfIgTags").value = reels ? (reels.hashtags || []).join(" ") : "";
  $("sfIgCover").value = reels ? reels.cover_text || "" : "";
  $("sfIgAlt").value = reels ? reels.alt_text || "" : "";
  $("sfTtTags").value = tiktok ? (tiktok.hashtags || []).join(" ") : "";
  renderUploadBox();
  if (!ytu) loadYtu().then(renderUploadBox);
  wirePostKits(box, c);

  box.querySelectorAll("[data-plat]").forEach((b) => {
    b.onclick = () => {
      seoPlatform = b.dataset.plat;
      box.querySelectorAll("[data-plat]").forEach((x) => {
        x.classList.toggle("on", x === b);
        x.setAttribute("aria-selected", String(x === b));
      });
      box.querySelectorAll("[data-pbody]").forEach((p) => { p.hidden = p.dataset.pbody !== seoPlatform; });
    };
  });

  box.querySelectorAll("[data-seocopy]").forEach((b) => {
    b.onclick = () => {
      const el = $(b.dataset.seocopy);
      copy(el && el.value, "Copied");
    };
  });

  // Every box with a limit keeps its count live: each app rejects or cuts
  // text past its own limit, whoever typed it.
  box.querySelectorAll(".sf").forEach((sf) => {
    const count = sf.querySelector(".sf-count");
    const input = sf.querySelector("input, textarea");
    const limit = count && Number((count.textContent.split("/")[1] || "").trim());
    if (!count || !input || !limit) return;
    const paint = () => {
      count.textContent = `${input.value.length}/${limit}`;
      count.classList.toggle("over", input.value.length > limit);
    };
    input.addEventListener("input", paint);
    paint();
  });

  // Editing was already possible; keeping the edit was not. Every box now
  // arms the Save button, so a title you rewrote survives closing the panel
  // instead of being thrown away the next time this renders.
  seoDirty = false;
  $("seoSave").disabled = true;
  $("seoSave").textContent = "Save changes";
  ["sfSubject", "sfTitle", "sfDesc", "sfTags", "sfHook", "sfIgCaption", "sfIgTags",
   "sfIgCover", "sfIgAlt", "sfTtCaption", "sfTtTags"].forEach((id) => {
    const el = $(id);
    if (el) el.addEventListener("input", markSeoDirty);
  });

  // A ranked option goes into its box rather than straight to disk, so it can
  // be tweaked first and is kept by the same Save as typed text.
  const wireOptions = (key, list, field, target) => {
    box.querySelectorAll(`[data-${key}]`).forEach((b) => {
      b.onclick = () => {
        const o = list[+b.dataset[key]];
        if (!o) return;
        $(target).value = o[field];
        $(target).dispatchEvent(new Event("input"));
        box.querySelectorAll(`[data-${key}]`).forEach((x) => x.classList.toggle("on", x === b));
      };
    });
  };
  wireOptions("topt", options, "title", "sfTitle");
  wireOptions("dopt", descOptions, "description", "sfDesc");
  wireOptions("copt", capOptions, "caption", "sfIgCaption");

  // The chips and the tag box are one list seen two ways: toggling a chip
  // edits the box, and typing in the box relights the chips.
  const tagsBox = $("sfTags");
  const current = () => tagsBox.value.split(",").map((t) => t.trim().toLowerCase()).filter(Boolean);
  const paintChips = () => {
    const have = new Set(current());
    box.querySelectorAll("[data-tchip]").forEach((b) => {
      const o = tagOptions[+b.dataset.tchip];
      b.classList.toggle("on", !!o && have.has(o.tag));
    });
    const count = $("sfTagCount");
    if (count) {
      // YouTube counts the commas between tags against its 500 too.
      const used = current().join(",").length;
      count.textContent = `${used}/500`;
      count.classList.toggle("over", used > 500);
    }
  };
  box.querySelectorAll("[data-tchip]").forEach((b) => {
    b.onclick = () => {
      const o = tagOptions[+b.dataset.tchip];
      if (!o) return;
      const have = current();
      tagsBox.value = (have.includes(o.tag) ? have.filter((t) => t !== o.tag) : [...have, o.tag])
        .join(", ");
      paintChips();
      markSeoDirty();
    };
  });
  tagsBox.addEventListener("input", paintChips);
  paintChips();
}

// What the clip was filed under, and a box to put it right. The app names a
// game only when something on screen or in the clip confirms it; a person
// who knows better types the real name here and every rewrite after uses it.
function aboutField(c, seo) {
  const a = seo.about || {};
  const scene = c.scene || {};
  const kind = (a.content_type || scene.content_type || "").replace(/_/g, " ");
  const genre = a.genre || scene.genre || "";
  const by = {
    you: "you set this", on_screen_text: "named on screen", speech: "said in the clip",
    source_listing: "from the video's title", unmistakable: "recognised on screen",
    mentioned_in_video: "matches a name said in the video", frames: "seen on screen",
  }[a.by] || "";
  let hint;
  if (c.subject_override) {
    hint = `Filed under ${esc(c.subject_override)} because you said so.`;
  } else if (a.confirmed && a.subject) {
    hint = `Filed under <b>${esc(a.subject)}</b>${by ? ` — ${esc(by)}` : ""}. Wrong? Type the real name and hit Rewrite.`;
  } else if (a.guess) {
    hint = `Looks like it could be ${esc(a.guess)}, but nothing on screen confirms it, so the titles
      say ${genre ? `“${esc(genre)}”` : "what happens"} instead. Type the real name and hit Rewrite.`;
  } else {
    hint = "Not named. Type what this is — a game, a show, a topic — and hit Rewrite.";
  }
  return `
    <div class="sf">
      <div class="sf-top"><span>What's in this clip</span>
        ${kind ? `<i class="sf-count">${esc(kind)}${genre ? ` · ${esc(genre)}` : ""}</i>` : ""}</div>
      <input id="sfSubject" type="text" spellcheck="false" maxlength="80"
        value="${esc(c.subject_override || "")}"
        placeholder="${esc(a.subject || a.guess || "e.g. Fear to Fathom")}">
      <p class="sf-hint">${hint}</p>
    </div>`;
}

function scoreNote(o) {
  const parts = [`Score ${o.score}/100`];
  if (o.model_score != null) parts.push(`editor rubric ${o.model_score}`);
  if (o.check_score != null) parts.push(`the app's own check ${o.check_score}`);
  return parts.join(" · ");
}

let seoDirty = false;

function markSeoDirty() {
  seoDirty = true;
  $("seoSave").disabled = false;
}

// Save the words in the boxes, whoever wrote them. The server renames the mp4
// to match a new title, so the open player has to be pointed at the new name.
async function saveSeo() {
  const c = clips[cur];
  if (!c || !c.file) return;
  const btn = $("seoSave");
  btn.disabled = true;
  btn.textContent = "Saving…";
  $("seoMsg").innerHTML = "";
  try {
    const body = {
      title: $("sfTitle").value,
      description: $("sfDesc").value,
      tags: $("sfTags").value,
      hook_text: $("sfHook").value,
      subject: $("sfSubject") ? $("sfSubject").value : undefined,
      reels_caption: $("sfIgCaption").value,
      reels_hashtags: $("sfIgTags").value,
      reels_cover_text: $("sfIgCover").value,
      reels_alt_text: $("sfIgAlt").value,
      tiktok_caption: $("sfTtCaption").value,
      tiktok_hashtags: $("sfTtTags").value,
    };
    const d = await api(
      `/api/jobs/${encodeURIComponent(jobOf(c))}/clips/${encodeURIComponent(c.file)}/seo`,
      json("PUT", body));
    const renamed = d.file && d.file !== c.file;
    patchClip(c, { seo: d.seo, file: d.file, url: d.url, subject_override: d.subject_override });
    const said = renamed ? "Saved — the file was renamed to match." : "Saved.";
    if (!inPlayer(c)) { toast(said); return; }
    if (renamed) {
      const at = vid.currentTime, playing = !vid.paused;
      vid.src = `${d.url}?v=${Date.now()}`;
      vid.currentTime = at;
      if (playing) vid.play().catch(() => {});
      $("pDownload").href = d.url;
      $("pDownload").setAttribute("download", d.file);
    }
    $("pTitle").textContent = (d.seo && d.seo.title) || d.title || "Untitled";
    seoDirty = false;
    btn.textContent = "Saved";
    toast(said);
  } catch (e) {
    if (!inPlayer(c)) { toast(e.message, true); return; }
    $("seoMsg").innerHTML = `<div class="err">${esc(e.message)}</div>`;
    btn.disabled = false;
    btn.textContent = "Save changes";
  }
}
$("seoSave").onclick = saveSeo;

function toggleSeo() {
  const p = $("player");
  if (p.classList.contains("seo-on")) { p.classList.remove("seo-on"); return; }
  if (!clips[cur]) return;
  p.classList.remove("trim-on", "cap-on");
  closeFrame();
  renderSeo();
  p.classList.add("seo-on");
}
$("pSeoBtn").onclick = toggleSeo;
$("seoClose").onclick = () => $("player").classList.remove("seo-on");

$("seoCopyAll").onclick = () => {
  const c = clips[cur];
  if (!c || !c.seo) return;
  // Everything for the app whose tab is open: that is the one being posted to.
  if (seoPlatform === "ig") {
    copy([
      `${$("sfIgCaption").value}\n\n${$("sfIgTags").value}`.trim(),
      `COVER TEXT\n${$("sfIgCover").value}`,
      `ALT TEXT\n${$("sfIgAlt").value}`,
    ].join("\n\n"), "Caption, hashtags, cover and alt text copied.");
    return;
  }
  if (seoPlatform === "tt") {
    copy(`${$("sfTtCaption").value}\n\n${$("sfTtTags").value}`.trim(),
         "Caption and hashtags copied.");
    return;
  }
  copy([
    `TITLE\n${$("sfTitle").value}`,
    `DESCRIPTION\n${$("sfDesc").value}`,
    `TAGS\n${$("sfTags").value}`,
    `ON-SCREEN HOOK\n${$("sfHook").value}`,
  ].join("\n\n"), "Title, description, tags and hook copied.");
};

$("seoRedo").onclick = () => {
  const c = clips[cur];
  if (!c) return;
  // A rewrite replaces every box, including ones somebody typed by hand.
  // Losing your own title to a button you meant to press once is the kind of
  // thing you only forgive an app once.
  if (seoDirty || (c.seo && c.seo.edited)) {
    ask("Rewrite over your own words?",
        "This clip has a title you edited. Rewriting replaces it, along with the "
        + "description, tags, hook and the Instagram and TikTok captions.", rewriteSeo);
    return;
  }
  rewriteSeo();
};

async function rewriteSeo() {
  const c = clips[cur];
  if (!c) return;
  const btn = $("seoRedo");
  btn.disabled = true;
  busy(c, "Writing the title and tags…");
  $("seoMsg").innerHTML = "";
  try {
    // A name typed into "What's in this clip" is the reason to rewrite, so it
    // is saved first -- otherwise the rewrite would file the clip under the
    // very guess it was meant to correct.
    const typed = $("sfSubject") ? $("sfSubject").value.trim() : null;
    if (typed !== null && typed !== (c.subject_override || "")) {
      const s = await api(
        `/api/jobs/${encodeURIComponent(jobOf(c))}/clips/${encodeURIComponent(c.file)}/seo`,
        json("PUT", { subject: typed }));
      patchClip(c, { subject_override: s.subject_override });
    }
    // Just this clip. The rest of the run keeps its titles, and is sent along
    // so the new one does not open the same way as any of them.
    const d = await api(
      `/api/jobs/${encodeURIComponent(jobOf(c))}/seo?force=true&only=${encodeURIComponent(c.file)}`,
      { method: "POST" });
    // Match on index, not on filename. A rewrite renames the mp4 to its new
    // title, so every x.file coming back is the *new* name -- matching the
    // old one finds nothing, silently, and leaves the card holding a url
    // whose file no longer exists. That is a 404, which the <video> reports
    // as a black frame and MEDIA_ERR_SRC_NOT_SUPPORTED.
    const fresh = (x) => ({ seo: x.seo, file: x.file, url: x.url, title: x.title,
                            scene: x.scene, subject_override: x.subject_override });
    const mine = (d.clips || []).find((x) => x.index === c.index);
    if (mine) patchClip(c, fresh(mine));
    // Everything else in that run was rewritten too — take the new copy.
    (d.clips || []).forEach((x) => {
      const local = clips.find((y) => y.index === x.index && jobOf(y) === jobOf(c));
      if (local && local !== c) Object.assign(local, fresh(x));
    });
    renderClips();
    if (!inPlayer(c)) { toast("Rewritten."); return; }
    renderSeo();
    // The open <video> keeps whatever src it was rendered with, so a rename
    // has to be pushed onto the element by hand -- same as the trim path.
    if (mine) {
      const at = vid.currentTime, playing = !vid.paused;
      vid.src = `${mine.url}?v=${Date.now()}`;
      vid.currentTime = at;
      if (playing) vid.play().catch(() => {});
      $("pDownload").href = mine.url;
      $("pDownload").setAttribute("download", mine.file);
    }
    $("pTitle").textContent = (clips[cur].seo && clips[cur].seo.title) || clips[cur].title;
    toast("Rewritten.");
  } catch (e) {
    editFailed(c, "seoMsg", e);
  } finally {
    busy(c);
    btn.disabled = false;
  }
}

// ---------------------------------------------------------------- trim

function toggleTrim() {
  const p = $("player");
  if (p.classList.contains("trim-on")) { p.classList.remove("trim-on"); return; }
  if (!clips[cur]) return;
  resetTrim();
  p.classList.remove("seo-on", "cap-on");
  closeFrame();
  p.classList.add("trim-on");
}

// ---------------------------------------------------------------- captions
//
// Whisper mishears names. The fix is typed as the line should read, and the
// server lays it back onto the timings that were heard and burns it in again.

function canFixCaptions(c) {
  return !!(c && (c.heard_words || []).length && c.edit
            && c.edit.captions && c.edit.captions !== "off");
}

// Scripts written without spaces are joined without them.
function joinWords(words) {
  const sample = words.slice(0, 40).map((w) => w.word).join("");
  const tight = (sample.match(/[\u3040-\u30ff\u3400-\u9fff\u0e00-\u0e7f]/g) || []).length
    > sample.length * 0.3;
  return words.map((w) => String(w.word || "").trim()).join(tight ? "" : " ");
}

function toggleCaptions() {
  const p = $("player");
  if (p.classList.contains("cap-on")) { p.classList.remove("cap-on"); return; }
  const c = clips[cur];
  if (!canFixCaptions(c)) return;
  $("capText").value = joinWords((c.caption_words || []).length ? c.caption_words : c.heard_words);
  $("capFixMsg").innerHTML = "";
  p.classList.remove("seo-on", "trim-on", "text-on", "react-on", "zoom-on");
  closeFrame();
  p.classList.add("cap-on");
}
$("pCapBtn").onclick = toggleCaptions;
$("capClose").onclick = () => $("player").classList.remove("cap-on");
$("capReset").onclick = () => {
  const c = clips[cur];
  if (c && c.heard_words) $("capText").value = joinWords(c.heard_words);
};

$("capApply").onclick = async () => {
  const c = clips[cur];
  if (!canFixCaptions(c)) return;
  $("capApply").disabled = true;
  busy(c, "Burning the captions in again…");
  $("capFixMsg").innerHTML = "";
  vid.pause();
  try {
    const updated = await api(
      `/api/jobs/${encodeURIComponent(jobOf(c))}/clips/${encodeURIComponent(c.file)}/captions`,
      json("PUT", { text: $("capText").value }));
    if (showEdited(c, updated, "Captions fixed.")) $("player").classList.remove("cap-on");
  } catch (e) {
    editFailed(c, "capFixMsg", e);
  } finally {
    busy(c);
    $("capApply").disabled = false;
  }
};
// ---------------------------------------------------------------- frame
//
// Automatic framing is sometimes wrong: the face-follow picks the wrong
// person, the centre crop halves the action, the gameplay panel shows the
// empty side of the screen. This panel shows the whole source picture with
// the part the Short keeps marked on it, and the box goes wherever it is
// dragged. The captions' height is set here too, with a guide line drawn over
// the clip while it moves. Both are rendered again from the source, and stay
// with the clip through any later trim or caption fix.

let framer = null;   // the server's geometry, plus what has been changed here

function canFrame(c) {
  return !!(c && c.start_time != null && c.end_time != null && c.url);
}

function frameUrl(c, tail) {
  return `/api/jobs/${encodeURIComponent(jobOf(c))}/clips/${encodeURIComponent(c.file)}/${tail}`;
}

async function toggleFrame() {
  const p = $("player");
  if (p.classList.contains("frame-on")) { closeFrame(); return; }
  const c = clips[cur];
  if (!canFrame(c)) return;
  p.classList.remove("seo-on", "trim-on", "cap-on", "text-on", "react-on", "zoom-on");
  p.classList.add("frame-on");
  $("frMsg").innerHTML = "";
  $("frNote").textContent = "";
  $("frApply").disabled = true;
  $("frLoad").classList.remove("hidden");
  $("frWin").style.display = "none";
  $("frCam").classList.add("hidden");
  framer = null;
  try {
    const g = await api(frameUrl(c, "frame"));
    if (clips[cur] !== c || !p.classList.contains("frame-on")) return;
    framer = { ...g, clip: c, moved: false, capMoved: false, camMoved: false,
               mode: "game", mark: g.cam_mark ? { ...g.cam_mark } : null };
    $("frModeBar").classList.toggle("hidden", !g.can_mark_cam);
    $("frAll").checked = !!g.cam_mark_run;
    setFrameMode(g.can_mark_cam && g.no_webcam ? "cam" : "game");
    $("frStage").style.aspectRatio = `${g.src_w} / ${g.src_h}`;
    $("frTime").value = 500;
    loadStill();
    // Nothing to place when the window already is the whole picture.
    const travels = g.win_w < g.src_w || g.win_h < g.src_h;
    $("frWin").style.display = travels ? "" : "none";
    $("frStage").classList.toggle("fixed", !travels);
    drawFrame();
    $("frCapRow").classList.toggle("hidden", !g.has_captions);
    $("frCapY").min = Math.round(g.caption_min * 100);
    $("frCapY").max = Math.round(g.caption_max * 100);
    $("frCapY").value = Math.round(g.caption_y * 100);
    $("frNote").textContent = frameNote(g, travels);
  } catch (e) {
    $("frLoad").classList.add("hidden");
    $("frMsg").innerHTML = `<div class="err">${esc(e.message)}</div>`;
  }
}

function frameNote(g, travels) {
  if (!travels) return I18N.t("This clip already shows the whole picture across. There is nothing to move, but the captions can go higher or lower.");
  if (g.no_webcam) return I18N.t("No webcam was found in this clip, so it shows the game on its own. Draw a box around your webcam to put it back on top.");
  if (g.panel === "gameplay") return I18N.t("Your webcam is found automatically. This moves the part of the game shown under it.");
  if (g.manual) return I18N.t("Placed by hand. Back to automatic hands it back to the app.");
  if (g.moving) return I18N.t("Right now the frame follows the face, or whoever is talking. Placing it holds it still for the whole clip.");
  return "";
}

function setFrameMode(mode) {
  if (!framer) return;
  framer.mode = mode;
  for (const b of $("frModeBar").querySelectorAll("[data-frmode]")) {
    b.classList.toggle("on", b.dataset.frmode === mode);
  }
  const marking = mode === "cam";
  $("frStage").classList.toggle("marking", marking);
  $("frAllRow").classList.toggle("hidden", !marking);
  if (marking) {
    $("frNote").textContent = framer.mark
      ? I18N.t("Your webcam, marked by hand. Draw again to move it.")
      : I18N.t("Drag a box around your webcam overlay. It goes on top of the Short, the game under it.");
  } else {
    const travels = framer.win_w < framer.src_w || framer.win_h < framer.src_h;
    $("frNote").textContent = frameNote(framer, travels);
  }
  drawFrame();
}
$("frModeBar").onclick = (e) => {
  const b = e.target.closest("[data-frmode]");
  if (b) setFrameMode(b.dataset.frmode);
};
$("frAll").onchange = () => { if (framer) { framer.camMoved = framer.camMoved || !!framer.mark; drawFrame(); } };

function closeFrame() {
  $("player").classList.remove("frame-on");
  $("pCapGuide").classList.add("hidden");
  framer = null;
}

function loadStill() {
  if (!framer) return;
  const f = framer;
  const at = f.start + (f.end - f.start) * (Number($("frTime").value) / 1000);
  const img = $("frStill");
  $("frLoad").classList.remove("hidden");
  img.onload = img.onerror = () => { if (framer === f) $("frLoad").classList.add("hidden"); };
  img.src = frameUrl(f.clip, `still?t=${at.toFixed(2)}`);
}

function drawFrame() {
  const f = framer;
  if (!f) return;
  const box = $("frWin").style;
  const left = f.x * (f.src_w - f.win_w), top = f.y * (f.src_h - f.win_h);
  box.left = `${(left / f.src_w) * 100}%`;
  box.top = `${(top / f.src_h) * 100}%`;
  box.width = `${(f.win_w / f.src_w) * 100}%`;
  box.height = `${(f.win_h / f.src_h) * 100}%`;
  // A marked webcam is in fractions of the source; a found one in pixels.
  const cam = f.mark ? { x: f.mark.x * f.src_w, y: f.mark.y * f.src_h,
                         w: f.mark.w * f.src_w, h: f.mark.h * f.src_h }
    : (f.panel === "gameplay" ? f.cam : null);
  $("frCam").classList.toggle("hidden", !cam);
  if (cam) {
    Object.assign($("frCam").style, {
      left: `${(cam.x / f.src_w) * 100}%`, top: `${(cam.y / f.src_h) * 100}%`,
      width: `${(cam.w / f.src_w) * 100}%`, height: `${(cam.h / f.src_h) * 100}%`,
    });
  }
  $("frApply").disabled = !(f.moved || f.capMoved || f.camMoved);
}

// Wherever the pointer goes, the middle of the box follows, kept inside.
function frameAt(e) {
  const f = framer;
  const r = $("frStage").getBoundingClientRect();
  if (!f || !r.width) return;
  const px = ((e.clientX - r.left) / r.width) * f.src_w;
  const py = ((e.clientY - r.top) / r.height) * f.src_h;
  const travelX = f.src_w - f.win_w, travelY = f.src_h - f.win_h;
  if (travelX > 0) f.x = Math.min(1, Math.max(0, (px - f.win_w / 2) / travelX));
  if (travelY > 0) f.y = Math.min(1, Math.max(0, (py - f.win_h / 2) / travelY));
  f.moved = true;
  drawFrame();
}

// Marking the webcam: press at one corner, let go at the other.
function stagePoint(e) {
  const r = $("frStage").getBoundingClientRect();
  return { x: Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)),
           y: Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)) };
}
function markTo(e) {
  const f = framer, a = f.markFrom, b = stagePoint(e);
  f.mark = { x: Math.min(a.x, b.x), y: Math.min(a.y, b.y),
             w: Math.abs(b.x - a.x), h: Math.abs(b.y - a.y) };
  f.camMoved = f.mark.w > 0.03 && f.mark.h > 0.03;
  drawFrame();
}

$("frStage").addEventListener("pointerdown", (e) => {
  if (!framer) return;
  if (framer.mode === "cam") {
    $("frStage").setPointerCapture(e.pointerId);
    $("frStage").classList.add("drag");
    framer.markFrom = stagePoint(e);
    return;
  }
  if ($("frStage").classList.contains("fixed")) return;
  $("frStage").setPointerCapture(e.pointerId);
  $("frStage").classList.add("drag");
  frameAt(e);
});
$("frStage").addEventListener("pointermove", (e) => {
  if (!$("frStage").classList.contains("drag") || !framer) return;
  if (framer.mode === "cam") markTo(e); else frameAt(e);
});
["pointerup", "pointercancel"].forEach((ev) =>
  $("frStage").addEventListener(ev, () => $("frStage").classList.remove("drag")));

let stillTimer = null;
$("frTime").addEventListener("input", () => {
  clearTimeout(stillTimer);
  stillTimer = setTimeout(loadStill, 180);
});

function showCapGuide() {
  const guide = $("pCapGuide");
  guide.style.top = `${Number($("frCapY").value)}%`;
  guide.classList.remove("hidden");
}
$("frCapY").addEventListener("input", () => {
  if (!framer) return;
  framer.capMoved = true;
  showCapGuide();
  drawFrame();
});
$("frCapY").addEventListener("change", () => {
  clearTimeout(showCapGuide.t);
  showCapGuide.t = setTimeout(() => $("pCapGuide").classList.add("hidden"), 1600);
});

async function sendFrame(body, doing, done) {
  const c = framer && framer.clip;
  if (!c) return;
  $("frApply").disabled = $("frAuto").disabled = true;
  busy(c, doing);
  $("frMsg").innerHTML = "";
  vid.pause();
  try {
    const updated = await api(frameUrl(c, "frame"), json("PUT", body));
    const open = showEdited(c, updated, done);
    // The rest of the run is being made again: show it like a retry.
    if (updated.rerendering) {
      $("progress").classList.remove("hidden");
      follow(jobOf(c));
    }
    if (open) closeFrame();
  } catch (e) {
    editFailed(c, "frMsg", e);
  } finally {
    busy(c);
    $("frAuto").disabled = false;
    if (framer) drawFrame();
  }
}

$("frApply").onclick = () => {
  const f = framer;
  if (!f) return;
  const body = {};
  // A box never touched keeps whatever it had: automatic stays automatic.
  if (f.moved || f.manual) { body.x = f.x; body.y = f.y; } else body.auto = true;
  if (f.capMoved) body.caption_y = Number($("frCapY").value) / 100;
  else if (!f.caption_set) body.caption_auto = true;
  if (f.camMoved && f.mark) {
    body.cam = f.mark;
    body.cam_all = $("frAll").checked;
  }
  sendFrame(body, I18N.t("Framing it again from the source…"),
            body.cam_all ? I18N.t("Clip reframed. The rest of the run is being made again with this webcam.")
              : I18N.t("Clip reframed."));
};
$("frAuto").onclick = () => {
  if (!framer) return;
  sendFrame({ auto: true, caption_auto: true, cam_auto: true,
              cam_all: !!(framer.cam_mark_run && $("frAll").checked) },
            I18N.t("Handing the framing back to the app…"), I18N.t("Back to automatic framing."));
};
$("pFrameBtn").onclick = toggleFrame;

// ---------------------------------------------------------------- words on screen
//
// The hook line and the title are the model's writing burned into the
// picture, and the upload's title box cannot fix a word in them. This puts
// different words there, or none, and renders the clip again.

let textMode = "hook";

// Text boxes of the creator's own (issue #43). Times in the panel are the
// player's, which count the cold open; the server keeps them on the edited
// clip's own timeline, which starts after it.
let txLayers = [];
const TX_Y = [["Top", 0.08], ["High", 0.27], ["Middle", 0.5], ["Low", 0.73], ["Bottom", 0.92]];
const TX_X = [["Left", 0.06], ["Centre", 0.5], ["Right", 0.94]];
const TX_SIZE = [["Small", "s"], ["Medium", "m"], ["Large", "l"], ["Huge", "xl"]];

function txOffset(c) { return Number((c && c.hook_replay_seconds) || 0); }
function txNearest(list, v) {
  let best = list[0];
  for (const it of list) if (Math.abs(it[1] - v) < Math.abs(best[1] - v)) best = it;
  return best[1];
}
function txRound(v) { return Math.round(v * 10) / 10; }

function drawLayers() {
  const fonts = Object.values(captionFonts);
  const opt = (list, v) => list.map(([label, val]) =>
    `<option value="${val}"${val === v ? " selected" : ""}>${esc(I18N.t(label))}</option>`).join("");
  $("txLayers").innerHTML = txLayers.map((l, i) => `
    <div class="tl" data-i="${i}">
      <div class="tl-top">
        <input type="text" class="tl-text" data-k="text" maxlength="90" value="${esc(l.text)}" placeholder="${esc(I18N.t("What it says"))}">
        <button class="ibtn sm tl-del" data-del="${i}" title="${esc(I18N.t("Remove"))}"><svg><use href="#i-close"/></svg></button>
      </div>
      <div class="tl-row">
        <select data-k="y">${opt(TX_Y, txNearest(TX_Y, l.y))}</select>
        <select data-k="x">${opt(TX_X, txNearest(TX_X, l.x))}</select>
        <select data-k="size">${opt(TX_SIZE, l.size)}</select>
      </div>
      <div class="tl-row">
        <select data-k="font">${fonts.map((f) =>
          `<option value="${f.value}"${f.value === l.font ? " selected" : ""}>${esc(f.label)}</option>`).join("")}</select>
        <input type="color" data-k="color" value="#${l.color}" title="${esc(I18N.t("Colour"))}">
      </div>
      <div class="tl-row tl-time">
        <span>${esc(I18N.t("From"))}</span>
        <input type="number" data-k="start" min="0" step="0.1" value="${l.start}">
        <button class="linkish" data-now="start">${esc(I18N.t("Now"))}</button>
        <span>${esc(I18N.t("Until"))}</span>
        <input type="number" data-k="end" min="0" step="0.1" value="${l.end == null ? "" : l.end}" placeholder="${esc(I18N.t("the end"))}">
        <button class="linkish" data-now="end">${esc(I18N.t("Now"))}</button>
      </div>
    </div>`).join("");
  $("txAllRow").classList.toggle("hidden", !txLayers.length || clips.length < 2);
}

function loadLayers(c) {
  const off = txOffset(c);
  txLayers = (c.text_layers || []).map((l) => ({
    ...l,
    start: txRound(Number(l.start || 0) + (Number(l.start || 0) > 0 ? off : 0)),
    end: l.end == null ? null : txRound(Number(l.end) + off),
  }));
  $("txAll").checked = false;
  drawLayers();
}

function layersForServer(c) {
  const off = txOffset(c);
  return txLayers.filter((l) => l.text.trim()).map((l) => ({
    ...l,
    start: Math.max(0, txRound(Number(l.start || 0) - off)),
    end: l.end == null || l.end === "" ? null : Math.max(0, txRound(Number(l.end) - off)),
  }));
}

$("txLayers").addEventListener("input", (e) => {
  const row = e.target.closest(".tl");
  const k = e.target.dataset.k;
  if (!row || !k) return;
  const l = txLayers[Number(row.dataset.i)];
  let v = e.target.value;
  if (k === "x" || k === "y") v = Number(v);
  else if (k === "color") v = v.replace("#", "").toUpperCase();
  else if (k === "start") v = Number(v) || 0;
  else if (k === "end") v = v === "" ? null : Number(v);
  l[k] = v;
});
$("txLayers").addEventListener("click", (e) => {
  const del = e.target.closest("[data-del]");
  if (del) { txLayers.splice(Number(del.dataset.del), 1); drawLayers(); return; }
  const now = e.target.closest("[data-now]");
  if (!now) return;
  const row = now.closest(".tl");
  txLayers[Number(row.dataset.i)][now.dataset.now] = txRound(vid.currentTime || 0);
  drawLayers();
});
$("txAdd").onclick = () => {
  if (txLayers.length >= 8) return;
  txLayers.push({ text: "", x: 0.5, y: 0.92, size: "m", font: "montserrat",
                  color: "FFFFFF", start: 0, end: null });
  drawLayers();
  const inputs = $("txLayers").querySelectorAll(".tl-text");
  inputs[inputs.length - 1].focus();
};

function shownText(c) {
  if (c.overlay_text != null) return c.overlay_text;
  const seo = c.seo || {};
  return (c.edit && c.edit.title ? seo.title : seo.hook_text) || "";
}
function shownMode(c) {
  if (c.overlay_mode) return c.overlay_mode;
  if (c.edit && c.edit.title) return "title";
  return c.edit && c.edit.captions && c.edit.captions !== "off" ? "hook" : "off";
}
function drawTextMode() {
  for (const b of $("txModeBar").querySelectorAll("[data-mode]")) {
    b.classList.toggle("on", b.dataset.mode === textMode);
  }
  $("txText").disabled = textMode === "off";
}
function toggleText() {
  const p = $("player");
  if (p.classList.contains("text-on")) { p.classList.remove("text-on"); return; }
  const c = clips[cur];
  if (!canFrame(c)) return;
  textMode = shownMode(c);
  $("txText").value = shownText(c).replace(/#\w+/g, "").replace(/\s+/g, " ").trim();
  $("txMsg").innerHTML = "";
  drawTextMode();
  loadLayers(c);
  p.classList.remove("seo-on", "trim-on", "cap-on", "react-on", "zoom-on");
  closeFrame();
  p.classList.add("text-on");
  $("txText").focus();
}
$("pTextBtn").onclick = toggleText;
$("txClose").onclick = () => $("player").classList.remove("text-on");
$("txModeBar").onclick = (e) => {
  const b = e.target.closest("[data-mode]");
  if (!b) return;
  textMode = b.dataset.mode;
  drawTextMode();
};
$("txReset").onclick = () => {
  const c = clips[cur];
  if (!c) return;
  const seo = c.seo || {};
  $("txText").value = (textMode === "title" ? seo.title : seo.hook_text) || "";
};
$("txApply").onclick = async () => {
  const c = clips[cur];
  if (!canFrame(c)) return;
  $("txApply").disabled = true;
  busy(c, I18N.t("Burning the words in again…"));
  $("txMsg").innerHTML = "";
  vid.pause();
  try {
    const all = $("txAll").checked && !$("txAllRow").classList.contains("hidden");
    const updated = await api(frameUrl(c, "text"),
                              json("PUT", { text: $("txText").value, mode: textMode,
                                            layers: layersForServer(c), layers_all: all }));
    if (showEdited(c, updated, I18N.t(
      updated.rerendering ? "Putting the text on the run's other clips too."
                          : "Words on screen changed."))) $("player").classList.remove("text-on");
  } catch (e) {
    editFailed(c, "txMsg", e);
  } finally {
    busy(c);
    $("txApply").disabled = false;
  }
};
// ---------------------------------------------------------------- zooms
//
// Zooms placed by hand (issue #43): the automatic punch-ins follow speech,
// so gameplay nobody talks over never got one. Times are the player's, like
// the text boxes, and kept on the edited clip's own timeline on the server.

let zmList = [];
let zmAiming = -1;   // which zoom the next click on the video aims, or -1
const ZM_LEVELS = [["1.25×", 1.25], ["1.5×", 1.5], ["2×", 2]];

function zmWhere(z) {
  const v = z.y < 0.34 ? "top" : z.y > 0.66 ? "bottom" : "middle";
  const h = z.x < 0.34 ? "left" : z.x > 0.66 ? "right" : "";
  if (v === "middle" && !h) return I18N.t("the centre");
  return I18N.t(`the ${v}${h ? " " + h : ""}`);
}

function drawZooms() {
  $("zmList").innerHTML = zmList.map((z, i) => `
    <div class="tl${zmAiming === i ? " aiming" : ""}" data-i="${i}">
      <div class="tl-row">
        <select data-k="level">${ZM_LEVELS.map(([l, v]) =>
          `<option value="${v}"${v === z.level ? " selected" : ""}>${l}</option>`).join("")}</select>
        <button class="btn ghost sm" data-aim="${i}">${esc(I18N.t(zmAiming === i ? "Click the video…" : "Aim"))}</button>
        <button class="ibtn sm tl-del" data-del="${i}" title="${esc(I18N.t("Remove"))}"><svg><use href="#i-close"/></svg></button>
      </div>
      <div class="tl-row zm-at">${esc(I18N.t("Toward"))} ${esc(zmWhere(z))}</div>
      <div class="tl-row tl-time">
        <span>${esc(I18N.t("From"))}</span>
        <input type="number" data-k="start" min="0" step="0.1" value="${z.start}">
        <button class="linkish" data-now="start">${esc(I18N.t("Now"))}</button>
        <span>${esc(I18N.t("Until"))}</span>
        <input type="number" data-k="end" min="0" step="0.1" value="${z.end}">
        <button class="linkish" data-now="end">${esc(I18N.t("Now"))}</button>
      </div>
    </div>`).join("");
  drawAim();
}

function drawAim() {
  const z = zmList[zmAiming >= 0 ? zmAiming : 0];
  const show = $("player").classList.contains("zoom-on") && !!z;
  $("pAim").classList.toggle("hidden", !show);
  if (show) {
    $("pAim").style.left = `${z.x * 100}%`;
    $("pAim").style.top = `${z.y * 100}%`;
  }
  $("pTap").classList.toggle("aim-mode", zmAiming >= 0);
}

function toggleZoom() {
  const p = $("player");
  if (p.classList.contains("zoom-on")) { closeZoom(); return; }
  const c = clips[cur];
  if (!canFrame(c)) return;
  const off = txOffset(c);
  zmList = (c.zooms || []).map((z) => ({ ...z, start: txRound(z.start + off), end: txRound(z.end + off) }));
  zmAiming = -1;
  $("zmMsg").innerHTML = "";
  p.classList.remove("seo-on", "trim-on", "cap-on", "text-on", "react-on");
  closeFrame();
  p.classList.add("zoom-on");
  drawZooms();
}
function closeZoom() {
  $("player").classList.remove("zoom-on");
  zmAiming = -1;
  drawAim();
}
$("pZoomBtn").onclick = toggleZoom;
$("zmClose").onclick = closeZoom;

$("zmAdd").onclick = () => {
  if (zmList.length >= 12) return;
  const at = txRound(vid.currentTime || 0);
  const end = txRound(Math.min(at + 2, vid.duration || at + 2));
  zmList.push({ start: at, end: end > at + 0.4 ? end : txRound(at + 2), level: 1.5, x: 0.5, y: 0.5 });
  zmAiming = zmList.length - 1;
  drawZooms();
};
$("zmList").addEventListener("input", (e) => {
  const row = e.target.closest(".tl");
  const k = e.target.dataset.k;
  if (!row || !k) return;
  zmList[Number(row.dataset.i)][k] = Number(e.target.value) || 0;
});
$("zmList").addEventListener("click", (e) => {
  const del = e.target.closest("[data-del]");
  if (del) {
    zmList.splice(Number(del.dataset.del), 1);
    zmAiming = -1;
    drawZooms();
    return;
  }
  const aim = e.target.closest("[data-aim]");
  if (aim) {
    const i = Number(aim.dataset.aim);
    zmAiming = zmAiming === i ? -1 : i;
    vid.pause();
    drawZooms();
    return;
  }
  const now = e.target.closest("[data-now]");
  if (now) {
    zmList[Number(now.closest(".tl").dataset.i)][now.dataset.now] = txRound(vid.currentTime || 0);
    drawZooms();
  }
});
// While aiming, a click on the video picks the point instead of playing.
$("pTap").addEventListener("click", (e) => {
  if (zmAiming < 0 || !$("player").classList.contains("zoom-on")) return;
  e.stopImmediatePropagation();
  e.preventDefault();
  const r = vid.getBoundingClientRect();
  const z = zmList[zmAiming];
  z.x = Math.round(Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)) * 1000) / 1000;
  z.y = Math.round(Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)) * 1000) / 1000;
  zmAiming = -1;
  drawZooms();
}, true);
$("zmClear").onclick = () => { zmList = []; zmAiming = -1; drawZooms(); };
// Zooms toward where the gameplay moves most, as a start to adjust. Nothing
// is rendered until Zoom in again.
$("zmFind").onclick = async () => {
  const c = clips[cur];
  if (!canFrame(c)) return;
  $("zmFind").disabled = true;
  $("zmMsg").innerHTML = "";
  try {
    const d = await api(frameUrl(c, "action"));
    const found = (d.zooms || []).map((z) => ({ ...z, start: txRound(z.start), end: txRound(z.end) }));
    if (!found.length) {
      $("zmMsg").innerHTML = `<div class="hint">${esc(I18N.t("Nothing in this clip stands out enough to zoom on."))}</div>`;
      return;
    }
    // Keep the ones placed by hand; add what was found where nothing is.
    let added = 0;
    for (const z of found) {
      if (!zmList.some((m) => z.start < m.end && z.end > m.start)) { zmList.push(z); added += 1; }
    }
    zmList.sort((a, b) => a.start - b.start);
    zmAiming = -1;
    drawZooms();
    $("zmMsg").innerHTML = `<div class="hint">${esc(I18N.t(added
      ? "Found the busiest moments. Adjust them, then press Zoom in again."
      : "The busiest moments are already covered by your zooms."))}</div>`;
  } catch (e) {
    $("zmMsg").innerHTML = `<div class="err">${esc(e.message)}</div>`;
  } finally {
    $("zmFind").disabled = false;
  }
};
$("zmApply").onclick = async () => {
  const c = clips[cur];
  if (!canFrame(c)) return;
  const off = txOffset(c);
  const bad = zmList.find((z) => !(Number(z.end) - Number(z.start) >= 0.4));
  if (bad) {
    $("zmMsg").innerHTML = `<div class="err">${esc(I18N.t("Each zoom needs to last at least half a second."))}</div>`;
    return;
  }
  $("zmApply").disabled = true;
  busy(c, I18N.t("Zooming in…"));
  $("zmMsg").innerHTML = "";
  vid.pause();
  try {
    const body = zmList.map((z) => ({ ...z, start: Math.max(0, txRound(z.start - off)),
                                      end: Math.max(0, txRound(z.end - off)) }));
    const updated = await api(frameUrl(c, "zooms"), json("PUT", { zooms: body }));
    if (showEdited(c, updated, I18N.t(body.length ? "Zooms in." : "Zooms taken off."))) closeZoom();
  } catch (e) {
    editFailed(c, "zmMsg", e);
  } finally {
    busy(c);
    $("zmApply").disabled = false;
  }
};

// ---------------------------------------------------------------- reaction
//
// One image or sound from the creator's own library on the clip's big
// moment (issue #21). The run suggests one by mood when asked to; here it can
// be swapped for any file in the library, or taken off, and the clip is
// rendered again. What is chosen here sticks through later renders.

let rxPick = null;   // the file chosen in the panel; "" for none

function reactionUrl(name) { return `/api/reactions/file?name=${encodeURIComponent(name)}`; }

function drawReaction() {
  const c = clips[cur];
  if (!c) return;
  const has = (c.edit && c.edit.reaction) || "";
  $("rxNow").textContent = has ? `${I18N.t("This clip has")} ${has}` : I18N.t("This clip has no reaction.");
  const tags = reactionState.tags || [];
  const chip = (name, label, kind) =>
    `<button class="chip${rxPick === name ? " on" : ""}" data-rx="${esc(name)}">${kind === "sound" ? "&#9835; " : ""}${esc(label)}</button>`;
  $("rxList").innerHTML = tags.length
    ? chip("", I18N.t("None"), "") + tags.map((t) =>
        `<div class="rx-tag"><span>${esc(t.tag)}</span><div class="chipbar wrap">${
          t.files.map((f) => chip(f.name, f.name.split("/").pop(), f.kind)).join("")}</div></div>`).join("")
    : `<p class="hint">${esc(I18N.t("The reactions folder is empty. Open it and put images or sounds in a subfolder per mood."))}</p>`;
  const prev = $("rxPreview");
  if (rxPick) {
    const sound = /\.(mp3|wav|m4a|aac|ogg|flac|opus)$/i.test(rxPick);
    prev.innerHTML = sound
      ? `<audio controls src="${reactionUrl(rxPick)}"></audio>`
      : `<img src="${reactionUrl(rxPick)}" alt="">`;
  } else prev.innerHTML = "";
  $("rxApply").disabled = rxPick === null || rxPick === has;
  $("rxApply").textContent = I18N.t(rxPick === "" ? "Take it off" : "Put it in");
}

async function toggleReaction() {
  const p = $("player");
  if (p.classList.contains("react-on")) { p.classList.remove("react-on"); return; }
  const c = clips[cur];
  if (!canFrame(c)) return;
  rxPick = null;
  $("rxMsg").innerHTML = "";
  p.classList.remove("seo-on", "trim-on", "cap-on", "text-on", "zoom-on");
  closeFrame();
  p.classList.add("react-on");
  drawReaction();
  await loadReactions();
  drawReaction();
}
$("pReactBtn").onclick = toggleReaction;
$("rxClose").onclick = () => $("player").classList.remove("react-on");
$("rxOpen").onclick = async () => { await openReactions(); drawReaction(); };
$("rxList").onclick = (e) => {
  const b = e.target.closest("[data-rx]");
  if (!b) return;
  rxPick = b.dataset.rx;
  drawReaction();
};
$("rxApply").onclick = async () => {
  const c = clips[cur];
  if (!canFrame(c) || rxPick === null) return;
  $("rxApply").disabled = true;
  const name = rxPick;      // opening another clip's reactions clears it
  busy(c, I18N.t(name ? "Putting the reaction in…" : "Taking the reaction off…"));
  $("rxMsg").innerHTML = "";
  vid.pause();
  try {
    const updated = await api(frameUrl(c, "reaction"), json("PUT", { name }));
    if (showEdited(c, updated, I18N.t(name ? "Reaction changed." : "Reaction taken off."))) {
      $("player").classList.remove("react-on");
    }
  } catch (e) {
    editFailed(c, "rxMsg", e);
  } finally {
    busy(c);
    drawReaction();
  }
};

$("frClose").onclick = closeFrame;
$("pTrimBtn").onclick = toggleTrim;
$("trimClose").onclick = () => $("player").classList.remove("trim-on");

function resetTrim() {
  const c = clips[cur];
  if (!c) return;
  const start = Number(c.start_time) || 0;
  const end = Number(c.end_time) || start + 30;
  const pad = Math.max(20, (end - start) * 0.8);
  trim = { lo: Math.max(0, start - pad), hi: end + pad, start, end };
  $("tMute").checked = !!c.muted;
  $("tMsg").innerHTML = "";
  drawTrim();
}
$("tReset").onclick = resetTrim;

function drawTrim() {
  if (!trim) return;
  const span = trim.hi - trim.lo || 1;
  const a = ((trim.start - trim.lo) / span) * 100;
  const b = ((trim.end - trim.lo) / span) * 100;
  $("tFill").style.left = `${a}%`;
  $("tFill").style.width = `${Math.max(0, b - a)}%`;
  $("tStartH").style.left = `${a}%`;
  $("tEndH").style.left = `${b}%`;
  $("tStart").value = clock(trim.start);
  $("tEnd").value = clock(trim.end);
  $("tLen").textContent = `${(trim.end - trim.start).toFixed(1)}s`;
  $("tScaleA").textContent = clock(trim.lo);
  $("tScaleB").textContent = clock(trim.hi);
}

function dragHandle(which, e) {
  const track = $("tTrack");
  const h = which === "start" ? $("tStartH") : $("tEndH");
  h.classList.add("drag");

  const move = (ev) => {
    const r = track.getBoundingClientRect();
    const f = Math.max(0, Math.min(1, (ev.clientX - r.left) / r.width));
    const t = trim.lo + f * (trim.hi - trim.lo);
    if (which === "start") trim.start = Math.min(t, trim.end - 1);
    else trim.end = Math.max(t, trim.start + 1);
    drawTrim();
  };
  const up = () => {
    h.classList.remove("drag");
    window.removeEventListener("pointermove", move);
    window.removeEventListener("pointerup", up);
  };
  move(e);
  window.addEventListener("pointermove", move);
  window.addEventListener("pointerup", up);
}
$("tStartH").addEventListener("pointerdown", (e) => { e.preventDefault(); dragHandle("start", e); });
$("tEndH").addEventListener("pointerdown", (e) => { e.preventDefault(); dragHandle("end", e); });

function commitField(which) {
  const v = parseClock(which === "start" ? $("tStart").value : $("tEnd").value);
  if (!isFinite(v)) { drawTrim(); return; }
  if (which === "start") trim.start = Math.max(0, Math.min(v, trim.end - 1));
  else trim.end = Math.max(trim.start + 1, v);
  trim.lo = Math.min(trim.lo, Math.max(0, trim.start - 5));
  trim.hi = Math.max(trim.hi, trim.end + 5);
  drawTrim();
}
["tStart", "tEnd"].forEach((id) => {
  const which = id === "tStart" ? "start" : "end";
  $(id).addEventListener("change", () => commitField(which));
  $(id).addEventListener("keydown", (e) => { if (e.key === "Enter") commitField(which); });
});

document.querySelectorAll("[data-nudge]").forEach((b) => {
  b.onclick = () => {
    const [which, step] = b.dataset.nudge.split(":");
    const d = parseFloat(step);
    if (which === "start") trim.start = Math.max(0, Math.min(trim.start + d, trim.end - 1));
    else trim.end = Math.max(trim.start + 1, trim.end + d);
    trim.lo = Math.min(trim.lo, Math.max(0, trim.start - 5));
    trim.hi = Math.max(trim.hi, trim.end + 5);
    drawTrim();
  };
});

// An edit takes a while, and the player can be on another clip, or closed, by
// the time it is done. So an edit holds on to the clip it began on, and what
// comes back goes to that clip, never to whichever one is open.
const working = new Map();      // clip -> what is being done to it

function sameClip(a, b) {
  return !!a && !!b && (a === b || (jobOf(a) === jobOf(b) && a.index != null && a.index === b.index));
}
function inPlayer(c) {
  return body.classList.contains("player-on") && sameClip(clips[cur], c);
}
function busy(c, text) {
  if (text) working.set(c, text); else working.delete(c);
  drawBusy();
}
function drawBusy() {
  const now = [...working].find(([c]) => sameClip(c, clips[cur]));
  $("pBusy").classList.toggle("hidden", !now);
  if (now) $("pBusyText").textContent = now[1];
}

// The flat list and the per-run lists hold the same clip objects, so patching
// one in place keeps the grid and the player telling the same story.
function patchClip(clip, updates) {
  const c = clips.find((x) => sameClip(x, clip));     // the library may have been read again
  if (!c) return null;
  Object.assign(c, updates);
  renderClips();
  return c;
}

// Its address, changed by an edit: a clip made again can keep a name the
// browser already holds the old video under.
function clipSrc(c) { return c.v ? `${c.url}?v=${c.v}` : c.url; }

// A clip made again. True when it is the one in the player, which then plays it.
function showEdited(c, updated, said) {
  const now = patchClip(c, { ...updated, v: Date.now() });
  toast(said);
  if (!now || !inPlayer(c)) return false;
  vid.src = clipSrc(now);
  $("pDownload").href = updated.url;
  $("pDownload").setAttribute("download", updated.file);
  vid.play().catch(() => {});
  return true;
}
function editFailed(c, id, e) {
  if (inPlayer(c)) $(id).innerHTML = `<div class="err">${esc(e.message)}</div>`;
  else toast(e.message, true);
}

function dropClip(c) {
  const i = clips.indexOf(c);
  if (i < 0) return;
  const run = runs.find((r) => r.id === jobOf(c));
  if (run) run.clips = run.clips.filter((x) => x !== c);
  runs = runs.filter((r) => r.clips.length);
  clips.splice(i, 1);
  // Splicing shifts every clip after this one, so the cards' stored positions
  // are stale until they are handed out again.
  reindex();
  renderClips();
}


// Move the player `delta` cards along the visible grid. Falls back to the flat
// list when the clip in the player is not on screen — which is what happens if
// you filter it out while it is playing.
function stepClip(delta) {
  const order = shown.length ? shown : clips.map((_, i) => i);
  const at = order.indexOf(cur);
  const next = at === -1 ? cur + delta : order[at + delta];
  if (next != null && next >= 0 && next < clips.length) openPlayer(next);
}


// ---------------------------------------------------------------- library filters

function applyLibFilters() {
  renderClips();
}

$("libQ").addEventListener("input", (e) => {
  libQ = e.target.value;
  $("libQClear").classList.toggle("hidden", !libQ);
  clearTimeout(libTimer);
  libTimer = setTimeout(applyLibFilters, 120);
});

$("libQClear").onclick = () => {
  libQ = "";
  $("libQ").value = "";
  $("libQ").focus();
  applyLibFilters();
};

$("libWhen").onclick = (e) => {
  const btn = e.target.closest("[data-when]");
  if (!btn) return;
  libWhen = btn.dataset.when;
  for (const b of $("libWhen").querySelectorAll(".chip")) b.classList.toggle("on", b === btn);
  applyLibFilters();
};

$("libReset").onclick = () => {
  libQ = "";
  libWhen = "all";
  $("libQ").value = "";
  for (const b of $("libWhen").querySelectorAll(".chip")) {
    b.classList.toggle("on", b.dataset.when === "all");
  }
  applyLibFilters();
};

try {
  const saved = localStorage.getItem("clipmint.libsort");
  if (saved && [...$("libSort").options].some((o) => o.value === saved)) libSort = saved;
} catch (_) { /* private mode: ranked it is */ }
$("libSort").value = libSort;
$("libSort").onchange = () => {
  libSort = $("libSort").value;
  try { localStorage.setItem("clipmint.libsort", libSort); } catch (_) { /* a nicety */ }
  renderClips();
};

$("tApply").onclick = async () => {
  const c = clips[cur];
  if (!c || !trim) return;
  $("tApply").disabled = true;
  busy(c, "Re-cutting from the source…");
  $("tMsg").innerHTML = "";
  vid.pause();
  try {
    const updated = await api(
      `/api/jobs/${encodeURIComponent(jobOf(c))}/clips/${encodeURIComponent(c.file)}/trim`,
      json("POST", { start: trim.start, end: trim.end, mute: $("tMute").checked }));
    if (showEdited(c, updated, "Clip re-cut.")) {
      renderWhy(clips[cur]);
      $("pCapBtn").classList.toggle("hidden", !canFixCaptions(clips[cur]));
      $("pMeta").textContent =
        `${clock(updated.start_time)} → ${clock(updated.end_time)} · ${updated.duration}s`
        + (updated.muted ? " · muted" : "");
      $("player").classList.remove("trim-on");
    }
  } catch (e) {
    editFailed(c, "tMsg", e);
  } finally {
    busy(c);
    $("tApply").disabled = false;
  }
};

// ---------------------------------------------------------------- how your Shorts did
//
// The numbers come from the channel (webapp/youtube_stats.py) and the reading
// of them from shorts_generator/performance.py. This only shows them: what
// holds up, what might, what does not yet, and whether the ranking moved.

let perf = null;

function perfAgo(ts) {
  const mins = Math.round((Date.now() / 1000 - ts) / 60);
  if (mins < 1) return I18N.t("just now");
  if (mins < 60) return `${mins} min ago`;
  if (mins < 60 * 24) return `${Math.round(mins / 60)} h ago`;
  return whenMade(ts);
}

function fmtViews(n) {
  n = Number(n) || 0;
  if (n >= 10000) return `${Math.round(n / 1000)}K`;
  if (n >= 1000) return `${(n / 1000).toFixed(1)}K`;
  return String(n);
}

async function loadPerformance() {
  try {
    perf = await api("/api/performance");
  } catch (_) {
    perf = null;
  }
  renderPerformance();
  return perf;
}

function renderPerformance() {
  const box = $("perf");
  if (!perf) { box.classList.add("hidden"); return; }
  box.classList.remove("hidden");
  const chk = perf.check || {};
  const a = perf.analysis || {};
  const running = chk.state === "running";
  $("perfCheck").disabled = running || !perf.connected;
  $("perfCheck").textContent = I18N.t(running ? "Checking…" : "Check now");
  $("perfWhen").textContent = chk.checked_at
    ? `${I18N.t("Checked")} ${perfAgo(Date.parse(chk.checked_at) / 1000)}` : "";

  if (!perf.connected) {
    $("perfBody").innerHTML = `<p>${esc(I18N.t("Connect your YouTube channel in Settings to see how the Shorts you post actually do, and let that tune the ranking."))}</p>
      <button class="btn ghost sm" id="perfConnect">${esc(I18N.t("Open Settings"))}</button>`;
    $("perfConnect").onclick = openDrawer;
    return;
  }
  const bits = [];
  if (chk.state === "error" && chk.error) bits.push(`<p class="perf-err">${esc(chk.error)}</p>`);
  const found = (a.clips || 0) + (a.waiting || 0);
  if (!found) {
    bits.push(`<p>${esc(I18N.t(running
      ? "Reading your channel…"
      : "None of these clips is on your channel yet. Upload some, and their views show up here."))}</p>`);
    $("perfBody").innerHTML = bits.join("");
    return;
  }
  bits.push(`<p class="perf-stats">${a.clips} ${esc(I18N.t(a.clips === 1 ? "clip" : "clips"))} ${esc(I18N.t("on YouTube"))}`
    + (a.median_views != null ? ` · ${esc(I18N.t("median"))} ${fmtViews(a.median_views)} ${esc(I18N.t("views"))}` : "")
    + (a.waiting ? ` · ${a.waiting} ${esc(I18N.t("more are under two days old"))}` : "") + `</p>`);

  const shown = (a.findings || []).filter((f) => f.verdict !== "none");
  const quiet = (a.findings || []).filter((f) => f.verdict === "none");
  if ((a.clips || 0) < 6) {
    bits.push(`<p>${esc(I18N.t("Too few clips old enough to judge yet. Patterns show up here once there are six."))}</p>`);
  } else if (shown.length) {
    bits.push(`<ul class="perf-list">${shown.map((f) => `<li><span class="perf-tag ${f.verdict}">${
      esc(I18N.t(f.verdict === "real" ? "Looks real" : "Worth watching"))}</span><span>${esc(f.text)}
      <span class="perf-small">(${f.groups[0]} ${esc(I18N.t("vs"))} ${f.groups[1]} ${esc(I18N.t("clips"))})</span></span></li>`).join("")}</ul>`);
  } else {
    bits.push(`<p>${esc(I18N.t("Nothing stands out yet: no difference between clips is bigger than chance would make."))}</p>`);
  }
  if (quiet.length) {
    bits.push(`<p class="perf-small">${esc(I18N.t("No clear link yet:"))} ${quiet.map((f) => esc(f.label)).join(", ")}.</p>`);
  }
  const tune = a.tuning || {};
  const names = { audio_spike: "loudness", keyword: "reaction words", motion: "motion",
                  silence_to_peak: "build-up", chat_velocity: "chat" };
  bits.push(`<p class="perf-small">${Object.keys(tune).length
    ? esc(I18N.t("The ranking now leans on what worked here:")) + " "
      + Object.entries(tune).map(([k, v]) => `${esc(names[k] || k)} ×${Number(v).toFixed(2)}`).join(", ")
    : esc(I18N.t("The ranking is unchanged: nothing here is strong enough to move it yet."))}</p>`);
  bits.push(`<p class="perf-small">${esc(I18N.t("Only clips at least two days old are compared, and every pattern is tested against chance. Numbers are refreshed on each check and kept for at most 30 days, as YouTube requires."))}</p>`);
  $("perfBody").innerHTML = bits.join("");
}

$("perfCheck").onclick = async () => {
  $("perfCheck").disabled = true;
  try {
    await api("/api/performance/check", { method: "POST" });
  } catch (e) {
    toast(e.message, true);
  }
  // Poll until the check finishes, then show the new numbers on the cards too.
  for (let i = 0; i < 60; i++) {
    await loadPerformance();
    if (!perf || (perf.check || {}).state !== "running") break;
    await new Promise((r) => setTimeout(r, 2000));
  }
  await loadLibrary();
  if (perf && (perf.check || {}).state === "done") toast(I18N.t("Views updated."));
};

// ---------------------------------------------------------------- save / delete

$("pSave").onclick = async () => {
  const c = clips[cur];
  if (!c) return;
  $("pSave").disabled = true;
  try {
    const d = await api(
      `/api/jobs/${encodeURIComponent(jobOf(c))}/clips/${encodeURIComponent(c.file)}/save`,
      json("POST", { name: ((c.seo && c.seo.title) || c.title || "short").slice(0, 60) }));
    patchClip(c, { saved_to: d.path });
    toast(`Saved to ${d.path}`);
  } catch (e) {
    toast(e.message, true);
  } finally {
    $("pSave").disabled = false;
  }
};

$("pDelete").onclick = () => {
  const c = clips[cur];
  if (!c) return;
  ask("Delete this clip?", `"${c.title || "Untitled"}" is removed from your PC. This cannot be undone.`,
    async () => {
      try {
        await deleteClipFile(c);
        dropClip(c);
        toast("Clip deleted.");
        if (!clips.length) { closePlayer(); closeMini(); return; }
        openPlayer(Math.min(cur, clips.length - 1));
      } catch (e) {
        renderClips();            // its picture was let go of to delete it
        openPlayer(cur);
        toast(e.message, true);
      }
    });
};

// ---------------------------------------------------------------- mini player

const mvid = $("mVideo");

function openMini(i) {
  const c = clips[i];
  if (!c) return;
  cur = i;
  mvid.src = c.url;
  mvid.muted = true;          // autoplay only survives if it starts silent
  $("mTitle").textContent = (c.seo && c.seo.title) || c.title || "Untitled";
  $("mini").classList.remove("hidden");
  setMiniIcons();
  mvid.play().catch(() => {});
}

function closeMini() {
  $("mini").classList.add("hidden");
  mvid.pause();
  mvid.removeAttribute("src");
  mvid.load();
}

function setMiniIcons() {
  $("mPlay").querySelector("use").setAttribute("href", mvid.paused ? "#i-play" : "#i-pause");
  $("mMute").querySelector("use").setAttribute("href", mvid.muted ? "#i-mute" : "#i-vol");
}

$("mPlay").onclick = () => { if (mvid.paused) mvid.play().catch(() => {}); else mvid.pause(); };
$("mMute").onclick = () => { mvid.muted = !mvid.muted; setMiniIcons(); };
$("mClose").onclick = () => closeMini();
$("mExpand").onclick = () => openPlayer(cur);
mvid.addEventListener("play", setMiniIcons);
mvid.addEventListener("pause", setMiniIcons);
mvid.addEventListener("ended", () => { mvid.currentTime = 0; mvid.play().catch(() => {}); });
mvid.addEventListener("timeupdate", () => {
  $("mFill").style.width = `${(mvid.duration ? mvid.currentTime / mvid.duration : 0) * 100}%`;
});
$("mini").querySelector("video").onclick = () => openPlayer(cur);

$("pMini").onclick = () => {
  const t = vid.currentTime;
  closePlayer();
  openMini(cur);
  mvid.addEventListener("loadedmetadata", () => { mvid.currentTime = t; }, { once: true });
};

// ---------------------------------------------------------------- boot

keyLinkFor($("setProvider").value);
loadProfiles();
checkSetup();
refreshUsage();
loadProcessor();
checkInterrupted();
loadLocations();
refreshPreview();

// Deliberately not saveKey(): that switches the active provider, and this key
// is meant to sit behind Gemini rather than replace it.
$("capSave").onclick = async () => {
  const msg = $("capMsg"), btn = $("capSave");
  btn.disabled = true;
  try {
    // as_fallback keeps this from switching the active provider to OpenAI.
    await api("/api/settings", json("POST", {
      provider: "openai", daily_limit: $("capOpenai").value.trim(), as_fallback: true,
    }));
    msg.innerHTML = `<div class="ok-box">Saved. The OpenAI meter will fill against it.</div>`;
    refreshUsage();
  } catch (e) {
    msg.innerHTML = `<div class="err">${esc(e.message)}</div>`;
  } finally {
    btn.disabled = false;
  }
};

$("fbSave").onclick = async () => {
  const key = $("fbKey").value.trim();
  const msg = $("fbMsg"), btn = $("fbSave");
  if (!key) { msg.innerHTML = `<div class="err">Paste an OpenAI key first.</div>`; return; }
  btn.disabled = true;
  const label = btn.textContent;
  btn.textContent = "Saving…";
  try {
    await api("/api/settings", json("POST", {
      provider: "openai", api_key: key, as_fallback: true,
    }));
    msg.innerHTML = `<div class="ok-box">Saved. Gemini stays your main provider; `
      + `OpenAI takes over if a run hits the daily cap.</div>`;
    $("fbKey").value = "";
    await checkSetup();     // the switcher can now offer OpenAI
    refreshUsage();
  } catch (e) {
    msg.innerHTML = `<div class="err">${esc(e.message)}</div>`;
  } finally {
    btn.disabled = false;
    btn.textContent = label;
  }
};
// Clips made in earlier sessions are still on disk — show them straight away.
loadLibrary();

// ---------------------------------------------------------------- language
//
// English is what a fresh install shows. I18N only departs from it once the
// user has picked something, and it remembers that pick per browser profile.

(function initLanguage() {
  const sel = $("uiLang");
  if (!sel || !window.I18N) return;

  sel.innerHTML = I18N.codes
    .map((c) => `<option value="${c}">${esc(I18N.name(c))}</option>`)
    .join("");
  sel.value = I18N.lang;
  sel.onchange = () => I18N.set(sel.value);

  // Most of this UI is drawn after load -- clip cards, the library, the
  // upload panel. Rather than teaching every render function to translate,
  // watch for what they insert and translate that. The guard matters: apply()
  // rewrites text nodes, which the observer would otherwise see as more work
  // and hand straight back to apply().
  let inside = false;
  const observer = new MutationObserver((records) => {
    if (inside || I18N.lang === "en") return;
    inside = true;
    try {
      records.forEach((r) => {
        r.addedNodes.forEach((n) => {
          if (n.nodeType === 1) I18N.apply(n);
        });
      });
    } finally {
      // Let this batch's own mutations settle before listening again.
      setTimeout(() => { inside = false; }, 0);
    }
  });
  observer.observe(document.body, { childList: true, subtree: true });

  I18N.apply(document.body);
})();

// Read by index.html: the page arrived whole, so a later failure may retry.
window.appReady = true;
