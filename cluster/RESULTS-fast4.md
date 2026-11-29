# fast4 results (floor try continues after a first overshoot of at most 17 %)

Rule, constants and offline evidence: `PREREG-fast4.md`, committed before the e windows were drawn. Ground truth is the full
sweep (ncpu pinned to 16). Miss = more than 0.3 dB under the ground truth. c*, w* and d* are in-sample for this round;
only e01-e14 are out-of-sample.

## Summary (measured)

| set | n | within 0.3 dB | same winner | worst five (dB) | over-limit files | CPU-s ratio total / median vs GT |
|---|---|---|---|---|---|---|
| old 41 (in-sample) | 41 | 41 | 40 (c38: vp9-1916p60 against x264-958p60, -0.01 dB) | c06 -0.11, c40 -0.08, c03 -0.04, c09 -0.03, c23 -0.02 | 0 | 0.284 / 0.300 |
| d01-d14 (in-sample now) | 14 | 14 | 13 (d14) | d14 -0.13, d13 -0.02, d02 -0.01, d01 0.00, d03 0.00 | 0 | 0.316 / 0.336 |
| e01-e14 (out-of-sample) | 14 | 13 | 12 (e06, e08) | e10 -1.59, e08 -0.20, e07 -0.01, e13 -0.01, e03 0.00 | 0 | 0.307 / 0.338 |

No error JSONs. Wall-clock ratios (total): old 0.389, d 0.453, e 0.426 (pods shared nodes, so CPU and wall ratios carry
contention noise). The three old-41 shards that failed once (a pod's client connection dropped after 30 minutes with no input:
one shard of 11 windows) were rerun with the same code and settings; the windows are normal results, not cherry-picked.

fast4 against fast3 on the same 55 old and d windows: total CPU-s 119,549 against 114,989 (+4.0 %). The offline estimate was
+1.5 % (d02 only). d02 itself is +2,180 CPU-s (2,479 to 4,659), and the rest of the difference is contention noise and
run-to-run variation (measured; the cause of the noise share is inferred).

## Misses

- **e10, -1.59 dB (a miss).** A static 10 s clip scored near the lossless end: ground truth vp9-720p60 80.13 dB, fast4 vp9-720p60
  78.54 dB (same winner). No floor try and no half-rate check fired (both x264 twins screened 16 to 22 dB behind). The cause is the
  size-fit ladder, not the new rule: fast4 gave the VP9 final three rounds (6 encodes) and ended at 3.665 MB (87 % of the limit),
  "0/2 candidates in the band"; the ground truth had a fourth try at 5,953 kbps that reached 3.818 MB (91 %) and scored 80.13.
  At this size the score is nearly flat in bitrate and the size barely follows it (2.98 MB at 3,285 kbps, 3.67 MB at 5,268), so
  the 3-round cap leaves headroom unused. It is 80 against 78.5 dB on a clip that is visually identical either way (inferred, not
  looked at). c14 (94 dB) is the only similar window in the old set and it matched. Not retuned, per the round's rule.
- d02 (the motivating miss) is recovered: -0.86 dB in fast3, now -0.01 dB (vp9-1080p60 chosen, 33.91 against 33.92). The floor try
  overshot by 16.3 %, rounds 2 and 3 fit it (5 encodes, 1341 kbps).
- e08, -0.20 dB (within tolerance, different winner): ground truth vp9-720p60 31.82, fast4 x264-720p60 31.62. The probe
  predicted x264-600p60 34.11 dB against vp9-720p60 33.65, so only one final ran (x264-720p60, "top 1"); the VP9 candidate was
  kept but got no final. A probe-ranking effect, no floor try, not caused by this round.
