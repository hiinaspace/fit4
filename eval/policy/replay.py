"""Replay plan.py's choices against the full-grid results of 75 windows: uv run python eval/policy/replay.py

windows.json has, per window: judder ceiling at half rate, VP9 fit ratios, detail ceilings (capped sources only)
and every grid cell as [codec, height, fps divisor, dB or null if it never fit, was it a final, first try's bytes].
dB is the final's where one ran. An x264 cell without a final gets that window's measured gain from the slow
preset, so its figure is an estimate. The fit ratios come from the previous probe, which was not run on 6 windows.
"""

import json
import statistics as st
from fractions import Fraction
from pathlib import Path

from fit4 import plan
from fit4.encode import Candidate

LIMIT = 4194304


def replay(w):
    cells = {Candidate(c, h, Fraction(60, d)): (db, final, size) for c, h, d, db, final, size in w["cells"]}
    facts = plan.Facts(
        fit={int(h): r for h, r in w["fit"].items()},
        judder={"30": w["judder"]},
        detail={int(h): float("inf") if d is None else d for h, d in w["detail"].items()},
    )
    picks = list(plan.first_round(facts, list(cells)))
    one_try = [c for c in picks if c.codec == "vp9"][:-1]
    done = {c: cells[c][0] for c in picks if cells[c][0] is not None and not (c in one_try and cells[c][2] > LIMIT)}
    lead = max(done, key=done.get)
    up = list(plan.taller(facts, list(cells), lead, done[lead]))
    done |= {c: cells[c][0] for c in up if cells[c][0] is not None and not (c.codec == "vp9" and cells[c][2] > LIMIT)}
    lead = max(done, key=done.get)
    lower = list(plan.lower_rates(facts, list(cells), lead, done[lead]))
    done |= {c: cells[c][0] for c in lower if cells[c][0] is not None}
    best = max(db for db, final, _ in cells.values() if final and db is not None)
    encodes = sum(1 + (cells[c][2] > LIMIT and c not in one_try) for c in [*picks, *up, *lower])
    return max(0.0, best - max(done.values())), encodes, bool(lower), bool(up)


rows = {k: replay(w) for k, w in json.loads((Path(__file__).parent / "windows.json").read_text()).items() if w["fit"]}
loss = [r[0] for r in rows.values()]
print(f"{len(rows)} windows: dB lost median {st.median(loss):.3f}, mean {st.mean(loss):.3f}, worst {max(loss):.2f}")
print(f"encodes (one retry per over-limit first try): mean {st.mean(r[1] for r in rows.values()):.2f}")
print(f"half rate tried in {sum(r[2] for r in rows.values())}")
print("taller height tried in", [k for k, r in rows.items() if r[3]])
print("worst:", ", ".join(f"{k} {r[0]:.2f}" for k, r in sorted(rows.items(), key=lambda t: -t[1][0])[:5]))
print(f"windows losing 0.5 dB or more: {sum(x >= 0.5 for x in loss)}")
