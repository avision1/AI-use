"use strict";
const $ = id => document.getElementById(id);
const audio = document.querySelector("audio");
const message = text => $("status").textContent = text;
let token, catalog = [], current, serial = 0, objectURL, lastSave = 0;
const api = "https://www.googleapis.com/drive/v3/files";
async function drive(path) {
  const response = await fetch(api + path, {headers:{Authorization:"Bearer " + token}});
  if (!response.ok) throw Error(response.status === 401 ?
    "Drive session expired. Connect Drive again." : "Drive returned " + response.status + ". Try reconnecting.");
  return response;
}
async function list(q) {
  const files = [];
  let pageToken = "";
  do {
    const params = new URLSearchParams({q:"trashed=false and " + q, pageSize:1000,
      fields:"nextPageToken,files(id,name,parents,size,modifiedTime)",pageToken});
    const data = await (await drive("?" + params)).json();
    files.push(...data.files);
    pageToken = data.nextPageToken;
  } while (pageToken);
  return files;
}
function entry(file, book) {
  const match = /^amazingtts-(cast|narrator)-(book|chapter-(\d+))-([a-f0-9]{16})\.m4b$/i.exec(file.name);
  const mode = match?.[1] || "Local";
  const chapter = Number(match?.[3] || 0);
  return {file, book, mode, chapter, key:"novel.audio:" + (file.id || file.mounted || file.name + ":" + file.size),
    label:match ? mode + " · " + (chapter ? "Chapter " + chapter : "Full export") : file.name};
}
async function scan() {
  message("Looking for completed recordings…");
  const folder = "mimeType='application/vnd.google-apps.folder'";
  const roots = await list(folder + " and name='NovelScraper'");
  if (!roots.length) throw Error("No NovelScraper folder found in this account.");
  const books = new Map();
  for (const root of roots) {
    for (const book of await list(folder + " and '" + root.id + "' in parents")) books.set(book.id,book.name);
  }
  const folders = new Map();
  for (const f of await list(folder + " and name='audio'")) {
    const parent = f.parents?.[0];
    if (books.has(parent)) folders.set(f.id,books.get(parent));
  }
  const tracks = [];
  for (const file of await list("name contains 'amazingtts-'")) {
    const book = folders.get(file.parents?.[0]);
    if (!book || !Number(file.size)) continue;
    const item = entry(file,book);
    if (item.mode !== "Local") tracks.push(item);
  }
  load(tracks);
}
$("drive").onclick = async () => {
  try {
    const {client} = await (await fetch("/config.json")).json();
    if (!client) return message("Drive sign-in needs a Google web client ID. Local playback is available.");
    if (!window.google?.accounts) {
      const script = document.createElement("script");
      script.src = "https://accounts.google.com/gsi/client";
      script.onload = () => { $("drive").textContent = "Sign in to Drive"; message("Click Sign in to Drive to choose your Google account."); };
      script.onerror = () => message("Could not load Google sign-in.");
      document.head.append(script);
      return;
    }
    google.accounts.oauth2.initTokenClient({client_id:client,
      scope:"https://www.googleapis.com/auth/drive.readonly",
      callback:result => {
        if (!result.access_token) return message("Drive sign-in cancelled.");
        token = result.access_token;
        scan().catch(error => message(error.message));
      }}).requestAccessToken();
  } catch (error) { message(error.message); }
};
$("open").onclick = () => $("files").click();
$("files").onchange = e => load([...e.target.files].map(file => entry(file,"Local recordings")));
function position(item) {
  try { return Number(localStorage.getItem(item.key)) || 0; } catch { return 0; }
}
function save() {
  if (!current || !audio.readyState) return;
  try {
    localStorage.setItem(current.key, audio.ended ? 0 : audio.currentTime);
    localStorage.setItem("novel.last", current.key);
  } catch { message("Browser storage unavailable. Position won't be saved."); }
}
async function mounted(url) {
  const response = await fetch(url,{headers:{"X-Novel-Audio":"local"}});
  if (!response.ok) throw Error("Could not read mounted Drive. Check the mount and retry.");
  return response;
}
if (location.port === "8771" && ["127.0.0.1","localhost"].includes(location.hostname)) {
  const refresh = document.createElement("button");
  refresh.textContent = "Browse mounted Drive";
  refresh.onclick = async () => {
    message("Checking mounted audio folders…");
    try {
      const files = await (await mounted("/mounted")).json();
      load(files.map(file => entry(file,file.book)));
    } catch (error) { message(error.message); }
  };
  $("drive").replaceWith(refresh);
}
function load(items) {
  ++serial;
  save();
  current = null;
  audio.pause();
  audio.removeAttribute("src");
  audio.load();
  if (objectURL) URL.revokeObjectURL(objectURL);
  $("edition").textContent = "YOUR AUDIOBOOK PLAYER";
  $("title").textContent = "Pick up a story";
  $("track").textContent = "Choose a recording from your library.";
  catalog = items.sort((a,b) => a.book.localeCompare(b.book) || a.mode.localeCompare(b.mode)
    || a.chapter-b.chapter || (b.file.modifiedTime || "").localeCompare(a.file.modifiedTime || "")
    || a.file.name.localeCompare(b.file.name,undefined,{numeric:true}));
  $("search").value = "";
  message(items.length ? items.length + " recordings available" : "No completed recordings found in NovelScraper book audio folders.");
  draw();
}
function draw() {
  const library = $("library");
  library.replaceChildren();
  const groups = new Map();
  let last;
  try { last = localStorage.getItem("novel.last"); } catch {}
  for (const item of catalog) {
    if (!item.book.toLowerCase().includes($("search").value.toLowerCase())) continue;
    if (!groups.has(item.book)) {
      const box = document.createElement("details");
      const title = document.createElement("summary");
      title.textContent = item.book;
      box.append(title);
      groups.set(item.book,box);
      library.append(box);
    }
    const box = groups.get(item.book);
    const button = document.createElement("button");
    const seconds = Math.floor(position(item));
    button.textContent = item.label + " · " + (item.file.size/1e6).toFixed(1) + " MB"
      + (item.file.modifiedTime ? " · " + item.file.modifiedTime.slice(0,10) : "")
      + (seconds ? " · Resume " + Math.floor(seconds/60) + ":" + String(seconds%60).padStart(2,"0") : "");
    if (item === current || (!current && item.key === last)) {
      box.open = true;
      button.className = "active";
      library.prepend(box);
    }
    button.onclick = () => play(item);
    box.append(button);
  }
}
$("search").oninput = draw;
async function play(item) {
  const generation = ++serial;
  save();
  current = null;
  audio.pause();
  audio.removeAttribute("src");
  audio.load();
  if (objectURL) URL.revokeObjectURL(objectURL);
  message("Opening " + item.label + "…");
  try {
    const blob = item.file.mounted ? await (await mounted(item.file.mounted)).blob() : item.file.id ? await (await drive("/" + encodeURIComponent(item.file.id) + "?alt=media")).blob() : item.file;
    if (generation !== serial) return;
    if (blob.size !== Number(item.file.size)) throw Error("Incomplete download. Please retry.");
    current = item;
    $("title").textContent = item.book;
    $("track").textContent = item.label;
    $("edition").textContent = "NOW PLAYING";
    const start = position(item);
    audio.onloadedmetadata = () => {
      if (start < audio.duration) audio.currentTime = start;
      audio.playbackRate = Number($("speed").value);
    };
    objectURL = URL.createObjectURL(blob.slice(0,blob.size,/\.mp3$/i.test(item.file.name) ? "audio/mpeg" : "audio/mp4"));
    audio.src = objectURL;
    draw();
    message("");
    await audio.play();
  } catch (error) {
    if (generation === serial) message(error.name === "NotAllowedError" ? "Press play to listen." : error.message);
  }
}
function move(delta) {
  if (!current) return;
  const target = current.chapter ? catalog.find(t => t.book === current.book && t.mode === current.mode &&
    t.chapter > 0 && t.chapter === current.chapter + delta) : current.mode === "Local" ?
    catalog[catalog.indexOf(current)+delta] : null;
  if (target) play(target);
  else message("No adjacent recording in this edition.");
}
audio.ontimeupdate = () => { if (Date.now()-lastSave > 3000) { save(); lastSave = Date.now(); } };
audio.onpause = save;
window.addEventListener("pagehide",save);
audio.onended = () => { save(); if ($("auto").checked) move(1); };
$("speed").onchange = () => audio.playbackRate = Number($("speed").value);
$("back").onclick = () => audio.currentTime = Math.max(0,audio.currentTime-15);
$("skip").onclick = () => audio.currentTime += 15;
$("prev").onclick = () => move(-1);
$("next").onclick = () => move(1);
