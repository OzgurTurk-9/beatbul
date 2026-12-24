"use strict";
const $ = (id) => document.getElementById(id);
const token = document.querySelector('meta[name="token"]').content;
const GENRES = ["trap", "drill", "boom bap", "arabesk rap", "melodik", "R&B", "lo-fi", "jersey club", "afrobeat", "dark"];
const STEP = 48;

let tab = "discover", viewNo = 0;
let query = "", page = 0, found = [];
let channels = { channels: [], client: false, google: {} }, feed = [], feedLoaded = false, feedShown = STEP, feedFailed = 0, managing = false;
const plugin = window.__JUCE__?.backend;  // yalnızca FL Studio eklentisinde var
let shown = [], current = null;
let jobs = [], pollTimer = 0;

async function api(path, body) {
  const options = { headers: { "X-Token": token } };
  if (body) Object.assign(options, { method: "POST", body: JSON.stringify(body) });
  let response;
  try { response = await fetch(path, options); }
  catch { throw new Error("Uygulamaya ulaşılamıyor. Kapatıp yeniden aç."); }
  const data = await response.json();
  if (!response.ok) throw new Error(data.error);
  return data;
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  if (tag === "button") node.type = "button";
  return node;
}

function time(seconds) {
  const s = Math.floor(seconds || 0), h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60;
  const two = (n) => String(n).padStart(2, "0");
  return h ? `${h}:${two(m)}:${two(s % 60)}` : `${m}:${two(s % 60)}`;
}

function ago(timestamp) {
  const days = (Date.now() / 1000 - timestamp) / 86400;
  const format = new Intl.RelativeTimeFormat("tr", { numeric: "auto" });
  if (days < 1) return format.format(-Math.max(1, Math.round(days * 24)), "hour");
  if (days < 30) return format.format(-Math.round(days), "day");
  return days < 365 ? format.format(-Math.round(days / 30), "month") : format.format(-Math.round(days / 365), "year");
}

const compact = new Intl.NumberFormat("tr", { notation: "compact" });
const details = (v) => [v.views ? `${compact.format(v.views)} izlenme` : "", v.published ? ago(v.published) : ""].filter(Boolean);

function message(text, bad = false) {
  $("message").textContent = text;
  $("message").hidden = !text;
  $("message").classList.toggle("bad", bad);
}

/* Liste */
function show(videos) {
  shown = videos;
  const old = new Map([...$("results").children].map((c) => [c.dataset.id, c]));
  $("results").replaceChildren(...videos.map((v) => old.get(v.id) || card(v)));
  updateButtons();
  markCurrent();
}

function card(video) {
  const node = el("article", "card");
  node.dataset.id = video.id;
  const cover = el("button", "cover");
  const img = el("img");
  img.src = `https://i.ytimg.com/vi/${video.id}/mqdefault.jpg`;
  img.alt = "";
  img.loading = "lazy";
  cover.append(img, icon(PLAY));
  if (video.duration) cover.append(el("span", "time", time(video.duration)));
  cover.addEventListener("click", () => (current?.id === video.id ? toggle() : listen(video)));
  const title = el("h3", "", video.title);
  title.title = video.title;
  const meta = el("p", "meta");
  if (video.channel_id && video.channel) {
    const name = el("button", "", video.channel);
    name.title = "Bu kanalı Kanallarım'da aç";
    name.addEventListener("click", () => openChannel(video.channel_id, video.channel));
    meta.append(name);
  } else meta.append(video.channel);
  for (const part of details(video)) meta.append(" · " + part);
  node.append(cover, title, meta, actions(video));
  return node;
}

/* Bölümler */
function openTab(name) {
  tab = name;
  viewNo++;
  for (const t of ["discover", "channels"]) $("tab-" + t).toggleAttribute("aria-current", t === name);
  message("");
  scrollTo(0, 0);
  if (name === "discover") {
    $("channel-bar").hidden = $("connect").hidden = true;
    $("start").hidden = !!query;
    show(found);
    $("more").hidden = !query || !found.length || query.includes("://");
  } else {
    $("start").hidden = true;
    renderChannels();
    if (channels.channels.length && !feedLoaded) loadFeed();
  }
}

