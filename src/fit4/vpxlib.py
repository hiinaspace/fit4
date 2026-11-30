"""Choosing and proving the libvpx that runs fit4's VP9 encodes.

An optional "fast" libvpx build ships as the `libvpx-fit4` wheel (module `libvpx_fit4`). It is a drop-in
`libvpx.so.12`: ffmpeg picks it up when its directory is first on LD_LIBRARY_PATH and, when it does, libvpx prints a
version ending in `-fit4.<n>` as the encoder opens. That line is the proof; nothing else is trusted. An ffmpeg linked
statically or against another soname ignores the directory and reports its own version, which is a normal outcome
(stock libvpx runs), not an error.

The environment is never changed in this process: the sweep runs encodes from several threads, so the selected
backend's environment goes to each VP9 subprocess explicitly (`env_for`), and `guard` switches an `auto` run to stock
once if a fast-library encode fails.
"""

from __future__ import annotations

import os
import platform
import re
import subprocess
import sys
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from . import ff
from .probe import BadInput

MODES = ("auto", "stock", "fast")
ENV_DIR = "FIT4_LIBVPX_DIR"
FAST_MARK = "-fit4."
NO_LIB = "no fast library installed"

_VERSION_LINE = re.compile(r"\[libvpx-vp9 @ 0x[0-9a-fA-F]+\]\s+(v\S+)")


@dataclass(frozen=True)
class Backend:
    name: str  # "stock" | "fast"
    version: str | None  # what ffmpeg printed, when it was asked
    reason: str | None  # why stock was chosen (None for fast and for an explicit --libvpx stock)
    env: Mapping[str, str] | None  # full environment for VP9 encodes; None = inherit


STOCK = Backend("stock", None, None, None)


def parse_version(stderr: str) -> str | None:
    """The libvpx version ffmpeg printed when it opened the encoder, e.g. `v1.17.0-fit4.1`."""
    m = _VERSION_LINE.search(stderr)
    return m.group(1) if m else None


def is_fast(version: str | None) -> bool:
    return bool(version) and FAST_MARK in version  # type: ignore[operator]


def supported_platform() -> bool:
    return sys.platform.startswith("linux") and platform.machine() in ("x86_64", "AMD64")


def find_lib_dir() -> Path | None:
    """The directory holding the fast libvpx.so.12: $FIT4_LIBVPX_DIR, else the wheel's; None when neither."""
    if not supported_platform():
        return None
    override = os.environ.get(ENV_DIR)
    if override:
        return Path(override)
    try:
        import libvpx_fit4  # ty: ignore[unresolved-import]

        return Path(libvpx_fit4.lib_dir())
    except (ImportError, AttributeError, OSError, TypeError):  # absent or a broken install: no fast library
        return None


def wheel_version() -> str | None:
    try:
        import libvpx_fit4  # ty: ignore[unresolved-import]

        return str(libvpx_fit4.VERSION)
    except (ImportError, AttributeError):
        return None


def make_env(lib_dir: Path | None, base: Mapping[str, str] | None = None) -> dict[str, str]:
    """A copy of the environment with `lib_dir` first on LD_LIBRARY_PATH."""
    env = dict(os.environ if base is None else base)
    if lib_dir is not None:
        old = env.get("LD_LIBRARY_PATH")
        env["LD_LIBRARY_PATH"] = f"{lib_dir}{os.pathsep}{old}" if old else str(lib_dir)
    return env


def probe(lib_dir: Path | None) -> str | None:
    """Version string ffmpeg's libvpx-vp9 reports with `lib_dir` first on LD_LIBRARY_PATH (None: as installed).

    One 64x64 frame to the null muxer. None when the encode fails or prints no version line.
    """
    cmd = [
        *ff.FFMPEG, "-v", "info", "-f", "lavfi", "-i", "color=c=black:s=64x64:r=1:d=1",
        "-frames:v", "1", "-c:v", "libvpx-vp9", "-f", "null", "-",
    ]  # fmt: skip
    try:
        r = ff.run(cmd, capture=True, env=make_env(lib_dir) if lib_dir is not None else None)
    except (subprocess.CalledProcessError, OSError):
        return None
    return parse_version(r.stderr)


def classify(lib_dir: Path | None) -> tuple[str | None, str | None]:
    """(version the fast library reports, why it is not usable). Exactly one of the two is None."""
    if lib_dir is None:
        return None, NO_LIB
    if not (lib_dir / "libvpx.so.12").exists():
        return None, "no libvpx.so.12 in the fast library directory"
    v = probe(lib_dir)
    if v is None:
        return None, "probe encode failed"
    if not is_fast(v):
        return None, f"this ffmpeg did not load it (reported {v})"
    return v, None


def select(mode: str) -> Backend:
    """The backend for `mode`: stock never probes; auto uses fast when ffmpeg loads it; fast insists."""
    if mode == "stock":
        return STOCK
    if mode not in MODES:
        raise ValueError(mode)
    lib_dir = find_lib_dir()
    version, why = classify(lib_dir)
    if version is not None:
        return Backend("fast", version, None, make_env(lib_dir))
    if mode == "fast":
        raise BadInput(f"--libvpx fast: {why}")
    return Backend("stock", None, why, None)


# -- the backend a run is using ---------------------------------------------------------------------------------


class _State:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        self.backend = STOCK
        self.mode = "auto"
        self.fell_back = False
        self.log: Callable[[str], None] = lambda _msg: None
        self.initial = STOCK


_state = _State()


def configure(backend: Backend, mode: str, log: Callable[[str], None] | None = None) -> None:
    """Set the backend for this invocation (once, before the sweep); read-only apart from the auto fallback."""
    with _state.lock:
        _state.reset()
        _state.backend = _state.initial = backend
        _state.mode = mode
        if log is not None:
            _state.log = log


def current() -> Backend:
    return _state.backend


def env_for(codec: str) -> Mapping[str, str] | None:
    """Environment for a `codec` encode: the backend's for VP9, None (inherit) for everything else."""
    return _state.backend.env if codec == "vp9" else None


def guard[T](codec: str, fn: Callable[[], T]) -> T:
    """Run a VP9 encode step `fn`. If it fails on the fast backend in auto mode, switch the run to stock and redo it.

    `fn` must read the backend afresh (via env_for / first_pass_key) and be safe to run twice from the start.
    """
    if codec != "vp9":
        return fn()
    used = _state.backend
    try:
        return fn()
    except subprocess.CalledProcessError as e:
        if used.name != "fast" or _state.mode != "auto":
            raise
        with _state.lock:
            if _state.backend is used:
                tail = (e.stderr or "").strip().splitlines()[-1:] if isinstance(e.stderr, str) else []
                why = f"a VP9 encode failed (exit {e.returncode}){': ' + tail[0] if tail else ''}"
                _state.backend = Backend("stock", None, why, None)
                _state.fell_back = True
                _state.log(f"fast libvpx failed; switching to stock libvpx and redoing the encode ({why})")
        return fn()


def describe(b: Backend | None = None) -> str:
    b = b or _state.backend
    if b.name == "fast":
        return f"VP9 encoder: fast libvpx {b.version}"
    why = f" ({b.reason})" if b.reason and b.reason != NO_LIB else ""
    return f"VP9 encoder: stock libvpx{why}"


def record() -> dict[str, object]:
    """The `vp9_encoder` object for results.json."""
    b = _state.backend
    return {"backend": b.name, "version": b.version or _state.initial.version, "reason": b.reason,
            "fell_back": _state.fell_back}  # fmt: skip
