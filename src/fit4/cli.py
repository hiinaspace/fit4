"""Command line: argument parsing, input checks, exit codes."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import replace
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from rich.console import Console
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    SpinnerColumn,
    TextColumn,
    TimeElapsedColumn,
    TimeRemainingColumn,
)

from . import bench, ff, hwdec, plan, report, vpxlib
from .boards import BOARDS, Board
from .encode import EXT, Candidate, FirstPassCache, budget_kbps
from .layout import Layout, available_cpus, plan_layout
from .probe import BadInput, Source, probe, trim
from .search import Trial, grid, pick_finalists, run_trials

# Exit codes (also in --help and the README).
OK, FAILED, USAGE, NO_FFMPEG, INTERRUPTED = 0, 1, 2, 3, 130
# Below this video bitrate neither encoder produces anything watchable.
MIN_VIDEO_KBPS = 30
# The quick sweep accepts a first try from here up: a retry doubles the wait and gains under 0.2 dB.
QUICK_LOW = 0.95

EPILOG = """\
examples:
  fit4 clip.mp4                          4 MiB
  fit4 clip.mp4 --limit 10MB             any byte limit (B, KB, KiB, MB, MiB)
  fit4 clip.mp4 --full-grid              encode every candidate (slow)
  fit4 bench [clip.mp4]                  time stock against the faster libvpx on this machine (fit4 bench --help)

time: a few seconds of measuring, then two or three full encodes, usually a few
minutes in all. It grows with clip length and frame rate. --full-grid encodes
all 16 candidates and takes several times longer.

