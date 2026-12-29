import * as kit from "../kit/kit.js";
const $ = (s, r = document) => r.querySelector(s);
const el = (tag, cls, html) => { const e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; };
const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
const END = kit.moments.at(-1).b, FOLD = 4, EPS = 0.06;
const mmss = (t) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;
const wait = (s) => (s >= 60 ? mmss(Math.ceil(s)) + " min" : Math.ceil(s) + " s");
const secs = (s) => (s < 9.95 && Math.abs(s - Math.round(s)) > 0.05 ? s.toFixed(1) : Math.round(s)) + " s";

// ---- sizes: what a piece needs, and what a box full of pieces looks like
const dur = (p) => (p.b - p.a) / (p.fold ? FOLD : 1);
const need = (ps, lv) => ps.reduce((s, p) => s + kit.cost([p.a, p.b], lv) / (p.fold ? FOLD : 1), 0);
function lookOf(ps) { // same rule as kit.look, plus folded pieces
  const c = [0, 1, 2, 3, 4].map((i) => need(ps, i));
  if (c[4] > 1) return null;
  if (c[0] <= 1) return 0;
  for (let i = 1; i < 5; i++) if (c[i] <= 1) return i - 1 + clamp(Math.log(c[i - 1]) / Math.log(c[i - 1] / c[i]), 0, 1);
}
const total = (ps) => ps.reduce((s, p) => s + dur(p), 0);
function worstOf(ps) {
  const lk = lookOf(ps) ?? 4, open = ps.filter((p) => !p.fold), r = (open.length ? open : ps).map((p) => [p.a, p.b]);
  return kit.worst(r, lk) ?? Math.floor(ps[0].a);
}
function planOf(ps) {
  const s = total(ps), base = kit.plan([[0, s]]), lk = lookOf(ps) ?? 4, d = clamp(lk + (lk > 0.5 ? 1.3 : 0.2), 0, 4);
  return { draftSec: base.draftSec, finalSec: base.finalSec, draftLook: d, finalLook: lk, waitShows: Math.round(d) !== Math.round(lk) || !!realFor(ps), // the kit has nothing rougher than its last look, so there it can't show the gap
    unsure: lk > 0.5 };
}
const NAT = Math.max(0, [0, 1, 2, 3].findIndex((l) => kit.cost([0, END], l) <= 10)); // the look at which pieces lie on the table unsqueezed
const secW = Array.from({ length: 120 }, (_, i) => kit.cost([i, i + 1], NAT) + 0.0004);
const cumAt = (t) => { let s = 0, i = 0; for (; i < Math.floor(t); i++) s += secW[i]; return s + (t - i) * (secW[i] ?? 0); };
const CUM = Array.from({ length: 121 }, (_, i) => cumAt(i));
const cum = (t) => { const i = clamp(Math.floor(t), 0, 119); return CUM[i] + (t - i) * secW[i]; };
const widthOf = (a, b) => cum(b) - cum(a); // in boxes
function timeAt(a, b, f) { const goal = cum(a) + clamp(f, 0, 1) * widthOf(a, b); let i = Math.floor(a); while (i < 119 && CUM[i + 1] < goal) i++; return clamp(i + (goal - CUM[i]) / secW[i], a, b); }
const xAt = (a, b, t) => (cum(t) - cum(a)) / widthOf(a, b);
const heat = (v) => { const k = clamp((v - 0.4) / 0.5, 0, 1), m = (x, y) => Math.round(x + (y - x) * k); return `rgb(${m(104, 240)},${m(107, 140)},${m(113, 50)})`; };

// quiet stretches come from the recording's own loudness
const quiet = kit.moments.map((m) => { const { step, rms } = kit.audio, r = rms.slice(Math.floor(m.a / step), Math.floor(m.b / step)); return r.reduce((s, v) => s + v, 0) / r.length < -24.1; });
const momentAt = (t) => kit.moments.find((m) => t < m.b) ?? kit.moments.at(-1);

// ---- pictures
const cache = new Map();
function pic(sec, lk) {
  const src = kit.still(sec, lk); let e = cache.get(src);
  if (!e) { const img = new Image(); e = { img, ok: false }; img.src = src; e.p = img.decode().then(() => { e.ok = true; }, () => {}); cache.set(src, e); if (cache.size > 160) cache.delete(cache.keys().next().value); }
  return e;
}
const spots = new Map();
/** Where in the frame a hard squeeze does the most damage: [x, y] of 1280x720. */
function spot(sec) {
  let s = spots.get(sec); if (s) return s;
  s = { x: 640, y: 330 }; spots.set(sec, s);
  const A = pic(sec, null), B = pic(sec, 4);
  s.p = Promise.all([A.p, B.p]).then(() => {
    if (!A.ok || !B.ok) return;
    const read = (img) => { const c = new OffscreenCanvas(640, 360), g = c.getContext("2d", { willReadFrequently: true }); g.drawImage(img, 0, 0, 640, 360); return g.getImageData(0, 0, 640, 360).data; };
    const a = read(A.img), b = read(B.img), N = 20, cols = 32, rows = 18, g = new Float32Array(cols * rows);
    for (let y = 0; y < 360; y++) for (let x = 0; x < 640; x++) { const i = (y * 640 + x) * 4, d = a[i] - b[i] + a[i + 1] - b[i + 1] + a[i + 2] - b[i + 2]; g[Math.floor(y / N) * cols + Math.floor(x / N)] += d * d; }
    let best = -1; const w = 10, h = 5;
    for (let y = 1; y + h <= 15; y++) for (let x = 1; x + w < cols; x++) { let t = 0; for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) t += g[(y + j) * cols + x + i]; if (t > best) { best = t; s.x = (x + w / 2) * 40; s.y = (y + h / 2) * 40; } }
  });
  return s;
}
const warm = (sec) => { for (const l of [null, 0, 1, 2, 3, 4]) pic(sec, l); spot(sec); };
const files = new Map();
/** The same, from a cut that was really encoded: its roughest spot, 1920x1080 frames. */
function shootReal(shot, real, kind) {
  const sp = [...real.spots].sort((a, b) => a.psnr.draft - b.psnr.draft)[0], src = sp[kind]; let e = files.get(src);
  if (!e) { const img = new Image(); e = { img, ok: false }; img.src = src; e.p = img.decode().then(() => { e.ok = true; }, () => {}); files.set(src, e); }
  paint(shot, src, e, { x: sp.x + sp.w / 2, y: sp.y + sp.h / 2 }, 1920, 1080);
}
/** Draw a 1:1 crop into a .shot. Keeps the old picture until the new one is ready. */
function shoot(shot, sec, lk) {
  paint(shot, sec + ":" + Math.round(lk), pic(sec, lk), spot(sec), 1280, 720);
}
function paint(shot, key, e, s, W, H) {
  shot.dataset.want = key;
  const draw = () => {
    if (shot.dataset.want !== key || !e.ok) return;
    const w = shot.clientWidth, h = shot.clientHeight; if (!w || !h) return;
    const sig = `${key}|${w}x${h}|${s.x},${s.y}`; if (shot.dataset.sig === sig) return; shot.dataset.sig = sig;
    let c = shot.querySelector("canvas"); if (!c) shot.prepend((c = el("canvas")));
    if (c.width !== w || c.height !== h) { c.width = w; c.height = h; }
    c.getContext("2d").drawImage(e.img, clamp(Math.round(s.x - w / 2), 0, Math.max(0, W - w)), clamp(Math.round(s.y - h / 2), 0, Math.max(0, H - h)), w, h, 0, 0, w, h);
  };
  if (e.ok) draw(); else e.p.then(draw);
  s.p?.then(draw);
}

