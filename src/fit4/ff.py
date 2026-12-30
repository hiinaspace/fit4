"""Running ffmpeg/ffprobe, and checking the local build has what fit4 needs."""

from __future__ import annotations

import shutil
import subprocess
import threading
from collections.abc import Callable, Iterable, Mapping, Sequence

# Every ffmpeg call gets -nostdin and stdin=DEVNULL. Otherwise ffmpeg reads the
# terminal for its interactive keys and can swallow a caller's heredoc or piped
# script. ffprobe has no -nostdin option, so it only gets the DEVNULL.
FFMPEG = ("ffmpeg", "-nostdin", "-hide_banner")
FFPROBE = ("ffprobe", "-hide_banner")

VIDEO_ENCODERS = {"x264": "libx264", "vp9": "libvpx-vp9"}
AUDIO_ENCODERS = {"x264": "aac", "vp9": "libopus"}
# fps/scale/format/select are core filters; listed so a stripped build fails
# here instead of halfway through a sweep.
FILTERS = ("xpsnr", "ssim", "setparams", "scale", "fps", "format", "select", "split")
REPORT_ENCODER = "libwebp"  # lossless frame grabs for the A/B viewer


class MissingFFmpeg(RuntimeError):
    """ffmpeg/ffprobe absent, or the build lacks an encoder or filter."""


class _HwState:
    """Whether graphics-card decoding has failed in this run; encodes call `run` from several threads."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.failed = False
        self.log: Callable[[str], None] = lambda _msg: None


_hw = _HwState()


def reset_hwaccel(log: Callable[[str], None] | None = None) -> None:
    """Forget an earlier failure (once per invocation, before the sweep) and say where to report a new one."""
    with _hw.lock:
        _hw.failed = False
        _hw.log = log or (lambda _msg: None)


def hwaccel_failed() -> bool:
    return _hw.failed


def without_hwaccel(args: Sequence[str]) -> list[str]:
    out: list[str] = []
    it = iter(args)
    for a in it:
        if a == "-hwaccel":
            next(it, None)
        else:
            out.append(a)
    return out


def run(
    args: Sequence[str],
    *,
    capture: bool = False,
    env: Mapping[str, str] | None = None,
    timeout: float | None = None,
    cpu_retry: bool = True,
) -> subprocess.CompletedProcess[str]:
    """Run a command; `env` (a full environment) replaces the inherited one for this call only.

    A command that decodes with -hwaccel and fails is run again without it, so it must be safe to run twice;
    `cpu_retry=False` lets it fail instead.
    """
    if args[0] == "ffmpeg" and "-nostdin" not in args:
        raise AssertionError("ffmpeg call without -nostdin")

    def go(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            cmd, stdin=subprocess.DEVNULL, check=True, capture_output=capture, text=True, env=env, timeout=timeout
        )

    if "-hwaccel" not in args or not cpu_retry:
        return go(list(args))
    if _hw.failed:
        return go(without_hwaccel(args))
    try:
        return go(list(args))
    except subprocess.CalledProcessError:
        done = go(without_hwaccel(args))  # fails again if the card was not the problem
        with _hw.lock:
            first, _hw.failed = not _hw.failed, True
        if first:
            _hw.log("decoding on the graphics card failed; redid that step on the CPU, which does the rest too")
        return done


def parse_listing(text: str) -> set[str]:
    """Names from `ffmpeg -encoders` or `ffmpeg -filters` output.

    Entry lines are `<flags> <name> <description>`; legend lines are
    `<flags> = <meaning>` and the separator is a lone `------`.
    """
    names = set()
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[1] != "=":
            names.add(parts[1])
    return names


def missing_features(encoders: set[str], filters: set[str], codecs: Iterable[str], audio: bool) -> list[str]:
    need = []
    for c in codecs:
        need.append(("encoder", VIDEO_ENCODERS[c]))
        if audio:
            need.append(("encoder", AUDIO_ENCODERS[c]))
    need.append(("encoder", REPORT_ENCODER))
    need += [("filter", f) for f in FILTERS]
    out = []
    for kind, name in dict.fromkeys(need):
        have = encoders if kind == "encoder" else filters
        if name not in have:
            out.append(f"{name} {kind}")
    return out


def require_binaries() -> None:
    absent = [b for b in ("ffmpeg", "ffprobe") if shutil.which(b) is None]
    if absent:
        raise MissingFFmpeg(
            f"{' and '.join(absent)} not found on PATH. fit4 needs FFmpeg 7.1 or newer "
            "built with libx264, libvpx and libwebp (most distro and static builds are)."
        )


def check(codecs: Iterable[str], audio: bool) -> None:
    """Raise MissingFFmpeg naming every encoder/filter the sweep would need but lacks."""
    require_binaries()
    words = run([*FFMPEG, "-version"], capture=True).stdout.split()
    version = f"ffmpeg {words[2]}" if len(words) > 2 else "this ffmpeg"
    enc = parse_listing(run([*FFMPEG, "-encoders"], capture=True).stdout)
    filt = parse_listing(run([*FFMPEG, "-filters"], capture=True).stdout)
    missing = missing_features(enc, filt, codecs, audio)
    if missing:
        hints = []
        if "xpsnr filter" in missing:
            hints.append("the xpsnr filter arrived in FFmpeg 7.1")
        if any(m.startswith(("libx264", "libvpx")) for m in missing):
            hints.append("--codecs limits the sweep to the encoders you have")
        if any(m.startswith(("aac", "libopus")) for m in missing):
            hints.append("--no-audio drops the audio track")
        hint = f" ({'; '.join(hints)})" if hints else ""
        raise MissingFFmpeg(f"{version} lacks: {', '.join(missing)}{hint}.")
