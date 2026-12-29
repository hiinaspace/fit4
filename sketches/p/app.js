import * as kit from "../kit/kit.js";
const $ = (s) => document.querySelector(s), el = (t, p = {}, ...c) => { const e = Object.assign(document.createElement(t), p); e.append(...c); return e; };
const clamp = (x, a, b) => Math.min(b, Math.max(a, x)), END = 119, M = kit.moments, r1 = (x) => Math.round(x * 10) / 10;
const secs = (p) => `${Math.round(p.b - p.a)} s`, key = (p) => `${p.a.toFixed(1)}-${p.b.toFixed(1)}`;
const wait = (s) => (s < 60 ? `${Math.ceil(s)} s` : `${Math.round(s / 60)} min`);
const at = (sec) => M.find((m) => sec < m.b) ?? M.at(-1);
const lookOf = (p) => kit.look([p.a, p.b]);

// ---------- rival versions, made around one subject second ----------
const CONTEXT = await (await fetch("../data/context.json")).json(); // suggested texts, kept with the clip data
const BEST = [6, 10, 3, 12, 7, 13]; // the machine's guess at the strongest moments, by hand
function post(a, b, subj) {
  a = clamp(r1(a), 0, END - 2); b = clamp(r1(b), a + 2, END);
  while (lookOf({ a, b }) == null) { if (subj - a > b - subj) a = r1(a + 0.5); else b = r1(b - 0.5); }
  const real = kit.realCuts.find((c) => Math.abs(c.s - a) < 1.6 && Math.abs(c.e - b) < 1.6);
  return real ? { a: real.s, b: real.e, subj } : { a, b, subj };
}
function grow(sec, len) { // a little more before the moment than after it
  let a = sec - len * 0.55, b = a + len;
  if (a < 0) [a, b] = [0, len]; if (b > END) [a, b] = [Math.max(0, END - len), END];
  return { a: r1(a), b: r1(b) };
}
function versionsFor(sec) {
  const m = at(sec), n = m.b - m.a, shortOf = (m, s) => { if (n >= 6 && n <= 13 || m !== at(sec) && m.b - m.a <= 13) return post(m.a, m.b, s); const g = grow(s, 10); return post(g.a, g.b, s); };
  const prev = M[m.id - 1] ?? m; let a = m.a - prev.a <= 12 ? prev.a : m.a - 8, b = m.b, i = m.id;
  while (b - a < 20 && M[i + 1]) b = M[++i].b;
  if (b - a > 32) { a = Math.max(a, sec - 14); b = Math.min(b, sec + 14); }
  const g = grow(sec, 45), other = M[BEST.find((x) => M[x].b <= m.a || M[x].a >= m.b)], os = kit.worst([other.a, other.b], 2);
  const t = grow(sec, 30), tiny = grow(sec, 6);
  const all = [
    { name: "Short", posts: [shortOf(m, sec)] },
    { name: "With its lead-in", posts: [post(a, b, sec)] },
    m.b <= 60 ? { name: "Long, from the menu", posts: [post(0, Math.max(m.b, 50), sec)] } : { name: "Long", posts: [post(g.a, g.b, sec)] },
    { name: "Two posts", posts: [shortOf(m, sec), shortOf(other, os)] },
    { name: "Half a minute", posts: [post(t.a, t.b, sec)] },
    { name: "Very short", posts: [post(tiny.a, tiny.b, sec)] },
    { name: "Ends on it", posts: [post(sec - 16, sec + 2, sec)] },
    { name: "Starts on it", posts: [post(sec - 1, sec + 17, sec)] },
  ];
  const out = [];
  for (const v of all) if (!out.some((o) => o.posts.length === v.posts.length && Math.abs(o.posts[0].a - v.posts[0].a) + Math.abs(o.posts[0].b - v.posts[0].b) < 3)) out.push(v);
  out.forEach((v, i) => (v.id = `${sec}:${i}`));
  return out;
}

// ---------- state ----------
const firstSubject = kit.worst([M[6].a, M[6].b], 2);
let all = versionsFor(firstSubject);
let S = { list: all.slice(0, 4), pool: all.slice(4), on: 0, side: 0 };
S.on = Math.max(0, S.list.findIndex((v) => v.name.startsWith("Long")));
const texts = ["", ""], undo = [], jobs = new Map(), saved = new Set();
let which = "better", playing = true, drag = null, cold = null, say = null, speed = 10, settle = 0;
const ver = () => S.list[S.on], cur = () => ver().posts[S.side] ?? ver().posts[0];
const snap = () => { undo.push(structuredClone(S)); if (undo.length > 60) undo.shift(); };

