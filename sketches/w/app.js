import * as kit from "../kit/kit.js";
const $ = (s, r = document) => r.querySelector(s);
const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
const END = 119.5;
const REACH = 2, TAP_MS = 280, TAP_BEFORE = 6, TAP_AFTER = 2, OPEN_FOR = 8; // seconds of recording, except TAP_MS
const mmss = (t) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;
const long = (s) => (s < 59.5 ? `${Math.max(1, Math.round(s))} s` : `${Math.floor(Math.round(s) / 60)} min ${Math.round(s) % 60 ? (Math.round(s) % 60) + " s" : ""}`.trim());
const setText = (e, t) => { if (e.textContent !== t) e.textContent = t; };

/* ---------- pictures ---------- */
const load = (() => { const m = new Map(); return (url) => { if (!m.has(url)) { const i = new Image(); i.src = url; m.set(url, i.decode().then(() => i)); } return m.get(url); }; })();
// Where in a second's picture the damage is biggest: recording against the roughest look, both real.
const spotCache = new Map();
function spot(sec) {
  if (!spotCache.has(sec)) spotCache.set(sec, (async () => {
    const [a, b] = await Promise.all([load(kit.still(sec, null)), load(kit.still(sec, 4))]);
    const W = 160, H = 90, px = (i) => { const c = el("canvas", { width: W, height: H }), g = c.getContext("2d", { willReadFrequently: true }); g.drawImage(i, 0, 0, W, H); return g.getImageData(0, 0, W, H).data; };
    const p = px(a), q = px(b), w = 48, h = 26; let best = -1, at = [640, 360];
    for (let y = 4; y + h <= 74; y += 3) for (let x = 4; x + w <= W - 4; x += 4) {
      let s = 0; for (let j = y; j < y + h; j += 2) for (let i = x; i < x + w; i += 2) { const k = (j * W + i) * 4; s += Math.abs(p[k] - q[k]) + Math.abs(p[k + 1] - q[k + 1]) + Math.abs(p[k + 2] - q[k + 2]); }
      if (s > best) { best = s; at = [(x + w / 2) * 8, (y + h / 2) * 8]; }
    }
    return at;
  })());
  return spotCache.get(sec);
}
// A 1:1 window onto one second at one look. Swaps only once the new picture is decoded.
function crop() {
  const box = el("div", { className: "crop" }); let key = "", at = [640, 360];
  const place = () => { const i = box.firstChild; if (!i) return; const w = box.clientWidth, h = box.clientHeight, k = Math.max(1, w / 1280, h / 720); i.style.width = 1280 * k + "px"; i.style.left = -clamp(at[0] * k - w / 2, 0, 1280 * k - w) + "px"; i.style.top = -clamp(at[1] * k - h / 2, 0, 720 * k - h) + "px"; };
  new ResizeObserver(place).observe(box);
  box.show = async (sec, lk) => {
    const url = kit.still(sec, lk); if (url === key) return; key = url;
    const [img, p] = await Promise.all([load(url), spot(sec)]); if (key !== url) return;
    at = p; box.replaceChildren(el("img", { src: img.src, alt: "", draggable: false })); box.dataset.url = url; place();
  };
  return box;
}
const lookOf = (pieces) => kit.look(pieces) ?? 4;
const fits = (pieces) => kit.look(pieces) != null;

