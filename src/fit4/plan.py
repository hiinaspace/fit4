"""Decide which few encodes are worth running, from measurements that are not full encodes.

Replaying the grid sweep's own results over 75 gameplay windows (eval/policy/) showed that almost all of
the grid never wins, and that three facts say which part does:

- fit: a VP9 height's share of the budget over its CRF-63 bitrate. libvpx's 2-pass mode cannot go below a
  floor near that bitrate. The best VP9 candidate is the tallest one that fits: stepping down a height
  gained more than 0.22 dB in 1 of 213 cases.
- judder: XPSNR of the source against itself at half the frame rate, frames doubled back. No encode at that
  rate can score higher, so half rate is worth encoding only when this is well above the full-rate result.
- detail: the same for height. When the best encode so far is close to what its height can score at all (screen
  text), a taller one is encoded too. And when the source is taller than the board allows, a height that keeps
  no more detail than the next one down just spends more bits.

What no cheap measurement settles is x264 against VP9 (predictions miss by over 1 dB), so both are encoded,
side by side: x264 runs on threads VP9 leaves idle.
"""

from __future__ import annotations

import math
import re
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from fractions import Fraction
from itertools import pairwise
from pathlib import Path

from . import ff
from .encode import Candidate, budget_kbps, norm_filter
from .metrics import XPSNR_CAP, combine, parse_xpsnr
from .preflight import (
    GOP_SECONDS,
    TIMELINE_CRF,
    TIMELINE_HEIGHT,
    CandCurve,
    Probe,
    build_reel,
    encode_point,
    per_second,
    pick_slices,
)
from .probe import Source

# Of 10 replayed VP9 heights under 2x, the four under 1.6x all went over on the first try, and one of those came
# back under on its third. Four of the six from 1.6x to 2x fit at once, so such a height gets one try with a lower
# one beside it. From FIT_SURE up all 262 fit.
FIT_MIN = 1.6
FIT_SURE = 2.0
# Half the frames get twice the bits each, worth about 3 dB of coding quality. Added to the judder as noise,
# that beats the full-rate result only when the judder ceiling is 3 dB above it. Half a dB of slack.
JUDDER_MIN_DB = 2.5
SAME_DETAIL_DB = 0.3
TALLER_MIN_DB = 0.5
# Coding error grows with about height^0 for VP9 and height^0.6 for x264 at a fixed size (medians, eval/policy data).
CODING_GROWTH = 0.5
REEL = (2, 2.0)  # slices, seconds each
X264_CRFS = (26, 34, 42)
X264_CLOSE_DB = 0.5


@dataclass
class Facts:
    fit: dict[int, float] = field(default_factory=dict)  # VP9 height -> budget over CRF-63 bitrate
    judder: dict[str, float] = field(default_factory=dict)  # lower frame rate -> dB ceiling
    detail: dict[int, float] = field(default_factory=dict)  # height -> dB ceiling
    x264: dict[int, float] = field(default_factory=dict)  # height -> predicted dB, when VP9 is not swept
    seconds: float = 0.0

    def to_dict(self) -> dict:
        return asdict(self)


def full_rate(cands: Sequence[Candidate]) -> list[Candidate]:
    top = max(c.fps for c in cands)
    return [c for c in cands if c.fps == top]


