"use strict";
const $ = (id) => document.getElementById(id);
const token = document.querySelector('meta[name="token"]').content;
const GENRES = ["trap", "drill", "boom bap", "arabesk rap", "melodik", "R&B", "lo-fi", "jersey club", "afrobeat", "dark"];
const STEP = 48;

let tab = "discover", viewNo = 0, feedNo = 0;
let query = "", page = 0, found = [];
let channels = { channels: [], session: false, login: {} }, feed = [], feedLoaded = false, feedShown = STEP, feedFailed = 0, managing = false;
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
    $("search-bar").hidden = !query || query.includes("://");
    show(found);
    $("more").hidden = !query || !found.length || query.includes("://");
  } else {
    $("start").hidden = $("search-bar").hidden = true;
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
    const videos = await api(`/api/search?page=${wanted}&` + new URLSearchParams({ q: query, sort: $("sort").value, period: $("period").value }));
    if (no !== viewNo) return;
    page = wanted;
    const known = new Set(found.map((v) => v.id));
    const fresh = videos.filter((v) => !known.has(v.id));
    found = [...found, ...fresh];
    show(found);
    message(found.length ? "" : $("period").value ? "Bu tarih aralığında sonuç yok. Daha geniş bir aralık seç." : "Sonuç bulunamadı. Başka kelimelerle dene.");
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
  $("login").textContent = channels.session && channels.login.state !== "error" ? "Aboneliklerimi güncelle" : "Oturum aç";
  $("login").disabled = channels.login.state === "waiting";
  $("logout").hidden = !channels.session;
  $("login-status").textContent = channels.login.message || "";
  $("login-status").classList.toggle("bad", channels.login.state === "error");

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
  const no = ++feedNo, view = ++viewNo;
  const popular = $("channel-sort").value === "popular";
  const wanted = new URLSearchParams({ ...(fresh && { fresh: 1 }), ...(popular && { popular: 1, channel: $("channel").value }) });
  if (!feedLoaded) message("Kanalların videoları getiriliyor…");
  $("refresh").disabled = true;
  try {
    const data = await api(`/api/feed?${wanted}`);
    if (no !== feedNo) return;
    feed = data.videos;
    feedFailed = data.failed;
    feedLoaded = true;
    if (tab === "channels" && !managing) renderFeed();
  } catch (error) {
    if (no === feedNo && view === viewNo) message(error.message, true);
  } finally { if (no === feedNo) $("refresh").disabled = false; }
}

function reloadFeed() {
  feedLoaded = false;
  feedShown = STEP;
  show([]);
  $("more").hidden = true;
  loadFeed();
}

async function changeChannels(change, status) {
  if (status) { status.textContent = ""; status.classList.remove("bad"); }
  try {
    const before = channels.channels.length;
    channels = await api("/api/channels", change);
    if (status && change.csv) status.textContent = `${channels.channels.length} kanal takip ediliyor.`;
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
  if ($("channel-sort").value === "popular") reloadFeed();
  else if (feedLoaded) renderFeed();
}

async function logIn() {
  if (!await changeChannels({ login: true }, $("login-status"))) return;
  renderChannels();
  const wait = setInterval(async () => {
    const now = await api("/api/channels").catch(() => null);
    if (!now || now.login.state === "waiting") return;
    clearInterval(wait);
    channels = now;
    if (now.login.state === "done") { managing = false; feedLoaded = false; }
    if (tab === "channels") { renderChannels(); if (!feedLoaded && !managing && now.channels.length) loadFeed(); }
  }, 1000);
}

function onFile(input, use) {
  input.addEventListener("change", async () => {
    const [file] = input.files;
    if (file) use(await file.text());
    input.value = "";
  });
}

/* Oynatıcı: YouTube'un gömülü oynatıcısı, kendi kumandamızla */
const PLAY = "M7 4v16l13-8z", PAUSE = "M6 4h4v16H6zM14 4h4v16h-4z";
const YOUTUBE = "https://www.youtube.com";
let frame = $("frame");
let player = { time: 0, length: 0, playing: false, ready: false, failed: 0 };
let seeking = false, hello = 0;
let gapless = null, context = null;  // döngünün indirilmiş sesten çalan hâli
let loop = null, loopTimer = 0, sectionsTimer = 0, jump = null;

function icon(path) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.append(document.createElementNS(svg.namespaceURI, "path"));
  svg.firstChild.setAttribute("d", path);
  return svg;
}