/* ---------- playback: the sound and clock come from the recording, the picture from a real encode ---------- */
const master = $("#master"); master.src = kit.video;
const looks = [0, 1, 2, 3, 4].map((i) => { const v = el("video", { muted: true, preload: "auto", playsInline: true }); $("#looks").append(v); return v; });
// Into memory one after another: five open streams would use up the browser's connections and stall saves and pictures.
(async () => { for (const i of [0, 1, 2, 3, 4]) try { looks[i].src = URL.createObjectURL(await (await fetch(kit.lookVideo(i))).blob()); } catch { /* the recording shows instead */ } })();
let rate = 2, want = 0, shown = -1, armed = null, ahead = null, lead = 0.8;
// Only one look decodes at a time. The next one waits, paused on a frame just ahead (seeks are slow: keyframes are 20 s apart), and takes over when the playhead gets there.
// Until then the last look stays up; with none ready, the recording itself shows.
function arm(level, at) { if (armed && armed.level === level && armed.at === at) return; armed = { level, at }; looks[level].pause(); looks[level].currentTime = at; }
function follow() {
  const t = master.currentTime, going = !master.paused && !master.ended, r = master.playbackRate, near = (v, tol) => !v.seeking && v.readyState >= 2 && Math.abs(v.currentTime - t) < tol;
  looks.forEach((v, i) => { if (!v.paused && (!going || i !== shown)) v.pause(); });
  if (!going) { armed = null; const v = looks[want]; if (Math.abs(v.currentTime - t) > 0.03) { if (!v.seeking && v.readyState) v.currentTime = t; } else if (near(v, 0.05)) shown = want; }
  else if (!master.seeking) {
    if (shown >= 0) { const v = looks[shown], d = v.currentTime - t; if (Math.abs(d) > 0.45) { v.pause(); shown = -1; } else { if (v.paused) v.play().catch(() => {}); v.playbackRate = clamp(r * (1 - d * 1.5), r * 0.6, r * 1.6); } }
    if (armed && t >= armed.at - 0.05 * r) {
      const v = looks[armed.level];
      if (near(v, 0.3)) { v.playbackRate = r; v.play().catch(() => {}); shown = armed.level; lead = 0.8; } else lead = Math.min(4, lead * 2);
      armed = ahead = null;
    }
    const next = ahead && (review || want === shown) ? ahead : want !== shown ? { level: want } : null;
    if (!next) armed = null;
    else if (!armed || armed.level !== next.level || (next.at ?? armed.at) !== armed.at || armed.at > t + 5 * r + (next.at ? 99 : 0)) arm(next.level, Math.min(END, next.at ?? t + lead * r));
  }
  looks.forEach((v, i) => v.classList.toggle("on", i === shown && near(v, 0.5)));
}
const seek = (t) => { master.currentTime = clamp(t, 0, END); };
const play = () => { if (master.currentTime >= END - 0.1) seek(0); $("#bigplay").hidden = true; master.play().catch(() => {}); };
const pause = () => master.pause();
const setRate = (r) => { rate = r; if (!review) master.playbackRate = r; [...$("#speeds").children].forEach((b) => b.classList.toggle("on", +b.dataset.r === r)); };