// ---- state
let uid = 1;
const newBox = () => ({ id: uid++, pieces: [], sec: null, changed: 0, job: null });
const S = { boxes: [newBox()], active: 0, sel: null, must: new Set(), packing: false, speed: 10, drag: null };
S.active = S.boxes[0].id;
const undo = [];
const snap = () => JSON.stringify({ b: S.boxes.map((b) => ({ id: b.id, pieces: b.pieces })), active: S.active });
function remember(before = snap()) { if (undo.at(-1) !== before) undo.push(before); if (undo.length > 100) undo.shift(); $("#undo").disabled = false; }
function goBack() {
  if (!undo.length || S.drag) return; const o = JSON.parse(undo.pop());
  S.boxes = o.b.map((n) => { const old = S.boxes.find((b) => b.id === n.id) ?? newBox(); if (JSON.stringify(old.pieces) !== JSON.stringify(n.pieces)) touch(old); return Object.assign(old, { id: n.id, pieces: n.pieces }); });
  S.active = o.active; S.sel = null; $("#undo").disabled = !undo.length; render();
}
const boxOf = (id) => S.boxes.find((b) => b.id === id);
const active = () => boxOf(S.active) ?? S.boxes[0];
const sort = (ps) => ps.sort((p, q) => p.a - q.a);
function touch(b) { b.changed = performance.now(); b.job = null; }
const ownerAt = (t) => { for (const b of S.boxes) for (const p of b.pieces) if (t >= p.a && t < p.b) return { b, p }; return null; };
/** Put [a,b] into a list of pieces; joins up with what is already there from the same moment. */
function put(ps, piece) {
  let bits = [[piece.a, piece.b]];
  for (const q of ps) bits = bits.flatMap(([a, b]) => (q.b <= a || q.a >= b ? [[a, b]] : [[a, q.a], [q.b, b]].filter(([x, y]) => y - x > 0.05)));
  const out = ps.map((p) => ({ ...p }));
  bits.forEach(([a, b], i) => {
    const near = out.find((q) => !q.cutBy && !!q.fold === !!piece.fold && momentAt(q.a) === momentAt(a) && !piece.solo && (Math.abs(q.b - a) < EPS || Math.abs(q.a - b) < EPS));
    if (near) { near.a = Math.min(near.a, a); near.b = Math.max(near.b, b); near.hand = near.hand || piece.hand; }
    else out.push({ ...piece, id: i ? uid++ : piece.id, a, b });
  });
  return sort(out);
}
function freeBit(m, t) { // the part of moment m around t that no box holds
  let a = m.a, b = m.b;
  for (const x of S.boxes) for (const p of x.pieces) { if (p.b <= t && p.b > a) a = Math.min(p.b, m.b); if (p.a > t && p.a < b) b = Math.max(p.a, m.a); }
  return { a, b };
}
function addPiece(piece) { // a click: into the active box, or a fresh one if it can't be squeezed any further
  remember(); let b = active(), next = put(b.pieces, piece);
  if (lookOf(next) == null) { b = S.boxes.find((x) => !x.pieces.length) ?? newBox(); if (!S.boxes.includes(b)) S.boxes.push(b); next = put(b.pieces, piece); }
  b.pieces = next; S.active = b.id; const p = next.find((q) => piece.a >= q.a && piece.a < q.b); S.sel = { pid: p.id, at: midOf(p) }; touch(b); render(); reveal(b);
}
function takeOut(pid) { const b = S.boxes.find((x) => x.pieces.some((p) => p.id === pid)); if (!b) return; remember(); b.pieces = b.pieces.filter((p) => p.id !== pid); S.sel = null; touch(b); render(); }
const midOf = (p) => { const m = Math.round((p.a + p.b) / 2); return m > p.a && m < p.b ? m : (p.a + p.b) / 2; };
const reveal = (b) => requestAnimationFrame(() => b.el?.scrollIntoView({ block: "nearest", inline: "nearest" }));