// ---------- video: a few hidden players, parked on the openings we may need next, so swaps and loops start at once ----------
const slots = []; let vid = null, pending = null; // vid: the slot on screen
function park(url, off, t, force) {
  let s = slots.find((x) => x !== vid && x.url === url && x.at != null && Math.abs(x.at - t) < 0.03);
  if (!s) {
    if (slots.length < 9) { s = { v: el("video", { muted: true, playsInline: true, preload: "auto" }) }; $("#vids").append(s.v); slots.push(s); }
    else s = slots.filter((x) => x !== vid && x !== pending).sort((x, y) => x.used - y.used)[0];
    if (s.url !== url) { s.url = url; s.v.src = url; }
    s.off = off; s.at = t; s.ready = false; s.v.pause();
    const n = (s.n = (s.n ?? 0) + 1);
    s.v.addEventListener("seeked", () => { if (s.n === n) { s.ready = true; s.then?.(); } }, { once: true });
    s.v.currentTime = Math.max(0.001, t - off);
  }
  s.used = performance.now(); return s;
}
function source(p, w = which) { // the real files where they exist, else the recording at the look the cut gets
  const pl = planOf(p), t = jobOf(p)?.t ?? 0, real = realOf(p), draft = w === "draft" && t >= pl.draftSec;
  if (real && draft) return [real.draft.file, real.s, pl.draftLook];
  if (real && t >= pl.finalSec) return [real.final.file, real.s, pl.finalLook];
  const l = draft ? pl.draftLook : pl.finalLook; return [kit.lookVideo(l), 0, l];
}
const now = () => (vid ? vid.v.currentTime + vid.off : cur().a);
let warmT = 0;
function prewarm() { clearTimeout(warmT); warmT = setTimeout(() => { if (drag || say) return; for (const p of [cur(), ...ver().posts, ...S.list.map((v) => v.posts[0])]) { const [u, off] = source(p, p === cur() ? which : "better"); park(u, off, p.a); } }, 250); }
const proxy = $("#proxy"); proxy.src = kit.video;
const grab = el("video", { muted: true, preload: "auto", src: kit.video });
let grabAt = null, grabBusy = false;
function thumbAt(t) { grabAt = t; if (grabBusy) return; grabBusy = true; grab.currentTime = grabAt + 0.02; }
grab.addEventListener("seeked", () => { $("#thumb canvas").getContext("2d").drawImage(grab, 0, 0, 320, 180); grabBusy = false; if (Math.abs(grab.currentTime - 0.02 - grabAt) > 0.03) thumbAt(grabAt); });
const seek = (v, t) => { if (v.want === t && v.seeking) return; v.want = t; if (!v.seeking) v.currentTime = t; else v.addEventListener("seeked", () => { if (v.want !== v.currentTime) v.currentTime = v.want; }, { once: true }); };

const jobOf = (p) => jobs.get(key(p));
const planOf = (p) => kit.plan([p.a, p.b]);
const cover = $("#cover");
function showVideo(t) { // t: jump there; otherwise keep the place
  const p = cur(), [url, off, l] = source(p), to = clamp(t ?? now(), p.a, p.b - 0.05);
  if (t == null && vid?.url === url) return;
  const s = park(url, off, to); pending = s;
  const go = () => { if (pending !== s) return; pending = null; s.then = null; const old = vid; vid = s; s.at = null; s.v.classList.add("on"); if (old) { old.v.classList.remove("on"); old.v.pause(); } cover.classList.remove("on"); if (playing && !cold && !say) s.v.play().catch(() => {}); prewarm(); };
  if (s.ready) return go();
  s.then = go;
  if (t != null) { const src = kit.still(to, l), i = new Image(); i.src = src; i.decode().then(() => { if (pending === s) { cover.src = src; cover.classList.add("on"); } }).catch(() => {}); }
}
function setPlaying(on) { playing = on; $("#play").textContent = on ? "Pause" : "Play"; if (!cold) on ? vid?.v.play().catch(() => {}) : vid?.v.pause(); }