/* ---------- posts ---------- */
// post: {id, pieces:[[a,b]..], anchor (when you pressed), t (job clock, s), stopped, saved}
let posts = [], nextId = 1, openId = null, openUntil = 0, hold = null, sel = null, jobRate = 10, review = null, view = null;
let history = [];
const byId = (id) => posts.find((p) => p.id === id);
const snap = () => { history.push(JSON.stringify(posts)); if (history.length > 40) history.shift(); };
const sorted = () => posts.sort((p, q) => p.pieces[0][0] - q.pieces[0][0]);
const num = (p) => posts.indexOf(p) + 1;
function merge(pieces) { // time order, overlaps become one piece
  const out = []; for (const [a, b] of pieces.map((p) => [...p]).sort((x, y) => x[0] - y[0])) { const l = out.at(-1); if (l && a <= l[1] + 0.05) l[1] = Math.max(l[1], b); else out.push([a, b]); }
  return out;
}
const openPost = () => (openId != null && byId(openId)) || null;
const recut = (p, pieces) => { p.pieces = merge(pieces); p.t = 0; p.stopped = false; p.saved = null; };
function add(a, b, anchor) {
  a = clamp(a, 0, END - 1); b = clamp(b, a + 1, END); snap();
  let p = openPost();
  if (p && fits(merge([...p.pieces, [a, b]]))) recut(p, [...p.pieces, [a, b]]);
  else { p = { id: nextId++, pieces: [[a, b]], anchor, t: 0, stopped: false, saved: null }; posts.push(p); sorted(); }
  openId = p.id; openUntil = b + OPEN_FOR; draw(); $("#cards").querySelector(`[data-id="${p.id}"]`)?.scrollIntoView({ block: "nearest" });
}
const livePieces = (t = master.currentTime) => { const mine = [hold.a, Math.max(hold.a + 0.5, t)], p = hold.into && byId(hold.into); return merge([...(p ? p.pieces : []), mine]); };
function press() {
  if (hold || review || sel != null) return;
  const t = master.currentTime, wasPaused = master.paused; if (wasPaused) play();
  hold = { at: performance.now(), t, a: Math.max(0, t - REACH), wasPaused, into: openPost()?.id ?? null, live: false };
}
function release() {
  if (!hold) return; const h = hold, t = master.currentTime, quick = performance.now() - h.at < TAP_MS; hold = null; want = 0;
  if (quick && h.wasPaused) return;
  shown = -1; armed = ahead = null;
  if (quick) add(h.t - TAP_BEFORE, h.t + TAP_AFTER, h.t); else add(h.a, t, h.t);
}
const lastTen = () => { if (hold || review || sel != null) return; const t = master.currentTime; if (t > 1) add(t - 10, t, Math.max(0, t - 10) + REACH); };
const closeOpen = () => { openId = null; draw(); };
function join(p) { const q = posts[posts.indexOf(p) - 1]; snap(); recut(q, [...q.pieces, ...p.pieces]); posts = posts.filter((x) => x !== p); if (openId === p.id) openId = q.id; if (sel === p.id) sel = q.id; draw(); }
const canJoin = (p) => { const i = posts.indexOf(p); return i > 0 && fits(merge([...posts[i - 1].pieces, ...p.pieces])); };
function split(p) { snap(); const rest = p.pieces.slice(1); recut(p, [p.pieces[0]]); for (const c of rest) posts.push({ id: nextId++, pieces: [c], anchor: c[0] + REACH, t: 0, stopped: false, saved: null }); openId = null; sorted(); draw(); }
function remove(p) { snap(); posts = posts.filter((x) => x !== p); if (openId === p.id) openId = null; if (sel === p.id) sel = null; draw(); }
function undo() { if (!history.length || hold) return; posts = JSON.parse(history.pop()); openId = null; if (sel != null && !byId(sel)) sel = null; draw(); }

/* ---------- jobs ---------- */
const plan = (p) => { const k = JSON.stringify(p.pieces); if (p.k !== k) { p.k = k; p.plan = kit.plan(p.pieces); } return p.plan; };
const stage = (p) => { const pl = plan(p); return p.t < pl.draftSec ? "drafting" : p.t < pl.finalSec ? "draft" : "better"; };
const isReal = (p) => p.pieces.length === 1 && kit.realCuts.find((r) => Math.abs(r.s - p.pieces[0][0]) <= 1.5 && Math.abs(r.e - p.pieces[0][1]) <= 1.5);
const left = (s) => long(Math.max(1, s));
function saveButton(which, id) {
  const label = which === "draft" ? "Save draft" : "Save better version", b = el("button", { textContent: label });
  b.onclick = (e) => {
    e.stopPropagation(); const p = byId(id), r = isReal(p);
    if (!r) { b.textContent = "Sketch: no real file"; clearTimeout(b.tm); b.tm = setTimeout(() => (b.textContent = label), 2000); return; }
    const f = r[which].file; el("a", { href: f, download: `post-${num(p)}${which === "draft" ? "-draft" : ""}.${f.split(".").pop()}` }).click(); p.saved = which; paint();
  };
  b.paint = () => b.classList.toggle("mock", !isReal(byId(id)));
  return b;
}

