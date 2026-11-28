# Pre-registration for the fast3 round (written before any new window was selected, run or looked at)

Everything below was fixed using only the 41 known windows (c01-c40 without c35, plus w1-w8 minus the failed ones:
the 41 in `RESULTS-fast2.md`): the ground-truth sweep JSONs (`cluster/`) and the fast2 JSONs (`cluster-fast2/`).
The 14 new windows (d01-d14) are not selected yet when this file is committed.

## Rule A: half-frame-rate check (new, runs after the finals and after the same-geometry x264 cross-check)

Conditions: the fast probe was used, the codecs include x264, the leading final (best score) is at the source frame
rate (fps >= 0.75 x source), source fps / 2 >= 10 (the grid has a half-rate row), and the x264 candidate at the
leader's height and half the source frame rate is not already a final.

1. Screen that x264 candidate (one screening encode, same stage as the cross-check). `gap = screen - leader's final score`.
2. If `gap >= -HALF_MARGIN_DB` give it a real final. `HALF_MARGIN_DB = 0.5`, equal to `CROSS_CHECK_DB`.
3. Only when step 2 fired: screen VP9 at the same height and half rate as well, and give it a final if its screening
   score is at least `best final score - HALF_VP9_MARGIN_DB`, `HALF_VP9_MARGIN_DB = 0.1`.