function tick() {
  requestAnimationFrame(tick);
  const p = cur();
  if (cold) {
    if (proxy.currentTime >= p.a - 0.03) endCold(true);
  } else if (vid && !pending && !drag && !say && playing) {
    if (!vid.v.seeking && (now() >= p.b - 0.04 || now() < p.a - 0.2 || vid.v.ended)) showVideo(p.a);
    else if (vid.v.paused && !vid.v.seeking) vid.v.play().catch(() => {});
  }
  const t = cold ? p.a : pending?.at ?? now();
  $("#bar i").style.left = clamp((t - p.a) / (p.b - p.a), 0, 1) * 100 + "%";
  for (const v of document.querySelectorAll(".card video")) if (!v.seeking && (v.currentTime >= v.p.b - 0.05 || v.currentTime < v.p.a - 0.2)) v.currentTime = v.p.a;
  if (say) { // the two sides stay on the same instant
    const [x, y] = say.vids, ready = !x.seeking && !y.seeking && x.readyState > 2 && y.readyState > 2;
    if (!ready || Math.abs(x.currentTime - y.currentTime) > 0.15 || x.currentTime >= say.to) { if (!x.paused) x.pause(); if (!y.paused) y.pause(); if (ready) x.currentTime = y.currentTime = say.from; }
    else if (x.paused) { x.play().catch(() => {}); y.play().catch(() => {}); }
  }
}

// ---------- drawing ----------
const stillReady = new Set();
async function picture(node, url, pos) { // swap only when loaded, so nothing flashes
  if (node.url === url && node.pos === pos) return; node.url = url; node.pos = pos;
  if (!stillReady.has(url)) { const i = new Image(); i.src = url; try { await i.decode(); } catch { return; } stillReady.add(url); }
  if (node.url === url) { node.style.backgroundImage = `url("${url}")`; node.style.backgroundPosition = pos; }
}
const preload = (url) => { if (!stillReady.has(url)) { const i = new Image(); i.src = url; i.decode().then(() => stillReady.add(url)).catch(() => {}); } };

function drawCards() {
  const box = $("#cards"), old = new Map([...box.children].map((c) => [c.dataset.id, c]));
  S.list.forEach((v, i) => {
    let c = old.get(v.id); old.delete(v.id);
    if (!c) {
      c = el("div", { className: "card", tabIndex: 0 }, el("div", { className: "live" }), el("p", {}, el("b"), el("span")), el("button", { className: "no", textContent: "Not this" }));
      c.dataset.id = v.id; const idx = () => S.list.findIndex((x) => x.id === v.id);
      c.onclick = () => pick(idx()); c.onkeydown = (e) => { if (e.key === "Enter" && e.target === c) pick(idx()); };
      c.lastChild.onclick = (e) => { e.stopPropagation(); reject(idx()); };
    }
    if (box.children[i] !== c) box.insertBefore(c, box.children[i] ?? null);
    c.classList.toggle("on", i === S.on);
    const live = c.querySelector(".live");
    v.posts.forEach((p, k) => {
      let x = live.children[k];
      if (!x) live.append((x = el("video", { muted: true, playsInline: true, autoplay: true, preload: "auto", src: kit.video, currentTime: p.a })));
      x.p = p;
    });
    c.querySelector("b").textContent = v.name;
    c.querySelector("p span").textContent = v.posts.map((p) => secs(p)).join(" + ");
  });
  for (const c of old.values()) c.remove();
}

const NICE = [5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 60, 75, 90];
function lengthsFor(sec) { const f = NICE.filter((n) => { const g = grow(sec, n); return lookOf(g) != null; }); return [0, 1, 2, 3, 4].map((i) => f[Math.round((i * (f.length - 1)) / 4)]); }
const bands = [0, 1, 2, 3, 4].map((i) => { const b = el("button", { className: "band" }, el("i"), el("span")); b.onclick = () => { snap(); const p = cur(), g = grow(p.subj, lengthsFor(p.subj)[i]); edit(g.a, g.b); setPlaying(true); commit(); }; $("#bands").append(b); return b; });
function drawBands() {
  const p = cur(), m = at(p.subj), hard = p.subj, w = $("#bands").clientWidth / 5, z = 1280, LENGTHS = lengthsFor(p.subj);
  bands.forEach((b, i) => {
    const g = grow(p.subj, LENGTHS[i]), l = kit.look([g.a, g.b]), n = p.b - p.a;
    b.classList.toggle("on", Math.abs(n - LENGTHS[i]) < 0.6);
    b.lastChild.textContent = `${LENGTHS[i]} s`;
    picture(b.firstChild, kit.still(hard, l), `${-(z / 2 - w / 2)}px 44%`); b.firstChild.style.backgroundSize = `${z}px auto`;
  });
  for (let l = 0; l < 5; l++) preload(kit.still(hard, l));
  $("#mname").textContent = m.name;
  rowEls.forEach((e, i) => { e.classList.toggle("on", i === m.id); e.classList.toggle("in", M[i].b > p.a + 0.2 && M[i].a < p.b - 0.2); });
}