- e06 +0.11 dB (different winner, above ground truth: x264-1080p60 36.46 against the ground truth's x264-1080p30 36.35; cause not examined).

## What the floor try and the half-rate check did

Floor try (fired in 5 of 69 windows; the leader must be VP9, the candidate floor-pruned at ratio 1.5-2.0 and taller):

| window | ratio | first try | outcome |
|---|---|---|---|
| c15 | 1.88 | fit in band | joined, won (32.78 dB, same as fast3 and ground truth) |
| c38 | 1.83 | fit in band | joined, won (34.77 dB) |
| d02 | 1.53 | over by 16.3 %, so continued | rounds 2 and 3, 5 encodes in all, fit at 4.171 MB, won (33.91, ground truth 33.92) |
| d06 | 1.77 | fit in band | joined, did not win (32.82 against 33.04): one wasted encode, as in fast3 |
| e07 | 1.51 | 4,633,585 B, over by 10.5 % (within 17 %, so continued) | rounds 2 and 3 got 4,609,564 and 4,605,887 B (libvpx floor: size barely moved), never under the limit, dropped. Result unchanged (vp9-900p60 chosen, -0.01 dB), but about four encodes more than fast3's one-try rule would have run (the ground truth's VP9 tries for that candidate show the same stall: 4,633,585, 4,602,841, 4,595,547 B). |

e07 is a false positive of the 17 % bound: the overshoot was inside the bound and the candidate still never fit. The prereg
expected about 1 in 4 firing windows to continue; it was 2 in 5, of which 1 recovered and 1 stalled.

Half-rate check: ran its x264 screen on every window with a full-rate leader and a half-rate row (see the logs). It promoted a
real final only on c30 (+3.75 dB, then the VP9 half-rate screen -0.18 dB against the best final, so no VP9 final; delivered
x264-1024p30 34.95 dB, ground truth 34.94). Every other window screened -0.5 dB or worse (closest: d14 -0.71, e06 -0.77,
d03 -0.85, c17 -0.90). No out-of-sample (e) window exercised the positive path. e06 is the only e window whose ground-truth winner is
a 30 fps encode (x264-1080p30); the half-rate screen read -0.77 dB and was not promoted, and fast4 delivered 60 fps at +0.11 dB
over the ground truth.

## Not checked

- The 17 % bound rests on one recovered candidate above 5.5 %; the e result gives one more data point (e07, 10.5 %, did not
  recover), so the bound is not shown to be right, only not shown wrong for recovery.
- No retuning after seeing e. e10's miss is a size-fit effect outside the floor-try rule.
- The full test suite ran in a cluster pod (the long-benchmark lock on the local machine did not free in 20 minutes): 116 passed,
  1 failed (tests/test_half_rate.py::test_floor_try_tallest_in_band_once, which asserted the old one-round call). I fixed that
  assertion afterwards and reran only test_half_rate.py and test_floor_try.py locally (14 passed); the whole suite was not
  rerun after the fix.
- e window selection: only one pool window (q02, dup ratio 0.34) met the dup-ratio 0.30 screen, so 13 of the 14 are the first
  pool windows in draw order, not half-rate candidates; the half-rate check's positive path had almost no out-of-sample exposure.
- The half-rate gap lines were not tabulated per window here beyond those named; the logs are under cluster-fast4/ID/log.txt.

## e windows: pool and draw

Seed 20261129 (`cluster/pool-e.json`, tag q, 32 windows: the pool of the recordings not used by any c, w or d window, which
ran out at 32, not 40), dup ratios in `cluster/dup-pool-e.json`, picks in `cluster/windows-e.json`. Every recording used by a
c, w or d window was excluded, so no recording repeats.

## Per-window tables

### old 41

