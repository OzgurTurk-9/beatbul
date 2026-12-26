"use strict";
const $ = (id) => document.getElementById(id);
const token = document.querySelector('meta[name="token"]').content;
const GENRES = ["trap", "drill", "boom bap", "arabesk rap", "melodic", "R&B", "lo-fi", "jersey club", "afrobeat", "dark"];
let tab = "discover", viewNo = 0, feedNo = 0;
let query = "", page = 0, found = [];
let channels = { channels: [], session: false, login: {} }, managing = false;
let feed = [], feedLoaded = false, feedTotal = 0, feedAt = 0, reading = {}, readTimer = 0;
const FEED_KEEP = 600e3;  // after this, opening the tab looks for new videos
const plugin = window.__JUCE__?.backend;  // only exists in the FL Studio plugin
let similar = null, similarTimer = 0;
let shown = [], current = null;
let jobs = [], pollTimer = 0;

async function api(path, body) {
  const options = { headers: { "X-Token": token } };
  if (body) Object.assign(options, { method: "POST", body: JSON.stringify(body) });
  let response;
  try { response = await fetch(path, options); }
  catch { throw new Error("Cannot reach the app. Close it and open it again."); }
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
  const format = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
  if (days < 1) return format.format(-Math.max(1, Math.round(days * 24)), "hour");
  if (days < 30) return format.format(-Math.round(days), "day");
  return days < 365 ? format.format(-Math.round(days / 30), "month") : format.format(-Math.round(days / 365), "year");
}

const compact = new Intl.NumberFormat("en", { notation: "compact" });
const details = (v) => [v.views ? `${compact.format(v.views)} views` : "", v.published ? ago(v.published) : ""].filter(Boolean);

function message(text, bad = false) {
  $("message").textContent = text;
  $("message").hidden = !text;
  $("message").classList.toggle("bad", bad);
}

/* List */
function show(videos) {
  shown = videos;
  const old = new Map([...$("results").children].map((c) => [c.dataset.id, c]));
  // A card is kept as it is, unless the beat's tags are different now.
  $("results").replaceChildren(...videos.map((v) => {
    const kept = old.get(v.id);
    return kept && kept.dataset.tags === String(v.tags || "") ? kept : card(v);
  }));
  updateButtons();
  markCurrent();
}

function card(video) {
  const node = el("article", "card");
  node.dataset.id = video.id;
  node.dataset.tags = String(video.tags || "");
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
    name.title = "Open this channel in My channels";
    name.addEventListener("click", () => openChannel(video.channel_id, video.channel));
    meta.append(name);
  } else meta.append(video.channel);
  for (const part of details(video)) meta.append(" · " + part);
  node.append(cover, title, meta);
  if (video.tags) node.append(tagList(el("ul", "tags"), video.tags, { id: video.id, title: video.title, genres: video.genres, moods: video.moods }));
  node.append(actions(video));
  return node;
}

/* Tabs */
function openTab(name) {
  tab = name;
  viewNo++;
  for (const t of ["discover", "similar", "channels"]) $("tab-" + t).toggleAttribute("aria-current", t === name);
  message("");
  scrollTo(0, 0);
  $("similar").hidden = name !== "similar";
  if (name !== "discover") $("start").hidden = $("search-bar").hidden = true;
  if (name !== "channels") $("channel-bar").hidden = $("connect").hidden = true;
  if (name === "discover") {
    $("start").hidden = !!query;
    $("search-bar").hidden = !query || query.includes("://");
    show(found);
    $("more").hidden = !query || !found.length || query.includes("://");
  } else if (name === "similar") {
    $("more").hidden = true;
    renderSimilar();
    $("similar-query").focus();
  } else {
    renderChannels();
    if (channels.channels.length && !managing && (!feedLoaded || (Date.now() - feedAt > FEED_KEEP && $("channel-sort").value !== "random"))) loadFeed();
  }
}

/* Search */
async function search(text, next = false) {
  if (!next) {
    query = text;
    found = [];
    $("query").value = text;
    openTab("discover");
    message("Searching…");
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
    message(found.length ? "" : $("period").value ? "No results in this period. Choose a longer one." : "No results. Try different words.");
    $("more").hidden = !fresh.length || query.includes("://");
  } catch (error) {
    if (no === viewNo) message(error.message, true);
  } finally { busyMore(false); }
}

