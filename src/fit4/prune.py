"""Use a pre-flight Probe to drop screening candidates that cannot win.

Pure: takes a Probe and the candidate grid, returns one Decision per candidate
with the reason, so the sweep can log what was skipped and why.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from .encode import Candidate
from .preflight import Probe

DEFAULT_MARGIN_DB = 1.5
DEFAULT_MIN_KEEP = 4


@dataclass(frozen=True)
class Decision:
    cand: Candidate
    keep: bool
    reason: str  # "kept", "floor", "margin", "unprobed" ...
    predicted: float | None  # dB (probe prediction plus the fast-setting offset); None if infeasible/unprobed
    ceiling: bool = False  # the budget is above the best measured point: the figure is a capped guess

    def line(self) -> str:
        p = "   n/a" if self.predicted is None else f"{self.predicted:6.2f}"
        cap = " (at ceiling)" if self.ceiling else ""
        return f"{self.cand.label():<18} predicted {p} dB{cap}  {'keep' if self.keep else 'skip'}: {self.reason}"


def curve_for(probe: Probe, cand: Candidate):
    for c in probe.curves:
        if c.codec == cand.codec and c.height == cand.height and abs(c.fps - float(cand.fps)) < 1e-3:
            return c
    return None


def floor_ratio(probe: Probe, cand: Candidate, limit: int, audio_kbps: float = 0.0) -> float | None:
    """The window's video budget over the candidate's CRF-63 bitrate (the VP9 floor rule compares this with 2); None without a curve."""
    from .preflight import video_budget

    curve = curve_for(probe, cand)
    if curve is None or not curve.points:
        return None
    a, b = probe.start, probe.start + probe.duration
    floor_kbps = probe.kbps_at(curve, max(curve.points, key=lambda p: p.crf), a, b)
    kb = video_budget(limit, b - a, audio_kbps)
    return kb / floor_kbps if floor_kbps > 0 and kb > 0 else None


def decide(
    probe: Probe,
    cands: Sequence[Candidate],
    limit: int,
    *,
    audio_kbps: Mapping[str, float] | None = None,
    offsets: Mapping[str, float] | None = None,
    margin: float = DEFAULT_MARGIN_DB,
    min_keep: int = DEFAULT_MIN_KEEP,
    unprobed: Mapping[Candidate, str] | None = None,
) -> list[Decision]:
    """Keep candidates within `margin` dB of the predicted best, or the top `min_keep`, whichever is more.

    offsets: dB to add per codec to turn a fast-setting prediction into the
    screening setting's (so x264 and VP9 compare on one scale). unprobed:
    candidates the probe deliberately skipped, with the reason to log. A VP9
    candidate under the bitrate floor is dropped whatever its rank.
    """
    from .preflight import video_budget

    offs = offsets or {}
    a, b = probe.start, probe.start + probe.duration
    scored: list[tuple[float | None, Candidate, str]] = []
    ceil: set[Candidate] = set()
    for c in cands:
        if unprobed and c in unprobed:
            scored.append((None, c, unprobed[c]))
            continue
        curve = curve_for(probe, c)
        if curve is None:
            scored.append((None, c, "unprobed"))
            continue
        kb = video_budget(limit, b - a, (audio_kbps or {}).get(c.codec, 0.0))
        q = probe.predict(curve, a, b, kb) if kb > 0 else None
        if q is None:
            scored.append((None, c, "floor"))
        else:
            scored.append((q + offs.get(c.codec, 0.0), c, "kept"))
            if probe.at_ceiling(curve, a, b, kb):
                ceil.add(c)
    ranked = sorted((s for s in scored if s[0] is not None), key=lambda s: s[0], reverse=True)
    best = ranked[0][0] if ranked else None
    keep_set = set()
    for i, (q, c, _) in enumerate(ranked):
        if i < min_keep or (best is not None and q is not None and q >= best - margin):
            keep_set.add(c)
    if ranked and ranked[0][1] in ceil:
        # The top figure is a capped guess, so a lower frame rate (whose estimate is not capped the same
        # way) is not safely behind it: keep the best of each frame rate.
        seen: set[float] = set()
        for _, c, _ in ranked:
            if float(c.fps) not in seen:
                seen.add(float(c.fps))
                keep_set.add(c)
    out = []
    for q, c, why in scored:
        if q is None:
            out.append(Decision(c, False, _explain(why), None))
        elif c in keep_set:
            out.append(Decision(c, True, "kept", q, c in ceil))
        else:
            gap = (best or 0.0) - q
            out.append(Decision(c, False, f"{gap:.2f} dB behind the predicted best (margin {margin:g})", q, c in ceil))
    return out


def _explain(why: str) -> str:
    return {
        "floor": "budget under 2x the VP9 CRF-63 bitrate: libvpx 2-pass would not get under the limit",
        "unprobed": "no probe curve",
    }.get(why, why)
