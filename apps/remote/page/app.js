// Connects: this browser's touch, mouse and keyboard → the remote's WebSocket.
// Messages: move {x,y}, wheel {x,y} (120 a notch, down and right positive),
// btn {b,d}, key {c,d} (KeyboardEvent.code), text {s}, release. The server
// turns them into a real input device; holding a key repeats there.
"use strict";
const $ = (id) => document.getElementById(id);
const body = document.body;

// --- the connection ---
let socket = null, heard = 0, wait = 500;

function state(name, text) {
  body.dataset.state = name;
  $("status").lastElementChild.textContent = text;
  if (name === "pair") $("code").focus();
}

function send(message) {
  if (socket?.readyState === 1) socket.send(JSON.stringify(message));
}

function connect() {
  socket = new WebSocket(`ws${location.protocol === "https:" ? "s" : ""}://${location.host}/ws`);
  socket.onopen = () => { heard = Date.now(); wait = 500; };
  socket.onmessage = (event) => {
    heard = Date.now();
    const m = JSON.parse(event.data);
    if (m.host) { $("host").textContent = document.title = m.host; }
    if (m.t === "hello") { state("live", "Connected"); offerFull(m.full); }
    if (m.t === "pair") state("pair", "");
    if (m.t === "error") state("lost", m.text);
  };
  socket.onclose = () => {
    released();
    if (body.dataset.state === "pair") return;
    if (body.dataset.state === "live") state("lost", "Reconnecting");
    setTimeout(connect, wait);
    wait = Math.min(wait * 2, 4000);
  };
}

setInterval(() => {
  if (document.hidden || socket?.readyState !== 1) return;
  if (body.dataset.state === "live" && Date.now() - heard > 5000) return socket.close();
  send({ t: "ping" });
}, 1500);

function released() {
  document.exitPointerLock?.();
  document.querySelectorAll(".down").forEach((e) => e.classList.remove("down"));
  letGo();
}
document.addEventListener("visibilitychange", () => { if (document.hidden) { send({ t: "release" }); released(); } });

// Left, but kept by the browser to go back to: the TV's side is closed, and opened again on return.
addEventListener("pagehide", () => { if (socket) { socket.onclose = null; socket.close(); } });
addEventListener("pageshow", (e) => { if (e.persisted) { state("connecting", "Connecting"); connect(); } });

// --- pairing ---
async function pair(what) {
  const answer = await fetch("pair", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(what) });
  const said = await answer.json();
  $("code").value = "";
  $("pair-note").textContent = said.text || "";
  if (answer.ok) { state("connecting", "Connecting"); socket?.close(); if (socket?.readyState === 3) connect(); }
}
$("code").addEventListener("input", (e) => {
  e.target.value = e.target.value.replace(/\D/g, "");
  if (e.target.value.length === 4) pair({ code: e.target.value });
});
$("pair").firstElementChild.addEventListener("submit", (e) => e.preventDefault());
$("new-code").addEventListener("click", () => pair({ again: true }));

// --- moving: sent at once, at most every EVERY ms; while the network is behind,
// moves are added up instead of queued, so the pointer never trails after ---
const EVERY = 8, sum = { move: [0, 0], wheel: [0, 0] };
let sent = 0, later = 0;
function gather(kind, x, y) {
  sum[kind][0] += x; sum[kind][1] += y;
  if (later) return;
  const ready = !socket?.bufferedAmount && performance.now() - sent >= EVERY;
  if (ready) flush(); else later = setTimeout(retry, EVERY);
}
function retry() {
  later = 0;
  if (socket?.bufferedAmount) later = setTimeout(retry, EVERY); else flush();
}
function flush() {
  sent = performance.now();
  for (const t of ["move", "wheel"]) {
    const [x, y] = sum[t].map(Math.trunc);
    if (x || y) send({ t, x, y });
    sum[t][0] -= x; sum[t][1] -= y;
  }
}
function button(b, d) { flush(); send({ t: "btn", b, d }); }
function click(b) { button(b, 1); button(b, 0); }
function tap(c) { send({ t: "key", c, d: 1 }); send({ t: "key", c, d: 0 }); }

