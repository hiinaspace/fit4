"""Full-reference quality scores at the source's display size and framerate."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from . import ff
from .encode import norm_filter
from .probe import Source


@dataclass
class Score:
    xpsnr_y: float
    xpsnr_yuv: float  # combine(y, u, v)
    ssim_y: float
    per_frame_y: list[float]  # XPSNR y per source-rate frame

    @property
    def primary(self) -> float:
        return self.xpsnr_yuv


def distorted_filter(src: Source) -> str:
    # Upscale to display size (bicubic, roughly what a browser does) and
    # duplicate frames back to the source rate so low-fps candidates pay for
    # their judder instead of being scored on fewer frames.
    return f"scale={src.width}:{src.height}:flags=bicubic,fps=fps={src.fps},format=yuv420p,setpts=PTS-STARTPTS"


def reference_filter(src: Source) -> str:
    chain = norm_filter(src) + ",setpts=PTS-STARTPTS"
    if ff.setpts_unsets_frame_rate():
        # FFmpeg 7.1.x: give xpsnr back the frame rate setpts dropped (it reads the reference's rate and would divide
        # by zero). For a constant-rate source this passes every frame through unchanged, and the scores match 8.0's
        # exactly; a variable-rate source is resampled to its average rate here, so its scores can differ from 8.0's.
        chain += f",fps=fps={src.fps}"
    return chain


XPSNR_CAP = 60.0  # no visible error; identical planes (the chroma of a greyscale clip) score infinity


def combine(y: float, u: float, v: float) -> float:
    """(4y + u + v) / 6, each plane capped so that one lossless plane does not hide the others."""
    return (4 * min(y, XPSNR_CAP) + min(u, XPSNR_CAP) + min(v, XPSNR_CAP)) / 6


_NUM = r"(\d+(?:\.\d+)?|inf)"


def parse_xpsnr(text: str) -> tuple[float, float, float] | None:
    """The last (y, u, v) XPSNR summary in ffmpeg's stderr, or None.

    The three figures are normally on one line, but another writer on the same stderr (a muxer warning,
    for instance) can cut the line between them, so u and v are looked for in the text after the last
    `XPSNR y:` rather than on the same line.
    """
    heads = list(re.finditer(r"XPSNR\s+y:\s*" + _NUM, text))
    if not heads:
        return None
    tail = text[heads[-1].end() :][:2000]
    u, v = re.search(r"\bu:\s*" + _NUM, tail), re.search(r"\bv:\s*" + _NUM, tail)
    if not u or not v:
        return None
    return float(heads[-1].group(1)), float(u.group(1)), float(v.group(1))


def score(src: Source, dist: Path, stats: Path, ssim: bool = True) -> Score:
    if ssim:
        lavfi = (
            f"[0:v]{distorted_filter(src)},split[d1][d2];"
            f"[1:v]{reference_filter(src)},split[r1][r2];"
            f"[d1][r1]ssim;"
            f"[d2][r2]xpsnr=shortest=1:stats_file={stats}"
        )
    else:  # the probe only needs XPSNR
        lavfi = (
            f"[0:v]{distorted_filter(src)}[d];[1:v]{reference_filter(src)}[r];[d][r]xpsnr=shortest=1:stats_file={stats}"
        )
    out = ff.run(
        [
            *ff.FFMPEG,
            "-nostats",
            "-i",
            str(dist),
            *src.in_args,
            "-i",
            str(src.path),
            "-lavfi",
            lavfi,
            "-an",  # the source's audio would be auto-mapped into the null muxer, whose warnings interleave with the stats
            "-f",
            "null",
            "-",
        ],
        capture=True,
    ).stderr
    yuv = parse_xpsnr(out)
    if yuv is None:
        raise RuntimeError(f"no XPSNR in ffmpeg output for {dist}:\n{out[-2000:]}")
    y, u, v = yuv
    s = re.findall(r"SSIM Y:([\d.]+)", out)
    per = [float(x) for x in re.findall(r"XPSNR y:\s*([\d.inf]+)", stats.read_text())]
    return Score(xpsnr_y=y, xpsnr_yuv=combine(y, u, v), ssim_y=float(s[-1]) if s else 0.0, per_frame_y=per)