// ---- layout of the table
let U = 400, rowH = 88; // U: px for one box
const GAP = 4;
function layoutWall() {
  const W = innerWidth - 40, rows = 3; rowH = innerHeight > 1000 ? 112 : 88;
  const place = (u) => { let x = 0, r = 0; const out = []; for (const m of kit.moments) { const w = Math.max(10, widthOf(m.a, m.b) * u); if (x && x + w > W) { x = 0; r++; } out.push({ x, r, w }); x += w + GAP; } return r < rows && out.every((o) => o.w <= W) ? out : null; };
  let lo = 100, hi = 1000; for (let i = 0; i < 30; i++) { const mid = (lo + hi) / 2; place(mid) ? (lo = mid) : (hi = mid); }
  U = Math.floor(Math.min(lo, (W - 118) / 3 - 34)); // three boxes and a free spot side by side
   const at = place(U);
  const wall = $("#wall"); wall.replaceChildren(); wall.style.height = (at.at(-1).r + 1) * (rowH + 6) - 6 + "px";
  kit.moments.forEach((m, i) => {
    const e = el("div", "mo" + (quiet[i] ? " quiet" : "")); e.dataset.m = i; e.tabIndex = 0; e.setAttribute("role", "button"); e.setAttribute("aria-label", m.name);
    Object.assign(e.style, { left: at[i].x + "px", top: at[i].r * (rowH + 6) + "px", width: at[i].w + "px", height: rowH + "px" });
    skin(e, m.a, m.b, at[i].w, rowH, m.name); e.append(el("div", "holes"), el("div", "at")); wall.append(e);
  });
}
/** Pictures and the strip of seconds. A second is as wide as the room it takes. */
function skin(e, a, b, w, h, name) {
  const n = clamp(Math.round(w / (h * 1.45)), 1, 14), film = el("div", "film");
  for (let i = 0; i < n; i++) { const im = new Image(); im.decoding = "sync"; im.draggable = false; im.alt = ""; im.src = kit.thumb(timeAt(a, b, (i + 0.5) / n)); film.append(im); }
  const strip = el("div", "secs"); for (let i = Math.floor(a); i < b - 0.01; i++) { const t = el("i"); t.style.flexGrow = Math.max(1e-4, widthOf(Math.max(a, i), Math.min(b, i + 1))) * 1000; t.style.background = heat(kit.busy[i] ?? 0); strip.append(t); }
  for (const c of [".film", ".secs", ".lbl", ".len"]) e.querySelector(c)?.remove();
  e.prepend(film, strip, el("div", "lbl", name), el("div", "len", secs(b - a)));
}