| window | old winner | old dB | old s | old CPU-s | new winner | new dB | new s | new CPU-s | dB diff | CPU ratio | wall ratio | under limit | same winner |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| c01 | x264-720p60 | 36.77 | 1871.2 | 5529.7 | x264-720p60 | 36.79 | 562.6 | 1336.6 | +0.03 | 0.242 | 0.301 | yes | yes |
| c02 | x264-1024p60 | 41.97 | 1081.9 | 3199.2 | x264-1024p60 | 42.00 | 692.6 | 1443.9 | +0.03 | 0.451 | 0.640 | yes | yes |
| c03 | vp9-1024p60 | 39.17 | 1767.2 | 5283.3 | vp9-1024p60 | 39.13 | 572.8 | 1328.7 | -0.04 | 0.251 | 0.324 | yes | yes |
| c04 | x264-1024p60 | 42.00 | 1802.9 | 5376.0 | x264-1024p60 | 42.01 | 887.8 | 1854.2 | +0.01 | 0.345 | 0.492 | yes | yes |
| c05 | vp9-1024p60 | 34.05 | 2853.6 | 8426.0 | vp9-1024p60 | 34.06 | 1137.0 | 2330.6 | +0.01 | 0.277 | 0.398 | yes | yes |
| c06 | x264-1080p60 | 47.55 | 1230.1 | 3636.8 | x264-1080p60 | 47.43 | 786.6 | 1596.1 | -0.11 | 0.439 | 0.639 | yes | yes |
| c07 | vp9-1080p60 | 38.04 | 2486.5 | 7230.6 | vp9-1080p60 | 38.14 | 1319.1 | 2809.3 | +0.10 | 0.389 | 0.531 | yes | yes |
| c08 | vp9-1080p60 | 34.08 | 4875.5 | 14267.2 | vp9-1080p60 | 34.12 | 1988.5 | 4208.4 | +0.04 | 0.295 | 0.408 | yes | yes |
| c09 | vp9-1080p60 | 38.24 | 3333.3 | 9838.2 | vp9-1080p60 | 38.20 | 1477.7 | 3582.4 | -0.03 | 0.364 | 0.443 | yes | yes |
| c10 | x264-720p30.001 | 36.47 | 1465.7 | 4286.9 | x264-720p30.001 | 36.51 | 862.0 | 1685.2 | +0.04 | 0.393 | 0.588 | yes | yes |
| c11 | vp9-720p60.0008 | 35.86 | 1289.3 | 3757.2 | vp9-720p60.0008 | 35.86 | 1050.5 | 2223.7 | +0.00 | 0.592 | 0.815 | yes | yes |
| c12 | x264-540p60 | 29.12 | 8649.1 | 25818.4 | x264-540p60 | 29.24 | 1135.2 | 2597.5 | +0.11 | 0.101 | 0.131 | yes | yes |
| c13 | x264-720p60 | 36.85 | 1267.1 | 3760.3 | x264-720p60 | 36.89 | 572.0 | 1375.4 | +0.03 | 0.366 | 0.451 | yes | yes |
| c14 | vp9-720p60 | 94.36 | 718.3 | 2135.6 | vp9-720p60 | 94.36 | 275.2 | 586.0 | +0.00 | 0.274 | 0.383 | yes | yes |
| c15 | vp9-1080p60 | 32.78 | 6432.3 | 19133.7 | vp9-1080p60 | 32.78 | 2157.2 | 4635.9 | +0.00 | 0.242 | 0.335 | yes | yes |
| c16 | x264-720p60 | 33.25 | 1809.6 | 5349.8 | x264-720p60 | 33.36 | 751.2 | 1784.1 | +0.11 | 0.333 | 0.415 | yes | yes |
| c17 | x264-958p60 | 32.54 | 4496.1 | 13353.0 | x264-958p60 | 32.55 | 1717.6 | 3978.9 | +0.01 | 0.298 | 0.382 | yes | yes |
| c18 | vp9-720p60 | 40.34 | 1689.2 | 5037.6 | vp9-720p60 | 40.34 | 700.9 | 1521.6 | +0.00 | 0.302 | 0.415 | yes | yes |
| c19 | vp9-720p60 | 39.79 | 1640.5 | 4884.3 | vp9-720p60 | 39.79 | 735.4 | 1592.9 | +0.00 | 0.326 | 0.448 | yes | yes |
| c20 | vp9-720p60 | 31.12 | 1722.1 | 5029.3 | vp9-720p60 | 31.13 | 1312.0 | 2671.4 | +0.00 | 0.531 | 0.762 | yes | yes |
| c21 | vp9-1024p60 | 37.26 | 2271.8 | 6763.9 | vp9-1024p60 | 37.25 | 966.3 | 1938.5 | -0.01 | 0.287 | 0.425 | yes | yes |
| c22 | x264-720p60 | 43.92 | 1956.9 | 5834.0 | x264-720p60 | 43.97 | 397.4 | 951.0 | +0.05 | 0.163 | 0.203 | yes | yes |
| c23 | x264-720p60 | 39.64 | 2414.3 | 7206.8 | x264-720p60 | 39.62 | 593.2 | 1288.8 | -0.02 | 0.179 | 0.246 | yes | yes |
| c24 | x264-1080p60 | 42.30 | 1983.2 | 5797.7 | x264-1080p60 | 42.36 | 1046.8 | 2455.5 | +0.06 | 0.424 | 0.528 | yes | yes |
| c25 | x264-720p60 | 29.80 | 3196.3 | 9564.1 | x264-720p60 | 29.80 | 797.6 | 1748.6 | +0.00 | 0.183 | 0.250 | yes | yes |
| c26 | x264-1080p60 | 45.34 | 2547.8 | 7525.4 | x264-1080p60 | 45.32 | 1041.7 | 2105.7 | -0.02 | 0.280 | 0.409 | yes | yes |
| c27 | vp9-852p60 | 31.91 | 3104.2 | 9224.3 | vp9-852p60 | 31.91 | 948.0 | 2061.5 | +0.00 | 0.223 | 0.305 | yes | yes |
| c28 | x264-1152p60 | 34.73 | 3967.6 | 11692.6 | x264-1152p60 | 34.71 | 1589.6 | 3513.0 | -0.02 | 0.300 | 0.401 | yes | yes |
| c29 | vp9-720p60 | 29.71 | 2820.2 | 8364.4 | vp9-720p60 | 29.71 | 1046.7 | 2212.2 | +0.00 | 0.264 | 0.371 | yes | yes |
| c30 | x264-1024p30.0018 | 34.94 | 1808.7 | 5389.3 | x264-1024p30.0018 | 34.95 | 1266.1 | 2582.1 | +0.01 | 0.479 | 0.700 | yes | yes |
| c31 | vp9-1024p60 | 37.73 | 1470.0 | 4333.0 | vp9-1024p60 | 37.75 | 653.1 | 1340.9 | +0.02 | 0.309 | 0.444 | yes | yes |
| c32 | x264-1024p60 | 41.61 | 3358.1 | 9989.9 | x264-1024p60 | 41.62 | 658.9 | 1435.2 | +0.01 | 0.144 | 0.196 | yes | yes |
| c33 | vp9-720p60 | 35.32 | 4160.9 | 12378.9 | vp9-720p60 | 35.32 | 1335.4 | 2921.5 | +0.00 | 0.236 | 0.321 | yes | yes |
| c34 | vp9-1080p60 | 35.63 | 2113.6 | 6258.4 | vp9-1080p60 | 35.68 | 1119.1 | 2426.3 | +0.04 | 0.388 | 0.529 | yes | yes |
| c36 | x264-360p60 | 33.03 | 338.3 | 1011.7 | x264-360p60 | 33.08 | 284.2 | 536.2 | +0.05 | 0.530 | 0.840 | yes | yes |
| c37 | vp9-720p60 | 31.71 | 2083.3 | 6173.7 | vp9-720p60 | 31.74 | 1345.6 | 2868.7 | +0.03 | 0.465 | 0.646 | yes | yes |
| c38 | x264-958p60 | 34.79 | 5106.1 | 15119.6 | vp9-1916p60 | 34.77 | 1880.3 | 4103.4 | -0.01 | 0.271 | 0.368 | yes | no |
| c39 | x264-720p60 | 35.11 | 2223.6 | 6573.5 | x264-720p60 | 35.17 | 784.9 | 1984.7 | +0.05 | 0.302 | 0.353 | yes | yes |
| c40 | x264-1080p60 | 46.39 | 2056.1 | 6066.5 | x264-1080p60 | 46.31 | 925.9 | 1931.9 | -0.08 | 0.318 | 0.450 | yes | yes |
| w3-ardour | vp9-720p30.0002 | 57.68 | 1104.2 | 3255.0 | vp9-720p30.0002 | 57.68 | 491.7 | 906.0 | +0.00 | 0.278 | 0.445 | yes | yes |
| w7-flat | vp9-2048p60 | 36.03 | 5196.4 | 15311.4 | vp9-2048p60 | 36.03 | 1999.7 | 4180.1 | +0.00 | 0.273 | 0.385 | yes | yes |

