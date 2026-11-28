# fast3 results (half-rate check, one-try floor exception, XPSNR scoring fix)

Rules, constants and the offline evidence they come from are frozen in `PREREG-fast3.md` (committed before any fast3 data).
Ground truth is the full sweep (oracle tooling, ncpu pinned to 16). Miss = more than 0.3 dB under the oracle.

## Summary

| set | n | within 0.3 dB | same winner | misses | CPU-s ratio (total) | wall ratio (total) | over-limit files |
|---|---|---|---|---|---|---|---|
| old 41 (c01-c40 less c35, w3, w7), fast3 | 41 | 41 | 40 | none | 0.276 (fast2: 0.259) | 0.382 | 0 |
| new 14 (d01-d14, held out) | 14 | 13 | 12 | d02 -0.86 dB | 0.295 | 0.418 | 0 |

- The old 41 were used to set the rule; the d windows were drawn after the freeze (seed 20261128, dup-ratio screen 0.30 per amendment A1). Only the d result is out-of-sample.
- c30 (half-rate source, fast2 miss of -3.89 dB) is now caught: half-rate x264 screened +3.75 dB over the 60 fps final, the final landed at 34.95 vs oracle 34.94.
- c15 (fast2 miss of -0.51 dB) is recovered: the floor try ran vp9-1080p60 at ratio 1.88x and it matched the oracle (32.78).
- c10 (failed once in fast2 with "no XPSNR") ran clean in the batch: no audio in scoring commands, parse tolerates interleaved stderr (tests/test_metrics.py).
- CPU: fast3 adds 6.6% over fast2 on the old 41 (0.259 -> 0.276), against the offline estimates of +9.3% (half-rate) and +4.0% (floor try). Pods shared nodes, so ratios carry contention noise.
- No error JSONs; no windows retried.

## Misses and notable differences (new 14)

- d02 (-0.86 dB). Oracle winner vp9-1080p60 33.92; fast3 delivered vp9-720p60 33.06. The 1080p VP9 candidate was floor-pruned at 1.53x. The floor try ran one encode and it overshot the limit (4.88 MB against 4.19 MB, "never got under the limit"), so there was no retry (max one round, one encode by design). The oracle's rate-correction rounds do get under the limit. Cause: the one-try exception at a low ratio (1.53, near the 1.5 lower bound) wastes an encode and misses. The 1.5 bound came from the 3 offline cases; d02 is evidence that it is too low or that the try needs a second correction pass. Not changed in this round, since the rule is frozen.
- d14 (-0.13 dB, inside tolerance). Oracle winner x264-720p30 38.61; fast3 chose x264-720p60 38.48. The half-rate screen read -0.71 dB at 30 fps against a margin of -0.5 dB, so it was not promoted. The oracle gap was -0.13 dB.
- d06: floor try ran (1.77x), no gain, no loss, one wasted encode.
- c38: different winner (vp9-1916p60 against x264-958p60) at -0.01 dB. Floor try ran at 1.83x.
- Half-rate: 7 of the 14 d windows were dup-ratio candidates (d01, d05, d08, d10, d11, d12, d13). Only d13 has a 30 fps oracle winner (x264-720p30); fast3 also delivered 30 fps there (the leader was already at half rate, so the check skipped it). d14 is a 30 fps oracle winner that was not a dup candidate (dup 0.003) and was missed by 0.13 dB. So there is no out-of-sample case where the new check itself changed an outcome; c30 is the only one.

## Not checked

- The half-rate rule's out-of-sample recall: no d window exercised the check's positive path.
- The floor try's leader-is-VP9 condition and the 1.5 lower bound rest on 3 offline cases plus d02, d06, c15, c38.
- The d windows' dup-ratio threshold was amended (0.40 to 0.30) after seeing ratios, not outcomes. 27 unreadable recordings were skipped.
- CPU and wall ratios were measured with pods contending for nodes.

## Old 41 windows