/* Arama */
async function search(text, next = false) {
  if (!next) {
    query = text;
    found = [];
    $("query").value = text;
    openTab("discover");
    message("Aranıyor…");
  }
  const no = ++viewNo;
  const wanted = next ? page + 1 : 0;
  busyMore(next);
  try {
    const videos = await api(`/api/search?page=${wanted}&q=${encodeURIComponent(query)}`);
    if (no !== viewNo) return;
    page = wanted;
    const known = new Set(found.map((v) => v.id));
    const fresh = videos.filter((v) => !known.has(v.id));
    found = [...found, ...fresh];
    show(found);
    message(found.length ? "" : "Sonuç bulunamadı. Başka kelimelerle dene.");
    $("more").hidden = !fresh.length || query.includes("://");
  } catch (error) {
    if (no === viewNo) message(error.message, true);
  } finally { busyMore(false); }
}

function busyMore(busy) {
  $("more").disabled = busy;
  $("more").textContent = busy ? "Yükleniyor…" : "Daha fazla göster";
}

/* Kanallar */
function renderChannels() {
  const list = channels.channels;
  const setup = managing || !list.length;
  $("connect").hidden = !setup;
  $("channel-bar").hidden = !list.length;
  $("manage").textContent = managing ? "Beat'lere dön" : "Kanalları yönet";
  $("connect-google").hidden = !channels.client;
  $("google-status").textContent = channels.google.message || "";
  $("google-status").classList.toggle("bad", channels.google.state === "error");

  const chosen = $("channel").value;
  $("channel").replaceChildren(new Option("Tüm kanallar", ""), ...list.map((c) => new Option(c.title, c.id)));
  $("channel").value = list.some((c) => c.id === chosen) ? chosen : "";
  $("channel-list-box").hidden = !list.length;
  $("channel-list").replaceChildren(...list.map((c) => {
    const item = el("li"), remove = el("button", "", "Çıkar");
    remove.setAttribute("aria-label", `${c.title} kanalını çıkar`);
    remove.addEventListener("click", () => changeChannels({ unfollow: c.id }));
    item.append(el("span", "", c.title), remove);
    return item;
  }));
  if (setup) { show([]); $("more").hidden = true; message(""); } else renderFeed();
}

function renderFeed() {
  if (!feedLoaded) return show([]);
  const channel = $("channel").value, only = $("only-beats").checked;
  const known = new Set(channels.channels.map((c) => c.id));
  const videos = feed.filter((v) => known.has(v.channel_id) && (!channel || v.channel_id === channel) && (!only || v.beat));
  show(videos.slice(0, feedShown));
  $("more").hidden = videos.length <= feedShown;
  message(videos.length ? "" : feedFailed ? "YouTube şu an kanal videolarını vermiyor. Biraz sonra Yenile'ye bas."
    : only ? "Beat olarak tanınan video yok. \"Sadece beat'ler\" seçimini kaldırıp dene." : "Bu kanallarda video bulunamadı.");
}

async function loadFeed(fresh = false) {
  const no = ++viewNo;
  if (!feedLoaded) message("Kanalların videoları getiriliyor…");
  $("refresh").disabled = true;
  try {
    const data = await api("/api/feed" + (fresh ? "?fresh=1" : ""));
    feed = data.videos;
    feedFailed = data.failed;
    feedLoaded = true;
    if (tab === "channels" && !managing) renderFeed();
  } catch (error) {
    if (no === viewNo) message(error.message, true);
  } finally { $("refresh").disabled = false; }
}

async function changeChannels(change, status) {
  if (status) { status.textContent = ""; status.classList.remove("bad"); }
  try {
    const before = channels.channels.length;
    channels = await api("/api/channels", change);
    if (status) status.textContent = `${channels.channels.length} kanal takip ediliyor.`;
    if (channels.channels.length > before) { feedLoaded = false; managing = false; }
    if (tab === "channels") renderChannels();
    if (!feedLoaded && channels.channels.length && tab === "channels") loadFeed();
    return true;
  } catch (error) {
    if (status) { status.textContent = error.message; status.classList.add("bad"); } else message(error.message, true);
    return false;
  }
}

