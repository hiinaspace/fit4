// Draft first, better later. Replays real fit4 encodes of two parts of the recording (../data/enc/index.json):
// a quick draft, short samples encoded the slow way at the draft's roughest spots, then the finished sweep.
// d1 keeps all of it on the part's card and carries on by itself; d2 opens a result screen and asks.
const ENC = await (await fetch("../data/enc/index.json")).json();
const V = document.body.dataset.v;
const el = (html) => { const t = document.createElement("template"); t.innerHTML = html.trim(); return t.content.firstElementChild; };
const mib = (b) => (b / 1048576).toFixed(1) + " MiB";
const mmss = (t) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;
const left = (s) => (s > 90 ? `about ${Math.round(s / 60)} min` : s > 12 ? `about ${Math.ceil(s / 10) * 10} s` : "a few seconds");
const url = (f) => "../data/enc/" + f;

export function initOutput(app) {
  const { st, vid, fmt } = app;
  // Show the spots where waiting changes most first, and say so in words.
  const gain = (x) => x.psnr.after - x.psnr.draft;
  for (const r of ENC) r.spots.sort((a, b) => gain(b) - gain(a));
  const clearer = (r) => r.spots.filter((x) => gain(x) > 0.9);
  const verdict = (p, r) => { const c = clearer(r); return !c.length ? "Waiting won't show." : c.length === r.spots.length ? "Waiting clears up the rough parts." : `Waiting clears up ${c.map((x) => mmss(p.s + x.t)).join(" and ")}. The rest won't show.`; };
  const jobs = new Map(); // part id -> {r, t, stage, spot, stopped, kept}
  let speed = 10;
  const real = (p) => ENC.find((r) => Math.abs(r.s - p.s) < 0.11 && Math.abs(r.e - p.e) < 0.11);
  const job = (p) => { const j = jobs.get(p.id); if (j && real(p) !== j.r) { jobs.delete(p.id); return null; } return j; };
  const ends = (r) => ({ draft: r.draft.sec, samples: r.draft.sec + r.sampleSec, final: r.final.sec });
  const stageOf = (j) => { const e = ends(j.r); return j.t < e.draft ? "drafting" : j.t < e.final ? "draft" : "better"; };

  function start(p) {
    const r = real(p); if (!r) return;
    jobs.set(p.id, { r, t: 0, spot: 0, paused: false, seen: "" });
    st.sel = p.id; app.refresh();
  }
  let last = performance.now();
  setInterval(() => {
    const now = performance.now(), dt = ((now - last) / 1000) * speed; last = now;
    for (const p of st.parts) {
      const j = job(p); if (!j) continue;
      const e = ends(j.r);
      if (!j.paused && j.t < e.final) j.t = Math.min(e.final, j.t + dt);
      // d2 waits for a yes once the draft and its "after" pictures exist
      if (V === "d2" && !j.go && j.t >= e.samples) { j.t = e.samples; }
      const key = [stageOf(j), j.t >= e.samples, j.paused, j.go].join();
      if (key !== j.seen) { const first = !j.shown && stageOf(j) !== "drafting"; if (first) j.shown = true; j.seen = key; app.refresh(); if (V === "d2") { if (first) open(p); else renderResult(); } }
      else tick(p, j);
    }
  }, 200);

  /* ---- pictures ---- */
  // The same crop of the same frame, so only the encode differs.
  function crop(file, spot, w, cls = "") {
    const k = w / spot.w, h = Math.round(spot.h * k);
    return `<div class="shot ${cls}" style="width:${w}px;height:${h}px;background-image:url(${url(file)});background-size:${1920 * k}px auto;background-position:${-spot.x * k}px ${-spot.y * k}px"></div>`;
  }
  function pair(j, w) {
    const e = ends(j.r), s = j.r.spots[j.spot], done = stageOf(j) === "better";
    const right = done ? crop(s.final, s, w) : j.t >= e.samples ? crop(s.after, s, w) : `<div class="shot wait" style="width:${w}px;height:${Math.round((s.h * w) / s.w)}px">trying this spot…</div>`;
    return `<div class="pair"><figure>${crop(s.draft, s, w)}<figcaption>draft</figcaption></figure>
      <figure>${right}<figcaption>${done ? "better version" : "after the wait (preview)"}</figcaption></figure></div>`;
  }

  /* ---- d1: everything on the card ---- */
  function card(p, root) {
    const out = root.querySelector(".out"), j = job(p), r = real(p), look = root.querySelector(".look"), row2 = root.querySelector(".row2");
    look.hidden = row2.hidden = !!j && stageOf(j) !== "drafting" && V === "d1";
    if (!j) {
      out.innerHTML = r ? `<button class="go">Encode</button>` : `<span class="meta">Sketch: only ${ENC.map((x) => `${fmt(x.s)}–${fmt(x.e)}`).join(" and ")} s have real encodes. <a class="reset">Go back to those</a></span>`;
      const go = out.querySelector(".go"); if (go) go.onclick = (ev) => { ev.stopPropagation(); start(p); };
      const rs = out.querySelector(".reset"); if (rs) rs.onclick = (ev) => { ev.stopPropagation(); Object.assign(p, nearest(p)); app.refresh(); };
      return;
    }
    const sg = stageOf(j);
    if (sg === "drafting") out.innerHTML = `<div class="line"><span>Making a draft…</span><span class="eta"></span></div><div class="bar"><i></i></div>`;
    else if (V === "d2") {
      out.innerHTML = `<div class="line"><b>${sg === "better" ? "Better version ready" : j.go ? "Improving" : "Draft ready"}</b><span class="eta"></span><span class="sp"></span><button class="open">Look</button></div>${j.go && sg !== "better" ? '<div class="bar"><i></i></div>' : ""}`;
      out.querySelector(".open").onclick = (ev) => { ev.stopPropagation(); open(p); };
    } else {
      const f = sg === "better" ? j.r.final : j.r.draft, n = j.r.spots.length;
      out.innerHTML = `<div class="line"><b class="t-ok">${sg === "better" ? "Better version ready" : "Draft ready to post"}</b><span class="meta">${mib(f.bytes)}</span><span class="sp"></span><a class="btn save" download href="${url(f.file)}">Save</a></div>
        ${pair(j, 191)}
        <div class="line spots"><button class="pv" title="Another rough spot">‹</button><span class="meta">rough spot ${j.spot + 1} of ${n}, at ${mmss(p.s + j.r.spots[j.spot].t)}</span><button class="nx" title="Another rough spot">›</button></div>
        ${sg !== "better" && j.t >= ends(j.r).samples ? `<div>${verdict(p, j.r)}</div>` : ""}
        ${sg === "better" ? "" : j.paused ? `<div class="line"><span class="meta">Stopped. The draft is yours.</span><span class="sp"></span><button class="cont">Keep improving</button></div>`
          : `<div class="line"><span>Improving</span><span class="eta"></span><span class="sp"></span><button class="stop">Stop here</button></div><div class="bar"><i></i></div>`}`;
      const on = (c, f) => { const b = out.querySelector(c); if (b) b.onclick = (ev) => { ev.stopPropagation(); f(); app.refresh(); }; };
      const step = (d) => () => { j.spot = (j.spot + d + n) % n; app.seek(p.s + j.r.spots[j.spot].t); };
      on(".pv", step(-1)); on(".nx", step(1)); on(".stop", () => (j.paused = true)); on(".cont", () => (j.paused = false));
      out.querySelector(".save").onclick = (ev) => ev.stopPropagation();
    }
    tick(p, j);
  }
  function tick(p, j) {
    const e = ends(j.r), draft = stageOf(j) === "drafting", lo = draft ? 0 : e.draft, hi = draft ? e.draft : e.final;
    for (const root of document.querySelectorAll(`[data-job="${p.id}"]`)) {
      const b = root.querySelector(".bar i"); if (b) b.style.width = (100 * (j.t - lo)) / (hi - lo) + "%";
      const t = root.querySelector(".eta"); if (t) t.textContent = j.t < e.final && (draft || j.go || V === "d1") ? left(hi - j.t) + (draft ? "" : " left") : "";
    }
  }
  const nearest = (p) => { const r = [...ENC].sort((a, b) => Math.abs(a.s - p.s) - Math.abs(b.s - p.s))[0]; return { s: r.s, e: r.e }; };

  /* ---- where the encode is rough, drawn on the part ---- */
  function lane(root) {
    for (const p of st.parts) {
      const box = root.querySelector(`.part[data-id="${p.id}"]`); if (!box) continue;
      let s = box.querySelector(".rough"); const j = job(p);
      if (!j || stageOf(j) === "drafting") { s?.remove(); continue; }
      if (!s) { s = document.createElement("div"); s.className = "rough"; s.title = "How rough each second came out"; box.append(s); }
      s.style.background = strip(stageOf(j) === "better" ? j.r.final : j.r.draft);
    }
  }
  const col = (db) => (db < 25 ? "#ff6b6b" : db < 27 ? "#f4a261" : db < 29 ? "#e9d46b" : "#7bd88f");
  const strip = (f) => `linear-gradient(90deg,${f.persec.map((v, i, a) => `${col(v)} ${(100 * i) / a.length}% ${(100 * (i + 1)) / a.length}%`).join(",")})`;

  /* ---- watch the encode in the main player, in step with the recording ---- */
  const enc = el('<video id="enc" muted playsinline hidden></video>'), sw = el('<div id="which" class="seg" hidden></div>');
  document.getElementById("stage").append(enc, sw);
  let which = "rec";
  const here = () => st.parts.find((p) => vid.currentTime >= p.s - 0.01 && vid.currentTime < p.e && job(p) && stageOf(job(p)) !== "drafting");
  function follow() {
    const p = here(), j = p && job(p);
    sw.hidden = !p || !!document.querySelector("#result.open");
    if (!p) { enc.hidden = true; enc.pause(); return; }
    const opts = [["rec", "Recording"], ["draft", "Draft"], ...(stageOf(j) === "better" ? [["final", "Better"]] : [])];
    if (!opts.some((o) => o[0] === which)) which = "rec";
    const key = opts.map((o) => o[0]).join() + which;
    if (sw.dataset.k !== key) { sw.dataset.k = key; sw.innerHTML = ""; for (const [k, n] of opts) { const b = el(`<button class="${k === which ? "on" : ""}">${n}</button>`); b.onclick = () => { which = k; follow(); }; sw.append(b); } }
    enc.hidden = which === "rec";
    if (enc.hidden) { enc.pause(); return; }
    const src = url(j.r[which].file); if (enc.getAttribute("src") !== src) enc.src = src;
    const t = vid.currentTime - p.s;
    if (Math.abs(enc.currentTime - t) > (vid.paused ? 0.01 : 0.12)) enc.currentTime = t;
    if (vid.paused !== enc.paused) vid.paused ? enc.pause() : enc.play().catch(() => {});
  }
  setInterval(follow, 120); for (const e of ["seeked", "play", "pause"]) vid.addEventListener(e, follow);
  enc.onclick = () => document.getElementById("play").click();

  /* ---- d2: the result screen ---- */
  const res = el('<div id="result"></div>'); document.body.append(res);
  let cur = null, wipe = 50, playing = null;
  function open(p) { cur = p.id; vid.pause(); res.classList.add("open"); renderResult(); }
  function close() { cur = null; playing = null; res.classList.remove("open"); res.innerHTML = ""; }
  addEventListener("keydown", (ev) => { if (ev.key === "Escape" && cur != null) close(); });
  function renderResult() {
    const p = st.parts.find((q) => q.id === cur), j = p && job(p); if (!j) return;
    const e = ends(j.r), sg = stageOf(j), s = j.r.spots[j.spot], done = sg === "better", ready = done || j.t >= e.samples, rf = done ? s.final : s.after;
    res.dataset.job = p.id;
    res.innerHTML = `<div class="rhead"><b>${done ? "The better version is ready" : "Your draft is ready"}</b><span class="meta">${fmt(p.e - p.s)} s · ${mib(j.r.draft.bytes)}, fits</span><span class="sp"></span><button class="back">Back to cutting</button></div>
      <div class="rstage"><div class="fr"><img src="${url(s.draft)}">${ready ? `<img class="r" src="${url(rf)}"><div class="dv"><b></b></div>` : ""}
        <span class="tl">draft</span><span class="tr">${done ? "better version" : ready ? "after the wait (preview)" : "trying this spot the slow way…"}</span></div>
        ${playing ? `<video class="pl" src="${url(j.r[playing].file)}" autoplay controls></video>` : ""}</div>
      <div class="rspots"><span class="meta">Roughest spots</span>${j.r.spots.map((x, i) => `<button class="sp1 ${i === j.spot && !playing ? "on" : ""}" data-i="${i}">${crop(x.draft, x, 150)}<span>${mmss(p.s + x.t)}</span></button>`).join("")}
        <button class="sp1 w ${playing === "draft" ? "on" : ""}" data-w="draft">▶ Watch the draft</button>${done ? `<button class="sp1 w ${playing === "final" ? "on" : ""}" data-w="final">▶ Watch the better one</button>` : ""}</div>
      <div class="rfoot">${done ? `<a class="btn pri" download href="${url(j.r.final.file)}">Save the better one</a><a class="btn" download href="${url(j.r.draft.file)}">Save the draft</a>`
        : j.go ? `<a class="btn" download href="${url(j.r.draft.file)}">Save the draft</a><div class="grow"><div class="line"><span>Improving</span><span class="eta"></span><span class="sp"></span><button class="halt">Stop</button></div><div class="bar"><i></i></div></div>`
        : `<a class="btn pri" download href="${url(j.r.draft.file)}">Save the draft</a><button class="yes">Make it better · ${left(e.final - e.samples)}</button><span>${ready ? verdict(p, j.r) : ""}</span>`}</div>`;
    const fr = res.querySelector(".fr"), set = () => { const r = res.querySelector("img.r"); if (r) { r.style.clipPath = `inset(0 0 0 ${wipe}%)`; res.querySelector(".dv").style.left = wipe + "%"; } }; set();
    fr.onpointerdown = fr.onpointermove = (ev) => { if (ev.type === "pointermove" && !ev.buttons) return; ev.preventDefault(); const b = fr.getBoundingClientRect(); wipe = Math.min(100, Math.max(0, (100 * (ev.clientX - b.left)) / b.width)); set(); };
    res.querySelector(".back").onclick = close;
    for (const b of res.querySelectorAll("[data-i]")) b.onclick = () => { j.spot = +b.dataset.i; playing = null; renderResult(); };
    for (const b of res.querySelectorAll("[data-w]")) b.onclick = () => { playing = playing === b.dataset.w ? null : b.dataset.w; renderResult(); };
    const y = res.querySelector(".yes"); if (y) y.onclick = () => { j.go = true; };
    const h = res.querySelector(".halt"); if (h) h.onclick = () => { j.go = false; j.t = e.samples; };
    tick(p, j);
  }

  /* ---- sketch control, not part of the design ---- */
  const sk = el(`<div id="sk">sketch: waits run at <select><option value="1">real time</option><option value="10" selected>10×</option><option value="60">60×</option></select></div>`);
  sk.querySelector("select").onchange = (ev) => (speed = +ev.target.value);
  document.getElementById("transport").append(sk);

  app.seek = (t) => { vid.currentTime = t; };
  return { card: (p, root) => { root.dataset.job = p.id; card(p, root); }, lane, realParts: () => ENC.map((r) => [r.s, r.e]) };
}