// --- keys on the page: down while pressed ---
for (const key of document.querySelectorAll("[data-key]")) {
  const c = key.dataset.key;
  let held = false;
  const up = () => { if (held) { held = false; key.classList.remove("down"); send({ t: "key", c, d: 0 }); } };
  key.addEventListener("pointerdown", (e) => {
    if (e.button) return;
    e.preventDefault();  // the typing field keeps the phone's keyboard open
    key.setPointerCapture(e.pointerId);
    held = true;
    key.classList.add("down");
    navigator.vibrate?.(8);
    send({ t: "key", c, d: 1 });
  });
  for (const end of ["pointerup", "pointercancel", "lostpointercapture"]) key.addEventListener(end, up);
  key.addEventListener("click", (e) => { if (e.detail === 0) tap(c); });  // Enter or a screen reader
  key.addEventListener("contextmenu", (e) => e.preventDefault());
}

// --- the touchpad ---
const TAP_MS = 220, AGAIN_MS = 280, STILL = 8;
const pad = $("pad"), fingers = new Map();
let began = 0, travelled = 0, most = 0, lastTap = 0, drag = "";  // drag: "" | "maybe" | "on"

pad.addEventListener("pointerdown", (e) => {
  e.preventDefault();
  pad.setPointerCapture(e.pointerId);
  // The first finger down: any still here left without a word (the phone gave the
  // touch to a notification or another app), and would turn every move into scrolling.
  if (e.isPrimary) letGo();
  if (!fingers.size) {
    began = e.timeStamp; travelled = 0; most = 0;
    drag = e.timeStamp - lastTap < AGAIN_MS ? "maybe" : "";
  }
  fingers.set(e.pointerId, [e.clientX, e.clientY]);
  most = Math.max(most, fingers.size);
  pad.classList.add("down", "used");
});
pad.addEventListener("pointermove", (e) => {
  const was = fingers.get(e.pointerId);
  if (!was) return;
  const dx = e.clientX - was[0], dy = e.clientY - was[1];
  fingers.set(e.pointerId, [e.clientX, e.clientY]);
  travelled += Math.hypot(dx, dy);
  if (travelled < STILL) return;
  if (most > 1) return gather("wheel", -dx * 4 / fingers.size, -dy * 4 / fingers.size);  // what is under the fingers follows them
  if (drag === "maybe") { drag = "on"; button("left", 1); }
  const speed = 1.4 + Math.min(Math.hypot(dx, dy) / 8, 2.6);  // slow is exact, fast crosses the TV
  gather("move", dx * speed, dy * speed);
});
function letGo() {
  fingers.clear();
  if (drag === "on") button("left", 0);
  drag = "";
}
function lift(e) {
  if (!fingers.delete(e.pointerId) || fingers.size) return;
  pad.classList.remove("down");
  const tapped = e.type === "pointerup" && e.timeStamp - began < TAP_MS && travelled < STILL;
  if (drag === "on") button("left", 0);
  else if (tapped) click(most > 1 ? "right" : "left");
  lastTap = tapped && most === 1 ? e.timeStamp : 0;
  drag = "";
}
pad.addEventListener("pointerup", lift);
pad.addEventListener("pointercancel", lift);

// --- the phone's keyboard: what changed in the field is what is typed ---
const EMPTY = "\u200b", text = $("text");  // never truly empty, so a delete on it is still told
let before = EMPTY;
function typing(on) {
  if (on) numbering(false);
  body.classList.toggle("typing", on);
  $("typing").setAttribute("aria-pressed", on);
  text.value = before = EMPTY;
  on ? text.focus() : text.blur();
}
function numbering(on) {  // a television's number pad, where the touchpad is
  if (on) typing(false);
  body.classList.toggle("numbering", on);
  $("numbering").setAttribute("aria-pressed", on);
}
$("numbering").addEventListener("click", () => numbering(!body.classList.contains("numbering")));
$("typing").addEventListener("click", () => typing(!body.classList.contains("typing")));
text.addEventListener("input", () => {
  const now = [...text.value], old = [...before];
  let same = 0;
  while (same < now.length && same < old.length && now[same] === old[same]) same++;
  for (let i = same; i < old.length; i++) tap("Backspace");
  const parts = now.slice(same).join("").replaceAll(EMPTY, "").split("\n");
  parts.forEach((part, i) => { if (i) tap("Enter"); if (part) send({ t: "text", s: part }); });
  before = text.value;
  if (parts.length > 1 || !before.startsWith(EMPTY)) text.value = before = EMPTY;
});
const view = window.visualViewport;
view?.addEventListener("resize", () => { body.style.setProperty("--height", `${view.height}px`); scrollTo(0, 0); });