// ---- boxes
function spread(ps, room) { // widths: at rest while there is room, pressed together once there isn't
  const joined = ps.map((p, i) => i > 0 && Math.abs(ps[i - 1].b - p.a) < EPS && !!ps[i - 1].fold === !!p.fold);
  const gaps = joined.reduce((s, j, i) => s + (i && !j ? 8 : 0), 0), nat = ps.map((p) => Math.max(8, (widthOf(p.a, p.b) / (p.fold ? FOLD : 1)) * room));
  const small = nat.map((w) => w <= 8), fixed = nat.reduce((s, w, i) => s + (small[i] ? w : 0), 0), flex = nat.reduce((s, w, i) => s + (small[i] ? 0 : w), 0);
  const k = Math.min(1, (room - gaps - fixed) / (flex || 1)); let x = 0;
  return ps.map((p, i) => { if (i && !joined[i]) x += 8; const w = nat[i] * (small[i] ? 1 : k), o = { x, w, nat: nat[i], jl: joined[i], jr: !!joined[i + 1] }; x += w; return o; });
}
function fillTray(tray, ps, room, h, held) {
  const pos = spread(ps, room), keep = new Set();
  ps.forEach((p, i) => {
    let e = tray.querySelector(`[data-p="${p.id}"]`); const o = pos[i];
    if (!e) { e = el("div", "pc"); e.dataset.p = p.id; e.append(el("div", "cut"), el("div", "edge l"), el("div", "edge r")); e.style.left = o.x + "px"; e.style.width = "0px"; tray.append(e); e.offsetWidth; }
    keep.add(e); e.classList.remove("gone");
    const sig = [Math.floor(p.a), Math.floor(p.b), p.fold, Math.round(o.nat / 40), h].join();
    if (e.dataset.sig !== sig) { e.dataset.sig = sig; skin(e, p.a, p.b, o.nat, h, momentAt((p.a + p.b) / 2).name); }
    e.querySelector(".len").textContent = secs(p.b - p.a) + (p.fold ? " at 4x" : "");
    e.style.left = o.x + "px"; e.style.width = o.w + "px";
    e.classList.toggle("jl", o.jl); e.classList.toggle("jr", o.jr); e.classList.toggle("fold", !!p.fold);
    e.classList.toggle("held", held === p.id); e.classList.toggle("sel", S.sel?.pid === p.id && !held);
    if (S.sel?.pid === p.id) e.querySelector(".cut").style.left = `calc(${xAt(p.a, p.b, clamp(S.sel.at, p.a, p.b)) * 100}% - 1px)`;
  });
  for (const e of [...tray.children]) if (!keep.has(e) && e.classList.contains("pc")) e.remove();
}
function makeBox(b) {
  const e = (b.el = el("article", "box")); e.dataset.b = b.id; e.style.width = U + 20 + "px";
  e.innerHTML = `<div class="hd"><b></b><span></span><button class="play">Play</button><button class="empty">Remove</button></div>
    <div class="pic"><div class="shot one"><b></b></div><div class="shot two" hidden><b></b></div><div class="hint">Drag or click moments in</div><div class="inset" hidden><video muted playsinline preload="auto"></video><b></b></div></div>
    <div class="tray"></div><div class="tools"></div><div class="job"><i></i><span></span><button class="stop"></button><button class="save main"></button></div>`;
  return e;
}
/** What each box holds right now, counting a piece that is still in the hand. */
function held(b) {
  const d = S.drag; if (!d) return b.pieces;
  let ps = d.from === b.id ? b.pieces.filter((p) => p.id !== d.piece.id) : b.pieces;
  if (d.over === b.id) ps = put(ps, { ...d.piece, solo: true });
  return ps;
}
function render() {
  const T = $("#table"), room = U;
  if (S.boxes.length > 1 && !S.drag) { const full = S.boxes.filter((b) => b.pieces.length || b.id === S.active); for (const b of S.boxes) if (!full.includes(b)) b.el?.remove(); S.boxes = full.length ? full : [newBox()]; }
  if (!boxOf(S.active)) S.active = S.boxes[0].id;
  let nb = $("#newbox"); if (!nb) { nb = el("button", "", "New box"); nb.id = "newbox"; T.append(nb); }
  nb.hidden = S.boxes.length === 1 && !S.boxes[0].pieces.length && !S.drag;
  S.boxes.forEach((b, i) => {
    if (!b.el) T.insertBefore(makeBox(b), nb);
    const e = b.el, ps = held(b), q = (s) => $(s, e);
    e.classList.toggle("active", b.id === S.active && S.boxes.length > 1); e.classList.toggle("over", S.drag?.over === b.id); e.classList.toggle("full", S.drag?.full === b.id);
    q(".hd b").textContent = "Box " + (i + 1); q(".hd span").textContent = ps.length ? secs(total(ps)) : "";
    q(".play").hidden = q(".empty").hidden = !ps.length; q(".hint").hidden = ps.length > 0;
    fillTray(q(".tray"), ps, room, 84, S.drag?.over === b.id ? S.drag.piece.id : null);
    if (ps.length) {
      const inside = b.sec != null && ps.some((p) => b.sec + 0.5 >= p.a && b.sec + 0.5 < p.b);
      if (!inside) b.sec = worstOf(ps);
    } else b.sec = null;
    tools(b, ps); job(b, ps);
  });
  for (const e of T.querySelectorAll(".box")) if (!S.boxes.some((b) => b.el === e)) e.remove();
  document.querySelectorAll(".mo").forEach((e) => {
    const m = kit.moments[e.dataset.m], h = $(".holes", e), used = []; let html = "";
    S.boxes.forEach((b, i) => { for (const p of held(b)) { const a = Math.max(p.a, m.a), z = Math.min(p.b, m.b); if (z - a > 0.02) html += `<div class="hole" style="left:${xAt(m.a, m.b, a) * 100}%;width:${(xAt(m.a, m.b, z) - xAt(m.a, m.b, a)) * 100}%">${i + 1}</div>`; if (z - a > 0.02) used.push([a, z]); } });
    let from = m.a; if (used.length) for (const [a, z] of [...used.sort((x, y) => x[0] - y[0]), [m.b, m.b]]) { // what is left of a moment says its own length
      if (a - from > 0.2) html += `<div class="bit" style="left:${xAt(m.a, m.b, from) * 100}%;width:${(xAt(m.a, m.b, a) - xAt(m.a, m.b, from)) * 100}%"><div class="len">${secs(a - from)}</div></div>`; from = Math.max(from, z); }
    e.classList.toggle("part", used.length > 0);
    if (h.dataset.html !== html) { h.innerHTML = html; h.dataset.html = html; }
    e.classList.toggle("must", S.packing && S.must.has(m.id));
  });
  document.body.classList.toggle("picking", S.packing); $("#table").hidden = S.packing; $("#pack").hidden = !S.packing;
}
function tools(b, ps) {
  const e = $(".tools", b.el), p = !S.drag && ps.find((x) => x.id === S.sel?.pid), key = p ? [p.id, p.fold, S.sel.at.toFixed(1)].join() : ""; if (e.dataset.key === key) return; e.dataset.key = key;
  e.innerHTML = p ? `<button data-do="split">Split at ${mmss(S.sel.at)}</button><button data-do="fold">${p.fold ? "Unfold" : "Fold to 4x"}</button><button data-do="out">Take out</button>` : "";
}
function job(b, ps) {
  const e = b.el, q = (s) => $(s, e), J = q(".job"); J.style.visibility = ps.length ? "" : "hidden"; if (!ps.length) return;
  const pl = planOf(ps), j = !S.drag && b.job, st = j ? j.stage : "drafting", one = q(".one"), two = q(".two");
  const split = st === "draft" && pl.waitShows && !j.stopped;
  two.hidden = !split;
  const real = st !== "drafting" && realFor(ps);
  if (real) { shootReal(one, real, st === "draft" ? "draft" : "final"); if (split) shootReal(two, real, "final"); }
  else { shoot(one, b.sec, st === "draft" ? pl.draftLook : pl.finalLook); if (split) shoot(two, b.sec, pl.finalLook); }
  const left = j ? pl.finalSec - j.t : pl.finalSec, say = (n, t) => { if (n.textContent !== t) n.textContent = t; };
  say($("b", one), split ? "Draft" : st === "better" ? "Better, worst moment" : st === "draft" ? "Draft, worst moment" : "Worst moment"); say($("b", two), `Better, in ${wait(left)}`);
  say(q(".job span"), st === "drafting" ? `Draft in ${wait(j ? pl.draftSec - j.t : pl.draftSec)}` : st === "better" ? "Better is ready" : j.stopped ? "Stopped" : pl.waitShows ? "Draft is ready" : pl.unsure ? `Better in ${wait(left)}` : "Waiting won't look better");
  const stop = q(".stop"), save = q(".save"); stop.hidden = st !== "draft"; say(stop, j?.stopped ? "Make better" : "Stop");
  say(save, st === "better" ? "Save better version" : "Save draft"); save.disabled = st === "drafting"; save.classList.toggle("off", st !== "drafting" && !realFor(ps));
  q(".job i").style.width = st === "better" || !j ? "0" : 100 * Math.min(1, st === "drafting" ? j.t / pl.draftSec : j.t / pl.finalSec) + "%";
}
/** The two cuts that were really encoded. */
function realFor(ps) {
  if (!ps.length || ps.some((p, i) => p.fold || (i && Math.abs(ps[i - 1].b - p.a) > EPS))) return null;
  return kit.realCuts.find((r) => Math.abs(r.s - ps[0].a) <= 1.01 && Math.abs(r.e - ps.at(-1).b) <= 1.01) ?? null;
}
let last = performance.now();
setInterval(() => { // drafts start by themselves once a box has been left alone for a moment
  const n = performance.now(), dt = (n - last) / 1000; last = n; if (S.drag) return;
  for (const b of S.boxes) {
    if (!b.pieces.length || !b.el) continue;
    if (!b.job) { if (n - b.changed < 700) continue; const w = worstOf(b.pieces); warm(w); b.sec = w; b.job = { t: 0, stage: "drafting" }; }
    const j = b.job, pl = planOf(b.pieces); if (j.stage === "better") continue;
    if (!j.stopped) j.t += dt * S.speed; j.stage = j.t < pl.draftSec ? "drafting" : j.t < pl.finalSec ? "draft" : "better"; job(b, b.pieces);
  }
}, 100);
function save(b) {
  const r = realFor(b.pieces), kind = b.job.stage === "better" ? "final" : "draft";
  if (!r) return toast("This is a sketch: only 0:00 to 0:50 and 1:12 to 1:35 can really be saved");
  const a = el("a"); a.href = r[kind].file; a.download = `clip-${mmss(r.s).replace(":", "m")}-${kind === "final" ? "better" : "draft"}.${r[kind].file.split(".").pop()}`; a.click(); toast(kind === "final" ? "Better one saved" : "Draft saved");
}
let toastT; function toast(t) { const e = $("#toast"); e.textContent = t; e.classList.add("on"); clearTimeout(toastT); toastT = setTimeout(() => e.classList.remove("on"), 3200); }