exit codes: 0 done (or nothing to do), 1 an encode failed or nothing fit,
2 bad arguments or unusable input, 3 ffmpeg missing or lacking a feature,
130 interrupted.
"""

_UNITS = {"": 1, "b": 1, "kb": 1000, "kib": 1024, "mb": 1000**2, "mib": 1024**2, "gb": 1000**3, "gib": 1024**3}


def parse_size(text: str) -> int:
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([a-zA-Z]*)\s*", text)
    unit = m and m.group(2).lower()
    if not m or unit not in _UNITS:
        raise argparse.ArgumentTypeError(f"{text!r}: want bytes, or a number with B, KB, KiB, MB or MiB")
    n = int(float(m.group(1)) * _UNITS[unit])
    if n <= 0:
        raise argparse.ArgumentTypeError("limit must be positive")
    return n


def _csv(conv, check, what):
    def parse(text: str):
        try:
            vals = [conv(x) for x in text.split(",") if x.strip()]
        except ValueError:
            vals = []
        if not vals or not all(check(v) for v in vals):
            raise argparse.ArgumentTypeError(f"{text!r}: want a comma list of {what}")
        return vals

    return parse


parse_codecs = _csv(str.strip, lambda c: c in EXT, f"codecs from {', '.join(EXT)}")
parse_scales = _csv(float, lambda s: 0 < s <= 1, "height scales in (0, 1]")
parse_divs = _csv(int, lambda d: d >= 1, "whole framerate divisors >= 1")


def parse_time(text: str) -> float:
    """Seconds, M:SS or H:MM:SS (fractions allowed)."""
    try:
        parts = [float(p) for p in text.split(":")]
    except ValueError:
        parts = []
    if not 1 <= len(parts) <= 3 or any(p < 0 for p in parts):
        raise argparse.ArgumentTypeError(f"{text!r}: want seconds, M:SS or H:MM:SS")
    secs = 0.0
    for p in parts:
        secs = secs * 60 + p
    return secs


def parse_reel(text: str) -> tuple[int, float]:
    m = re.fullmatch(r"(\d+)x(\d+(?:\.\d+)?)", text.strip())
    if not m or int(m.group(1)) < 1 or float(m.group(2)) <= 0:
        raise argparse.ArgumentTypeError(f"{text!r}: want NxS, e.g. 3x2 for three 2-second slices")
    return int(m.group(1)), float(m.group(2))


def positive(text: str) -> int:
    try:
        n = int(text)
    except ValueError:
        n = 0
    if n < 1:
        raise argparse.ArgumentTypeError(f"{text!r}: want a whole number >= 1")
    return n


def build_parser() -> argparse.ArgumentParser:
    try:
        ver = version("fit4")
    except PackageNotFoundError:
        ver = "unknown"
    ap = argparse.ArgumentParser(
        prog="fit4",
        description="Squeeze a video under an upload size limit at the best measured quality. "
        "Screens x264 and VP9 at several sizes and frame rates, scores each with XPSNR/SSIM, "
        "final-encodes the leaders, and writes the winner plus an A/B report.html.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("input", type=Path, help="source video (anything ffmpeg can read)")
    ap.add_argument(
        "-o",
        "--output",
        type=Path,
        help="output file; default <input>.fit4.mp4|webm. A .mp4/.webm suffix picks the codec",
    )
    ap.add_argument("--limit", type=parse_size, help="size limit, e.g. 4MiB, 10MB, 8000000; default 4MiB")
    ap.add_argument(
        "--board",
        choices=sorted(BOARDS),
        default="4chan",
        help="upload preset: size limit, max dimension, duration warning (default: %(default)s); --limit overrides its size",
    )
    ap.add_argument("--codecs", type=parse_codecs, help="comma list from x264,vp9 (default: both)")
    ap.add_argument(
        "--scales",
        type=parse_scales,
        default="1,0.833,0.667,0.5",
        help="height scales to screen (default: %(default)s)",
    )
    ap.add_argument(
        "--fps-divs", type=parse_divs, default="1,2", help="frame rate divisors to screen (default: %(default)s)"
    )
    ap.add_argument(
        "--finals",
        type=positive,
        default=2,
        help="with --full-grid: slow-preset encodes of the leaders (default: %(default)s)",
    )
    ap.add_argument(
        "--jobs",
        type=positive,
        help="with --full-grid: most encodes at once (default: as many as the CPU budget allows; with --flat-layout, 4)",
    )
    ap.add_argument(
        "--flat-layout",
        action="store_true",
        help="with --full-grid, old scheduling: --jobs equal workers sharing the CPUs evenly, instead of VP9 jobs of 4 threads side by side",
    )
    ap.add_argument("--start", type=parse_time, default=0.0, help="trim: start here (seconds, M:SS or H:MM:SS)")
    ap.add_argument("--duration", type=parse_time, help="trim: encode only this much from --start (e.g. 51)")
    ap.add_argument("--end", type=parse_time, help="trim: stop here instead of using --duration")
    ap.add_argument(
        "--full-grid",
        action="store_true",
        help="encode every codec, height and frame rate, then the leaders again as finals (about 7x slower)",
    )
    ap.add_argument(
        "--libvpx",
        choices=vpxlib.MODES,
        default="auto",
        help="libvpx for VP9 encodes: auto = the faster build when it is installed and this ffmpeg loads it, else "
        "the stock one; stock = never use it; fast = require it (default: %(default)s)",
    )
    ap.add_argument(
        "--decoder",
        choices=hwdec.MODES,
        default="auto",
        help="what decodes the source: auto = an NVIDIA graphics card for HEVC clips it reads exactly as the CPU does, "
        "else the CPU; cpu = never use the card; gpu = require it (default: %(default)s)",
    )
    ap.add_argument("--no-audio", action="store_true", help="drop the audio track (frees its bits for video)")
    ap.add_argument("--force", action="store_true", help="re-encode even if the source already fits")
    ap.add_argument("--work", type=Path, help="work and report directory; default <input>.fit4.d next to the input")
    ap.add_argument("--version", action="version", version=f"%(prog)s {ver}")
    return ap


CONSOLE = Console(stderr=True, highlight=False)


def log(msg: str) -> None:
    CONSOLE.print(msg, markup=False, soft_wrap=True)


def run_stage(name: str, src, cands, limit, work, **kw):
    """run_trials under a progress bar (one per stage, so the ETA isn't skewed by slower final presets)."""
    with Progress(
        TextColumn("{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
        TimeElapsedColumn(),
        TextColumn("eta"),
        TimeRemainingColumn(),
        console=CONSOLE,
        transient=True,
    ) as prog:
        task = prog.add_task(name, total=len(cands))
        return run_trials(src, cands, limit, work, log=log, on_done=lambda: prog.advance(task), **kw)


def already_fits(src: Source, board: Board, limit: int, audio: bool) -> bool:
    """True when the source could be uploaded as-is: under the limit, in a format the target takes."""
    if src.size > limit or max(src.width, src.height) > board.max_dim:
        return False
    ext = src.path.suffix.lower()
    ok_video = (ext == ".mp4" and src.video_codec == "h264") or (ext == ".webm" and src.video_codec in ("vp8", "vp9"))
    if not src.has_audio or not audio:
        # With --no-audio a source that has audio still needs a re-encode to drop it.
        return ok_video and not src.has_audio
    ok_audio = src.audio_codec == ("aac" if ext == ".mp4" else "opus") or (
        ext == ".webm" and src.audio_codec == "vorbis"
    )
    return ok_video and ok_audio


def codecs_for(args: argparse.Namespace, board: Board) -> list[str]:
    codecs = args.codecs or list(board.codecs)
    if args.output and args.output.suffix.lower() in (".mp4", ".webm"):
        want = [c for c, e in EXT.items() if "." + e == args.output.suffix.lower()]
        if args.codecs and not set(codecs) & set(want):
            raise BadInput(f"--output {args.output.name} needs codec {want[0]}, but --codecs is {','.join(codecs)}")
        codecs = [c for c in codecs if c in want]
    elif args.output:
        raise BadInput(f"--output {args.output.name}: use a .mp4 (x264) or .webm (vp9) name")
    return codecs


def quick_sweep(src: Source, cands: list[Candidate], limit: int, work: Path, audio: bool, cache) -> list[Trial]:
    """Encode only what plan.py says can win. Empty if the measurements fail or nothing fits: sweep the grid then."""
    cpus = available_cpus()
    try:
        with Progress(
            SpinnerColumn(), TextColumn("{task.description}"), TimeElapsedColumn(), console=CONSOLE, transient=True
        ) as prog:
            prog.add_task("measuring the clip", total=None)
            facts = plan.measure(src, cands, limit, audio, work / "probe", cpus)
    except (subprocess.CalledProcessError, RuntimeError) as e:
        log(f"measuring the clip failed ({e}); sweeping the full grid")
        return []
    chosen: dict[str, str] = {}

    def encode(name: str, picks: dict[Candidate, str], hedged: frozenset[Candidate] = frozenset()) -> list[Trial]:
        for c, why in picks.items():
            log(f"  {c.label():<18} {why}")
            chosen[c.label()] = why
        (work / "plan.json").write_text(json.dumps({"facts": facts.to_dict(), "encoded": chosen}, indent=1))
        # All at once, each with half the CPUs: libvpx leaves many of its threads idle, x264 fills them.
        th = max(2, min(8, cpus // 2))
        each = dict.fromkeys(EXT, th)
        try:
            return run_stage(
                name, src, list(picks), limit, work, final=True, layout=Layout(th * len(picks), len(picks), each, each),
                audio=audio, cache=cache, low=QUICK_LOW, hedged=hedged,
            )  # fmt: skip
        except RuntimeError as e:
            log(f"  {e}")
            return []

    first = plan.first_round(facts, cands)
    log(f"measured the clip in {facts.seconds:.0f}s; encoding {len(first)} of {len(cands)} candidates")
    vp9 = [c for c in first if c.codec == "vp9"]
    finals = encode("encoding", first, frozenset(vp9[:-1]))  # the last one is the safe height
    if finals:
        lead = max(finals, key=lambda t: t.score.primary)
        if up := plan.taller(facts, cands, lead.cand, lead.score.primary):
            log("downscaling is the limit; a taller height could beat that:")
            finals += encode("taller", up, frozenset(c for c in up if c.codec == "vp9"))
            lead = max(finals, key=lambda t: t.score.primary)
        lower = plan.lower_rates(facts, cands, lead.cand, lead.score.primary)
        if lower:
            log("a lower frame rate could beat that:")
            finals += encode("lower frame rate", lower)
    else:
        log("nothing fit; sweeping the full grid")
    return finals


def full_sweep(src, cands, limit, work, audio, cache, args) -> tuple[list[Trial], list[Trial]]:
    """Every candidate as a fast screening encode, then the leaders as finals."""
    cpus = (os.cpu_count() or 4) if args.flat_layout else available_cpus()
    layout = plan_layout(cpus, sorted({c.codec for c in cands}), args.jobs, args.flat_layout)
    kw = {"layout": layout, "audio": audio, "cache": cache}
    log(f"screening {len(cands)} candidates ({layout.describe()})")
    screen = run_stage("screening", src, cands, limit, work, final=False, **kw)
    fin = pick_finalists(screen, args.finals)
    log(f"final encodes: {', '.join(c.label() for c in fin)}")
    return screen, run_stage("final encodes", src, fin, limit, work, final=True, **kw)


def run(args: argparse.Namespace) -> int:
    board = BOARDS[args.board]
    limit = args.limit or board.limit_bytes
    audio = not args.no_audio
    codecs = codecs_for(args, board)
    if not args.input.is_file():
        raise BadInput(f"{args.input}: no such file")
    ff.require_binaries()
    src = trim(probe(args.input), args.start, args.duration, args.end)
    log(
        f"{src.path.name}: {src.width}x{src.height} {float(src.fps):g}fps {src.duration:.1f}s "
        f"{f'(trimmed from {src.start:g}s) ' if src.trimmed else ''}{src.size / 1e6:.1f}MB{' +audio' if src.has_audio else ''}; limit {limit:,} B "
        f"→ {limit * 8 / src.duration / 1000:.0f} kbps total"
    )
    if not src.trimmed and already_fits(src, board, limit, audio) and not args.force:
        log(
            f"{src.path.name} already fits ({src.size:,} B) in an uploadable format; nothing to do (--force re-encodes)"
        )
        return OK
    if not src.trimmed and src.size <= limit:
        log("note: the source is under the limit, but its format or dimensions need a re-encode")
    if board.max_duration and src.duration > board.max_duration:
        log(f"warning: {src.duration:.0f}s exceeds {board.name}'s reported {board.max_duration:.0f}s max")
    ff.check(codecs, audio and src.has_audio)
    if "vp9" in codecs:
        vpxlib.configure(vpxlib.select(args.libvpx), args.libvpx, log)
        log(vpxlib.describe())
    else:
        vpxlib.configure(vpxlib.STOCK, args.libvpx, log)

    lowest = min(budget_kbps(src, Candidate(c, src.height, src.fps), limit, audio) for c in codecs)
    if lowest < MIN_VIDEO_KBPS:
        hint = "; --no-audio frees the audio's share" if audio and src.has_audio else ""
        raise BadInput(
            f"{src.duration:.0f}s leaves about {max(lowest, 0):.0f} kbps for video under {limit:,} B; "
            f"trim the clip or raise --limit{hint}"
        )

    ff.reset_hwaccel(log)
    decoder = hwdec.select(args.decoder, src)
    log(hwdec.describe(decoder))
    src = replace(src, hwaccel=decoder.hwaccel)

    stem = args.input.stem
    work = args.work or args.input.with_name(f"{stem}.fit4.d")
    work.mkdir(parents=True, exist_ok=True)
    cands = grid(src, board, codecs, args.scales, args.fps_divs)
    t0 = time.monotonic()
    cache = FirstPassCache(work / ".firstpass")
    try:
        screen, finals = ([], []) if args.full_grid else ([], quick_sweep(src, cands, limit, work, audio, cache))
        if not finals:
            screen, finals = full_sweep(src, cands, limit, work, audio, cache, args)
    finally:
        log(f"first passes: {cache.runs} run, {cache.hits} reused")
        cache.clear()
    chosen = max(finals, key=lambda t: t.score.primary)

    output = args.output or args.input.with_name(f"{stem}.fit4.{EXT[chosen.cand.codec]}")
    output.write_bytes(chosen.enc.path.read_bytes())
    for t in screen:  # screening encodes are only needed for their scores
        t.enc.path.unlink(missing_ok=True)
    rpt = report.write(work, src, limit, screen, finals, chosen, output)
    results = [
        {
            "stage": stage,
            "label": t.cand.label(),
            "bytes": t.enc.size,
            "kbps": round(t.enc.kbps, 1),
            "xpsnr_yuv": round(t.score.xpsnr_yuv, 3),
            "xpsnr_y": round(t.score.xpsnr_y, 3),
            "ssim_y": round(t.score.ssim_y, 5),
            "seconds": round(t.enc.seconds, 1),
            "attempts": t.enc.attempts,
            "floor_fix": t.enc.floor_fix,
        }
        for stage, ts in (("screen", screen), ("final", finals))
        for t in ts
    ]
    doc = {
        "vp9_encoder": vpxlib.record() if "vp9" in codecs else None,
        "decoder": hwdec.record(decoder),
        "results": results,
    }
    (work / "results.json").write_text(json.dumps(doc, indent=1))
    log(
        f"chose {chosen.cand.label()}: {chosen.enc.size:,} B, XPSNR {chosen.score.xpsnr_yuv:.2f} "
        f"({time.monotonic() - t0:.0f}s total)\n  report: {rpt}"
    )
    print(output)  # stdout carries only the result path, for scripts
    return OK


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "bench":  # a clip literally named "bench" needs a path: ./bench
        return bench.main(argv[1:], log)
    args = build_parser().parse_args(argv)
    try:
        return run(args)
    except BadInput as e:
        log(f"fit4: {e}")
        return USAGE
    except ff.MissingFFmpeg as e:
        log(f"fit4: {e}")
        return NO_FFMPEG
    except subprocess.CalledProcessError as e:
        tail = (e.stderr or "").strip().splitlines()[-5:] if isinstance(e.stderr, str) else []
        log(f"fit4: ffmpeg failed (exit {e.returncode}): {' '.join(map(str, e.cmd))[:300]}")
        for line in tail:
            log(f"  {line}")
        return FAILED
    except RuntimeError as e:  # e.g. an encode never got under the limit
        log(f"fit4: {e}")
        return FAILED
    except KeyboardInterrupt:
        log("fit4: interrupted")
        return INTERRUPTED