async function openChannel(id, title) {
  if (!channels.channels.some((c) => c.id === id) && !await changeChannels({ follow: id, title })) return;
  managing = false;
  feedShown = STEP;
  openTab("channels");
  $("channel").value = id;
  $("only-beats").checked = false;
  if (feedLoaded) renderFeed();
}

async function connectGoogle(client) {
  if (!await changeChannels(client ? { connect: true, client } : { connect: true }, $("google-status"))) return;
  $("google-status").textContent = channels.google.message;
  const wait = setInterval(async () => {
    const now = await api("/api/channels").catch(() => null);
    if (!now || now.google.state === "waiting") return;
    clearInterval(wait);
    channels = now;
    if (now.google.state === "done") { managing = false; feedLoaded = false; }
    if (tab === "channels") { renderChannels(); if (!feedLoaded && !managing && now.channels.length) loadFeed(); }
  }, 1500);
}

function onFile(input, use) {
  input.addEventListener("change", async () => {
    const [file] = input.files;
    if (file) use(await file.text());
    input.value = "";
  });
}

/* Oynatıcı */
const PLAY = "M7 4v16l13-8z", PAUSE = "M6 4h4v16H6zM14 4h4v16h-4z";
const audio = $("audio");
let seeking = false;

function icon(path) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.append(document.createElementNS(svg.namespaceURI, "path"));
  svg.firstChild.setAttribute("d", path);
  return svg;
}

function listen(video) {
  current = video;
  $("player").hidden = false;
  $("player").classList.add("loading");
  document.body.classList.add("playing");
  $("now-cover").src = `https://i.ytimg.com/vi/${video.id}/mqdefault.jpg`;
  $("now-title").textContent = $("now-title").title = video.title;
  $("now-meta").textContent = video.channel;
  $("now-meta").classList.remove("bad");
  $("now-actions").replaceChildren(...actions(video).children);
  audio.src = `/stream?id=${video.id}&t=${encodeURIComponent(token)}`;
  audio.play().catch(() => {});
  position();
  updateButtons();
  markCurrent();
}

function toggle() {
  if (!current) return;
  if (audio.error) return listen(current);
  if (audio.paused) audio.play().catch(() => {}); else audio.pause();
}

function skip(step) {
  const index = shown.findIndex((v) => v.id === current?.id);
  const next = index < 0 ? shown[0] : shown[index + step];
  if (next) listen(next);
}

function fill(range) {
  range.style.setProperty("--fill", `${(range.value / (range.max || 1)) * 100}%`);
}

function position() {
  const length = Number.isFinite(audio.duration) ? audio.duration : current?.duration || 0;
  $("seek").max = length || 1;
  if (!seeking) $("seek").value = audio.currentTime;
  $("at").textContent = time(seeking ? $("seek").value : audio.currentTime);
  $("length").textContent = time(length);
  fill($("seek"));
}

function markCurrent() {
  const state = audio.paused ? PLAY : PAUSE;
  $("play-icon").setAttribute("d", state);
  $("play").setAttribute("aria-label", audio.paused ? "Çal" : "Duraklat");
  for (const node of document.querySelectorAll(".card")) {
    const mine = node.dataset.id === current?.id;
    node.classList.toggle("current", mine);
    node.querySelector(".cover path").setAttribute("d", mine ? state : PLAY);
    node.querySelector(".cover").setAttribute("aria-label", mine && !audio.paused ? "Duraklat" : `Dinle: ${node.querySelector("h3").textContent}`);
  }
}