| window | old winner | old dB | old s | old CPU-s | new winner | new dB | new s | new CPU-s | dB diff | CPU ratio | wall ratio | under limit | same winner |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| c01 | x264-720p60 | 36.77 | 1871.2 | 5529.7 | x264-720p60 | 36.79 | 542.1 | 1276.5 | +0.03 | 0.231 | 0.290 | yes | yes |
| c02 | x264-1024p60 | 41.97 | 1081.9 | 3199.2 | x264-1024p60 | 42.00 | 737.2 | 1531.0 | +0.03 | 0.479 | 0.681 | yes | yes |
| c03 | vp9-1024p60 | 39.17 | 1767.2 | 5283.3 | vp9-1024p60 | 39.13 | 564.1 | 1253.7 | -0.04 | 0.237 | 0.319 | yes | yes |
| c04 | x264-1024p60 | 42.00 | 1802.9 | 5376.0 | x264-1024p60 | 42.01 | 949.8 | 2043.3 | +0.01 | 0.380 | 0.527 | yes | yes |
| c05 | vp9-1024p60 | 34.05 | 2853.6 | 8426.0 | vp9-1024p60 | 34.06 | 1174.0 | 2396.4 | +0.01 | 0.284 | 0.411 | yes | yes |
| c06 | x264-1080p60 | 47.55 | 1230.1 | 3636.8 | x264-1080p60 | 47.43 | 786.9 | 1557.3 | -0.11 | 0.428 | 0.640 | yes | yes |
| c07 | vp9-1080p60 | 38.04 | 2486.5 | 7230.6 | vp9-1080p60 | 38.14 | 1223.6 | 2506.4 | +0.10 | 0.347 | 0.492 | yes | yes |
| c08 | vp9-1080p60 | 34.08 | 4875.5 | 14267.2 | vp9-1080p60 | 34.12 | 2016.0 | 4345.5 | +0.04 | 0.305 | 0.413 | yes | yes |
| c09 | vp9-1080p60 | 38.24 | 3333.3 | 9838.2 | vp9-1080p60 | 38.20 | 1094.4 | 2331.2 | -0.03 | 0.237 | 0.328 | yes | yes |
| c10 | x264-720p30.001 | 36.47 | 1465.7 | 4286.9 | x264-720p30.001 | 36.51 | 898.4 | 1742.3 | +0.04 | 0.406 | 0.613 | yes | yes |
| c11 | vp9-720p60.0008 | 35.86 | 1289.3 | 3757.2 | vp9-720p60.0008 | 35.86 | 868.9 | 1733.0 | +0.00 | 0.461 | 0.674 | yes | yes |
| c12 | x264-540p60 | 29.12 | 8649.1 | 25818.4 | x264-540p60 | 29.24 | 1161.4 | 2666.7 | +0.11 | 0.103 | 0.134 | yes | yes |
| c13 | x264-720p60 | 36.85 | 1267.1 | 3760.3 | x264-720p60 | 36.89 | 505.3 | 1185.0 | +0.03 | 0.315 | 0.399 | yes | yes |
| c14 | vp9-720p60 | 94.36 | 718.3 | 2135.6 | vp9-720p60 | 94.36 | 277.4 | 590.0 | +0.00 | 0.276 | 0.386 | yes | yes |
| c15 | vp9-1080p60 | 32.78 | 6432.3 | 19133.7 | vp9-1080p60 | 32.78 | 2207.4 | 4721.5 | +0.00 | 0.247 | 0.343 | yes | yes |
| c16 | x264-720p60 | 33.25 | 1809.6 | 5349.8 | x264-720p60 | 33.36 | 632.8 | 1419.3 | +0.11 | 0.265 | 0.350 | yes | yes |
| c17 | x264-958p60 | 32.54 | 4496.1 | 13353.0 | x264-958p60 | 32.55 | 1740.2 | 3950.8 | +0.01 | 0.296 | 0.387 | yes | yes |
| c18 | vp9-720p60 | 40.34 | 1689.2 | 5037.6 | vp9-720p60 | 40.34 | 719.5 | 1555.7 | +0.00 | 0.309 | 0.426 | yes | yes |
| c19 | vp9-720p60 | 39.79 | 1640.5 | 4884.3 | vp9-720p60 | 39.79 | 796.4 | 1701.5 | +0.00 | 0.348 | 0.485 | yes | yes |
| c20 | vp9-720p60 | 31.12 | 1722.1 | 5029.3 | vp9-720p60 | 31.13 | 1321.5 | 2692.1 | +0.00 | 0.535 | 0.767 | yes | yes |
| c21 | vp9-1024p60 | 37.26 | 2271.8 | 6763.9 | vp9-1024p60 | 37.25 | 946.3 | 1900.7 | -0.01 | 0.281 | 0.417 | yes | yes |
| c22 | x264-720p60 | 43.92 | 1956.9 | 5834.0 | x264-720p60 | 43.97 | 398.9 | 960.6 | +0.05 | 0.165 | 0.204 | yes | yes |
| c23 | x264-720p60 | 39.64 | 2414.3 | 7206.8 | x264-720p60 | 39.62 | 641.0 | 1389.5 | -0.02 | 0.193 | 0.266 | yes | yes |
| c24 | x264-1080p60 | 42.30 | 1983.2 | 5797.7 | x264-1080p60 | 42.36 | 1077.9 | 2534.0 | +0.06 | 0.437 | 0.544 | yes | yes |
| c25 | x264-720p60 | 29.80 | 3196.3 | 9564.1 | x264-720p60 | 29.80 | 845.1 | 1831.1 | +0.00 | 0.191 | 0.264 | yes | yes |
| c26 | x264-1080p60 | 45.34 | 2547.8 | 7525.4 | x264-1080p60 | 45.32 | 1037.6 | 2105.8 | -0.02 | 0.280 | 0.407 | yes | yes |
| c27 | vp9-852p60 | 31.91 | 3104.2 | 9224.3 | vp9-852p60 | 31.91 | 919.3 | 2019.6 | +0.00 | 0.219 | 0.296 | yes | yes |
| c28 | x264-1152p60 | 34.73 | 3967.6 | 11692.6 | x264-1152p60 | 34.71 | 1524.1 | 3306.6 | -0.02 | 0.283 | 0.384 | yes | yes |
| c29 | vp9-720p60 | 29.71 | 2820.2 | 8364.4 | vp9-720p60 | 29.71 | 994.6 | 2130.2 | +0.00 | 0.255 | 0.353 | yes | yes |
| c30 | x264-1024p30.0018 | 34.94 | 1808.7 | 5389.3 | x264-1024p30.0018 | 34.95 | 1268.8 | 2596.4 | +0.01 | 0.482 | 0.701 | yes | yes |
| c31 | vp9-1024p60 | 37.73 | 1470.0 | 4333.0 | vp9-1024p60 | 37.75 | 848.9 | 1981.6 | +0.02 | 0.457 | 0.577 | yes | yes |
| c32 | x264-1024p60 | 41.61 | 3358.1 | 9989.9 | x264-1024p60 | 41.62 | 717.3 | 1543.8 | +0.01 | 0.155 | 0.214 | yes | yes |
| c33 | vp9-720p60 | 35.32 | 4160.9 | 12378.9 | vp9-720p60 | 35.32 | 1216.0 | 2445.3 | +0.00 | 0.198 | 0.292 | yes | yes |
| c34 | vp9-1080p60 | 35.63 | 2113.6 | 6258.4 | vp9-1080p60 | 35.68 | 1094.8 | 2446.0 | +0.04 | 0.391 | 0.518 | yes | yes |
| c36 | x264-360p60 | 33.03 | 338.3 | 1011.7 | x264-360p60 | 33.08 | 271.9 | 522.2 | +0.05 | 0.516 | 0.804 | yes | yes |
| c37 | vp9-720p60 | 31.71 | 2083.3 | 6173.7 | vp9-720p60 | 31.74 | 1263.9 | 2585.1 | +0.03 | 0.419 | 0.607 | yes | yes |
| c38 | x264-958p60 | 34.79 | 5106.1 | 15119.6 | vp9-1916p60 | 34.77 | 1892.6 | 4105.3 | -0.01 | 0.272 | 0.371 | yes | no |
| c39 | x264-720p60 | 35.11 | 2223.6 | 6573.5 | x264-720p60 | 35.17 | 531.0 | 1226.7 | +0.05 | 0.187 | 0.239 | yes | yes |
| c40 | x264-1080p60 | 46.39 | 2056.1 | 6066.5 | x264-1080p60 | 46.31 | 960.4 | 1948.9 | -0.08 | 0.321 | 0.467 | yes | yes |
| w3-ardour | vp9-720p30.0002 | 57.68 | 1104.2 | 3255.0 | vp9-720p30.0002 | 57.68 | 505.6 | 911.7 | +0.00 | 0.280 | 0.458 | yes | yes |
| w7-flat | vp9-2048p60 | 36.03 | 5196.4 | 15311.4 | vp9-2048p60 | 36.03 | 2029.7 | 4305.8 | +0.00 | 0.281 | 0.391 | yes | yes |