// ---- looking at moments: the pointer scrubs, resting plays
const peek = $("#peek"), pv = $("video", peek); pv.src = kit.video; let restT, peekOff = null;
const seek = (v, t) => { v._want = t; if (!v.seeking) { v._want = null; v.currentTime = t; } if (!v._on) { v._on = 1; v.addEventListener("seeked", () => { if (v._want != null) { const w = v._want; v._want = null; v.currentTime = w; } }); } };
function hidePeek() { peek.hidden = true; pv.pause(); clearTimeout(restT); }
function showPeek(m, t, r) {
  if (peekOff === m.id) return; peekOff = null; peek.hidden = false;
  peek.style.left = clamp(r.left + r.width / 2 - 242, 20, innerWidth - 504) + "px"; peek.style.top = $("#wall").getBoundingClientRect().bottom + 10 + "px";
  pv.pause(); seek(pv, t); $("b", peek).textContent = `${m.name}, ${mmss(t)}`; clearTimeout(restT);
  restT = setTimeout(() => { pv.play().catch(() => {}); }, 350); peek._m = m;
}
pv.addEventListener("timeupdate", () => { if (peek.hidden || pv.paused) return; const m = peek._m; if (pv.currentTime >= m.b) pv.currentTime = m.a; $("b", peek).textContent = `${m.name}, ${mmss(pv.currentTime)}`; const a = $(`.mo[data-m="${m.id}"] .at`); a.style.left = xAt(m.a, m.b, clamp(pv.currentTime, m.a, m.b)) * 100 + "%"; });
const wall = $("#wall");
wall.addEventListener("pointermove", (ev) => {
  if (S.drag || ev.buttons) return; const e = ev.target.closest(".mo"); if (!e) return hidePeek();
  const m = kit.moments[e.dataset.m], r = e.getBoundingClientRect(), f = (ev.clientX - r.left) / r.width, t = timeAt(m.a, m.b, f); $(".at", e).style.left = f * 100 + "%"; showPeek(m, t, r);
});
wall.addEventListener("pointerleave", () => { peekOff = null; hidePeek(); });
wall.addEventListener("pointerover", (ev) => { const e = ev.target.closest(".mo"); if (e) warm(kit.worst([kit.moments[e.dataset.m].a, kit.moments[e.dataset.m].b], 3) ?? 0); });
function inset(b, t) { const i = $(".inset", b.el), v = $("video", i); if (t == null) { i.hidden = true; return; } if (!v.src) v.src = kit.video; i.hidden = false; seek(v, clamp(t, 0, END)); $("b", i).textContent = mmss(t) + "." + Math.floor((t % 1) * 10); }