/* ---------- rail ---------- */
const cardUis = new Map();
function makeCard(id) {
  const pic = crop(); pic.style.height = "118px";
  const name = el("b"), len = el("span", { className: "dim" }), state = el("span", { className: "dim" }), act = el("span");
  const earlier = el("button", { textContent: "Start 3 s earlier", className: "quiet" }), rm = el("button", { textContent: "Remove", className: "quiet" });
  const root = el("div", { className: "card" }, pic, el("div", { className: "body" }, el("div", { className: "line" }, name, len), el("div", { className: "line act" }, state, act), el("div", { className: "line" }, earlier, el("button", { textContent: "Open", className: "quiet" }), rm)));
  root.dataset.id = id; root.onclick = () => openView(id);
  earlier.onclick = (e) => { e.stopPropagation(); moveStart(byId(id), -3); };
  rm.onclick = (e) => { e.stopPropagation(); remove(byId(id)); };
  let kind = null;
  return { root, paint() {
    const p = byId(id); if (!p) return; const pl = plan(p), st = stage(p);
    setText(name, `Post ${num(p)}`); setText(len, `${mmss(p.pieces[0][0])}, ${long(kit.seconds(p.pieces))}`);
    pic.show(kit.worst(p.pieces), st === "better" ? pl.finalLook : pl.draftLook);
    root.classList.toggle("sel", sel === id); root.classList.toggle("open", openId === id && !hold); earlier.disabled = !canMove(p, -3);
    const k = st === "drafting" ? "" : st === "better" ? "final" : "draft"; if (kind !== k) { kind = k; act.replaceChildren(...(k ? [saveButton(k, id)] : [])); }
    act.firstChild?.paint();
    setText(state, k && p.saved === k ? "Saved" : st === "drafting" ? `Draft in ${left(pl.draftSec - p.t)}` : st === "better" ? "Ready" : p.stopped ? "Draft" : pl.waitShows ? `Better in ${left(pl.finalSec - p.t)}` : "Waiting won't show");
  } };
}
const live = (() => { const pic = crop(); pic.style.height = "180px"; const b = el("b"), s = el("span", { className: "dim" }); const root = el("div", { className: "card live" }, pic, el("div", { className: "body" }, el("div", { className: "line" }, b, s))); return { root, pic, b, s }; })();
function draw() {
  sorted(); for (const id of [...cardUis.keys()]) if (!byId(id)) cardUis.delete(id);
  const kids = [];
  posts.forEach((p, i) => {
    if (!cardUis.has(p.id)) cardUis.set(p.id, makeCard(p.id));
    if (i) kids.push(canJoin(p) ? el("div", { className: "gap" }, el("button", { textContent: "Join", onclick: () => join(p) })) : el("div", { className: "gap none" }));
    kids.push(hold?.live && hold.into === p.id ? live.root : cardUis.get(p.id).root);
  });
  if (hold?.live && !hold.into) { if (kids.length) kids.push(el("div", { className: "gap none" })); kids.push(live.root); }
  $("#cards").replaceChildren(...kids); if (hold?.live) requestAnimationFrame(() => live.root.scrollIntoView({ block: "nearest" }));
  $("#undo").hidden = !history.length; bands(); drawView(); paint();
}
function bands() {
  const w = (t) => (t / END) * 100 + "%", out = [];
  const put = (pieces, n) => pieces.forEach(([a, b]) => { const d = el("div", {}, el("span", { textContent: n })); d.style.left = w(a); d.style.width = w(b - a); out.push(d); });
  posts.forEach((p) => { if (!(hold?.live && hold.into === p.id)) put(p.pieces, num(p)); });
  if (hold?.live) put(livePieces(), ""); $("#bands").replaceChildren(...out);
}
const paint = () => { cardUis.forEach((c) => c.paint()); view?.paint(); };