def first_round(facts: Facts, cands: Sequence[Candidate]) -> dict[Candidate, str]:
    """The full-rate candidates to encode, each with the reason."""
    full = full_rate(cands)
    heights = sorted({c.height for c in full}, reverse=True)
    redundant = {
        tall
        for tall, low in pairwise(heights)
        if facts.detail.get(tall, math.inf) < XPSNR_CAP  # the source's own height loses nothing
        and facts.detail.get(low, -math.inf) >= facts.detail[tall] - SAME_DETAIL_DB
    }
    heights = [h for h in heights if h not in redundant]
    by = {(c.codec, c.height): c for c in full}
    picks: dict[Candidate, str] = {}
    if any(c.codec == "vp9" for c in full):
        fits = [h for h in heights if facts.fit[h] >= FIT_MIN]
        if fits:
            top = fits[0]
            picks[by["vp9", top]] = f"tallest VP9 that should fit ({facts.fit[top]:.1f}x its floor)"
            if facts.fit[top] < FIT_SURE and len(fits) > 1:
                sure = next((h for h in fits[1:] if facts.fit[h] >= FIT_SURE), fits[1])
                picks[by["vp9", sure]] = f"in case {top}p does not fit ({facts.fit[sure]:.1f}x its floor)"
        low = min((c.height for c in picks), default=heights[-1])
        if ("x264", low) in by:
            picks[by["x264", low]] = "the other codec" if picks else "no VP9 height should fit"
        elif not picks:
            picks[by["vp9", low]] = "no height should fit; lowest has the best chance"
        return picks
    ranked = sorted(heights, key=lambda h: facts.x264[h], reverse=True)
    for h in ranked[:2]:
        if facts.x264[h] >= facts.x264[ranked[0]] - X264_CLOSE_DB:
            picks[by["x264", h]] = f"predicted {facts.x264[h]:.1f} dB"
    return picks


def taller(facts: Facts, cands: Sequence[Candidate], lead: Candidate, lead_db: float) -> dict[Candidate, str]:
    """The taller height, if any, that should beat the leader because downscaling is what limits it.

    Screen text is the usual case. The leader's error is taken as scaling error (known from `detail`) plus coding
    error, and coding error as growing slowly with height. In gameplay the scaling part is negligible.
    """

    def noise(db: float) -> float:
        return 10 ** (-db / 10)

    here = facts.detail.get(lead.height)
    if here is None:
        return {}
    coding = max(noise(lead_db) - noise(here), noise(lead_db) / 100)
    predicted = {
        h: -10 * math.log10(noise(d) + coding * (h / lead.height) ** CODING_GROWTH)
        for h, d in facts.detail.items()
        if h > lead.height
    }
    best = max(predicted, key=predicted.__getitem__, default=None)
    if best is None or predicted[best] < lead_db + TALLER_MIN_DB:
        return {}
    why = f"{lead.height}p can score at most {here:.1f} dB, {best}p {facts.detail[best]:.1f}"
    return {c: why for c in cands if c.fps == lead.fps and c.height == best}


def lower_rates(facts: Facts, cands: Sequence[Candidate], lead: Candidate, lead_db: float) -> dict[Candidate, str]:
    """Lower-frame-rate candidates at the leader's height that could beat its measured `lead_db`."""
    return {
        c: f"judder ceiling {j:.1f} dB against {lead_db:.1f}"
        for c in cands
        if c.fps < lead.fps and c.height == lead.height
        if (j := facts.judder.get(str(c.fps), -math.inf)) >= lead_db + JUDDER_MIN_DB
    }


# -- measurement ---------------------------------------------------------------------------------


def _xpsnr_all(stderr: str) -> list[float]:
    """One (4Y+U+V)/6 per xpsnr filter in the graph, in filter order."""
    found = re.findall(r"Parsed_xpsnr_(\d+) @[^\n]*?(XPSNR\s+y:[^\n]*)", stderr)
    out = []
    for _, text in sorted(found, key=lambda t: int(t[0])):
        yuv = parse_xpsnr(text)
        if yuv:
            out.append(combine(*yuv))
    return out