- windows compared: 41; new within 0.3 dB of oracle (or better): 41; same winner: 40
- worst 5 by dB loss: c06 -0.11, c40 -0.08, c03 -0.04, c09 -0.03, c23 -0.02
- CPU-s ratio (new/old): median 0.283; total 0.276
- wall ratio (new/old): median 0.407; total 0.382
- over-limit delivered files: none
- failures: none

## New 14 windows (d01-d14)

| window | old winner | old dB | old s | old CPU-s | new winner | new dB | new s | new CPU-s | dB diff | CPU ratio | wall ratio | under limit | same winner |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| d01 | vp9-1080p60 | 45.08 | 2389.0 | 7089.9 | vp9-1080p60 | 45.08 | 1007.2 | 1946.8 | +0.00 | 0.275 | 0.422 | yes | yes |
| d02 | vp9-1080p60 | 33.92 | 4639.6 | 13129.6 | vp9-720p60 | 33.06 | 1139.2 | 2479.5 | -0.86 | 0.189 | 0.246 | yes | no |
| d03 | vp9-720p60 | 35.05 | 1764.5 | 5222.2 | vp9-720p60 | 35.05 | 953.7 | 1961.3 | +0.00 | 0.376 | 0.540 | yes | yes |
| d04 | vp9-1080p60 | 34.97 | 2405.7 | 7156.8 | vp9-1080p60 | 35.04 | 1165.8 | 2533.0 | +0.08 | 0.354 | 0.485 | yes | yes |
| d05 | x264-720p60.0005 | 47.99 | 1535.5 | 4511.8 | x264-720p60.0005 | 48.01 | 521.5 | 1036.0 | +0.02 | 0.230 | 0.340 | yes | yes |
| d06 | vp9-900p60 | 33.03 | 6016.0 | 17777.1 | vp9-900p60 | 33.04 | 1809.0 | 3917.7 | +0.01 | 0.220 | 0.301 | yes | yes |
| d07 | vp9-720p60 | 30.55 | 1610.9 | 4774.6 | vp9-720p60 | 30.56 | 789.3 | 1683.2 | +0.01 | 0.353 | 0.490 | yes | yes |
| d08 | vp9-720p60 | 33.21 | 1999.2 | 5878.8 | vp9-720p60 | 33.21 | 875.5 | 1825.7 | +0.00 | 0.311 | 0.438 | yes | yes |
| d09 | x264-1080p60 | 45.23 | 2272.0 | 6710.7 | x264-1080p60 | 45.24 | 1142.0 | 2284.2 | +0.01 | 0.340 | 0.503 | yes | yes |
| d10 | x264-1024p60 | 43.71 | 1061.7 | 3157.4 | x264-1024p60 | 43.71 | 639.7 | 1315.4 | +0.00 | 0.417 | 0.603 | yes | yes |
| d11 | x264-1000p60 | 40.50 | 1374.4 | 4101.1 | x264-1000p60 | 40.52 | 579.5 | 1259.0 | +0.02 | 0.307 | 0.422 | yes | yes |
| d12 | x264-500p60 | 44.32 | 622.3 | 1856.1 | x264-500p60 | 44.38 | 367.0 | 710.3 | +0.05 | 0.383 | 0.590 | yes | yes |
| d13 | x264-720p30 | 43.70 | 1856.4 | 5540.1 | x264-720p30 | 43.67 | 789.4 | 1575.2 | -0.02 | 0.284 | 0.425 | yes | yes |
| d14 | x264-720p30 | 38.61 | 1592.9 | 4689.9 | x264-720p60 | 38.48 | 1226.4 | 2465.7 | -0.13 | 0.526 | 0.770 | yes | no |

- windows compared: 14; new within 0.3 dB of oracle (or better): 13; same winner: 12
- worst 5 by dB loss: d02 -0.86, d14 -0.13, d13 -0.02, d01 +0.00, d03 +0.00
- CPU-s ratio (new/old): median 0.325; total 0.295
- wall ratio (new/old): median 0.461; total 0.418
- over-limit delivered files: none
- failures: none
