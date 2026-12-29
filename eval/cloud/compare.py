"""Compare fit4 versions on one machine, with public clips only.

    uv run python eval/cloud/compare.py OUT.json [--quick] [--old DIR] [--parts info,spread,sweep,full]
        [--only quake,city,joined,generated]

info:   CPU, ffmpeg, encoders, which libvpx loads
spread: the same two-second x264 and VP9 encode five times, alternating
sweep:  each clip with the default sweep and the sweep before it (--old: a checkout of 4726c4c), twice each
full:   each clip with the full grid

Run nothing beside it: the times are only comparable on an idle machine.

Clips: the CC0 recordings of github.com/hiinaspace/libvpx-fit4 release clips-1, and one ffmpeg generates.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
URL = "https://github.com/hiinaspace/libvpx-fit4/releases/download/clips-1/"
NAMES = ["quake_720p60.mp4", "city_720p60.mp4", "scifi_720p60.mp4"]


def sh(*cmd: str, check: bool = False, **kw) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, check=check, capture_output=True, text=True, **kw)


def clips(d: Path) -> dict[str, tuple[Path, str]]:
    """name -> (file, limit). Limits are tight on purpose: the choice of height and codec has to matter."""
    d.mkdir(parents=True, exist_ok=True)
    if not (d / "SHA256SUMS").exists():
        urllib.request.urlretrieve(URL + "SHA256SUMS", d / "SHA256SUMS")
    lines = (d / "SHA256SUMS").read_text().splitlines()
    sums = {x.split()[1].lstrip("*"): x.split()[0] for x in lines if x}
    for n in NAMES:
        if not (d / n).exists():
            urllib.request.urlretrieve(URL + n, d / n)
        if hashlib.sha256((d / n).read_bytes()).hexdigest() != sums[n]:
            sys.exit(f"{n}: checksum differs")
    joined, made = d / "joined.mp4", d / "generated.mp4"
    if not joined.exists():
        (d / "list.txt").write_text("".join(f"file '{n}'\n" for n in NAMES))
        sh("ffmpeg", "-y", "-f", "concat", "-i", str(d / "list.txt"), "-c", "copy", str(joined), check=True)
    short = d / "short.mp4"
    if not short.exists():
        sh("ffmpeg", "-y", "-i", str(d / NAMES[0]), "-t", "2", "-c", "copy", str(short), check=True)
    if not made.exists():
        src = "testsrc2=s=1280x720:r=30:d=12"
        x264 = ["-c:v", "libx264", "-crf", "8", "-pix_fmt", "yuv420p"]
        sh("ffmpeg", "-y", "-f", "lavfi", "-i", src, *x264, str(made), check=True)
    return {
        "short": (short, "250KB"),
        "quake": (d / NAMES[0], "700KB"),
        "city": (d / NAMES[1], "700KB"),
        "joined": (joined, "1500KB"),
        "generated": (made, "400KB"),
    }


def info() -> dict:
    cpu = Path("/proc/cpuinfo").read_text()
    flags = set((re.search(r"^flags\s*: (.*)$", cpu, re.MULTILINE) or [0, ""])[1].split())
    model = re.search(r"^model name\s*: (.*)$", cpu, re.MULTILINE)
    quota = Path("/sys/fs/cgroup/cpu.max")
    ff = sh("ffmpeg", "-version").stdout.splitlines()[0]
    return {
        "cpu": model[1] if model else platform.machine(),
        "cpus": os.cpu_count(),
        "usable": len(os.sched_getaffinity(0)),
        "cgroup_cpu_max": quota.read_text().strip() if quota.exists() else None,
        "simd": sorted(f for f in flags if re.fullmatch(r"avx2|avx512\w*|avx_vnni|sse4_2", f)),
        "mem_gb": round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30, 1),
        "disk_free_gb": round(shutil.disk_usage(tempfile.gettempdir()).free / 1e9, 1),
        "kernel": platform.release(),
        "ffmpeg": ff,
        "commit": sh("git", "-C", str(ROOT), "rev-parse", "--short", "HEAD").stdout.strip(),
    }


def fit4(src_dir: Path, clip: Path, limit: str, *extra: str) -> dict:
    with tempfile.TemporaryDirectory() as t:
        env = {**os.environ, "PYTHONPATH": str(src_dir / "src"), "COLUMNS": "200"}
        cmd = [sys.executable, "-m", "fit4", str(clip), "--limit", limit, "--no-audio", "--force"]
        cmd += ["--work", f"{t}/w", *extra]
        out = clip.with_name(f"{clip.stem}.fit4")
        load, t0 = os.getloadavg()[0], time.monotonic()
        r = sh(*cmd, env=env)
        wall = time.monotonic() - t0
        for e in (".mp4", ".webm"):
            Path(f"{out}{e}").unlink(missing_ok=True)
        m = re.search(r"chose (\S+): ([\d,]+) B, XPSNR ([\d.]+)", r.stderr)
        vpx = re.search(r"VP9 encoder: (.*)", r.stderr)
        res = Path(t, "w", "results.json")
        doc = json.loads(res.read_text()) if res.exists() else {}
        rows = doc["results"] if isinstance(doc, dict) and "results" in doc else doc or []
        return {
            "rc": r.returncode,
            "wall": round(wall, 1),
            "load": round(load, 1),
            "pick": m and m[1],
            "db": m and float(m[3]),
            "encodes": sum(len(x["attempts"]) for x in rows),
            "scores": {f"{x['stage']}:{x['label']}": x["xpsnr_yuv"] for x in rows},
            "vp9": vpx and vpx[1],
            "err": None if m else r.stderr[-600:],
        }


def spread(clip: Path, n: int) -> dict:
    cpus = min(8, len(os.sched_getaffinity(0)))
    base = ["ffmpeg", "-v", "error", "-y", "-t", "2", "-i", str(clip), "-an", "-threads", str(cpus)]
    kinds = {
        "x264": ["-c:v", "libx264", "-preset", "veryslow", "-b:v", "900k"],
        "vp9": ["-c:v", "libvpx-vp9", "-b:v", "900k", "-deadline", "good", "-cpu-used", "3", "-row-mt", "1"],
    }
    t: dict[str, list[float]] = {k: [] for k in kinds}
    for _ in range(n):
        for k, a in kinds.items():
            t0 = time.monotonic()
            sh(*base, *a, "-f", "null", "-", check=True)
            t[k].append(round(time.monotonic() - t0, 2))
    med = {k: statistics.median(v) for k, v in t.items()}
    return {
        k: {"s": v, "median": med[k], "range_pct": round(100 * (max(v) - min(v)) / med[k], 1)} for k, v in t.items()
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out", type=Path)
    ap.add_argument("--old", type=Path, help="checkout of 4726c4c, the sweep before the predicting one")
    ap.add_argument("--quick", action="store_true", help="a two-second clip and two repeats: checks the setup")
    ap.add_argument("--parts", default="info,spread,sweep,full")
    ap.add_argument("--only", default="quake,city,joined,generated", help="clips to sweep")
    ap.add_argument("--clips", type=Path, default=Path(tempfile.gettempdir()) / "fit4-clips")
    a = ap.parse_args()
    parts, doc = a.parts.split(","), {}
    a.out.parent.mkdir(parents=True, exist_ok=True)

    def save(k: str, v: object) -> None:
        doc[k] = v
        a.out.write_text(json.dumps(doc, indent=1))
        print(k, json.dumps(v)[:900], flush=True)

    if "info" in parts:
        save("info", info())
    todo = clips(a.clips)
    if "spread" in parts:
        save("spread", spread(todo["quake"][0], 2 if a.quick else 5))
    names = ["short"] if a.quick else a.only.split(",")
    vers = {"new": ROOT, **({"old": a.old} if a.old else {})}
    # new, old, old, new: slow drift on a shared machine hits both alike
    order = [*vers] if a.quick else [*vers, *reversed(vers)]
    for name in names:
        if "sweep" in parts:
            for i, v in enumerate(order):
                save(f"{name}.{v}.{i}", fit4(vers[v], *todo[name]))
        if "full" in parts and not a.quick:
            save(f"{name}.full", fit4(ROOT, *todo[name], "--full-grid"))


if __name__ == "__main__":
    main()
