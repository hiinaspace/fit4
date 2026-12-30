# fit4

Squeeze a video under an upload size limit at the best *measured* quality.

Most "fit my clip under N MB" tools do bitrate arithmetic (size ÷ duration) and
a fixed resolution. fit4 instead encodes the clip several ways (x264 and VP9, a
few resolutions and frame rates), each landed just under the limit. It scores
every candidate against the source with XPSNR and SSIM and keeps the best one.
It also writes an HTML report so you can compare the leaders by eye.

![fit4 report: finals table, per-frame quality chart and A/B flicker viewer](docs/report.webp)

## Run it

You need [uv](https://docs.astral.sh/uv/) and FFmpeg (see below). No install
step: uv fetches and caches fit4 on first use.

```sh
uvx --from git+https://github.com/hiinaspace/fit4 fit4 clip.mp4
```

This writes `clip.fit4.mp4` (or `.webm`, whichever codec won) next to the input,
plus `clip.fit4.d/report.html`. The output path is the only thing printed on
stdout; progress goes to stderr.

```sh
fit4 clip.mp4 --limit 10MB          # any limit: bytes, or B/KB/KiB/MB/MiB
fit4 clip.mp4 -o out.webm           # the suffix picks the codec (.mp4 = x264, .webm = VP9)
fit4 clip.mp4 --no-audio            # drop audio and give its bits to the video
fit4 clip.mp4 --duration 51         # only the first 51 s (also --start 1:30, --end 2:00)
fit4 --help
```

To keep it around: `uv tool install git+https://github.com/hiinaspace/fit4`,
then just `fit4 clip.mp4`.

### Example

A 49 s 1080p60 screen recording (25.7 MB) under the default 4 MiB, here with `--full-grid`. Full
resolution and frame rate won here; on busier footage a lower height or frame
rate often does. The screenshot above is this run's report.

```
$ fit4 live1.mp4 --full-grid
live1.mp4: 1920x1080 60fps 48.8s 25.7MB; limit 4,194,304 B → 687 kbps total
screening 16 candidates (4 at a time, fast presets)
  x264-900p30         4.158 MB    673 kbps  XPSNR 37.468  SSIM 0.9798  (19s, 1 tries)
  x264-1080p30        4.154 MB    673 kbps  XPSNR 40.480  SSIM 0.9860  (23s, 1 tries)
  ...
  vp9-1080p60         4.015 MB    673 kbps  XPSNR 41.977  SSIM 0.9919  (169s, 1 tries)
  ...
  vp9-540p60          4.063 MB    695 kbps  XPSNR 33.072  SSIM 0.9681  (99s, 2 tries)
final encodes: vp9-1080p60, x264-1080p60
  x264-1080p60        4.146 MB    650 kbps  XPSNR 42.182  SSIM 0.9925  (105s, 2 tries)
  vp9-1080p60         4.139 MB    694 kbps  XPSNR 42.125  SSIM 0.9921  (264s, 2 tries)
chose x264-1080p60: 4,145,557 B, XPSNR 42.18 (728s total)
  report: live1.fit4.d/report.html
live1.fit4.mp4
```

### FFmpeg requirements

FFmpeg **7.1 or newer** (the `xpsnr` filter first shipped in 7.1), built with
`libx264`, `libvpx` (VP9) and `libwebp`; `aac` and `libopus` when the clip has
audio. Most current packages qualify (for example Homebrew, Arch, Debian 13 and
nixpkgs `ffmpeg-full`); Ubuntu 24.04's packaged 6.1 is too old, but the static
builds linked from <https://ffmpeg.org/download.html> work anywhere.

fit4 checks at startup and names whatever is missing:

```
fit4: ffmpeg 6.1.1 lacks: xpsnr filter (the xpsnr filter arrived in FFmpeg 7.1).
```

If you only lack one encoder, `--codecs x264` or `--codecs vp9` skips the other.

## How long it takes

fit4 measures the clip for a few seconds, then runs a handful of full encodes instead of the whole grid. On 8 CPU
threads of a desktop, with the fast libvpx:

| clip | default | `--full-grid` | XPSNR lost |
|---|---|---|---|
| 65 s game, 1080p90 | 8.4 min, 3 encodes | 36.9 min, 33 encodes | 0.2 dB |
| 29 s game, 1080p90 | 5.8 min, 3 encodes | 16.8 min, 29 encodes | 0.1 dB |
| 38 s screen recording, 1080p60 | 4.8 min, 7 encodes | 8.3 min, 26 encodes | 0.05 dB |
| 45 s screen recording, 1400p30 | 3.6 min, 12 encodes | 6.4 min, 28 encodes | none |

Over 21 clips the default's pick scored a median 0.03 dB under the full grid's. The worst were 1.7 dB on motion
graphics already at 57 dB, past what is visible, and 0.6 dB on a greyscale clip under 1 MiB.

| flag | default | effect |
|---|---|---|
| `--full-grid` | off | encode every codec, height and frame rate, then the leaders again as finals |
| `--codecs x264` | `x264,vp9` | restrict codecs |
| `--fps-divs 1` | `1,2` | never consider half the frame rate |
| `--decoder cpu` | `auto` | never read the source on the graphics card |
| `--scales 1,0.667` | `1,0.833,0.667,0.5` | fewer heights |
| `--finals N`, `--jobs N`, `--flat-layout` | `2`, CPU budget, off | with `--full-grid`: finals, most encodes at once, old scheduling |

### What it encodes, and why

Replaying 69 full-grid runs showed that most of the grid never wins (`eval/policy/replay.py`). What is left to
decide, fit4 measures (`src/fit4/plan.py`; the figures land in `plan.json`):

1. **Which height VP9 can reach.** libvpx cannot go below a bitrate floor, so a tall frame may never get under the
   limit. A 4 s sample encoded at VP9's lowest quality gives each height's floor. fit4 encodes the tallest height
   whose budget is at least 2x that; between 1.6x and 2x the outcome is open, so it runs
   with a lower height beside it and is dropped if it goes over.
2. **x264 or VP9.** No cheap measurement settled this, so x264 is encoded at the same height at the same time. It
   mostly uses threads libvpx leaves idle.
3. **Half the frame rate.** Scoring the source against itself with every second frame dropped gives the best score
   any half-rate encode could reach. Only when that is 2.5 dB above the finished encodes (doubled frames, or a
   budget so tight that judder is the smaller error) are half-rate versions encoded too.
4. **A taller frame.** Scaling a frame down and back up caps what a height can score, and on screen text that cap is
   low. When the best encode so far is within 8 dB of its height's cap, the tallest height is encoded too.

With `--codecs x264` there is no floor to measure, so the sample is encoded at three qualities per height and the
best predicted height is encoded, plus the second if it is within 0.5 dB.

If the measurement fails or nothing fits, fit4 falls back to the full grid. An encode counts as done from 95% of the
limit up; one that lands over it, or lower, is corrected and rerun.

## What the report shows

- **Finals**: the slow-preset encodes, their size as a share of the limit,
  XPSNR and SSIM, and which one was written.
- **Per-frame XPSNR chart** for the finals, to see where each one falls apart.
- **A/B flicker viewer** at the worst frame of each third of the clip: keys
  `1`–`9` pick the source or a candidate, `space` flips between the last two,
  `z` cycles fit / 1:1 / 2×, arrows change frame.
- The final videos, and with `--full-grid` the screening table. `results.json` holds the numbers.

## How it works

1. Probe the source and normalize to limited-range bt709 yuv420p (full-range
   `yuvj420p` game and phone captures are the usual offenders).
2. **Measure** what decides the sweep and pick the encodes worth running (above).
3. **Encode** them (x264 at `veryslow`, VP9 2-pass at `-cpu-used 3`), correcting the bitrate until each lands in
   95-100% of the limit.
4. **Score** each at the source's display size and frame rate: XPSNR (reported as (4Y+U+V)/6) and SSIM.
   Candidates are upscaled (bicubic) and frame-duplicated first, so low-resolution and low-frame-rate ones pay for
   what a viewer would see. The higher scorer wins.

`--full-grid` replaces steps 2 and 3 with a fast size-fitted encode of every candidate, then finals of the best.

Keyframes are spaced about 20 s apart, which suits screen recordings and game
captures with mostly static backgrounds.

## Behaviour worth knowing

- A source that is already under the limit, in an mp4 (H.264/AAC) or webm
  (VP8/VP9, Opus/Vorbis) a site would take, is left alone; `--force` re-encodes.
- Audio is kept by default (AAC 96 kbps in mp4, Opus 64 kbps in webm, at most
  stereo) and its bits come out of the budget. A clip too long to leave a usable
  video bitrate is refused with a suggestion.
- `--board` presets (`4chan`, the default: 4 MiB; `wsg`: 6 MiB) also cap the
  output dimension at 2048 px and warn past a reported maximum duration. These
  limits are community-reported, not official. `--limit` overrides the size.
- XPSNR doesn't model judder, so comparing a 30 fps and a 60 fps candidate by
  score alone is rough. The report's videos are there for that call.

Exit codes: 0 done (or nothing to do), 1 an encode failed or nothing fit,
2 bad arguments or unusable input, 3 FFmpeg missing or lacking a feature,
130 interrupted.

## Decoding on the graphics card

Every encode reads the source again. HEVC (what many recorders and phones write) is slow to decode on a CPU, so with an
NVIDIA card and an FFmpeg that has `cuda`, fit4 lets the card decode it. Sweeps of four HEVC clips (1080p90 and 4K30)
took 6 to 18% less time on an RTX 4090 and 8 CPU threads, and the chosen video was the same, bit for bit. Encoding
stays on the CPU. The card used about 1 GB of its memory.

`--decoder auto|cpu|gpu` (default `auto`):

- `auto`: use the card for HEVC clips of more than about 4 s of 1080p90, after decoding a few frames both ways to see
  that they match exactly. h264 and AV1 stay on the CPU: the card made h264 slower and AV1 no better.
- `cpu`: never use the card.
- `gpu`: use the card or exit with an error (exit 2) saying why not.

If the card fails during a run, fit4 says so once, redoes that step on the CPU and stays there. The progress log has a
line `decoding: ...`, and `results.json` has a `decoder` object (`hwaccel`, `reason`, `fell_back`).

## Faster VP9 (optional libvpx)

VP9 is most of a sweep's time. fit4 can run its VP9 encodes with a faster build of libvpx, shipped as the
`libvpx-fit4` wheel (Linux x86-64). It is a drop-in `libvpx.so.12`: fit4 puts its directory first on
`LD_LIBRARY_PATH` for the VP9 ffmpeg calls only, and asks ffmpeg which library it actually loaded. An ffmpeg that
links libvpx statically or under another soname ignores it, and then the stock library runs.

On Linux x86-64 the wheel installs with fit4, from the [libvpx-fit4](https://github.com/hiinaspace/libvpx-fit4)
releases (source, patches and measurements are there). `FIT4_LIBVPX_DIR` points fit4 at another directory holding a
`libvpx.so.12` instead.

`--libvpx auto|stock|fast` (default `auto`):

- `auto`: use the fast library when it is installed and your ffmpeg loads it; otherwise the stock one. If a VP9
  encode fails on the fast library, fit4 says so once, switches the run to stock and redoes that encode.
- `stock`: never use it.
- `fast`: use it or exit with an error (exit 2) saying why not; no fallback.

To see which one ran: the progress log has a line `VP9 encoder: ...`, and `results.json` has a `vp9_encoder`
object (`backend`, `version`, `reason`, `fell_back`; null when VP9 was not swept). The fast library's version ends
in `-fit4.<n>`; ffmpeg prints it at `-v info` when it opens the encoder.

### `fit4 bench`

```sh
fit4 bench clip.mp4          # 6 s of the clip, at most 720p, 1000 kbps, 3 rounds, 4 threads
fit4 bench --help            # --rounds --threads --height --kbps --seconds --json
```

It runs fit4's own screening-preset VP9 two-pass encode with stock and with fast libvpx through your ffmpeg,
interleaved, and prints min and median wall and CPU time per pass, output size, and XPSNR of one output per backend.
If the fast library is absent or your ffmpeg ignores it, it prints `incompatible: <reason>` and your system facts
and exits 0. It writes `fit4-bench.json` (or `--json PATH`) with the CPU model and AVX flags, core count, kernel,
ffmpeg and fit4 versions, both encoder version lines, the clip's name and sha256 (no paths) and every round's
numbers. Please send that file back. Without a clip path it downloads a pinned 31 MB test clip (CC0) into `~/.cache/fit4`.

Measured on one Ryzen 7 9800X3D: `fit4 bench` on the pinned clip took 15.8 s with stock and 7.9 s with fast (both
passes, wall); a whole default `fit4` run on a 20 s 1080p60 clip took 298 s and 185 s and picked the same variant
at the same size, XPSNR 32.69 and 32.63 dB. Not measured on other CPUs yet.

## Development

```sh
uv run pytest        # pure tests, plus a few seconds of real encodes when FFmpeg 7.1+ is on PATH
uv run ruff check && uv run ruff format --check && uv run ty check
```

No runtime dependencies beyond the Python standard library and FFmpeg.

## License

Public domain ([Unlicense](LICENSE)).