const PX = 99, films = [["#start", "a", 0.34], ["#stopat", "b", 0.66]].map(([q, side, f]) => ({ box: $(q), film: $(q + " .film"), side, f }));
for (const f of films) for (let i = 0; i < 119; i++) f.film.append(el("img", { src: kit.thumb(i), alt: "", draggable: false, style: `left:${i * PX}px` }));
function drawFilms() { const p = cur(); for (const f of films) f.film.style.transform = `translateX(${f.box.clientWidth * f.f - p[f.side] * PX}px)`; }

function drawPost() {
  const p = cur(), two = ver().posts.length > 1;
  $("#len").textContent = secs(p); $("#undo").disabled = !undo.length;
  $("#cold").disabled = p.a < 0.5; $("#words").disabled = p.subj - p.a < 4;
  const m = at(p.subj), L = p.b - p.a, x0 = clamp((m.a - p.a) / L, 0, 1), x1 = clamp((m.b - p.a) / L, 0, 1);
  $("#bar em").style.cssText = `left:${x0 * 100}%;right:${(1 - x1) * 100}%`;
  if (document.activeElement !== $("#text")) $("#text").value = texts[two ? S.side : 0];
  $("#pair").replaceChildren(...(two ? ver().posts.map((_, i) => { const b = el("button", { textContent: i ? "Second post" : "First post", className: i === S.side ? "on" : "" }); b.onclick = () => { S.side = i; which = "better"; cut(); }; return b; }) : []));
  thumbAt(p.a); drawFilms();
}

const shots = Object.fromEntries([...document.querySelectorAll(".shot")].map((b) => [b.dataset.w, b]));
for (const w in shots) shots[w].onclick = () => { if (w === "draft" && !(jobOf(cur())?.t >= planOf(cur()).draftSec)) return; which = w; showVideo(); drawJob(); };
const realOf = (p) => kit.realCuts.find((c) => Math.abs(c.s - p.a) < 0.05 && Math.abs(c.e - p.b) < 0.05);
function drawJob() {
  const p = cur(), pl = planOf(p), j = jobOf(p), t = j?.t ?? 0, stage = !j || t < pl.draftSec ? "drafting" : t < pl.finalSec ? "draft" : "better", real = realOf(p);
  if (stage === "drafting" && which === "draft") { which = "better"; showVideo(); }
  // the draft's roughest second, and the same second in the better version
  const w = kit.worst([p.a, p.b], pl.draftLook), box = shots.draft, spot = real?.spots[2];
  const pos = "50% 46%";
  picture(shots.better.firstChild, spot ? (stage === "better" ? spot.final : spot.after) : kit.still(w, pl.finalLook), pos);
  if (stage !== "drafting") picture(box.firstChild, spot ? spot.draft : kit.still(w, pl.draftLook), pos);
  else { box.firstChild.url = null; box.firstChild.style.backgroundImage = "none"; }
  box.lastChild.textContent = stage === "drafting" ? `Draft in ${wait(pl.draftSec - t)}` : "Draft";
  shots.better.lastChild.textContent = stage === "better" ? "Better, ready" : "Better";
  for (const k in shots) shots[k].classList.toggle("on", k === which);
  const left = wait(pl.finalSec - t), stop = $("#stop");
  $("#line").textContent = stage === "better" ? "" : j?.stopped ? "Draft only" : stage === "drafting" ? "" : (real ? real.final.db - real.draft.db > 2 : pl.waitShows) ? `Better one in ${left}` : `Waiting won't show. ${left} left`;
  stop.hidden = stage !== "draft"; stop.textContent = j?.stopped ? "Make it better" : "Keep the draft";
  $("#stamp").textContent = stage === "drafting" ? "" : stage === "draft" ? "Draft" : "Better"; $("#stamp").className = stage === "better" ? "done" : "";
  const b = $("#save"), what = stage === "better" ? "better version" : "draft", id = key(p) + what;
  b.disabled = stage === "drafting"; b.classList.toggle("fake", !real);
  b.textContent = b.note === id ? "Sketch: no file for this cut" : saved.has(id) ? `Saved ${what}. Save again` : `Save ${what}`;
  if (!cold) $("#tag").textContent = drag ? (drag.side === "a" ? "First frame" : "Last frame") : which === "draft" ? "Draft" : "Better";
}
$("#save").onclick = () => {
  const p = cur(), real = realOf(p), better = jobOf(p).t >= planOf(p).finalSec, id = key(p) + (better ? "better version" : "draft");
  if (!real) { $("#save").note = id; return drawJob(); }
  const f = better ? real.final.file : real.draft.file;
  el("a", { href: f, download: `post-${p.a}-${p.b}-${better ? "better" : "draft"}.${f.split(".").pop()}` }).click(); saved.add(id); drawJob();
};
$("#stop").onclick = () => { const j = jobOf(cur()); j.stopped = !j.stopped; which = j.stopped ? "draft" : "better"; showVideo(); drawJob(); };