// ---- hands
const ghost = $("#ghost");
const pieceOf = (pid) => { for (const b of S.boxes) { const p = b.pieces.find((x) => x.id === pid); if (p) return { b, p }; } };
function follow(down, move, up) {
  const mv = (e) => move(e), done = (e) => { removeEventListener("pointermove", mv); removeEventListener("pointerup", done); removeEventListener("pointercancel", done); up(e, e.type === "pointercancel"); };
  addEventListener("pointermove", mv); addEventListener("pointerup", done); addEventListener("pointercancel", done);
}
function hold(ev, piece, from, tap) {
  const x0 = ev.clientX, y0 = ev.clientY, before = snap(); let on = false, cancelled = false;
  const move = (e) => {
    if (!on) {
      if (Math.hypot(e.clientX - x0, e.clientY - y0) < 5) return;
      on = true; hidePeek(); S.boxes.forEach((b) => b.el && inset(b, null)); S.sel = null; S.drag = { piece, from, over: from, full: null }; document.body.classList.add("dragging");
      const w = clamp((widthOf(piece.a, piece.b) / (piece.fold ? FOLD : 1)) * U, 24, 520); ghost.replaceChildren(); skin(ghost, piece.a, piece.b, w, 84, momentAt((piece.a + piece.b) / 2).name); ghost.style.width = w + "px"; ghost.style.height = "84px"; ghost._w = w;
      warm(kit.worst([piece.a, piece.b], 3) ?? Math.floor(piece.a));
    }
    const d = S.drag, under = document.elementFromPoint(e.clientX, e.clientY), id = +(under?.closest(".box")?.dataset.b ?? 0); d.fresh = !!under?.closest("#newbox");
    let over = id || null, full = null;
    if (over) { const b = boxOf(over), rest = b.pieces.filter((p) => p.id !== piece.id); if (lookOf(put(rest, { ...piece, solo: true })) == null) { full = over; over = null; } }
    ghost.hidden = !!over; ghost.style.left = e.clientX - ghost._w / 2 + "px"; ghost.style.top = e.clientY - 42 + "px";
    const changed = d.over !== over || d.full !== full || !d.drawn; Object.assign(d, { over, full, drawn: true });
    if (changed) render(); $("#newbox").classList.toggle("over", d.fresh);
  };
  follow(ev, move, (e, cancel) => {
    if (!on) return tap(e); const d = S.drag; S.drag = null; ghost.hidden = true; document.body.classList.remove("dragging"); $("#newbox").classList.remove("over");
    if (cancel || cancelled) return render();
    let to = d.over; const src = from && boxOf(from); piece = { ...piece, hand: true };
    if (to === from && to) { S.sel = { pid: piece.id, at: midOf(piece) }; return render(); }
    if (d.fresh || d.full) { const b = newBox(); S.boxes.push(b); to = b.id; }
    if (!to && !from) return render();
    remember(before);
    if (src) { src.pieces = src.pieces.filter((p) => p.id !== piece.id); touch(src); }
    if (to) { const b = boxOf(to); b.pieces = put(b.pieces, piece); S.active = to; const p = b.pieces.find((q) => piece.a >= q.a && piece.a < q.b); S.sel = p && { pid: p.id, at: midOf(p) }; touch(b); reveal(b); }
    render();
  });
}
wall.addEventListener("pointerdown", (ev) => {
  const e = ev.target.closest(".mo"); if (!e || ev.button) return; ev.preventDefault();
  const m = kit.moments[e.dataset.m], r = e.getBoundingClientRect(), t = timeAt(m.a, m.b, (ev.clientX - r.left) / r.width); pressMoment(m, Math.min(t, m.b - 0.01), ev);
});
function pressMoment(m, t, ev) {
  if (S.packing) { S.must.has(m.id) ? S.must.delete(m.id) : S.must.add(m.id); render(); return drawPack(); }
  const o = ownerAt(t), tap = () => { peekOff = m.id; hidePeek(); o ? takeOut(o.p.id) : addPiece(piece); };
  const piece = o ? o.p : { id: uid++, ...freeBit(m, t), hand: true };
  ev ? hold(ev, piece, o ? o.b.id : null, tap) : tap();
}
wall.addEventListener("keydown", (e) => { const mo = e.target.closest(".mo"); if (mo && e.key === "Enter") pressMoment(kit.moments[mo.dataset.m], kit.moments[mo.dataset.m].a + 0.01); });

const table = $("#table");
table.addEventListener("pointerdown", (ev) => {
  if (ev.button) return; const be = ev.target.closest(".box"); if (!be) return; const b = boxOf(+be.dataset.b);
  if (ev.target.closest("button")) return;
  if (S.active !== b.id) { S.active = b.id; render(); }
  const pe = ev.target.closest(".pc"); if (!pe) { if (S.sel) { S.sel = null; render(); } return; }
  ev.preventDefault(); const p = b.pieces.find((x) => x.id === +pe.dataset.p), edge = ev.target.closest(".edge");
  if (edge) return trim(ev, b, p, edge);
  hold(ev, p, b.id, (e) => { const r = pe.getBoundingClientRect(); S.sel = { pid: p.id, at: cutAt(p, (e.clientX - r.left) / r.width) }; render(); });
});
function cutAt(p, f) { const t = timeAt(p.a, p.b, f), s = Math.round(t); return s > p.a + 0.2 && s < p.b - 0.2 ? s : clamp(t, p.a + (p.b - p.a) * 0.1, p.b - (p.b - p.a) * 0.1); }
function trim(ev, b, p, edge) {
  const left = edge.classList.contains("l"), before = snap(), x0 = ev.clientX, t0 = left ? p.a : p.b, i = b.pieces.indexOf(p), lo = left ? b.pieces[i - 1]?.b ?? 0 : p.a + 0.5, hi = left ? p.b - 0.5 : b.pieces[i + 1]?.a ?? END;
  const pxPerSec = edge.parentElement.getBoundingClientRect().width / (p.b - p.a); let moved = false; edge.classList.add("on"); document.body.classList.add("trimming");
  follow(ev, (e) => {
    let t = t0 + (e.clientX - x0) / Math.max(4, pxPerSec); const s = Math.round(t); if (Math.abs(t - s) < 0.22) t = s; t = clamp(t, Math.min(lo, hi), Math.max(lo, hi));
    const was = left ? p.a : p.b; if (t === was) return; if (!moved) { moved = true; remember(before); }
    if (left) p.a = t; else p.b = t; if (lookOf(b.pieces) == null) { if (left) p.a = was; else p.b = was; return; }
    p.hand = true; S.sel = { pid: p.id, at: midOf(p) }; touch(b); render(); inset(b, left ? t : t - 0.03);
  }, () => { edge.classList.remove("on"); document.body.classList.remove("trimming"); inset(b, null); if (!moved) S.sel = { pid: p.id, at: midOf(p) }; render(); });
}
table.addEventListener("pointermove", (ev) => {
  if (S.drag || ev.buttons) return; const pe = ev.target.closest(".pc");
  for (const b of S.boxes) if (!b.el.contains(pe)) inset(b, null);
  if (!pe) return; const { b, p } = pieceOf(+pe.dataset.p), r = pe.getBoundingClientRect(); inset(b, timeAt(p.a, p.b, (ev.clientX - r.left) / r.width));
});
table.addEventListener("pointerleave", () => { if (!document.body.classList.contains("trimming")) S.boxes.forEach((b) => b.el && inset(b, null)); });
function act(what) {
  const f = S.sel && pieceOf(S.sel.pid); if (!f) return; const { b, p } = f;
  if (what === "out") return takeOut(p.id);
  if (what === "fold") { remember(); p.fold = !p.fold; p.hand = true; if (lookOf(b.pieces) == null) { p.fold = true; undo.pop(); return toast("No room to unfold it here"); } }
  if (what === "split") { const t = S.sel.at; if (t - p.a < 0.2 || p.b - t < 0.2) return; remember(); const q = { ...p, id: uid++, a: t, hand: true, cutBy: 1 }; p.b = t; p.cutBy = 1; p.hand = true; b.pieces.push(q); sort(b.pieces); S.sel = { pid: q.id, at: midOf(q) }; }
  touch(b); render();
}
table.addEventListener("click", (ev) => {
  const t = ev.target.closest("button"); if (!t) return;
  if (t.id === "newbox") { const b = S.boxes.find((x) => !x.pieces.length) ?? newBox(); if (!S.boxes.includes(b)) S.boxes.push(b); S.active = b.id; S.sel = null; render(); return reveal(b); }
  const b = boxOf(+t.closest(".box").dataset.b);
  if (t.dataset.do) return act(t.dataset.do);
  if (t.matches(".play")) return play(b);
  if (t.matches(".empty")) { remember(); b.pieces = []; touch(b); S.sel = null; if (S.boxes.length > 1 && S.active === b.id) S.active = S.boxes.find((x) => x !== b).id; return render(); }
  if (t.matches(".stop")) { b.job.stopped = !b.job.stopped; return job(b, b.pieces); }
  if (t.matches(".save")) save(b);
});