function busyMore(busy) {
  $("more").disabled = busy;
  $("more").textContent = busy ? "Loading…" : "Show more";
}

/* Similar beats: the server listens to the reference and to the beats it finds, the page asks how far it is */
// With a target, the genre and mood tags are buttons that open the editor.
function tagList(list, tags, target) {
  const item = (text, title) => {
    const li = el("li");
    if (!target) { li.textContent = text; return li; }
    const button = el("button", "", text);
    button.title = title;
    button.addEventListener("click", () => editTags(target));
    li.append(button);
    return li;
  };
  const fixed = tags.filter((t) => !t.startsWith("#"));
  const named = tags.filter((t) => t.startsWith("#"));
  if (target && !named.length) named.push("# Add a tag");
  list.replaceChildren(...named.map((t) => item(t, "Wrong? Click to correct it")), ...fixed.map((t) => el("li", "", t)));
  return list;
}

/* Correcting tags: the server remembers them and learns from them */
let tagNames = null, editing = null;

async function editTags(target) {
  try { tagNames ??= await api("/api/tags"); }
  catch (error) { return message(error.message, true); }
  editing = target;
  $("tag-video").textContent = target.title;
  $("tag-error").hidden = true;
  for (const kind of ["genres", "moods"]) {
    $("tag-" + kind).replaceChildren(...tagNames[kind].map(([name, tag]) => {
      const chip = el("button", "chip", tag);
      chip.dataset.name = name;
      chip.setAttribute("aria-pressed", target[kind].includes(name));
      chip.addEventListener("click", () => chip.setAttribute("aria-pressed", chip.getAttribute("aria-pressed") !== "true"));
      return chip;
    }));
  }
  $("tag-editor").showModal();
}

async function saveTags() {
  const chosen = (kind) => [...$("tag-" + kind).querySelectorAll("[aria-pressed=true]")].map((chip) => chip.dataset.name);
  $("tag-save").disabled = true;
  try {
    const now = await api("/api/tags", { id: editing.id, genres: chosen("genres"), moods: chosen("moods") });
    if (now && similar?.query === now.query) similar = now;
    $("tag-editor").close();
    if (tab === "similar") renderSimilar();
  } catch (error) {
    $("tag-error").textContent = error.message;
    $("tag-error").hidden = false;
  } finally { $("tag-save").disabled = false; }
}

function findSimilar(text) {
  clearTimeout(similarTimer);
  similar = { query: text, state: "working", step: "Looking up the reference…", reference: null, videos: [], note: "" };
  renderSimilar();
  const mine = similar;
  const ask = async () => {
    try {
      const now = await api("/api/similar", { q: text });
      if (similar?.query !== mine.query) return;
      similar = now;
    } catch (error) {
      similar = { ...similar, state: "failed", error: error.message };
    }
    if (tab === "similar") renderSimilar();
    if (similar.state === "working") similarTimer = setTimeout(ask, 700);
  };
  ask();
}

function renderSimilar() {
  const { state, step, reference, videos = [], note, error } = similar || {};
  $("reference").hidden = !reference;
  if (reference) {
    $("reference-name").textContent = reference.name;
    $("reference-headline").textContent = reference.headline;
    $("reference-headline").hidden = !reference.headline;
    tagList($("reference-tags"), [...reference.tags, reference.bpm && `${reference.bpm} BPM`, reference.key].filter(Boolean),
      state === "ready" && reference.id ? { ...reference, title: reference.name } : null);
  }
  $("similar-step").textContent = state === "working" ? step : note || "";
  $("similar-step").hidden = !$("similar-step").textContent;
  $("similar-step").classList.toggle("working", state === "working");
  show(videos);
  message(state === "failed" ? error : "", true);
}