// ---------- changes ----------
function edit(a, b) { const p = cur(); if (!savedAny(p)) jobs.delete(key(p)); p.a = r1(a); p.b = r1(b); if (ver().posts.length < 2) ver().name = "Yours"; }
const savedAny = (p) => saved.has(key(p) + "draft");
function draw() { drawCards(); drawPost(); drawBands(); drawJob(); }
function cut(t) { endCold(false); draw(); showVideo(t ?? cur().a); clearTimeout(settle); settle = setTimeout(start, 700); }
function start() { for (const p of ver().posts) if (!jobOf(p)) jobs.set(key(p), { t: 0, p: { ...p } }); drawJob(); }
function commit(t) { const p = cur(); if (p.subj < p.a || p.subj + 0.5 > p.b) p.subj = kit.worst([p.a, p.b]) ?? Math.floor(p.a); which = "better"; cut(t); }
function pick(i) { if (i < 0 || i >= S.list.length) return; S.on = i; S.side = 0; which = "better"; setPlaying(true); cut(); }
function reject(i) {
  if (S.list.length < 2) return; snap();
  const next = S.pool.shift(); if (next) S.list.splice(i, 1, next); else { S.list.splice(i, 1); if (S.on > i || S.on >= S.list.length) S.on--; }
  if (S.side && ver().posts.length < 2) S.side = 0; cut();
}
function subject(sec) { snap(); const keep = ver().name, at0 = S.on; all = versionsFor(sec); S = { list: all.slice(0, 4), pool: all.slice(4), on: all.slice(0, 4).findIndex((v) => v.name === keep), side: 0 }; if (S.on < 0) S.on = at0; which = "better"; setPlaying(true); cut(); }
$("#undo").onclick = () => { if (!undo.length) return; S = undo.pop(); which = "better"; cut(); };
$("#text").oninput = (e) => (texts[ver().posts.length > 1 ? S.side : 0] = e.target.value);

// ---------- opening and ending strips ----------
function move(side, t) { const p = cur(), q = { a: p.a, b: p.b }; q[side] = r1(side === "a" ? clamp(t, 0, p.b - 2) : clamp(t, p.a + 2, END)); if (lookOf(q) == null) return; edit(q.a, q.b); drawPost(); drawBands(); if (drag) seek(proxy, side === "a" ? q.a : q.b - 0.05); drawJob(); }
for (const f of films) {
  f.box.onpointerdown = (e) => { if (e.button) return; f.box.setPointerCapture(e.pointerId); endCold(false); snap(); drag = { side: f.side, x: e.clientX, t0: cur()[f.side], moved: false }; vid?.v.pause(); clearTimeout(settle); seek(proxy, f.side === "a" ? cur().a : cur().b - 0.05); proxy.classList.add("on"); drawJob(); };
  f.box.onpointermove = (e) => { if (drag?.side !== f.side) return; drag.moved = true; move(f.side, drag.t0 - (e.clientX - drag.x) / PX); };
  f.box.onpointerup = f.box.onpointercancel = () => { if (!drag) return; const d = drag; drag = null; proxy.classList.remove("on"); if (!d.moved || cur()[d.side] === d.t0) { undo.pop(); drawPost(); drawJob(); setPlaying(playing); return; } setPlaying(true); commit(d.side === "a" ? cur().a : Math.max(cur().a, cur().b - 3)); };
  f.box.onkeydown = (e) => { const d = { ArrowLeft: -1, ArrowRight: 1 }[e.key]; if (!d) return; e.preventDefault(); if (!e.repeat) snap(); move(f.side, cur()[f.side] + d * (e.shiftKey ? 1 : 0.1)); commit(f.side === "a" ? cur().a : Math.max(cur().a, cur().b - 3)); };
}