/* ---------- one post: starts, verdict ---------- */
const starts = (p) => { // same end, three beginnings; anything offered fits
  const [[a, b], ...rest] = p.pieces, tight = clamp(p.anchor - REACH, 0, b - 1), lead = Math.max(0, tight - (TAP_BEFORE - REACH));
  let i = kit.moments.findIndex((m) => tight < m.b); if (i > 0 && lead - kit.moments[i].a < 3) i--;
  let scene = Math.min(kit.moments[i].a, lead); while (scene < lead && !fits([[scene, b], ...rest])) scene += 1;
  const c = [["Tight", tight], ["With lead-in", lead], ["With the scene before", scene]];
  if (scene > kit.moments[i].a + 0.5) c[2][0] = "As early as fits";
  return c.filter(([, s], k) => c.findIndex(([, z]) => Math.abs(z - s) < 1) === k).map(([name, s]) => ({ name, s, pieces: merge([[s, b], ...rest]) })).filter((o) => fits(o.pieces));
};
const withStart = (p, s) => [[s, p.pieces[0][1]], ...p.pieces.slice(1)];
const canMove = (p, d) => { const [a, b] = p.pieces[0], s = Math.max(0, a + d); return Math.abs(s - a) > 0.2 && b - s >= 1 && fits(merge(withStart(p, s))); };
function moveStart(p, d) { if (canMove(p, d)) setStart(p, Math.max(0, p.pieces[0][0] + d)); }
function setStart(p, s) { snap(); recut(p, withStart(p, s)); draw(); }
const canEnd = (p, d) => { const [a, b] = p.pieces.at(-1), e = Math.min(END, b + d); return Math.abs(e - b) > 0.2 && e - a >= 1 && fits([...p.pieces.slice(0, -1), [a, e]]); };
function moveEnd(p, d) { if (!canEnd(p, d)) return; snap(); const l = p.pieces.at(-1); recut(p, [...p.pieces.slice(0, -1), [l[0], Math.min(END, l[1] + d)]]); draw(); }
function openView(id) { if (hold) return; endReview(); pause(); sel = id; draw(); }
function closeView() { sel = null; draw(); }
function drawView() {
  const p = sel != null && byId(sel), root = $("#post"); root.hidden = !p || !!review; if (!p) { view = null; return; }
  if (view?.id !== p.id) view = makeView(p.id, root); view.shape();
}
function makeView(id, root) {
  const btn = (t, f, c = "") => el("button", { textContent: t, onclick: f, className: c }), P = () => byId(id);
  const h = el("h1"), range = el("span", { className: "dim" }), joinB = btn("", () => join(P())), splitB = btn("Split into separate posts", () => split(P()));
  const fan = el("div", { className: "fan" }), tiles = [0, 1, 2].map((k) => { const c = crop(), th = el("img", { alt: "" }), n = el("b"), s = el("span", { className: "dim" }), b = el("button", { className: "opt", onclick: () => setStart(P(), starts(P())[k].s) }, c, el("div", { className: "cap" }, th, el("div", {}, n, s))); fan.append(b); return { b, c, th, n, s }; });
  const sm = btn("1 s earlier", () => moveStart(P(), -1)), sp = btn("1 s later", () => moveStart(P(), 1)), em = btn("1 s earlier", () => moveEnd(P(), -1)), ep = btn("1 s later", () => moveEnd(P(), 1));
  const dPic = crop(), fPic = crop(), dName = el("b"), fName = el("b"), dSave = el("span"), fAct = el("span"), verdict = el("span", { className: "verdict" });
  const stop = btn("Stop", () => { P().stopped = true; paint(); }), again = btn("Make the better version", () => { P().stopped = false; paint(); });
  root.replaceChildren(
    el("header", {}, h, range, el("span", { className: "grow" }), joinB, splitB, btn("Remove", () => remove(P())), btn("Back to watching", closeView)),
    fan,
    el("div", { className: "steps" }, el("span", { className: "pair" }, "Start", sm, sp), el("span", { className: "pair" }, "End", em, ep), el("span", { className: "grow" }), btn("Play post", () => startReview("post")), btn("Cold start", () => startReview("cold"))),
    el("div", { className: "pics" }, el("div", { className: "pic" }, dPic, el("div", { className: "line" }, dName, dSave)), el("div", { className: "pic" }, fPic, el("div", { className: "line" }, fName, fAct))),
    verdict);
  let kd = "", kf = "";
  return { id,
    shape() {
      const p = P(); setText(h, `Post ${num(p)}`); setText(range, p.pieces.map(([a, b]) => `${mmss(a)} to ${mmss(b)}`).join(" + ") + `, ${long(kit.seconds(p.pieces))}`);
      joinB.hidden = !canJoin(p); setText(joinB, `Join with post ${num(p) - 1}`); splitB.hidden = p.pieces.length < 2;
      const o = starts(p), sec = kit.worst(o[0].pieces), base = Math.round(lookOf(o[0].pieces));
      tiles.forEach((t, k) => { const x = o[k]; t.b.hidden = !x; if (!x) return; const lk = lookOf(x.pieces); t.c.show(sec, lk); t.th.src = kit.thumb(x.s); setText(t.n, x.name); setText(t.s, long(kit.seconds(x.pieces)) + (k ? (Math.round(lk) > base ? ", rougher" : ", looks the same") : "")); t.b.classList.toggle("on", Math.abs(x.s - p.pieces[0][0]) < 0.3); });
      sm.disabled = !canMove(p, -1); sp.disabled = !canMove(p, 1); em.disabled = !canEnd(p, -1); ep.disabled = !canEnd(p, 1); kd = kf = "";
    },
    paint() {
      const p = P(); if (!p) return; const pl = plan(p), st = stage(p), sec = kit.worst(p.pieces);
      dPic.show(sec, pl.draftLook); fPic.show(sec, pl.finalLook);
      setText(dName, st === "drafting" ? `Draft in ${left(pl.draftSec - p.t)}` : p.saved === "draft" ? "Draft, saved" : "Draft");
      setText(fName, st === "better" ? (p.saved === "final" ? "Better version, saved" : "Better version") : p.stopped ? "Better version, stopped" : `Better version in ${left(pl.finalSec - p.t)}`);
      const nd = st !== "drafting" ? "s" : "w"; if (nd !== kd) { kd = nd; const b = saveButton("draft", id); b.disabled = nd === "w"; dSave.replaceChildren(b); }
      const nf = st === "better" ? "s" : p.stopped ? "x" : "w"; if (nf !== kf) { kf = nf; fAct.replaceChildren(nf === "s" ? saveButton("final", id) : nf === "x" ? again : stop); }
      const real = !!isReal(p), better = nf === "s" && pl.waitShows;
      dSave.firstChild.paint(); dSave.firstChild.classList.toggle("main", real && nd === "s" && !better); if (nf === "s") { fAct.firstChild.paint(); fAct.firstChild.classList.toggle("main", real && better); }
      setText(verdict, !pl.waitShows ? "Waiting won't show. Post the draft." : st === "better" ? "The better version is ready." : p.stopped ? "Stopped. You have the draft." : `Waiting shows. ${left(pl.finalSec - p.t)} to go.`);
    } };
}

