// Shared data for the concept sketches: one real recording, real predictions, real encoded pictures.
import { videoBudget, AUDIO_KBPS, GOP_SECONDS } from "../shared/predict.js";
const base = new URL("../data/", import.meta.url), J = async (f) => (await fetch(new URL(f, base))).json();
const [P, L, ENC, AUD, MOM] = await Promise.all([J("probe.json"), J("enc/ladder/ladder.json"), J("enc/index.json"), J("audio.json"), J("moments.json")]);
const u = (f) => new URL(f, base).href;
const clamp = (x, a, b) => Math.min(b, Math.max(a, x));

export const DURATION = P.duration, LIMIT_MIB = 4;
export const video = u("proxy.mp4"); // 960x540, 30 fps, seekable, with sound
export const busy = P.timeline.map((v) => v / Math.max(...P.timeline)); // 0..1 per second: how much of the limit a second eats
export const audio = AUD; // see shared/audio.js for the format
// Hand-written scene list ([from, to, name] in seconds, kept with the clip data), standing in for what cheap signals would find.
export const moments = MOM.map(([a, b, name], id) => ({ id, a, b, name }));

const list = (r) => (Array.isArray(r[0]) ? r : [r]); // [a,b] or [[a,b],...] joined into one file
export const seconds = (r) => list(r).reduce((s, [a, b]) => s + b - a, 0);
/** Share of one 4 MiB file these seconds would need at the look `level` (0 best .. 4 roughest). Can pass 1. */
export function cost(r, level = 2) { return bits(r, level) / (LIMIT_MIB * 1048576 * 8 * 0.98); }
const secBits = L.map((l) => { const m = P.timeline.reduce((s, v) => s + v, 0) / P.timeline.length; return P.timeline.map((v) => (l.kbps * 1000 * v) / m); });
function bits(r, level) { let t = 0; for (const [a, b] of list(r)) for (let i = Math.floor(a); i < Math.min(b, DURATION); i++) t += secBits[level][i] * (Math.min(b, i + 1) - Math.max(a, i)); return t; }
/** Which look a file holding `r` ends up with: a number 0 (best) .. 4 (roughest), or null when it can't fit at all. */
export function look(r) {
  const c = L.map((_, i) => cost(r, i)); if (c[4] > 1) return null; if (c[0] <= 1) return 0;
  for (let i = 1; i < c.length; i++) if (c[i] <= 1) return i - 1 + clamp(Math.log(c[i - 1]) / Math.log(c[i - 1] / c[i]), 0, 1);
}
export const WORDS = ["sharp", "clear", "soft", "smeared", "mush"];
export const word = (lk) => (lk == null ? "won't fit" : WORDS[Math.round(lk)]);
/** Real picture, 1280x720, of the middle of second `sec` at look `lk` (null or undefined = the recording itself). */
export const still = (sec, lk) => u(`enc/ladder/${lk == null ? "src" : "crf" + L[clamp(Math.round(lk), 0, 4)].crf}/${String(clamp(Math.floor(sec), 0, 118) + 1).padStart(3, "0")}.jpg`);
export const thumb = (sec) => u(`thumbs/${String(clamp(Math.floor(sec), 0, 119) + 1).padStart(3, "0")}.jpg`); // 320x180
/** Real encoded video of the whole recording at a look, for playing any part as it would look. No sound. */
export const lookVideo = (lk) => u(`enc/ladder/crf${L[clamp(Math.round(lk), 0, 4)].crf}.webm`);
/** The second in `r` that comes out worst at its look. */
export function worst(r, lk = look(r) ?? 4) { const q = L[clamp(Math.round(lk), 0, 4)].persec; let w = null; for (const [a, b] of list(r)) for (let i = Math.floor(a); i + 0.5 < Math.min(b, 119); i++) if (w == null || q[i] < q[w]) w = i; return w; }
/** Draft now, better later, for any cut. A draft comes out about 1 to 1.5 looks rougher on hard footage, the same on easy footage. */
export function plan(r) { const lk = look(r) ?? 4, s = seconds(r); const d = clamp(lk + (lk > 0.5 ? 1.3 : 0.2), 0, 4); return { draftSec: 4 + s * 0.35, finalSec: 40 + s * 3.4, draftLook: d, finalLook: lk, waitShows: Math.round(d) !== Math.round(lk) }; }
/** Two cuts were really encoded end to end: files, times and pictures of their roughest spots. */
export const realCuts = ENC.map((r) => ({ ...r, draft: { ...r.draft, file: u("enc/" + r.draft.file) }, final: { ...r.final, file: u("enc/" + r.final.file) }, spots: r.spots.map((s) => ({ ...s, ...Object.fromEntries(["src", "draft", "after", "final"].map((k) => [k, u("enc/" + s[k])])) })) }));
/** Replays a job's waits. on({stage:"drafting"|"draft"|"better", draftLeft, finalLeft, progress}). speed: 10 = ten times faster. */
export function runJob(r, on, speed = 10) {
  const p = plan(r); let t = 0, last = performance.now(), stop = false;
  const f = () => { if (stop) return; const n = performance.now(); t += ((n - last) / 1000) * speed; last = n; const st = t < p.draftSec ? "drafting" : t < p.finalSec ? "draft" : "better";
    on({ stage: st, draftLeft: Math.max(0, p.draftSec - t), finalLeft: Math.max(0, p.finalSec - t), progress: Math.min(1, t / p.finalSec), plan: p }); if (st !== "better") setTimeout(f, 200); };
  setTimeout(f, 0); return () => (stop = true);
}