// --- a computer: its mouse and keyboard, while captured ---
// With Keyboard Lock (Chrome and Edge, over HTTPS, in full screen) every key
// is the TV's: the Windows key, Alt+Tab, and Esc, which is held to leave.
// Without it the system keeps the Windows key, so it is never sent: one press
// must not open a menu on both. F2 stands for it, F1 for Esc.
const captured = () => document.pointerLockElement === $("capture");
const BUTTONS = ["left", "middle", "right"], INSTEAD = { F1: "Escape", F2: "MetaLeft" };
let full = false;  // every key is ours
body.classList.toggle("can-lock", Boolean(navigator.keyboard?.lock));

function offerFull(port) {
  $("full").hidden = location.protocol === "https:" || !window.chrome;
  $("full").firstElementChild.href = `https://${location.hostname}:${port}/`;
}
$("capture").addEventListener("click", async () => {
  if (captured()) return;
  $("capture").requestPointerLock();  // first: going full screen uses the click up
  if (!navigator.keyboard?.lock) return;
  try {
    await document.documentElement.requestFullscreen({ navigationUI: "hide" });
    await navigator.keyboard.lock();
    full = captured();
  } catch { full = false; }  // refused: the mouse and the ordinary keys still work
  body.classList.toggle("full", full);
});
document.addEventListener("pointerlockchange", () => {
  body.classList.toggle("captured", captured());
  send({ t: "release" });
  if (!captured()) {
    full = false;
    body.classList.remove("full");
    navigator.keyboard?.unlock?.();
    if (document.fullscreenElement) document.exitFullscreen();
  }
});
document.addEventListener("fullscreenchange", () => { if (full && !document.fullscreenElement) document.exitPointerLock(); });
addEventListener("blur", () => send({ t: "release" }));  // the system took a key (Alt+Tab): nothing stays held
// Every report of the mouse as it comes, where the browser gives them (HTTPS), not one a frame.
document.addEventListener("onpointerrawupdate" in window ? "pointerrawupdate" : "mousemove",
  (e) => { if (captured()) gather("move", e.movementX, e.movementY); });
for (const [name, d] of [["mousedown", 1], ["mouseup", 0]]) {
  document.addEventListener(name, (e) => { if (captured() && BUTTONS[e.button]) { e.preventDefault(); button(BUTTONS[e.button], d); } });
}
document.addEventListener("wheel", (e) => {
  if (!captured()) return;
  e.preventDefault();
  const unit = [1.2, 40, 120][e.deltaMode];
  gather("wheel", e.deltaX * unit, e.deltaY * unit);
}, { passive: false });
for (const [name, d] of [["keydown", 1], ["keyup", 0]]) {
  document.addEventListener(name, (e) => {
    if (!captured()) return;
    e.preventDefault();
    if (e.repeat || (!full && e.code.startsWith("Meta"))) return;
    send({ t: "key", c: (!full && INSTEAD[e.code]) || e.code, d });
  });
}
document.addEventListener("contextmenu", (e) => { if (captured() || e.target === pad) e.preventDefault(); });
addEventListener("beforeunload", (e) => { if (captured()) e.preventDefault(); });

// --- more keys, and the devices that can connect ---
async function devices() {
  const list = await (await fetch("devices")).json();
  $("devices").replaceChildren(...list.map((d) => {
    const li = document.createElement("li"), name = document.createElement("span"), forget = document.createElement("button");
    name.textContent = d.name + (d.here ? " (this one)" : "");
    forget.className = "key"; forget.textContent = "Forget";
    forget.onclick = async () => { await fetch(`devices/${d.id}`, { method: "DELETE" }); if (d.here) location.reload(); else devices(); };
    li.append(name, forget);
    return li;
  }));
}
$("more-open").addEventListener("click", () => { $("more").showModal(); devices(); });
$("more-close").addEventListener("click", () => $("more").close());
$("more").addEventListener("click", (e) => { if (e.target === $("more")) $("more").close(); });

// The QR code's key is used once, and does not stay in the address.
const key = location.hash.slice(1);
if (key) { history.replaceState(null, "", "."); pair({ key }).finally(() => socket || connect()); } else connect();