/* ---------- playing a post, and the cold start ---------- */
function startReview(kind) {
  const p = byId(sel); if (!p) return; const list = kind === "cold" ? [[p.pieces[0][0], Math.min(p.pieces[0][1], p.pieces[0][0] + 6)]] : p.pieces;
  review = { kind, list, i: 0, from: kind === "cold" ? Math.max(0, list[0][0] - 5) : list[0][0], look: Math.round(lookOf(p.pieces)), resume: review?.resume ?? master.currentTime, done: false, waiting: performance.now() + 2500 };
  $("#post").hidden = true; $("#after").hidden = true; $("#controls").classList.add("off"); master.playbackRate = 1; pause(); shown = -1; ahead = null; want = review.from < list[0][0] - 0.02 ? 0 : review.look; seek(review.from);
}
function endReview() { if (!review) return; pause(); seek(review.resume); review = null; want = 0; ahead = null; shown = -1; $("#controls").classList.remove("off"); $("#after").hidden = true; $("#tag").hidden = true; $("#screen").classList.remove("outside"); master.playbackRate = rate; }
const backToPost = () => { endReview(); draw(); };
function tickReview() {
  const r = review, t = master.currentTime, [a, b] = r.list[r.i], before = r.i === 0 && t < a - 0.02; if (master.seeking || r.done) return;
  $("#screen").classList.toggle("outside", before); const tag = $("#tag"); tag.hidden = r.kind === "post"; tag.classList.toggle("in", !before); setText(tag, before ? "Not in the post" : "Post starts here");
  if (r.waiting) { if (shown !== want && performance.now() < r.waiting) return; r.waiting = 0; if (before) ahead = { level: r.look, at: a }; play(); }
  want = before ? 0 : r.look;
  if (t >= b || master.ended) { if (r.list[r.i + 1]) seek(r.list[++r.i][0]); else { r.done = true; pause(); reviewDone(); } }
}
function reviewDone() {
  const p = byId(sel), next = starts(p).find((x) => x.s < p.pieces[0][0] - 0.3), k = review.kind, kids = [el("button", { textContent: "Play again", onclick: () => startReview(k) })];
  if (k === "cold" && next) kids.push(el("button", { textContent: `Start ${long(p.pieces[0][0] - next.s)} earlier`, onclick: () => { setStart(p, next.s); startReview("cold"); } }));
  kids.push(el("button", { textContent: "Back to post", className: "main", onclick: backToPost })); $("#after").replaceChildren(...kids); $("#after").hidden = false;
}