Evidence (41 windows, ground-truth screening scores of the x264 half-rate twin at the fast2 leader's height, minus
the fast2 leader's final score; windows whose leader is already at half rate (c10, w3) are not applicable, 39 left):
- c30 +3.74 dB (the leader was x264 1024p60 at 31.05 dB; the half-rate twin screens 34.79). Next highest: c33 -0.57,
  c18 -0.79, c17 -0.90, c19 -0.90, c01 -0.98, c37 -0.98. (A reader's +3.89 is against the true winner's final, 34.94, and
  -0.04 for c10 is the wrong comparison: its leader already is the half-rate x264 candidate.)
- x264's final gains over its own screening encode (47 ground-truth windows): median 0.37 dB, p90 0.92, max 1.64.
  VP9's: median 0.00, p90 0.06, max 0.17. Margin 0.5 is the one already used for the same-geometry cross-check
  (62 % of x264's final gains are at most 0.5 dB); it fires on 1 of 39 (c30). Margin 0.75 would add c33, 1.0 would
  add c01, c17, c18, c19, c33, c37 (6 extra finals, about 3,600 CPU-s, with nothing known to be gained: the ground
  truth never ran those finals). I take 0.5.
- VP9 at half rate: c30's VP9 1024p30 screened 34.77 against x264's 34.79 (final 34.94), so VP9 half rate can be a
  near tie. VP9 screening costs 4x x264's (about 860 against 220 CPU-s) and VP9's final adds about nothing over its
  screen, so VP9 half rate is checked only when the x264 half-rate check has already fired (cost only then), and
  needs to come within 0.1 dB (above VP9's p90 gain) of the best final. Known limit: a window where VP9 half rate
  wins but x264 half rate screens more than 0.5 dB under the leader is missed. In the 39 windows VP9's half-rate
  screen exceeds x264's by up to 0.7 dB (c37), and in none but c30 is it within 0.1 dB of the leader's final
  (best: c37 -0.30, c33 -0.36).
- CPU cost, from ground-truth per-candidate CPU-s: the x264 half-rate screens of the 39 windows add 6,850 CPU-s
  (8.3 % of fast2's 82,560 CPU-s over 41 windows); the fire on c30 adds one x264 final (about 615 CPU-s) and one
  VP9 half-rate screen (about 405 CPU-s). Total about +9.3 %.

## Rule B: floor-pruned VP9 at a larger height (c15), try once

Offline check of the 2x floor rule (ratio = budget kbps / VP9 CRF-63 kbps, from the fast2 probe curves, outcome
from the ground-truth VP9 screening tries; 162 VP9 candidates with a probed curve): first try failed at ratios
0.85, 1.20, 1.24 and 1.88 (c12 720p); first try fit at 1.83 (c38 1916p), 1.88 (c15 1080p), 2.10 and up (one more
at 2.48 needed a second try but fit). The 1.88 failure and the 1.88 fit are the same ratio, so no threshold
separates them: **the 2x threshold is not changed** (`VP9_FLOOR = 2.0`).

Alternative adopted: after the finals (and Rule A), if the leader is VP9, take the floor-pruned full-rate VP9
candidates whose ratio is at least `FLOOR_TRY_MIN_RATIO = 1.5` and whose height is greater than the leader's; of
those, the tallest gets exactly one final-preset encode at the budget bitrate (no other bitrates, no further rounds).
If it fits under the limit it is scored and joins the finals; if it overshoots it is dropped. The offline data has
no ratio between 1.24 and 1.83, so any lower bound in that gap gives the same result; 1.5 is its middle.
(The "probe's top prediction" condition is not usable: a floor-pruned candidate has no prediction, only its CRF-63
point. The leader-is-VP9 condition is the only thing separating c12 from c15 and c38 and rests on 3 cases.)

Offline hit and cost over the 41 windows: fires on c12 (x264 leader; excluded by the leader-is-VP9 condition, so it
does not fire), c15 (first try fits; ground-truth VP9 1080p60 32.78 dB against the delivered 32.27: recovers 0.51
dB), c38 (first try fits, 34.77 against delivered 34.70). Cost of one try at the ground-truth per-try CPU:
c15 1,655 + c38 1,428 CPU-s, scoring included about 3,300 CPU-s = 4.0 % of fast2's CPU-s (4.9 % if c12's wasted try
were included).

## Scoring and the no-audio fix

Scoring commands carry no source audio (`-an` on the source input), and XPSNR is parsed per line key rather than from one
line (task 1). These change no encodes and no scores.

## New held-out windows d01-d14

- Sampler: `cluster/choose_windows.py`'s logic (same filters, same group round-robin, same duration distribution,
  same 5 s edge), run by `cluster/choose_windows_d.py` on `eval/corpus.json` with `SEED_D = 20261128`,
  one window per recording (`MAX_PER_FILE = 1`), a pool of 40 windows, excluding every recording used by the 41 old
  windows and the 8 earlier w-windows, recordings the share cannot read, and sources under 24 fps (a half-rate row
  needs at least 20 fps). (Reproducibility: with the old arguments the script's logic reproduces `windows.json` exactly.)
- Bias without fit4's probe: for each pooled window, the duplicate-frame ratio of its first 10 s from
  `ffmpeg ... -vf mpdecimate` (default thresholds; ratio = 1 - kept frames / frames). The 7 windows with the highest ratio
  that is at least 0.40 are taken as half-rate candidates (fewer than 7 qualifying: take all of them and say so). The
  rest are filled with the pool's windows in the sampler's draw order, up to 14. Named d01-d14 in (file, start) order.
- Ground truth: the cluster-oracle tooling and settings unchanged (CPU count pinned to 16, 3-CPU pods, `--no-audio`,
  3 h timeout per window, a window that exceeds it is reported as a timeout). Fast sweep: this branch's code
  unmodified after the first d-window fast run starts.
- Judging: `cluster/compare_fast.py`, a miss is more than 0.3 dB under the ground-truth winner; the old 41 windows
  must stay at least 39 within 0.3 dB with c30 caught; the 14 new windows are reported separately with every miss's cause.

## Amendment A1 (2026-11-28, after the pool and its duplicate ratios were computed, before any ground-truth or fast run on a d window)

The pool (seed 20261128) holds 40 windows and uses up the readable eligible recordings: a second draw is empty. At the
planned threshold 0.40 only 3 of the 40 qualify (p07 0.497, p08 0.458, p10 0.422), too few for the six half-rate
candidates required. The threshold becomes 0.30 (next in line: p27 0.363, p16 0.348, p32 0.325, p11 0.302; then p15
0.238), which gives exactly 7 qualifying windows from 7 recordings. Nothing else changes: those 7 plus the first 7 of
the remaining pool windows in draw order (p01 to p09, skipping the qualifying ones) = the 14. The ratios are in
`cluster/dup-pool-d.json`, the pool in `cluster/pool-d.json`.