for (const event of ["play", "pause"]) audio.addEventListener(event, markCurrent);
for (const event of ["timeupdate", "durationchange"]) audio.addEventListener(event, position);
for (const event of ["waiting", "seeking"]) audio.addEventListener(event, () => $("player").classList.add("loading"));
for (const event of ["playing", "canplay", "seeked", "error"]) audio.addEventListener(event, () => $("player").classList.remove("loading"));
audio.addEventListener("ended", () => skip(1));
audio.addEventListener("error", async () => {
  if (!current) return;
  const id = current.id;
  let text = "Bu beat dinlenemedi.";
  try {
    const reply = await fetch(audio.src, { headers: { Range: "bytes=0-1" } });
    if (!reply.ok) text = (await reply.json()).error;
  } catch { /* genel mesaj yeterli */ }
  if (current.id !== id) return;
  $("now-meta").textContent = text;
  $("now-meta").classList.add("bad");
  markCurrent();
});
$("seek").addEventListener("input", () => { seeking = true; position(); });
$("seek").addEventListener("change", () => { audio.currentTime = Number($("seek").value); seeking = false; position(); });
$("volume").addEventListener("input", () => { audio.volume = $("volume").value ** 2; fill($("volume")); });
$("play").addEventListener("click", toggle);
$("prev").addEventListener("click", () => (audio.currentTime > 5 ? (audio.currentTime = 0) : skip(-1)));
$("next").addEventListener("click", () => skip(1));
document.addEventListener("keydown", (event) => {
  if (!current || event.ctrlKey || event.altKey || event.metaKey || event.target.closest("input, select, button, summary, a")) return;
  if (event.key === " ") toggle();
  else if (event.key === "ArrowRight") audio.currentTime += 5;
  else if (event.key === "ArrowLeft") audio.currentTime -= 5;
  else return;
  event.preventDefault();
});

/* İndirme */
function actions(video) {
  const box = el("div", "actions");
  for (const format of ["wav", "mp3"]) {
    const button = el("button", "", format.toUpperCase());
    Object.assign(button.dataset, { video: video.id, format });
    button.addEventListener("click", () => download(video, format));
    box.append(button);
  }
  return box;
}

const jobFor = (id, format) => jobs.find((j) => j.video === id && j.format === format);

async function download(video, format) {
  const existing = jobFor(video.id, format);
  if (existing?.state === "done") return openFolder(existing.id);
  try {
    await api("/api/download", { id: video.id, title: video.title, format });
  } catch (error) { message(error.message, true); }
  poll();
}

function openFolder(job) {
  api("/api/open", job ? { job } : {}).catch((error) => message(error.message, true));
}

function updateButtons() {
  for (const button of document.querySelectorAll("button[data-video]")) {
    const job = jobFor(button.dataset.video, button.dataset.format);
    const name = button.dataset.format.toUpperCase();
    const busy = job && (job.state === "queued" || job.state === "running");
    button.disabled = !!busy;
    button.classList.toggle("done", job?.state === "done");
    button.dataset.path = job?.path || "";
    button.title = job?.state === "done" ? (plugin ? "FL Studio'ya sürükle" : "Klasörde göster") : job?.state === "failed" ? job.error : `${name} olarak indir`;
    button.textContent = busy ? `${name} %${Math.round(job.progress * 100)}`
      : job?.state === "done" ? `${name} ${plugin ? "sürükle" : "hazır"}` : job?.state === "failed" ? `${name} tekrar dene` : name;
  }
}

function jobStatus(job) {
  if (job.state === "queued") return "Sırada";
  if (job.state === "failed") return job.error;
  return job.progress >= 1 ? "Hazırlanıyor" : `İndiriliyor %${Math.round(job.progress * 100)}`;
}

function renderJobs() {
  $("no-jobs").hidden = jobs.length > 0;
  $("job-list").replaceChildren(...jobs.map((job) => {
    const item = el("li"), line = el("div", "job-line split");
    const title = el("p", "job-title", job.title);
    title.title = job.title;
    item.append(title, line);
    line.append(el("span", "", job.format.toUpperCase()));
    if (job.state === "done") {
      const open = el("button", "text", "Klasörde göster");
      open.addEventListener("click", () => openFolder(job.id));
      line.append(open);
    } else line.append(el("span", job.state === "failed" ? "bad" : "", jobStatus(job)));
    item.dataset.path = job.path;
    if (job.info) item.append(el("p", "job-info", job.info));
    if (job.state === "running") {
      const bar = el("progress");
      bar.value = job.progress;
      item.append(bar);
    }
    return item;
  }));
  const active = jobs.filter((j) => j.state === "queued" || j.state === "running").length;
  $("count").textContent = active;
  $("count").hidden = !active;
}