// ---- pack it for me
function solve(lv) {
  const boxes = S.boxes.map((b) => ({ id: b.id, pieces: b.pieces.filter((p) => p.hand).map((p) => ({ ...p })) })).filter((b) => b.pieces.length);
  const taken = (a, b) => boxes.some((x) => x.pieces.some((p) => p.a < b - 0.05 && p.b > a + 0.05)), fits = (x, p) => need([...x.pieces, p], lv) <= 1;
  const bits = [];
  for (const m of kit.moments.filter((x) => S.must.has(x.id))) {
    let free = [[m.a, m.b]]; for (const x of boxes) for (const q of x.pieces) free = free.flatMap(([a, b]) => (q.b <= a || q.a >= b ? [[a, b]] : [[a, q.a], [q.b, b]].filter(([s, t]) => t - s > 0.3)));
    for (const [a, b] of free) { // too big for one box at this look: cut it in even parts
      let k = Math.max(1, Math.ceil(need([{ a, b }], lv))), parts;
      for (;; k++) { const at = Array.from({ length: k + 1 }, (_, i) => (i === 0 ? a : i === k ? b : Math.round(timeAt(a, b, i / k)))); parts = at.slice(1).map((t, i) => ({ a: at[i], b: t })); if (k > 12 || parts.every((p) => need([p], lv) <= 1)) break; }
      bits.push(...parts.filter((p) => p.b > p.a));
    }
  }
  const dist = (x, p) => Math.min(...x.pieces.map((q) => Math.max(q.a - p.b, p.a - q.b, 0)));
  for (const p of bits) { const x = boxes.filter((y) => fits(y, p)).sort((y, z) => dist(y, p) - dist(z, p))[0]; if (x) x.pieces.push({ ...p }); else boxes.push({ id: 0, pieces: [{ ...p }] }); }
  for (const x of boxes) sort(x.pieces);
  // leftover room: first what lies between two pieces, then the lead-in; quiet stretches go in folded
  const tryIn = (x, m) => { if (!m || taken(m.a, m.b)) return; const p = { a: m.a, b: m.b, ...(quiet[m.id] && m.b - m.a > 3 ? { fold: true } : {}) }; if (fits(x, p)) { x.pieces.push(p); sort(x.pieces); } };
  for (const x of boxes) { const a = x.pieces[0].a, b = x.pieces.at(-1).b; for (const m of kit.moments) if (m.a >= a && m.b <= b) tryIn(x, m); tryIn(x, kit.moments.find((m) => Math.abs(m.b - x.pieces[0].a) < EPS)); }
  return boxes.sort((x, y) => x.pieces[0].a - y.pieces[0].a);
}
function drawPack() {
  const e = $("#pack"), any = S.must.size > 0;
  if (!e.children.length) { e.innerHTML = `<div class="phead"><span></span><button>Cancel</button></div><div class="cards"></div>`; $("button", e).onclick = () => { S.packing = false; render(); };
    for (let l = 0; l < 4; l++) { const c = el("button", "card", `<div class="shot"></div><p></p>`); c.dataset.l = l; c.onclick = () => packNow(l); $(".cards", e).append(c); } }
  $(".phead span", e).textContent = any ? "Which one is good enough?" : "Click the moments you must have";
  const r = kit.moments.filter((m) => (any ? S.must.has(m.id) : !quiet[m.id])).map((m) => [m.a, m.b]), sec = kit.worst(r, 3) ?? Math.floor(r[0][0]);
  for (const c of e.querySelectorAll(".card")) { const l = +c.dataset.l; c.disabled = !any; shoot($(".shot", c), sec, l); const n = any ? solve(l).length : 0; $("p", c).textContent = any ? `${n} box${n > 1 ? "es" : ""}` : "\u00a0"; }
}
function packNow(l) {
  remember(); const plan = solve(l);
  S.boxes = plan.map((x) => { const b = boxOf(x.id) ?? newBox(), ps = x.pieces.map((p) => ({ id: uid++, ...p })); if (JSON.stringify(ps) !== JSON.stringify(b.pieces)) touch(b); b.pieces = ps; return b; });
  S.active = S.boxes[0].id; S.sel = null; S.packing = false; render(); const nb = $("#newbox"); for (const b of S.boxes) $("#table").insertBefore(b.el, nb);
}
$("#packBtn").onclick = () => { hidePeek(); S.packing = !S.packing; S.sel = null; render(); if (S.packing) drawPack(); };
$("#undo").onclick = goBack;