/* Channels */
function renderChannels() {
  const list = channels.channels;
  const setup = managing || !list.length;
  $("connect").hidden = !setup;
  $("channel-bar").hidden = !list.length;
  $("manage").textContent = managing ? "Back to beats" : "Manage channels";
  $("login").textContent = channels.session && channels.login.state !== "error" ? "Update my subscriptions" : "Sign in";
  $("login").disabled = channels.login.state === "waiting";
  $("logout").hidden = !channels.session;
  $("login-status").textContent = channels.login.message || "";
  $("login-status").classList.toggle("bad", channels.login.state === "error");

  const chosen = $("channel").value, music = list.filter((c) => c.music), others = list.filter((c) => !c.music);
  // A channel without music can be open too, from a click on its name.
  $("channel").replaceChildren(new Option("All channels", ""), ...list.filter((c) => c.music || c.id === chosen).map((c) => new Option(c.title, c.id)));
  $("channel").value = list.some((c) => c.id === chosen) ? chosen : "";
  $("channel-list-box").hidden = !list.length;
  const row = (c, text, label, change) => {
    const item = el("li"), button = el("button", "", text);
    button.setAttribute("aria-label", `${label} ${c.title}`);
    button.addEventListener("click", () => changeChannels(change));
    item.append(el("span", "", c.title), button);
    return item;
  };
  $("channel-list").replaceChildren(...music.map((c) => row(c, "Remove", "Remove", { unfollow: c.id })));
  $("left-out-box").hidden = !others.length;
  $("left-out-count").textContent = `Channels without music (${others.length})`;
  $("left-out").replaceChildren(...others.map((c) => row(c, "Show", "Show", { follow: c.id, title: c.title })));
  if (setup) { show([]); $("more").hidden = true; message(""); } else renderFeed();
}

function renderFeed() {
  if (!feedLoaded) return show([]);
  show(feed);
  $("more").hidden = feed.length >= feedTotal;
  const failed = !reading.what && reading.failed > channels.channels.length / 10;
  message(feed.length ? failed ? `YouTube did not return the newest videos of ${reading.failed} channels. Try again in a while.` : ""
    : reading.what ? "Loading videos from your channels…"
    : failed ? "YouTube is not returning channel videos right now. Try again in a while."
    : $("only-beats").checked ? "No videos recognized as beats. Try turning off \"Beats only\"." : "No videos found in these channels.");
}

// The server filters and sorts, because the channels can have tens of thousands of videos.
async function loadFeed(next = false) {
  const no = ++feedNo, view = ++viewNo;
  const wanted = new URLSearchParams({ sort: $("channel-sort").value, channel: $("channel").value, start: next ? feed.length : 0, ...($("only-beats").checked && { beats: 1 }) });
  if (!feedLoaded) message($("channel-sort").value === "random" ? "Picking beats at random…" : "Loading videos from your channels…");
  if (next) busyMore(true);
  $("refresh").disabled = true;
  try {
    const data = await api(`/api/feed?${wanted}`);
    if (no !== feedNo) return;
    const known = new Set(next ? feed.map((v) => v.id) : []);
    feed = next ? [...feed, ...data.videos.filter((v) => !known.has(v.id))] : data.videos;
    feedTotal = data.videos.length ? data.total : feed.length;
    if (!next) { feedAt = Date.now(); reading = { what: "new" }; watchReading(); }
    feedLoaded = true;
    if (tab === "channels" && !managing) renderFeed();
  } catch (error) {
    if (no === feedNo && view === viewNo) message(error.message, true);
  } finally { if (no === feedNo) { $("refresh").disabled = false; busyMore(false); } }
}

function reloadFeed() {
  feedLoaded = false;
  feed = [];
  show([]);
  $("more").hidden = true;
  loadFeed();
}

// The server reads new videos, and whole channels every few days, in the background. Then the list is loaded again.
async function watchReading() {
  clearTimeout(readTimer);
  const before = reading;
  const now = await api("/api/reading").catch(() => ({}));
  clearTimeout(readTimer);
  reading = now;
  $("reading").textContent = !now.what || !now.total ? ""
    : `${now.what === "new" ? "Looking for new videos" : "Reading all videos of your beat channels"}: ${now.done} of ${now.total}`;
  if (now.what) readTimer = setTimeout(watchReading, 2000);
  if (tab !== "channels" || managing) return;
  if (!feed.length && !now.what) renderFeed();  // the message changes
  const stepDone = before.total && before.what !== now.what;
  if (stepDone) {  // which channels have to do with music is known now
    channels = await api("/api/channels").catch(() => channels);
    if (tab === "channels" && !managing) renderChannels();
  }
  // Not under someone who is scrolling, and a random list stays as it is.
  const untouched = scrollY < 200 && feed.length <= 48 && $("channel-sort").value !== "random";
  if (feed.length < 12 ? now.total && now.done !== before.done || stepDone : stepDone && untouched) loadFeed();
}