let lastJobs = "";
async function poll() {
  clearTimeout(pollTimer);
  let active = false;
  try {
    jobs = await api("/api/jobs");
    active = jobs.some((j) => j.state === "queued" || j.state === "running");
    const now = JSON.stringify(jobs);
    if (now !== lastJobs) { lastJobs = now; renderJobs(); updateButtons(); }
  } catch { /* bir sonraki yoklamada tekrar denenir */ }
  clearTimeout(pollTimer);
  pollTimer = setTimeout(poll, active ? 500 : 5000);
}

async function settings(change) {
  try {
    const now = await api("/api/settings", change);
    $("folder").textContent = $("folder").title = now.folder;
    $("detect").checked = now.detect;
  } catch (error) {
    message(error.message, true);
    if (change) settings();
  }
}

/* FL Studio'ya sürükleme: işi eklenti yapar, sayfa yalnızca hangi dosya olduğunu söyler */
if (plugin) {
  document.body.classList.add("plugin");
  let grabbed = null;
  document.addEventListener("pointerdown", (event) => {
    const node = event.button === 0 && event.target.closest("[data-path]");
    grabbed = node && node.dataset.path ? { path: node.dataset.path, x: event.clientX, y: event.clientY } : null;
  });
  document.addEventListener("pointermove", (event) => {
    if (!grabbed || !(event.buttons & 1)) { grabbed = null; return; }
    if (Math.hypot(event.clientX - grabbed.x, event.clientY - grabbed.y) < 6) return;
    plugin.emitEvent("surukle", { path: grabbed.path });
    grabbed = null;
  });
}

/* Olaylar */
$("search").addEventListener("submit", (event) => {
  event.preventDefault();
  const text = $("query").value.trim();
  if (text) search(text);
});
$("tab-discover").addEventListener("click", () => {
  if (tab === "discover") { query = ""; found = []; $("query").value = ""; }
  openTab("discover");
});
$("tab-channels").addEventListener("click", () => { managing = false; openTab("channels"); });
$("more").addEventListener("click", () => {
  if (tab === "discover") return search(query, true);
  feedShown += STEP;
  renderFeed();
});
$("channel").addEventListener("change", () => { feedShown = STEP; if (managing) { managing = false; renderChannels(); } else renderFeed(); });
$("only-beats").addEventListener("change", () => { feedShown = STEP; if (!managing) renderFeed(); });
$("refresh").addEventListener("click", () => loadFeed(true));
$("manage").addEventListener("click", () => { managing = !managing; renderChannels(); if (!managing && !feedLoaded) loadFeed(); });
$("connect-google").addEventListener("click", () => connectGoogle());
onFile($("client-file"), connectGoogle);
onFile($("csv-file"), (csv) => changeChannels({ csv }, $("csv-status")));
$("toggle-jobs").addEventListener("click", () => {
  const open = $("jobs").hidden;
  $("jobs").hidden = !open;
  document.body.classList.toggle("jobs-open", open);
  $("toggle-jobs").setAttribute("aria-expanded", open);
});
$("open-folder").addEventListener("click", () => openFolder());
$("pick-folder").addEventListener("click", () => settings({ pick: true }));
$("detect").addEventListener("change", () => settings({ detect: $("detect").checked }));
$("chips").append(...GENRES.map((genre) => {
  const chip = el("button", "button", genre);
  chip.addEventListener("click", () => search(`${genre} type beat`));
  return chip;
}));
$("volume").dispatchEvent(new Event("input"));
api("/api/channels").then((data) => { channels = data; if (tab === "channels") openTab("channels"); }).catch(() => {});
settings();
poll();
