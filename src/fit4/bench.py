"""`fit4 bench`: time stock libvpx against the faster build on this machine, through the same ffmpeg.

Runs fit4's own screening-preset VP9 two-pass encode (the flags `codec_args` produces) at a fixed size and bitrate,
once per backend per round, interleaved with the order alternating each round so that thermal drift and noisy
neighbours do not favour one side. Each pass is timed (wall and child CPU). One output per backend is then scored
against the normalised reference. Writes a JSON file a friend can send back.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import resource
import ssl
import statistics
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from . import ff, metrics, vpxlib
from .encode import Candidate, _video_cmd
from .probe import BadInput, Source, probe, trim

# The pinned clip `fit4 bench` uses when none is given. While these are None the command asks for a path.
FIXTURE_URL: str | None = "https://github.com/hiinaspace/libvpx-fit4/releases/download/clips-1/quake_720p60.mp4"
FIXTURE_SHA256: str | None = "feb3c965215e943ac635d6ff7849a0e4774cf5e4ef3161a43d507e27f3498849"

DEFAULT_JSON = "fit4-bench.json"
CPU_FLAGS = ("avx2", "avx512f", "avx512bw")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "fit4"


# Standalone Python builds do not always find the distribution's CA bundle on their own.
CA_BUNDLES = ("/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt", "/etc/ssl/cert.pem")


def _tls_context() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    if not os.environ.get("SSL_CERT_FILE"):
        for bundle in CA_BUNDLES:
            if Path(bundle).is_file():
                ctx.load_verify_locations(bundle)
                break
    return ctx


def fetch_fixture(url: str | None = None, sha256: str | None = None, dest_dir: Path | None = None) -> Path:
    """Download the pinned clip into the user cache (once), checking its sha256 before it is used."""
    url = FIXTURE_URL if url is None else url
    sha256 = FIXTURE_SHA256 if sha256 is None else sha256
    if not url or not sha256:
        raise BadInput("no bench clip is published yet: pass a video, e.g. `fit4 bench clip.mp4`")
    dest_dir = dest_dir or cache_dir()
    dest = dest_dir / f"bench-{sha256[:12]}{Path(url).suffix or '.mp4'}"
    if dest.is_file() and sha256_file(dest) == sha256:
        return dest
    dest_dir.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    try:
        with urllib.request.urlopen(url, timeout=60, context=_tls_context()) as r, part.open("wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
    except (urllib.error.URLError, OSError) as e:
        part.unlink(missing_ok=True)
        raise BadInput(f"could not download the bench clip ({e}); pass a video instead: `fit4 bench clip.mp4`") from e
    if sha256_file(part) != sha256:
        part.unlink(missing_ok=True)
        raise BadInput("the downloaded bench clip did not match its pinned sha256; not using it")
    part.replace(dest)
    return dest


def parse_cpuinfo(text: str) -> dict[str, object]:
    model, flags = None, set()
    for line in text.splitlines():
        key, _, val = line.partition(":")
        key = key.strip()
        if key == "model name" and model is None:
            model = val.strip()
        elif key == "flags" and not flags:
            flags = set(val.split())
    return {"cpu_model": model, **{f: f in flags for f in CPU_FLAGS}}


def system_facts() -> dict[str, object]:
    try:
        info = parse_cpuinfo(Path("/proc/cpuinfo").read_text())
    except OSError:
        info = {"cpu_model": None, **{f: None for f in CPU_FLAGS}}
    try:
        fit4 = version("fit4")
    except PackageNotFoundError:
        fit4 = "unknown"
    try:
        words = ff.run([*ff.FFMPEG, "-version"], capture=True).stdout.splitlines()[0]
    except (subprocess.CalledProcessError, OSError, IndexError):
        words = None
    return {
        **info,
        "cores": os.cpu_count(),
        "usable_cores": len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None,
        "kernel": platform.release(),
        "machine": platform.machine(),
        "ffmpeg_version": words,
        "fit4": fit4,
        "libvpx_fit4_wheel": vpxlib.wheel_version(),
    }


@dataclass
class RunResult:
    backend: str
    round: int
    version: str | None
    pass1_wall: float
    pass1_cpu: float
    pass2_wall: float
    pass2_cpu: float
    bytes: int
    path: Path | None = None

    def to_json(self) -> dict[str, object]:
        return {
            "backend": self.backend, "round": self.round, "version": self.version,
            "pass1": {"wall_s": round(self.pass1_wall, 3), "cpu_s": round(self.pass1_cpu, 3)},
            "pass2": {"wall_s": round(self.pass2_wall, 3), "cpu_s": round(self.pass2_cpu, 3)},
            "bytes": self.bytes,
        }  # fmt: skip


def _timed(cmd: list[str], env) -> tuple[float, float, str]:
    """Run one ffmpeg call: (wall seconds, child CPU seconds, stderr). Runs are sequential, so the rusage delta is ours."""
    r0 = resource.getrusage(resource.RUSAGE_CHILDREN)
    t0 = time.monotonic()
    p = ff.run(cmd, capture=True, env=env)
    wall = time.monotonic() - t0
    r1 = resource.getrusage(resource.RUSAGE_CHILDREN)
    return wall, (r1.ru_utime + r1.ru_stime) - (r0.ru_utime + r0.ru_stime), p.stderr


def run_two_pass(src: Source, cand: Candidate, kbps: float, threads: int, work: Path, tag: str, env) -> RunResult:
    base = _video_cmd(src, cand, kbps, False, threads)
    base[base.index("-v") + 1] = "info"  # the encoder's version line is info-level
    base.insert(base.index("-v"), "-nostats")
    log_prefix = work / f"{tag}.pass"
    out = work / f"{tag}.webm"
    w1, c1, err1 = _timed([*base, "-an", "-pass", "1", "-passlogfile", str(log_prefix), "-f", "null", "-"], env)
    w2, c2, _ = _timed([*base, "-an", "-pass", "2", "-passlogfile", str(log_prefix), str(out)], env)
    for p in work.glob(log_prefix.name + "*"):
        p.unlink()
    return RunResult("", 0, vpxlib.parse_version(err1), w1, c1, w2, c2, out.stat().st_size, out)


def _stat(vals: list[float]) -> dict[str, float]:
    return {"min": round(min(vals), 3), "median": round(statistics.median(vals), 3)}


def summarize(runs: list[RunResult]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for name in ("stock", "fast"):
        rs = [r for r in runs if r.backend == name]
        out[name] = {
            "pass1_wall_s": _stat([r.pass1_wall for r in rs]),
            "pass2_wall_s": _stat([r.pass2_wall for r in rs]),
            "both_wall_s": _stat([r.pass1_wall + r.pass2_wall for r in rs]),
            "pass1_cpu_s": _stat([r.pass1_cpu for r in rs]),
            "pass2_cpu_s": _stat([r.pass2_cpu for r in rs]),
            "both_cpu_s": _stat([r.pass1_cpu + r.pass2_cpu for r in rs]),
            "bytes": sorted({r.bytes for r in rs}),
        }

    def change(key: str, stat: str) -> float:
        return round(100 * (out["fast"][key][stat] / out["stock"][key][stat] - 1), 1)

    out["change_pct"] = {
        f"{k}_{stat}": change(k, stat)
        for k in ("pass2_wall_s", "both_wall_s", "pass2_cpu_s", "both_cpu_s")
        for stat in ("min", "median")
    }
    return out


def format_table(summary: dict, quality: dict | None) -> str:
    s, f = summary["stock"], summary["fast"]
    rows = [("", "stock", "fast", "change")]
    for label, key in (
        ("pass 1 wall s", "pass1_wall_s"), ("pass 2 wall s", "pass2_wall_s"), ("both passes wall s", "both_wall_s"),
        ("both passes CPU s", "both_cpu_s"),
    ):  # fmt: skip
        pct = summary["change_pct"].get(f"{key}_median")
        rows.append((
            label + " (min/median)",
            f"{s[key]['min']:.2f} / {s[key]['median']:.2f}",
            f"{f[key]['min']:.2f} / {f[key]['median']:.2f}",
            f"{pct:+.1f}%" if pct is not None else f"{100 * (f[key]['median'] / s[key]['median'] - 1):+.1f}%",
        ))  # fmt: skip
    rows.append(("output bytes", ",".join(map(str, s["bytes"])), ",".join(map(str, f["bytes"])), ""))
    for k, label in (("frames", "frames decoded"), ("xpsnr_yuv", "XPSNR yuv dB")):
        if not quality:  # scoring failed; the timings above still stand
            break
        a, b = quality["stock"][k], quality["fast"][k]
        rows.append((label, f"{a:.2f}" if k == "xpsnr_yuv" else str(a), f"{b:.2f}" if k == "xpsnr_yuv" else str(b), ""))
    w = [max(len(r[i]) for r in rows) for i in range(4)]
    return "\n".join("  ".join(c.ljust(w[i]) for i, c in enumerate(r)).rstrip() for r in rows)


def count_frames(path: Path) -> int:
    out = ff.run(
        [*ff.FFPROBE, "-v", "error", "-count_frames", "-select_streams", "v:0",
         "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", str(path)],
        capture=True,
    ).stdout  # fmt: skip
    return int(out.strip().split(",")[0])


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="fit4 bench",
        description="Time stock libvpx against the faster build on this machine: the same VP9 two-pass encode through "
        "the same ffmpeg, interleaved, several rounds. Writes a JSON file to send back.",
    )
    ap.add_argument(
        "clip", nargs="?", type=Path, help="a video to encode (default: the pinned bench clip, once published)"
    )
    ap.add_argument("--rounds", type=int, default=3, help="encodes per backend (default: %(default)s)")
    ap.add_argument("--threads", type=int, default=4, help="libvpx threads (default: %(default)s)")
    ap.add_argument(
        "--height", type=int, default=720, help="encode height, capped at the source's (default: %(default)s)"
    )
    ap.add_argument("--fps", type=Fraction, help="encode frame rate (default: the source's)")
    ap.add_argument("--kbps", type=float, default=1000, help="video bitrate (default: %(default)s)")
    ap.add_argument("--seconds", type=float, default=6.0, help="use the first this many seconds (default: %(default)s)")
    ap.add_argument(
        "--json", type=Path, default=Path(DEFAULT_JSON), metavar="PATH", help="result file (default: %(default)s)"
    )
    return ap


def main(argv: list[str], log: Callable[[str], None]) -> int:
    args = build_parser().parse_args(argv)
    if args.rounds < 1 or args.threads < 1:
        log("fit4 bench: --rounds and --threads must be at least 1")
        return 2
    try:
        return _bench(args, log)
    except BadInput as e:
        log(f"fit4 bench: {e}")
        return 2
    except ff.MissingFFmpeg as e:
        log(f"fit4 bench: {e}")
        return 3
    except subprocess.CalledProcessError as e:
        tail = (e.stderr or "").strip().splitlines()[-5:] if isinstance(e.stderr, str) else []
        log(f"fit4 bench: ffmpeg failed (exit {e.returncode})")
        for line in tail:
            log(f"  {line}")
        return 1
    except KeyboardInterrupt:
        log("fit4 bench: interrupted")
        return 130


def _bench(args: argparse.Namespace, log: Callable[[str], None]) -> int:
    ff.check(["vp9"], audio=False, report=False)
    clip = args.clip or fetch_fixture()
    if not clip.is_file():
        raise BadInput(f"{clip}: no such file")
    src = trim(probe(clip), 0.0, min(args.seconds, probe(clip).duration))
    height = min(args.height, src.height)
    fps = args.fps or src.fps
    cand = Candidate("vp9", height, fps)
    facts = system_facts()
    lib_dir = vpxlib.find_lib_dir()
    stock_v = vpxlib.probe(None)
    fast_v, why = vpxlib.classify(lib_dir)
    doc: dict[str, object] = {
        "system": facts,
        "clip": {
            "name": clip.name,
            "sha256": sha256_file(clip),
            "source": {
                "width": src.width,
                "height": src.height,
                "fps": float(src.fps),
                "duration_s": round(src.duration, 3),
                "video_codec": src.video_codec,
            },
        },
        "settings": {
            "codec": "vp9",
            "height": height,
            "width": cand.width_for(src),
            "fps": float(fps),
            "kbps": args.kbps,
            "seconds": round(src.duration, 3),
            "threads": args.threads,
            "rounds": args.rounds,
            "preset": "fit4 screening, cpu-used 3",
            "flags": _video_cmd(src, cand, args.kbps, False, args.threads)[-24:],
        },
        "versions": {"stock": stock_v, "fast": fast_v},
    }
    if fast_v is None or stock_v == fast_v:
        reason = why or "both backends report the same version"
        doc.update(result="incompatible", reason=reason)
        args.json.write_text(json.dumps(doc, indent=1))
        log(f"incompatible: {reason}")
        for k in ("cpu_model", "cores", "kernel", "ffmpeg_version", "libvpx_fit4_wheel"):
            log(f"  {k}: {facts[k]}")
        log(f"  stock libvpx reports: {stock_v}")
        log(f"wrote {args.json}")
        return 0

    envs = {"stock": None, "fast": vpxlib.make_env(lib_dir)}
    runs: list[RunResult] = []

    def save(result: str, **extra: object) -> None:
        # Rewritten after every encode and again before scoring, so a run that dies later still leaves its timings.
        doc.update(result=result, rounds=[r.to_json() for r in runs], **extra)
        args.json.write_text(json.dumps(doc, indent=1))

    with tempfile.TemporaryDirectory(prefix="fit4-bench-") as td:
        work = Path(td)
        for rnd in range(1, args.rounds + 1):
            order = ("stock", "fast") if rnd % 2 else ("fast", "stock")
            for name in order:
                log(f"round {rnd}/{args.rounds}: {name}")
                r = run_two_pass(src, cand, args.kbps, args.threads, work, f"{name}{rnd}", envs[name])
                r.backend, r.round = name, rnd
                if r.version != (fast_v if name == "fast" else stock_v):
                    raise RuntimeError(
                        f"{name} run reported {r.version}, expected {fast_v if name == 'fast' else stock_v}"
                    )
                runs.append(r)
                save("partial")
                if rnd != args.rounds and r.path is not None:  # keep one output per backend, from the last round
                    r.path.unlink(missing_ok=True)
        summary = summarize(runs)
        save("unscored", summary=summary)
        log(f"stock {stock_v}, fast {fast_v}; {height}p {float(fps):g}fps {args.kbps:g} kbps, {args.threads} threads")
        quality: dict[str, dict] = {}
        try:
            for r in runs:
                if r.round == args.rounds and r.path is not None:
                    sc = metrics.score(src, r.path, work / f"{r.backend}.xpsnr.txt")
                    quality[r.backend] = {"frames": count_frames(r.path), "xpsnr_yuv": round(sc.xpsnr_yuv, 3),
                                          "xpsnr_y": round(sc.xpsnr_y, 3)}  # fmt: skip
        except (subprocess.CalledProcessError, RuntimeError) as e:
            save("unscored", summary=summary, quality_error=_failure(e))
            log(format_table(summary, None))
            log(f"fit4 bench: timings saved, but scoring the outputs failed: {_failure(e)}")
            log(f"wrote {args.json} (without quality)")
            return 1
    save("ok", summary=summary, quality=quality)
    log(format_table(summary, quality))
    log(f"wrote {args.json}")
    return 0


def _failure(e: Exception) -> str:
    if isinstance(e, subprocess.CalledProcessError):
        tail = (e.stderr or "").strip().splitlines()[-1:] if isinstance(e.stderr, str) else []
        return f"ffmpeg exit {e.returncode}" + (f": {tail[0]}" if tail else "")
    return str(e).splitlines()[0]