/* ---------- controls ---------- */
for (const r of [1, 1.5, 2, 3, 4]) { const b = el("button", { textContent: r + "x", onclick: () => setRate(r) }); b.dataset.r = r; $("#speeds").append(b); }
for (const r of [1, 10, 60]) { const b = el("button", { textContent: r + "x", onclick: () => { jobRate = r; [...$("#rate").children].forEach((x) => x.classList.toggle("on", x === b)); } }); if (r === jobRate) b.className = "on"; $("#rate").append(b); }
setRate(2);
for (let i = 0; i < 17; i++) $("#film").append(el("img", { src: kit.thumb((i + 0.5) * (END / 17)), alt: "", draggable: false }));
const toggle = () => { if (hold) return; review ? backToPost() : master.paused ? play() : pause(); };
$("#bigplay").onclick = $("#play").onclick = toggle; $("#back").onclick = () => { if (!hold && !review) seek(master.currentTime - 5); };
$("#mute").onclick = () => { master.muted = !master.muted; setText($("#mute"), master.muted ? "Unmute" : "Mute"); };
$("#last").onclick = lastTen; $("#fresh").onclick = closeOpen; $("#undo").onclick = undo;
$("#screen").onclick = (e) => { if (e.target.tagName === "VIDEO") toggle(); };
$("#screen").onwheel = (e) => { if (!hold && !review) seek(master.currentTime + Math.sign(e.deltaY)); };
const keep = $("#keep");
keep.onpointerdown = (e) => { if (e.button) return; keep.setPointerCapture(e.pointerId); press(); };
keep.onpointerup = keep.onpointercancel = release; keep.oncontextmenu = (e) => e.preventDefault();
const rib = $("#ribbon"), ribSeek = (e) => { const r = rib.getBoundingClientRect(); seek(((e.clientX - r.left) / r.width) * END); };
rib.onpointerdown = (e) => { if (hold || review) return; rib.setPointerCapture(e.pointerId); $("#bigplay").hidden = true; ribSeek(e); }; rib.onpointermove = (e) => { if (rib.hasPointerCapture(e.pointerId)) ribSeek(e); };
document.addEventListener("click", () => document.activeElement?.blur?.());
addEventListener("keydown", (e) => {
  if (e.code === "Space") { e.preventDefault(); if (e.repeat) return; if (review) backToPost(); else if (sel != null) startReview("post"); else press(); return; }
  if ((e.ctrlKey || e.metaKey) && e.key === "z") { e.preventDefault(); undo(); return; } if (e.ctrlKey || e.metaKey || e.altKey) return;
  const speeds = [1, 1.5, 2, 3, 4], at = speeds.indexOf(rate), k = e.key.toLowerCase();
  if (k === "escape") { if (review) backToPost(); else if (sel != null) closeView(); }
  else if (sel != null) return;
  else if (k === "g") lastTen(); else if (k === "n") closeOpen(); else if (k === "k") toggle();
  else if (k === "l") setRate(speeds[Math.min(4, at + 1)]); else if (k === "j") setRate(speeds[Math.max(0, at - 1)]);
  else if (!hold && k === "arrowleft") seek(master.currentTime - 5); else if (!hold && k === "arrowright") seek(master.currentTime + 5);
});
addEventListener("keyup", (e) => { if (e.code === "Space") { e.preventDefault(); release(); } });
addEventListener("blur", release);