function showFeed() {
  if (managing) { managing = false; renderChannels(); }
  scrollTo(0, 0);
  reloadFeed();
}

async function changeChannels(change, status) {
  if (status) { status.textContent = ""; status.classList.remove("bad"); }
  try {
    const before = channels.channels.length;
    channels = await api("/api/channels", change);
    if (change.unfollow || change.follow) feedLoaded = false;
    if (status && change.csv) status.textContent = `Following ${channels.channels.length} channels.`;
    if (channels.channels.length > before) { feedLoaded = false; managing = false; }
    if (tab === "channels") renderChannels();
    if (!feedLoaded && !managing && channels.channels.length && tab === "channels") loadFeed();
    return true;
  } catch (error) {
    if (status) { status.textContent = error.message; status.classList.add("bad"); } else message(error.message, true);
    return false;
  }
}

async function openChannel(id, title) {
  if (!channels.channels.some((c) => c.id === id) && !await changeChannels({ follow: id, title })) return;
  managing = false;
  feedLoaded = false;
  if ($("channel-sort").value === "random") $("channel-sort").value = "newest";
  $("only-beats").checked = false;
  $("channel").replaceChildren(...channels.channels.map((c) => new Option(c.title, c.id)));
  $("channel").value = id;
  openTab("channels");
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

/* Player: YouTube's embedded player with our own controls */
const PLAY = "M7 4v16l13-8z", PAUSE = "M6 4h4v16H6zM14 4h4v16h-4z";
const YOUTUBE = "https://www.youtube.com";
let frame = $("frame");
let player = { time: 0, length: 0, playing: false, ready: false, failed: 0 };
let seeking = false, hello = 0;
let gapless = null, context = null;  // the loop, played from downloaded audio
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
  // Each video gets a new frame, so late messages from the previous player cannot interfere.
  const fresh = frame.cloneNode();
  fresh.src = `${YOUTUBE}/embed/${video.id}?` + new URLSearchParams({
    autoplay: 1, enablejsapi: 1, origin: location.origin, rel: 0, playsinline: 1, hl: "en" });
  frame.replaceWith(fresh);
  frame = fresh;
  // Greet the player until it answers. If it never does, its own buttons still work.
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

/* Sections: click one to loop it, click again to stop looping */
function findSections(video) {
  clearTimeout(sectionsTimer);
  sectionNote("");
  // Do not start an analysis for every beat while the user skips through the list.
  sectionsTimer = setTimeout(async () => {
    sectionNote("Finding sections…");
    try {
      const data = await api(`/api/sections?id=${video.id}`);
      if (current === video) showSections(data.sections);
    } catch (error) {
      if (current === video) sectionNote("No sections found", error.message);
    }
  }, 2500);
}

function sectionNote(text, title = "") {
  $("sections").replaceChildren(...(text ? [el("span", "", text)] : []));
  $("sections").title = title;
}

function showSections(sections) {
  if (!sections.length) return sectionNote("No clear sections in this beat");
  const end = sections.at(-1).end;
  $("sections").title = "";
  $("sections").replaceChildren(...sections.map((section) => {
    const button = el("button", section.name === "Hook" ? "hook" : `g${section.group % 5}`, section.name);
    button.style.left = `${(section.start / end) * 100}%`;
    button.style.width = `${((section.end - section.start) / end) * 100}%`;
    button.title = `${section.name}, ${time(section.start)}–${time(section.end)}: loop this`;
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

// YouTube loops first. Once the section's audio is ready, the loop continues from it without gaps, in whole bars.
async function prepareLoop(mine, video) {
  context ??= new AudioContext();
  context.resume();
  const label = mine.button.title;
  mine.button.title = "Preparing a gapless loop…";
  try {
    let cut;
    do {
      cut = await api("/api/loop", { id: video.id, start: mine.start, end: mine.end });
      if (loop !== mine) return;
      if (cut.state !== "ready") await new Promise((done) => setTimeout(done, 400));
    } while (cut.state !== "ready" && loop === mine);
    const response = await fetch(`/api/audio?file=${cut.file.split(/[\\/]/).pop()}`, { headers: { "X-Token": token } });
    if (!response.ok) throw new Error("Could not get the loop's audio.");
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
    mine.button.title = cut.bars ? `${mine.button.textContent}: looping ${cut.bars} bars` : `${mine.button.textContent}: looping`;
  } catch (error) {
    mine.button.title = `${label}. Gapless looping failed: ${error.message}`;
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

// The player reports its position rarely, so the jump back is timed separately.
function planLoop() {
  clearTimeout(loopTimer);
  if (!loop || gapless || !player.playing) return;
  // YouTube shows suggestions when a video ends, so jump back just before that in the last section.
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
  // The old position can still arrive for a while after seeking.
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
  $("now-meta").textContent = code === 101 || code === 150 ? "YouTube does not allow this video to be played here."
    : code === 100 ? "This video is private or has been removed." : `YouTube could not play this video (${code}).`;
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
    return setLoop(null);  // the user left the loop; YouTube continues from here
  }
  player.time = Math.max(0, Math.min(seconds, player.length || seconds));
  command("seekTo", player.time, true);
  jump = { to: player.time, until: performance.now() + 1500 };
  if (loop && (player.time < loop.start - 0.5 || player.time >= loop.end)) setLoop(null);  // the user left the loop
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
  plugin?.emitEvent("playing", player.playing);  // keeps the page awake while the plugin window is closed
  const state = player.playing ? PAUSE : PLAY;
  $("play-icon").setAttribute("d", state);
  $("play").setAttribute("aria-label", player.playing ? "Pause" : "Play");
  for (const node of document.querySelectorAll(".card")) {
    const mine = node.dataset.id === current?.id;
    node.classList.toggle("current", mine);
    node.querySelector(".cover path").setAttribute("d", mine ? state : PLAY);
    node.querySelector(".cover").setAttribute("aria-label", mine && player.playing ? "Pause" : `Play ${node.querySelector("h3").textContent}`);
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

/* Downloads */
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
    button.title = job?.state === "done" ? (plugin ? "Drag into FL Studio" : "Show in folder") : job?.state === "failed" ? job.error : `Download as ${name}`;
    button.textContent = busy ? `${name} ${Math.round(job.progress * 100)}%`
      : job?.state === "done" ? plugin ? `Drag ${name}` : `${name} ready` : job?.state === "failed" ? `Retry ${name}` : name;
  }
}

function jobStatus(job) {
  if (job.state === "queued") return "Queued";
  if (job.state === "failed") return job.error;
  return job.progress >= 1 ? "Converting" : `Downloading ${Math.round(job.progress * 100)}%`;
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
      const open = el("button", "text", "Show in folder");
      open.addEventListener("click", () => openFolder(job.id));
      if (plugin) {
        const tone = el("button", "text", "Change key");
        tone.addEventListener("click", () => openTone(job));
        const both = el("span", "links");
        both.append(tone, open);
        line.append(both);
      } else line.append(open);
    } else line.append(el("span", job.state === "failed" ? "bad" : "", jobStatus(job)));
    item.dataset.path = job.path;
    item.dataset.job = job.id;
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
  } catch { /* the next poll tries again */ }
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

/* Dragging into FL Studio: the plugin does it, the page only says which file */
if (plugin) {
  document.body.classList.add("plugin");
  let grabbed = null;
  document.addEventListener("pointerdown", (event) => {
    const node = event.button === 0 && event.target.closest("[data-path]");
    grabbed = node && node.dataset.path ? { path: node.dataset.path, target: node.dataset.target || "", x: event.clientX, y: event.clientY } : null;
  });
  document.addEventListener("pointermove", (event) => {
    if (!grabbed || !(event.buttons & 1)) { grabbed = null; return; }
    if (Math.hypot(event.clientX - grabbed.x, event.clientY - grabbed.y) < 6) return;
    plugin.emitEvent("drag", { path: grabbed.path, target: grabbed.target });
    grabbed = null;
  });
}

/* Changing the key: the server prepares the transposed file, the plugin drags it into FL Studio */
const NOTES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
let toned = null, toneTimer = 0;

function openTone(job) {
  toned = { path: job.path, title: job.title, info: job.info, semitones: 0 };
  prepareTone();
}

function changeTone(step) {
  toned.semitones += step;
  prepareTone();
}

// Dragging stays disabled until the transposed file is ready.
function prepareTone() {
  clearTimeout(toneTimer);
  $("tone-bar").hidden = !toned;
  if (!toned) return;
  const mine = toned, tone = toned.semitones, button = $("tone-drag");
  const key = /([A-G]#?)(maj|m)(?![a-z])/.exec(mine.info || "");
  const moved = key ? NOTES[(NOTES.indexOf(key[1]) + tone + 12) % 12] + key[2] : "";
  const signed = (tone > 0 ? "+" : "") + String(tone).replace("-", "−");
  $("tone-title").textContent = $("tone-title").title = mine.title;
  $("tone").textContent = tone ? signed + (moved && ` (${moved})`) : moved || "0";
  $("tone-down").disabled = tone <= -12;
  $("tone-up").disabled = tone >= 12;

  const show = (path, target, label, state, bad = false) => {
    Object.assign(button.dataset, { path, target });
    button.disabled = !path;
    button.textContent = label;
    button.title = path ? "Drag into FL Studio" : "";
    $("tone-state").textContent = state;
    $("tone-state").classList.toggle("bad", bad);
  };
  if (!tone) return show(mine.path, "", "Drag", "Change the key in semitones, then drag it to the Playlist.");
  show("", "", "Preparing…", "Preparing the new key…");
  const current = () => toned === mine && mine.semitones === tone;
  const ask = async () => {
    try {
      const made = await api("/api/tone", { path: mine.path, semitones: tone });
      if (!current()) return;
      if (made.state === "ready") return show(made.file, made.target, "Drag in this key", "Ready. Drag it to the Playlist.");
      toneTimer = setTimeout(ask, 500);
    } catch (error) {
      if (current()) show("", "", "Failed", error.message, true);
    }
  };
  toneTimer = setTimeout(ask, 700);
}

$("tone-down").addEventListener("click", () => changeTone(-1));
$("tone-up").addEventListener("click", () => changeTone(1));
$("tone-close").addEventListener("click", () => { toned = null; prepareTone(); });

/* Right-click menu. Focus stays where it was, so the selection in a text field stays visible. */
let menu = null;

function closeMenu() {
  menu?.remove();
  menu = null;
}

// Each item is [label, action], [label, null] if it is not available now, or null for a line.
function openMenu(items, x, y, parent) {
  menu = el("div");
  menu.id = "menu";
  menu.setAttribute("role", "menu");
  for (const item of items) {
    if (!item) { menu.append(el("hr")); continue; }
    const [label, action] = item, button = el("button", "", label);
    button.setAttribute("role", "menuitem");
    button.disabled = !action;
    button.addEventListener("click", () => { closeMenu(); action(); });
    button.addEventListener("pointermove", () => pick(button));
    menu.append(button);
  }
  menu.addEventListener("mousedown", (event) => event.preventDefault());
  parent.append(menu);
  menu.style.left = `${Math.max(8, Math.min(x, innerWidth - menu.offsetWidth - 8))}px`;
  menu.style.top = `${Math.max(8, y + menu.offsetHeight + 8 > innerHeight ? y - menu.offsetHeight : y)}px`;
}

function pick(button) {
  menu.querySelector(".picked")?.classList.remove("picked");
  button.classList.add("picked");
}

const copyText = (text) => navigator.clipboard.writeText(text).catch(() => message("Could not copy. Try again.", true));

async function paste(field) {
  try {
    const { text } = await api("/api/clipboard");
    field.focus();
    // Unlike setting the value, this can be undone with Ctrl+Z.
    if (text.trim()) document.execCommand("insertText", false, text.trim().replace(/\s*[\r\n]+\s*/g, " "));
  } catch (error) { message(error.message, true); }
}

function fieldMenu(field) {
  const selected = field.selectionStart !== field.selectionEnd;
  const run = (name) => () => { field.focus(); document.execCommand(name); };
  return [["Cut", selected && run("cut")], ["Copy", selected && run("copy")], ["Paste", () => paste(field)], null,
    ["Select all", field.value && run("selectAll")]];
}

function beatMenu(video) {
  const link = `${YOUTUBE}/watch?v=${video.id}`;
  const playing = current?.id === video.id;
  return [
    [playing && player.playing ? "Pause" : "Play", () => (playing ? toggle() : listen(video))], null,
    ["Copy link", () => copyText(link)],
    ["Copy title", () => copyText(video.title)],
    ["Open on YouTube", () => window.open(link, "_blank", "noopener")], null,
    ["Find similar beats", () => { $("similar-query").value = link; openTab("similar"); findSimilar(link); }], null,
    ...["wav", "mp3"].map((format) => {
      const name = format.toUpperCase(), state = jobFor(video.id, format)?.state;
      if (state === "queued" || state === "running") return [`Downloading ${name}…`, null];
      return [state === "done" ? `Show ${name} in folder` : `Download ${name}`, () => download(video, format)];
    }),
  ];
}

function jobMenu(job) {
  // Files that were put in the folder by hand have no video.
  if (job.video) return beatMenu({ id: job.video, title: job.title, channel: "", duration: 0 });
  return [["Copy title", () => copyText(job.title)], ["Show in folder", () => openFolder(job.id)]];
}

document.addEventListener("contextmenu", (event) => {
  event.preventDefault();
  closeMenu();
  const { target } = event;
  const field = target.closest("input[type=search], input[type=text]");
  const beat = target.closest(".card"), row = target.closest("[data-job]");
  const video = beat ? shown.find((v) => v.id === beat.dataset.id) : target.closest("#player") && current;
  const job = row && jobs.find((j) => j.id === row.dataset.job);
  const text = field ? "" : getSelection().toString().trim();
  const items = field ? fieldMenu(field) : video ? beatMenu(video) : job ? jobMenu(job) : [];
  if (text) items.unshift(["Copy", () => copyText(text)], ...(items.length ? [null] : []));
  if (items.length) openMenu(items, event.clientX, event.clientY, target.closest("dialog") || document.body);
});
document.addEventListener("pointerdown", (event) => { if (!event.target.closest("#menu")) closeMenu(); }, true);
document.addEventListener("scroll", closeMenu, true);
addEventListener("resize", closeMenu);
addEventListener("blur", closeMenu);
document.addEventListener("keydown", (event) => {
  if (!menu) return;
  const choices = [...menu.querySelectorAll("button:enabled")], picked = menu.querySelector(".picked");
  const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
  if (step) pick(choices.at(picked ? (choices.indexOf(picked) + step) % choices.length : step > 0 ? 0 : -1));
  else if (event.key === "Enter" && picked) picked.click();
  else closeMenu();
  // Any other key closes the menu and then does what it normally does.
  if (step || event.key === "Enter" || event.key === "Escape") { event.preventDefault(); event.stopPropagation(); }
}, true);

/* Events */
$("search").addEventListener("submit", (event) => {
  event.preventDefault();
  const text = $("query").value.trim();
  if (text) search(text);
});
$("tab-discover").addEventListener("click", () => {
  if (tab === "discover") { query = ""; found = []; $("query").value = ""; }
  openTab("discover");
});
$("tag-save").addEventListener("click", saveTags);
$("tab-similar").addEventListener("click", () => openTab("similar"));
$("similar-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const text = $("similar-query").value.trim();
  if (text) findSimilar(text);
});
$("tab-channels").addEventListener("click", () => { managing = false; openTab("channels"); });
$("more").addEventListener("click", () => {
  if (tab === "discover") return search(query, true);
  loadFeed(true);
});
for (const id of ["channel", "channel-sort", "only-beats"]) $(id).addEventListener("change", () => showFeed());
for (const id of ["sort", "period"]) $(id).addEventListener("change", () => search(query));
$("refresh").addEventListener("click", () => { $("channel-sort").value = "random"; showFeed(); });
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