const tell = (data) => frame.contentWindow?.postMessage(JSON.stringify({ id: 1, channel: "widget", ...data }), YOUTUBE);
const command = (func, ...args) => tell({ event: "command", func, args });

function listen(video) {
  stopGapless();
  setLoop(null);
  current = video;
  player = { time: 0, length: video.duration || 0, playing: false, ready: false, failed: 0 };
  $("player").hidden = false;
  $("player").classList.add("loading");
  document.body.classList.add("playing");
  $("now-title").textContent = $("now-title").title = video.title;
  $("now-meta").textContent = video.channel;
  $("now-meta").classList.remove("bad");
  $("now-link").hidden = true;
  $("now-link").href = `${YOUTUBE}/watch?v=${video.id}`;
  $("now-actions").replaceChildren(...actions(video).children);
  // Her video yeni bir çerçevede açılır; eski oynatıcının geciken iletileri böylece karışmaz.
  const fresh = frame.cloneNode();
  fresh.src = `${YOUTUBE}/embed/${video.id}?` + new URLSearchParams({
    autoplay: 1, enablejsapi: 1, origin: location.origin, rel: 0, playsinline: 1, hl: "tr" });
  frame.replaceWith(fresh);
  frame = fresh;
  // Oynatıcı yanıt verene kadar selam ver; vermezse de kendi düğmeleriyle kullanılabilir.
  clearInterval(hello);
  let tries = 0;
  hello = setInterval(() => {
    if (player.ready || ++tries > 60) { clearInterval(hello); $("player").classList.remove("loading"); return; }
    tell({ event: "listening" });
  }, 250);
  position();
  updateButtons();
  markCurrent();
  jump = null;
  findSections(video);
}

/* Bölümler: birine basınca o kısım döner, yeniden basınca döngü kapanır */
function findSections(video) {
  clearTimeout(sectionsTimer);
  sectionNote("");
  // Listede hızlıca gezerken her beat için analiz başlatma.
  sectionsTimer = setTimeout(async () => {
    sectionNote("Bölümler aranıyor…");
    try {
      const data = await api(`/api/sections?id=${video.id}`);
      if (current === video) showSections(data.sections);
    } catch (error) {
      if (current === video) sectionNote("Bölümler bulunamadı", error.message);
    }
  }, 2500);
}

function sectionNote(text, title = "") {
  $("sections").replaceChildren(...(text ? [el("span", "", text)] : []));
  $("sections").title = title;
}

function showSections(sections) {
  if (!sections.length) return sectionNote("Bu beat'te belirgin bölüm yok");
  const end = sections.at(-1).end;
  $("sections").title = "";
  $("sections").replaceChildren(...sections.map((section) => {
    const button = el("button", section.name === "Nakarat" ? "hook" : `g${section.group % 5}`, section.name);
    button.style.left = `${(section.start / end) * 100}%`;
    button.style.width = `${((section.end - section.start) / end) * 100}%`;
    button.title = `${section.name}, ${time(section.start)}–${time(section.end)}: döngüye al`;
    button.setAttribute("aria-pressed", "false");
    button.addEventListener("click", () => {
      if (loop?.button === button) return setLoop(null);
      const wasGapless = !!gapless;
      stopGapless();
      setLoop({ start: section.start, end: section.end, button });
      seekTo(section.start);
      if (!player.playing || wasGapless) command("playVideo");
      prepareLoop(loop, current);
    });
    return button;
  }));
}