// ---- playing a box as the file would look
const player = $("#player"), vid = $(".screen video", player), sound = el("video"); let PL = null; sound.preload = "auto"; sound.src = kit.video;
function play(b) {
  hidePeek(); const pl = planOf(b.pieces), st = b.job?.stage; PL = { ps: b.pieces, i: 0, pl, on: true, look: null }; player.hidden = false;
  const which = $(".which", player); which.innerHTML = Math.round(pl.draftLook) !== Math.round(pl.finalLook) ? `<button data-w="draft">Draft</button><button data-w="better">Better</button>` : ""; PL.which = "better";
  const strip = $(".strip", player); strip.innerHTML = ""; fillTray(strip, PL.ps, strip.clientWidth, 56); strip.append(el("div", "head")); setLook("better", PL.ps[0].a); requestAnimationFrame(tick);
}
async function setLook(w, t) {
  PL.which = w; const src = kit.lookVideo(w === "draft" ? PL.pl.draftLook : PL.pl.finalLook);
  if (vid.src !== src) { vid.src = src; await new Promise((r) => vid.addEventListener("loadedmetadata", r, { once: true })); if (!PL) return; }
  go(t); for (const b of player.querySelectorAll("[data-w]")) b.classList.toggle("on", b.dataset.w === w);
}
function go(t) { const i = PL.ps.findIndex((p) => t >= p.a - 1e-3 && t < p.b); PL.i = Math.max(0, i); vid.currentTime = sound.currentTime = t; run(); }
function run() { const p = PL.ps[PL.i]; vid.playbackRate = sound.playbackRate = p.fold ? FOLD : 1; if (PL.on) { vid.play().catch(() => {}); sound.play().catch(() => {}); } else { vid.pause(); sound.pause(); } $(".pp", player).textContent = PL.on ? "Pause" : "Play"; }
function tick() {
  if (!PL) return; const { ps } = PL, p = ps[PL.i], t = vid.currentTime;
  if (!vid.seeking && t >= p.b - 0.02) { const n = PL.i + 1 < ps.length ? PL.i + 1 : 0, q = ps[n], flow = n && Math.abs(q.a - p.b) < EPS; PL.i = n; if (flow) run(); else go(q.a); }
  else if (PL.on && !vid.seeking && !sound.seeking && Math.abs(sound.currentTime - t) > 0.25) sound.currentTime = t;
  const c = ps[PL.i], e = $(`.strip [data-p="${c.id}"]`, player), tt = clamp(vid.currentTime, c.a, c.b); if (e) $(".head", player).style.left = parseFloat(e.style.left) + parseFloat(e.style.width) * xAt(c.a, c.b, tt) + "px";
  $(".time", player).textContent = `${mmss(total(ps.slice(0, PL.i)) + (tt - c.a) / (c.fold ? FOLD : 1))} of ${mmss(total(ps))}`; requestAnimationFrame(tick);
}
function closePlayer() { PL = null; player.hidden = true; vid.pause(); sound.pause(); }
const toggle = () => { PL.on = !PL.on; run(); };
player.addEventListener("click", (e) => {
  if (e.target === player || e.target.closest(".close")) return closePlayer(); if (e.target.closest(".pp") || e.target === vid) return toggle();
  const w = e.target.closest("[data-w]"); if (w) return setLook(w.dataset.w, vid.currentTime);
  const s = e.target.closest(".strip"); if (s) { const pe = e.target.closest(".pc"); if (!pe) return; const p = PL.ps.find((x) => x.id === +pe.dataset.p), r = pe.getBoundingClientRect(); go(timeAt(p.a, p.b - 0.05, (e.clientX - r.left) / r.width)); }
});

addEventListener("click", (e) => { if (e.detail) e.target.closest?.("button")?.blur(); });
addEventListener("keydown", (e) => {
  if (e.key === "Escape") { if (PL) closePlayer(); else if (S.packing) { S.packing = false; render(); } else { S.sel = null; render(); } return; }
  if (e.target.matches?.("button") && (e.key === " " || e.key === "Enter")) return;
  if (PL) { if (e.key === " ") { e.preventDefault(); toggle(); } return; }
  if ((e.ctrlKey || e.metaKey) && e.key === "z") { e.preventDefault(); return goBack(); }
  if (e.ctrlKey || e.metaKey || S.packing) return;
  if (e.key === " " && active().pieces.length) { e.preventDefault(); play(active()); } else if (e.key === "s") act("split"); else if (e.key === "f") act("fold"); else if (e.key === "Delete" || e.key === "Backspace") act("out");
});
$("#sketch").addEventListener("click", (e) => { const x = e.target.dataset.x; if (!x) return; S.speed = +x; for (const b of $("#sketch").querySelectorAll("button")) b.classList.toggle("on", b.dataset.x === x); $("#sketch").firstChild.textContent = `sketch: waits run at ${x}x `; });
let sizeT; addEventListener("resize", () => { clearTimeout(sizeT); sizeT = setTimeout(() => { layoutWall(); for (const b of S.boxes) { b.el?.remove(); b.el = null; } render(); if (S.packing) drawPack(); }, 80); });

layoutWall(); render();
window.__k = { S, U: () => U, NAT, lookOf, need, solve, planOf, spots };