// ---------- cold start: five seconds nobody else sees, then the opening ----------
function startCold() {
  const p = cur(); endCold(false); cold = true; vid?.v.pause(); setPlaying(true); proxy.currentTime = Math.max(0, p.a - 5);
  proxy.addEventListener("seeked", () => { if (!cold) return; proxy.classList.add("on"); $("#clip").classList.add("before"); $("#tag").textContent = "Not in the post"; $("#cold").textContent = "Stop"; proxy.play(); }, { once: true });
  showVideo(p.a);
}
function endCold(on) { if (!cold) return; cold = null; proxy.pause(); proxy.classList.remove("on"); $("#clip").classList.remove("before"); $("#cold").textContent = "Cold start"; if (on) { if (vid && Math.abs(now() - cur().a) < 0.1) vid.v.play().catch(() => {}); else showVideo(cur().a); } drawJob(); }
$("#cold").onclick = () => (cold ? (endCold(true)) : startCold());
$("#here").onclick = () => { const t = proxy.currentTime; endCold(false); snap(); if (lookOf({ a: t, b: cur().b }) != null) edit(t, cur().b); commit(); };

// ---------- say it in words ----------
function openSay() {
  const p = cur(), ti = ver().posts.length > 1 ? S.side : 0, box = $("#say"); endCold(false); vid?.v.pause();
  const m = at(p.subj), opening = M.filter((x) => x.a >= p.a - 1.5 && x.a < m.a); if (!opening.length) opening.push(at(p.a));
  const first = opening[0], hint = CONTEXT[first.id] ?? first.name;
  let keepFrom = Math.max(1, opening.length - 1); // words replace everything before this one
  say = { vids: [], from: m.a, to: Math.min(m.b, p.b, m.a + 8) };
  const side = (label, btn) => { const v = el("video", { muted: true, playsInline: true }), img = el("img", { alt: "" }), t = el("textarea", { spellcheck: false, placeholder: "Write the post" }), b = el("b"), go = el("button", { textContent: btn }); say.vids.push(v); const d = el("div", { className: "side" }, el("div", { className: "top" }, img, t), el("div", { className: "act" }, v, b), go); return { d, v, img, t, b, go, label }; };
  const L = side("", "Keep the opening"), R = side("", "Use the words");
  L.t.value = texts[ti]; R.t.value = texts[ti] || hint;
  const row = el("div"), cutrow = el("div", { id: "cutrow" }, el("h2", { textContent: "Say these in words" }), row);
  const newA = () => (keepFrom < opening.length ? opening[keepFrom].a : m.a);
  const put = (x, q) => { const l = Math.round(lookOf(q)); if (x.l !== l) { x.l = l; x.v.poster = kit.still(say.from, l); x.v.src = kit.lookVideo(l); } if (x.fresh !== l) { x.fresh = l; x.v.currentTime = say.from; } x.img.src = kit.thumb(q.a); x.b.textContent = secs(q); };
  const render = () => { put(L, p); put(R, { a: newA(), b: p.b }); row.replaceChildren(...opening.map((o, i) => { const b = el("button", { className: i < keepFrom ? "gone" : "kept", title: o.name, ariaLabel: o.name, style: `background-image:url("${kit.thumb((Math.max(o.a, p.a) + o.b) / 2)}")` }); b.onclick = () => { keepFrom = i < keepFrom ? Math.max(1, i) : i + 1; render(); }; return b; })); };
  const close = () => { say = null; box.hidden = true; box.replaceChildren(); setPlaying(true); };
  L.go.onclick = () => { texts[ti] = L.t.value; close(); draw(); };
  R.go.onclick = () => { texts[ti] = R.t.value; const a = newA(); close(); snap(); edit(a, p.b); commit(); };
  say.close = close; box.replaceChildren(L.d, R.d, cutrow); box.hidden = false; render();
}
$("#words").onclick = openSay;