function setLoop(next) {
  if (!next && gapless) {
    const playing = player.playing;
    stopGapless();
    seekTo(player.time);
    if (playing) command("playVideo");
  }
  loop?.button.setAttribute("aria-pressed", "false");
  loop = next;
  loop?.button.setAttribute("aria-pressed", "true");
  planLoop();
}

// Önce YouTube döner; bölümün sesi hazır olunca döngü oradan, boşluksuz ve tam ölçülü sürer.
async function prepareLoop(mine, video) {
  context ??= new AudioContext();
  context.resume();
  const label = mine.button.title;
  mine.button.title = "Boşluksuz döngü hazırlanıyor…";
  try {
    let cut;
    do {
      cut = await api("/api/loop", { id: video.id, start: mine.start, end: mine.end });
      if (loop !== mine) return;
      if (cut.state !== "ready") await new Promise((done) => setTimeout(done, 400));
    } while (cut.state !== "ready" && loop === mine);
    const response = await fetch(`/api/audio?file=${cut.file.split(/[\\/]/).pop()}`, { headers: { "X-Token": token } });
    if (!response.ok) throw new Error("Döngünün sesi alınamadı.");
    const sound = await context.decodeAudioData(await response.arrayBuffer());
    if (loop !== mine) return;
    Object.assign(mine, { start: cut.start, end: cut.end });
    const gain = context.createGain();
    gain.gain.value = volume() / 100;
    gain.connect(context.destination);
    gapless = { sound, gain, source: null, began: 0, tick: setInterval(followGapless, 100) };
    startGapless(player.time);
    if (player.playing) context.resume(); else context.suspend();
    command("pauseVideo");
    planLoop();
    mine.button.title = cut.bars ? `${mine.button.textContent}: ${cut.bars} ölçü dönüyor` : `${mine.button.textContent} dönüyor`;
  } catch (error) {
    mine.button.title = `${label}. Boşluksuz çalınamadı: ${error.message}`;
  }
}

function startGapless(from) {
  if (gapless.source) gapless.source.disconnect();
  const source = context.createBufferSource(), length = gapless.sound.duration;
  source.buffer = gapless.sound;
  source.loop = true;
  source.connect(gapless.gain);
  const offset = from >= loop.start && from < loop.end ? (from - loop.start) % length : 0;
  source.start(0, offset);
  gapless.source = source;
  gapless.began = context.currentTime - offset;
  followGapless();
}

function followGapless() {
  player.time = loop.start + (context.currentTime - gapless.began) % gapless.sound.duration;
  position();
}

function stopGapless() {
  if (!gapless) return;
  clearInterval(gapless.tick);
  gapless.source.stop();
  gapless.gain.disconnect();
  gapless = null;
}

// Oynatıcı konumu seyrek bildirir; başa dönüş anı bu yüzden ayrıca zamanlanır.
function planLoop() {
  clearTimeout(loopTimer);
  if (!loop || gapless || !player.playing) return;
  // Video biterse YouTube öneri ekranını açar; son bölümde ondan az önce dön.
  const end = player.length ? Math.min(loop.end, player.length - 0.4) : loop.end;
  loopTimer = setTimeout(() => { if (loop && player.playing) seekTo(loop.start); }, Math.max(0, end - player.time) * 1000);
}

addEventListener("message", (event) => {
  if (event.origin !== YOUTUBE || event.source !== frame.contentWindow || !current) return;
  let data;
  try { data = JSON.parse(event.data); } catch { return; }
  if (!player.ready) {
    player.ready = true;
    command("addEventListener", "onError");
    command("addEventListener", "onStateChange");
    command("setVolume", volume());
  }
  if (data.event === "onError") return failed(Number(data.info));
  const info = data.event === "onStateChange" ? { playerState: data.info } : data.info;
  if (!info || typeof info !== "object") return;
  if (info.duration > 0) player.length = info.duration;
  // Sarmadan sonra bir süre eski konum gelebilir.
  if (jump && (performance.now() > jump.until || Math.abs(info.currentTime - jump.to) < 1.5)) jump = null;
  if (Number.isFinite(info.currentTime) && !jump && !gapless) { player.time = info.currentTime; planLoop(); }
  if (Number.isFinite(info.playerState) && !gapless) stateChanged(info.playerState);
  position();
});