- windows compared: 41; new within 0.3 dB of oracle (or better): 41; same winner: 40
- worst 5 by dB loss: c06 -0.11, c40 -0.08, c03 -0.04, c09 -0.03, c23 -0.02
- CPU-s ratio (new/old): median 0.300; total 0.284
- wall ratio (new/old): median 0.415; total 0.389
- over-limit delivered files: none
- failures: none


### d01-d14

| window | old winner | old dB | old s | old CPU-s | new winner | new dB | new s | new CPU-s | dB diff | CPU ratio | wall ratio | under limit | same winner |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| d01 | vp9-1080p60 | 45.08 | 2389.0 | 7089.9 | vp9-1080p60 | 45.08 | 968.7 | 1850.5 | +0.00 | 0.261 | 0.405 | yes | yes |
| d02 | vp9-1080p60 | 33.92 | 4639.6 | 13129.6 | vp9-1080p60 | 33.91 | 2419.6 | 4659.2 | -0.01 | 0.355 | 0.522 | yes | yes |
| d03 | vp9-720p60 | 35.05 | 1764.5 | 5222.2 | vp9-720p60 | 35.05 | 924.2 | 1923.7 | +0.00 | 0.368 | 0.524 | yes | yes |
| d04 | vp9-1080p60 | 34.97 | 2405.7 | 7156.8 | vp9-1080p60 | 35.04 | 1217.5 | 2681.9 | +0.08 | 0.375 | 0.506 | yes | yes |
| d05 | x264-720p60.0005 | 47.99 | 1535.5 | 4511.8 | x264-720p60.0005 | 48.01 | 521.5 | 1034.5 | +0.02 | 0.229 | 0.340 | yes | yes |
| d06 | vp9-900p60 | 33.03 | 6016.0 | 17777.1 | vp9-900p60 | 33.04 | 1759.5 | 3825.0 | +0.01 | 0.215 | 0.292 | yes | yes |
| d07 | vp9-720p60 | 30.55 | 1610.9 | 4774.6 | vp9-720p60 | 30.56 | 773.4 | 1616.7 | +0.01 | 0.339 | 0.480 | yes | yes |
| d08 | vp9-720p60 | 33.21 | 1999.2 | 5878.8 | vp9-720p60 | 33.21 | 880.4 | 1851.4 | +0.00 | 0.315 | 0.440 | yes | yes |
| d09 | x264-1080p60 | 45.23 | 2272.0 | 6710.7 | x264-1080p60 | 45.24 | 1140.8 | 2295.9 | +0.01 | 0.342 | 0.502 | yes | yes |
| d10 | x264-1024p60 | 43.71 | 1061.7 | 3157.4 | x264-1024p60 | 43.71 | 666.2 | 1383.7 | +0.00 | 0.438 | 0.627 | yes | yes |
| d11 | x264-1000p60 | 40.50 | 1374.4 | 4101.1 | x264-1000p60 | 40.52 | 578.1 | 1257.2 | +0.02 | 0.307 | 0.421 | yes | yes |
| d12 | x264-500p60 | 44.32 | 622.3 | 1856.1 | x264-500p60 | 44.38 | 326.1 | 620.5 | +0.05 | 0.334 | 0.524 | yes | yes |
| d13 | x264-720p30 | 43.70 | 1856.4 | 5540.1 | x264-720p30 | 43.67 | 802.7 | 1607.8 | -0.02 | 0.290 | 0.432 | yes | yes |
| d14 | x264-720p30 | 38.61 | 1592.9 | 4689.9 | x264-720p60 | 38.48 | 1135.1 | 2305.9 | -0.13 | 0.492 | 0.713 | yes | no |