/* ---------- the loop ---------- */
let lastTick = performance.now(), lastPaint = 0;
function tick(now) {
  const dt = clamp((now - lastTick) / 1000, 0, 1); lastTick = now;
  for (const p of posts) { const pl = plan(p); if (p.t < pl.draftSec || !p.stopped) p.t += dt * jobRate; }
  const t = master.currentTime;
  if (!review && t >= END && !master.paused) { release(); pause(); }
  if (openId != null && !hold && (t > openUntil || t < openUntil - OPEN_FOR - 3)) { openId = null; draw(); }
  if (hold) {
    if (!hold.live && now - hold.at >= TAP_MS) { hold.live = true; draw(); }
    if (hold.live) {
      const cut = livePieces();
      if (!fits(cut)) { add(hold.a, t - 0.05, hold.t); openId = null; hold = { ...hold, a: t, t, into: null }; draw(); }
      else {
        const lk = lookOf(cut); want = Math.round(lk);
        if (!ahead && want === shown && want < 4) for (let s = t; s < END; s += 0.1) { const n = kit.look(livePieces(s)); if (n == null) break; if (Math.round(n) > want) { ahead = { level: want + 1, at: s }; break; } }
        live.pic.show(kit.worst(cut), lk); setText(live.b, hold.into ? `Adding to post ${num(byId(hold.into))}` : "Keeping"); setText(live.s, long(kit.seconds(cut))); bands();
      }
    }
  } else if (!review) want = 0;
  if (review) tickReview();
  follow();
  const o = openPost(), held = !!hold; keep.classList.toggle("held", held);
  setText(keep.children[0], held ? "Keeping" : o ? `Hold to add to post ${num(o)}` : "Hold to keep"); setText(keep.children[1], held ? "Let go to stop" : "Tap for a moment that just happened");
  $("#drain").style.width = o && !held ? clamp((openUntil - t) / OPEN_FOR, 0, 1) * 100 + "%" : "0"; $("#fresh").disabled = !o || held; $("#last").disabled = held || !!review;
  setText($("#play"), master.paused ? "Play" : "Pause"); setText($("#clock"), `${mmss(t)} of ${mmss(END)}`); $("#head").style.left = (t / END) * 100 + "%";
  if (now - lastPaint > 150) { lastPaint = now; paint(); }
  requestAnimationFrame(tick);
}
draw(); requestAnimationFrame(tick);