// ---------- moments: every second of the recording is reachable ----------
const peek = $("#peek");
const rowEls = M.map((m) => {
  const e = el("button", { className: "mom", ariaLabel: m.name, style: `background-image:url("${kit.thumb((m.a + m.b) / 2)}")` });
  const secAt = (x) => { const r = e.getBoundingClientRect(); return clamp(Math.floor(m.a + ((x - r.left) / r.width) * (m.b - m.a)), Math.floor(m.a), Math.min(118, Math.ceil(m.b) - 1)); };
  e.onpointermove = (ev) => { const s = secAt(ev.clientX), r = e.getBoundingClientRect(); peek.hidden = false; peek.children[0].src = kit.thumb(s); peek.children[1].textContent = m.name; peek.style.left = clamp(r.left + r.width / 2 - 166, 8, innerWidth - 340) + "px"; peek.style.top = r.top - peek.offsetHeight - 8 + "px"; };
  e.onpointerleave = () => (peek.hidden = true);
  e.onclick = (ev) => { peek.hidden = true; subject(ev.detail ? Math.max(secAt(ev.clientX), Math.ceil(m.a)) : Math.floor((m.a + m.b) / 2)); };
  $("#row").append(e); return e;
});

// ---------- controls ----------
$("#play").onclick = () => { endCold(false); setPlaying(!playing); };
$("#bar").onpointerdown = (e) => { const b = $("#bar"), go = (e) => { const r = b.getBoundingClientRect(), p = cur(); endCold(false); showVideo(p.a + clamp((e.clientX - r.left) / r.width, 0, 0.995) * (p.b - p.a)); }; b.setPointerCapture(e.pointerId); go(e); b.onpointermove = go; b.onpointerup = () => (b.onpointermove = null); };
addEventListener("keydown", (e) => {
  if (e.key === "Escape") { if (say) { say.close(); draw(); } else endCold(true); return; }
  if (say || e.target.matches("textarea")) return;
  if ((e.ctrlKey || e.metaKey) && e.key === "z") { e.preventDefault(); $("#undo").click(); }
  else if (e.ctrlKey || e.metaKey || e.altKey) return;
  else if (e.key === " " && !e.target.matches("button")) { e.preventDefault(); $("#play").click(); }
  else if (/^[1-4]$/.test(e.key)) pick(+e.key - 1);
  else if (e.key === "Delete") reject(S.on);
});
for (const n of [1, 10, 60]) { const b = el("button", { textContent: n + "x", className: n === speed ? "on" : "" }); b.onclick = () => { speed = n; for (const c of $("#speeds").children) c.classList.toggle("on", c === b); }; $("#speeds").append(b); }
let last = performance.now();
setInterval(() => { const n = performance.now(), dt = ((n - last) / 1000) * speed; last = n; const p = cur(), j0 = jobOf(p), was = j0?.t; for (const j of jobs.values()) if (!j.stopped) j.t += dt; if (j0 && was < planOf(p).finalSec && j0.t >= planOf(p).finalSec && which === "better" && !cold && !drag && !say) showVideo(); if (!drag) drawJob(); }, 200);

function layout() {
  const root = document.documentElement.style, W = innerWidth, H = innerHeight;
  const rail = clamp(Math.min(W * 0.161, ((H - 24 - 78 - 40) / 4 - 32) * 1.78), 180, 320); root.setProperty("--rail", rail + "px");
  const mainW = W - 24 - 12 - rail, rowH = (mainW - 8 - 64) / 17 * 0.5625 + 26;
  const free = H - 24 - 20 - rowH - (22 + 178 + 25) - (24 + 44 + 56);
  root.setProperty("--cw", Math.floor(clamp(Math.min(free / 0.5625, mainW - 24 - 14 - 380), 480, 1280)) + "px");
}
addEventListener("resize", () => { layout(); draw(); });
layout(); setPlaying(true); cut(); tick();