- windows compared: 14; new within 0.3 dB of oracle (or better): 14; same winner: 13
- worst 5 by dB loss: d14 -0.13, d13 -0.02, d02 -0.01, d01 +0.00, d03 +0.00
- CPU-s ratio (new/old): median 0.336; total 0.316
- wall ratio (new/old): median 0.491; total 0.453
- over-limit delivered files: none
- failures: none


### e01-e14

| window | old winner | old dB | old s | old CPU-s | new winner | new dB | new s | new CPU-s | dB diff | CPU ratio | wall ratio | under limit | same winner |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| e01 | vp9-2048p60 | 38.83 | 3442.4 | 10224.6 | vp9-2048p60 | 38.85 | 1695.0 | 3554.2 | +0.03 | 0.348 | 0.492 | yes | yes |
| e02 | x264-2048p60 | 39.39 | 3480.7 | 10302.2 | x264-2048p60 | 39.41 | 1069.6 | 2733.8 | +0.01 | 0.265 | 0.307 | yes | yes |
| e03 | vp9-1080p60 | 33.57 | 3687.5 | 10977.7 | vp9-1080p60 | 33.57 | 1304.6 | 2765.2 | +0.00 | 0.252 | 0.354 | yes | yes |
| e04 | vp9-1080p60 | 34.42 | 2477.7 | 7269.5 | vp9-1080p60 | 34.42 | 1823.2 | 3705.1 | +0.00 | 0.510 | 0.736 | yes | yes |
| e05 | vp9-1080p60 | 37.10 | 3237.2 | 9552.0 | vp9-1080p60 | 37.10 | 1733.2 | 3600.0 | +0.00 | 0.377 | 0.535 | yes | yes |
| e06 | x264-1080p30 | 36.35 | 5672.0 | 16783.2 | x264-1080p60 | 36.46 | 1259.4 | 3042.9 | +0.11 | 0.181 | 0.222 | yes | no |
| e07 | vp9-900p60 | 31.25 | 5954.9 | 17340.1 | vp9-900p60 | 31.24 | 3488.5 | 7098.2 | -0.01 | 0.409 | 0.586 | yes | yes |
| e08 | vp9-720p60 | 31.82 | 1430.9 | 4264.6 | x264-720p60 | 31.62 | 558.1 | 1298.4 | -0.20 | 0.304 | 0.390 | yes | no |
| e09 | x264-720p60 | 46.93 | 960.4 | 2803.4 | x264-720p60 | 47.14 | 389.1 | 921.8 | +0.21 | 0.329 | 0.405 | yes | yes |
| e10 | vp9-720p60 | 80.13 | 649.5 | 1924.3 | vp9-720p60 | 78.54 | 370.8 | 734.3 | -1.59 | 0.382 | 0.571 | yes | yes |
| e11 | vp9-1024p60 | 41.67 | 2623.2 | 7701.8 | vp9-1024p60 | 41.73 | 916.4 | 1728.7 | +0.07 | 0.224 | 0.349 | yes | yes |
| e12 | x264-1080p60 | 41.45 | 5174.9 | 15341.2 | x264-1080p60 | 41.46 | 955.7 | 2222.3 | +0.01 | 0.145 | 0.185 | yes | yes |
| e13 | x264-1024p60 | 41.25 | 973.9 | 2860.2 | x264-1024p60 | 41.24 | 718.0 | 1486.2 | -0.01 | 0.520 | 0.737 | yes | yes |
| e14 | vp9-1916p60 | 35.11 | 3009.9 | 8786.2 | vp9-1916p60 | 35.11 | 1945.5 | 3864.0 | +0.00 | 0.440 | 0.646 | yes | yes |

- windows compared: 14; new within 0.3 dB of oracle (or better): 13; same winner: 12
- worst 5 by dB loss: e10 -1.59, e08 -0.20, e07 -0.01, e13 -0.01, e03 +0.00
- CPU-s ratio (new/old): median 0.338; total 0.307
- wall ratio (new/old): median 0.449; total 0.426
- over-limit delivered files: none
- failures: none