function stateChanged(state) {
  $("player").classList.toggle("loading", state === 3);
  const playing = state === 1 || state === 3;
  if (state === 0 && loop) { seekTo(loop.start); command("playVideo"); return; }
  if (state === 0 && player.playing) { player.playing = false; skip(1); return; }
  if (playing !== player.playing) { player.playing = playing; markCurrent(); planLoop(); }
}

function failed(code) {
  player.failed = code;
  player.playing = false;
  $("player").classList.remove("loading");
  $("now-meta").textContent = code === 101 || code === 150 ? "YouTube bu videonun burada oynatılmasına izin vermiyor."
    : code === 100 ? "Bu video kaldırılmış veya gizli." : `YouTube bu videoyu oynatamadı (${code}).`;
  $("now-meta").classList.add("bad");
  $("now-link").hidden = false;
  markCurrent();
}

function toggle() {
  if (!current) return;
  if (player.failed) return listen(current);
  if (gapless) {
    player.playing = !player.playing;
    if (player.playing) context.resume(); else context.suspend();
    return markCurrent();
  }
  command(player.playing ? "pauseVideo" : "playVideo");
}

function seekTo(seconds) {
  if (gapless) {
    if (seconds >= loop.start && seconds < loop.end) return startGapless(seconds);
    player.time = Math.max(0, Math.min(seconds, player.length || seconds));
    return setLoop(null);  // döngüden elle çıkıldı; YouTube bu yerden sürer
  }
  player.time = Math.max(0, Math.min(seconds, player.length || seconds));
  command("seekTo", player.time, true);
  jump = { to: player.time, until: performance.now() + 1500 };
  if (loop && (player.time < loop.start - 0.5 || player.time >= loop.end)) setLoop(null);  // döngüden elle çıkıldı
  planLoop();
  position();
}

function closePlayer() {
  clearInterval(hello);
  clearTimeout(sectionsTimer);
  stopGapless();
  setLoop(null);
  const empty = frame.cloneNode();
  empty.removeAttribute("src");
  frame.replaceWith(empty);
  frame = empty;
  current = null;
  player.playing = false;
  $("player").hidden = true;
  document.body.classList.remove("playing");
  markCurrent();
}

function skip(step) {
  const index = shown.findIndex((v) => v.id === current?.id);
  const next = index < 0 ? shown[0] : shown[index + step];
  if (next) listen(next); else markCurrent();
}

const volume = () => Math.round($("volume").value * 100);

function fill(range) {
  range.style.setProperty("--fill", `${(range.value / (range.max || 1)) * 100}%`);
}

function position() {
  $("seek").max = player.length || 1;
  if (!seeking) $("seek").value = player.time;
  $("at").textContent = time(seeking ? $("seek").value : player.time);
  $("length").textContent = time(player.length);
  fill($("seek"));
}

function markCurrent() {
  const state = player.playing ? PAUSE : PLAY;
  $("play-icon").setAttribute("d", state);
  $("play").setAttribute("aria-label", player.playing ? "Duraklat" : "Çal");
  for (const node of document.querySelectorAll(".card")) {
    const mine = node.dataset.id === current?.id;
    node.classList.toggle("current", mine);
    node.querySelector(".cover path").setAttribute("d", mine ? state : PLAY);
    node.querySelector(".cover").setAttribute("aria-label", mine && player.playing ? "Duraklat" : `Dinle: ${node.querySelector("h3").textContent}`);
  }
}