def whole_clip(
    src: Source, rates: Sequence[Fraction], work: Path, threads: int
) -> tuple[list[float], dict[str, float]]:
    """One decode of the clip: cost per second (as preflight.timeline) and the judder ceiling of each rate."""
    h = min(TIMELINE_HEIGHT, src.height)
    out = work / "timeline.mkv"
    n = len(rates)
    graph = f"[0:v]fps={src.fps},{norm_filter(src, h)},split={1 + 2 * n}[t]" + "".join(
        f"[a{i}][b{i}]" for i in range(n)
    )
    for i, r in enumerate(rates):
        graph += f";[b{i}]fps={r},fps={src.fps}[c{i}];[c{i}][a{i}]xpsnr=shortest=1[x{i}]"
    cmd = [
        *ff.FFMPEG, "-nostats", "-y", *src.in_args, "-i", str(src.path), "-filter_complex", graph,
        "-map", "[t]", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", str(TIMELINE_CRF),
        "-g", str(round(float(src.fps) * GOP_SECONDS)), "-threads", str(threads), str(out),
    ]  # fmt: skip
    for i in range(n):
        cmd += ["-map", f"[x{i}]", "-f", "null", "-"]
    err = ff.run(cmd, capture=True).stderr
    db = _xpsnr_all(err)
    if len(db) != n:
        raise RuntimeError(f"expected {n} judder figures, ffmpeg printed {len(db)}")
    return per_second(src, out), {str(r): j for r, j in zip(rates, db)}


def detail_ceilings(src: Source, reel: Source, heights: Sequence[int]) -> dict[int, float]:
    """XPSNR of the reel scaled down to each height and back up."""
    n = len(heights)
    graph = f"[0:v]split={2 * n}" + "".join(f"[r{i}][s{i}]" for i in range(n))
    for i, h in enumerate(heights):
        graph += f";[s{i}]scale=-2:{h}:flags=lanczos,scale={src.width}:{src.height}:flags=bicubic[d{i}]"
        graph += f";[d{i}][r{i}]xpsnr=shortest=1[o{i}]"
    cmd = [*ff.FFMPEG, "-nostats", "-i", str(reel.path), "-filter_complex", graph]
    for i in range(n):
        cmd += ["-map", f"[o{i}]", "-f", "null", "-"]
    db = _xpsnr_all(ff.run(cmd, capture=True).stderr)
    return dict(zip(heights, db)) if len(db) == n else {}


def measure(src: Source, cands: Sequence[Candidate], limit: int, audio: bool, work: Path, cpus: int) -> Facts:
    """Everything first_round and lower_rates need, with the whole-clip pass and the reel side by side."""
    t0 = time.monotonic()
    work.mkdir(parents=True, exist_ok=True)
    full = full_rate(cands)
    rates = sorted({c.fps for c in cands if c.fps < full[0].fps})
    vp9 = [c for c in full if c.codec == "vp9"]
    jobs = [(c, 63) for c in vp9] or [(c, q) for c in full for q in X264_CRFS]
    slices = pick_slices(src, *REEL)
    facts = Facts()
    with ThreadPoolExecutor(max(4, cpus // 2)) as ex:
        clip = ex.submit(whole_clip, src, rates, work, cpus)
        reel = build_reel(src, slices, work)
        th = max(1, min(4, cpus // 4))
        points = [ex.submit(encode_point, reel, c, crf, work, th, scored=not vp9) for c, crf in jobs]
        facts.detail = detail_ceilings(src, reel, sorted({c.height for c in full}, reverse=True))
        timeline, facts.judder = clip.result()
        curves: dict[Candidate, CandCurve] = {}
        for (c, _), p in zip(jobs, points):
            curves.setdefault(c, CandCurve(c.codec, c.height, float(c.fps))).points.append(p.result())
    on_reel = []
    for a, d in slices:
        i = int(a - src.start)
        seg = timeline[i : max(i + 1, math.ceil(a + d - src.start))]
        on_reel.append(sum(seg) / len(seg))
    a, b = src.start, src.start + src.duration
    probe = Probe(a, src.duration, float(src.fps), timeline, sum(on_reel) / len(on_reel), slices, list(curves.values()))
    for c, curve in curves.items():
        if vp9:
            facts.fit[c.height] = budget_kbps(src, c, limit, audio) / probe.kbps_at(curve, curve.points[0], a, b)
        else:
            q = probe.predict(curve, a, b, budget_kbps(src, c, limit, audio))
            facts.x264[c.height] = -math.inf if q is None else q
    reel.path.unlink(missing_ok=True)
    facts.seconds = time.monotonic() - t0
    return facts
