"""Choosing and proving the decoder that reads the source.

Every encode, score and measurement decodes the source again, and at 1080p90 that is a large part of the time. An
NVIDIA card can do it instead, which pays for HEVC. Only decoding moves: frames come back to RAM and go through the same filters, so the
encoders see the same pixels. That is checked, not assumed: a few frames of the clip itself are decoded both ways, and
the card is used only when they match. If the card fails later (a game takes its memory, say), `ff.run` repeats that
call on the CPU and the rest of the run stays there.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, replace

from . import ff
from .encode import norm_filter
from .probe import BadInput, Source

MODES = ("auto", "cpu", "gpu")
HWACCEL = "cuda"
CHECK_FRAMES = 12
# Starting the card costs time in every ffmpeg call, so it has to save more than that. Whole sweeps with and without it
# (RTX 4090, 8 CPU threads): HEVC took 6 to 18% less time, down to 4 s of 1080p90, the smallest tried. h264 took 2 to
# 18% more on all eight clips up to 90 s, 1080p90 included; AV1 at 1080p90 broke even.
AUTO_CODECS = ("hevc",)
AUTO_MIN_PIXELS = 700_000_000  # width x height x frames


@dataclass(frozen=True)
class Choice:
    hwaccel: str  # "" = CPU
    reason: str | None = None  # why the CPU was chosen (None for the card and for an explicit cpu)


def frame_hashes(src: Source, gpu: bool) -> list[str]:
    """Hashes of the first frames after fit4's own conversion, decoded on the card or the CPU.

    On the card the frames are kept there and downloaded by a filter, so a clip it cannot decode is an error here
    instead of FFmpeg's silent switch to software. Turning a rotated clip upright would need the frames in RAM first.
    """
    hw = ["-hwaccel", HWACCEL, "-hwaccel_output_format", HWACCEL] if gpu else []
    src = replace(src, hwaccel=HWACCEL if gpu else "")
    layout = "p010le" if "10" in src.pix_fmt else "nv12"
    vf = (f"hwdownload,format={layout}," if gpu else "") + norm_filter(src)
    cmd = [
        *ff.FFMPEG, "-v", "error", "-noautorotate", *hw, *replace(src, hwaccel="").in_args, "-i", str(src.path),
        "-map", "0:V:0", "-vf", vf, "-frames:v", str(CHECK_FRAMES), "-f", "framemd5", "-",
    ]  # fmt: skip
    out = ff.run(cmd, capture=True, timeout=30, cpu_retry=False).stdout
    return [line.rsplit(",", 1)[-1].strip() for line in out.splitlines() if line and not line.startswith("#")]


def check(src: Source) -> str | None:
    """Why the card cannot decode this clip exactly as the CPU does, or None when it can."""
    try:
        gpu = frame_hashes(src, gpu=True)
    except (subprocess.SubprocessError, OSError):
        return "no graphics card here can decode it"
    try:
        cpu = frame_hashes(src, gpu=False)
    except (subprocess.SubprocessError, OSError):
        return "the check failed on the CPU"
    if not cpu or gpu != cpu:
        return "the graphics card's frames differ from the CPU's"
    return None


def not_worth_it(src: Source) -> str | None:
    """Why `auto` leaves this clip to the CPU without trying the card, or None."""
    if src.video_codec not in AUTO_CODECS:
        return f"faster for {src.video_codec or 'this format'}"
    if src.width * src.height * src.nb_frames < AUTO_MIN_PIXELS:
        return "faster for a clip this small"
    return None


def select(mode: str, src: Source) -> Choice:
    """The decoder for `mode`: cpu never checks; auto uses the card when it helps and passes; gpu insists."""
    if mode not in MODES:
        raise ValueError(mode)
    if mode == "cpu":
        return Choice("")
    why = (not_worth_it(src) if mode == "auto" else None) or check(src)
    if why is None:
        return Choice(HWACCEL)
    if mode == "gpu":
        raise BadInput(f"--decoder gpu: {why}")
    return Choice("", why)


def describe(c: Choice) -> str:
    if c.hwaccel:
        return "decoding: graphics card"
    return f"decoding: CPU{f' ({c.reason})' if c.reason else ''}"


def record(c: Choice) -> dict[str, object]:
    """The `decoder` object for results.json."""
    return {"hwaccel": c.hwaccel or None, "reason": c.reason, "fell_back": ff.hwaccel_failed()}