$("seek").addEventListener("input", () => { seeking = true; position(); });
$("seek").addEventListener("change", () => { seeking = false; seekTo(Number($("seek").value)); });
$("volume").addEventListener("input", () => { command("setVolume", volume()); if (gapless) gapless.gain.gain.value = volume() / 100; fill($("volume")); });
$("play").addEventListener("click", toggle);
$("close").addEventListener("click", closePlayer);
$("prev").addEventListener("click", () => (player.time > 5 ? seekTo(0) : skip(-1)));
$("next").addEventListener("click", () => skip(1));
document.addEventListener("keydown", (event) => {
  if (!current || event.ctrlKey || event.altKey || event.metaKey || event.target.closest("input, select, button, summary, a")) return;
  if (event.key === " ") toggle();
  else if (event.key === "ArrowRight") seekTo(player.time + 5);
  else if (event.key === "ArrowLeft") seekTo(player.time - 5);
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
      if (plugin) {
        const play = el("button", "text", "Projede çal");
        play.addEventListener("click", () => playInProject(job));
        const both = el("span", "links");
        both.append(play, open);
        line.append(both);
      } else line.append(open);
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
    const waiting = new Set(jobs.filter((j) => j.state === "queued" || j.state === "running").map((j) => `${j.video} ${j.format}`));
    jobs = await api("/api/jobs");
    // Yeni inen beat, "Projede çal"a basılınca bekletmesin diye projenin temposuna şimdiden hazırlanır.
    if (plugin) for (const j of jobs) if (j.state === "done" && waiting.has(`${j.video} ${j.format}`)) plugin.emitEvent("hazirla", { path: j.path });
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
  // Eklenti penceresi kapanınca sayfa açık kalır ama ses arkada çalmaya devam etmesin.
  document.addEventListener("visibilitychange", () => { if (document.hidden && player.playing) toggle(); });
  let grabbed = null;
  document.addEventListener("pointerdown", (event) => {
    const node = event.button === 0 && event.target.closest("[data-path]");
    grabbed = node && node.dataset.path ? { path: node.dataset.path, target: node.dataset.target || "", x: event.clientX, y: event.clientY } : null;
  });
  document.addEventListener("pointermove", (event) => {
    if (!grabbed || !(event.buttons & 1)) { grabbed = null; return; }
    if (Math.hypot(event.clientX - grabbed.x, event.clientY - grabbed.y) < 6) return;
    plugin.emitEvent("surukle", { path: grabbed.path, target: grabbed.target });
    grabbed = null;
  });
}

/* Projede çalma: sesi eklenti çalar; sayfa hangi beat'in, hangi tonda çalınacağını söyler */
const NOTES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
let sync = null, toneTimer = 0, gainTimer = 0;

function playInProject(job) {
  sync = { path: job.path, title: job.title, info: job.info, semitones: 0, shift: 0, gain: Number($("sync-gain").value) };
  if (player.playing) toggle();  // YouTube önizlemesi üstüne binmesin
  sendSync();
  prepareDrag();
}

function sendSync() {
  plugin.emitEvent("senkron", sync || { path: "" });
  showSync({ state: sync ? "working" : "" });
}

function showSync(status) {
  $("sync").hidden = !sync;
  if (!sync) return;
  const key = /([A-G]#?)(maj|m)(?![a-z])/.exec(sync.info || "");
  const now = key ? NOTES[(NOTES.indexOf(key[1]) + sync.semitones + 12) % 12] + key[2] : "";
  const signed = (n) => (n > 0 ? "+" : "") + String(n).replace("-", "−");
  $("sync-title").textContent = $("sync-title").title = sync.title;
  $("tone").textContent = sync.semitones ? `${signed(sync.semitones)}${now && ` (${now})`}` : now || "0";
  $("shift").textContent = signed(sync.shift);
  $("tone-down").disabled = sync.semitones <= -12;
  $("tone-up").disabled = sync.semitones >= 12;
  $("sync-gain").value = sync.gain;
  fill($("sync-gain"));
  if (status.state === undefined) return;
  const bpm = (n) => String(Math.round(n * 10) / 10).replace(".", ",");
  $("sync-state").classList.toggle("bad", status.state === "failed");
  $("sync-state").textContent = status.state === "failed" ? status.error
    : status.state === "ready" ? `${bpm(status.beatBpm)} → ${bpm(status.projectBpm)} BPM. FL Studio'da Play'e bas.`
    : status.projectBpm === 0 ? "FL Studio'nun temposu bekleniyor…" : "Projenin temposuna hazırlanıyor…";
}

function changeSync(change) {
  Object.assign(sync, change);
  sendSync();
  if ("semitones" in change) prepareDrag();
}

// Tonu değişen dosya hazır olana kadar sürükleme kapalı kalır.
function prepareDrag() {
  clearTimeout(toneTimer);
  const button = $("sync-drag"), mine = sync, tone = sync.semitones;
  const ready = (path, target, text) => {
    Object.assign(button.dataset, { path, target });
    button.disabled = !path;
    button.textContent = text;
    button.title = path ? "FL Studio'ya sürükle" : "";
  };
  if (!tone) return ready(mine.path, "", "Sürükle");
  ready("", "", "Hazırlanıyor…");
  const ask = async () => {
    try {
      const made = await api("/api/tone", { path: mine.path, semitones: tone });
      if (sync !== mine || sync.semitones !== tone) return;
      if (made.state === "ready") return ready(made.file, made.target, "Bu tonda sürükle");
      toneTimer = setTimeout(ask, 500);
    } catch (error) {
      if (sync === mine && sync.semitones === tone) { ready("", "", "Hazırlanamadı"); button.title = error.message; }
    }
  };
  toneTimer = setTimeout(ask, 700);
}

if (plugin) {
  plugin.addEventListener("senkronDurum", (status) => {
    const theirs = status.choice;
    // Proje açılınca seçim eklentiden gelir; sonrasında sayfadaki geçerlidir.
    if (!sync && theirs?.path) {
      sync = { title: "", info: "", semitones: 0, shift: 0, gain: 0.8, ...theirs };
      prepareDrag();
    }
    if (sync && theirs?.path === sync.path && theirs.semitones === sync.semitones) showSync(status);
  });
  $("tone-down").addEventListener("click", () => changeSync({ semitones: sync.semitones - 1 }));
  $("tone-up").addEventListener("click", () => changeSync({ semitones: sync.semitones + 1 }));
  $("shift-back").addEventListener("click", () => changeSync({ shift: sync.shift - 1 }));
  $("shift-on").addEventListener("click", () => changeSync({ shift: sync.shift + 1 }));
  $("sync-gain").addEventListener("input", () => {
    sync.gain = Number($("sync-gain").value);
    fill($("sync-gain"));
    clearTimeout(gainTimer);
    gainTimer = setTimeout(() => sync && plugin.emitEvent("senkron", sync), 60);
  });
  $("sync-close").addEventListener("click", () => { sync = null; clearTimeout(toneTimer); sendSync(); });
  plugin.emitEvent("senkronSor", {});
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
$("channel").addEventListener("change", () => {
  feedShown = STEP;
  if (managing) { managing = false; renderChannels(); } else renderFeed();
  // Tek kanalın en çok izlenenleri ayrıca, daha uzun bir listeyle istenir.
  if ($("channel-sort").value === "popular") reloadFeed();
});
$("channel-sort").addEventListener("change", () => { if (managing) { managing = false; renderChannels(); } reloadFeed(); });
for (const id of ["sort", "period"]) $(id).addEventListener("change", () => search(query));
$("only-beats").addEventListener("change", () => { feedShown = STEP; if (!managing) renderFeed(); });
$("refresh").addEventListener("click", () => loadFeed(true));
$("manage").addEventListener("click", () => { managing = !managing; renderChannels(); if (!managing && !feedLoaded) loadFeed(); });
$("login").addEventListener("click", logIn);
$("logout").addEventListener("click", async () => { if (await changeChannels({ logout: true }, $("login-status"))) renderChannels(); });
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
fill($("volume"));
api("/api/channels").then((data) => { channels = data; if (tab === "channels") openTab("channels"); }).catch(() => {});
settings();
poll();
