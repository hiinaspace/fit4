import json
import os
import subprocess
from pathlib import Path

import pytest

from fit4 import bench, cli, ff, vpxlib

LIB = os.environ.get(vpxlib.ENV_DIR)


def test_parse_cpuinfo():
    text = "processor : 0\nmodel name\t: Fancy CPU 9000\nflags\t\t: fpu sse2 avx2 avx512f\n\nprocessor : 1\nmodel name : x\n"
    info = bench.parse_cpuinfo(text)
    assert info == {"cpu_model": "Fancy CPU 9000", "avx2": True, "avx512f": True, "avx512bw": False}


def test_fixture_unpublished_asks_for_a_clip(monkeypatch):
    monkeypatch.setattr(bench, "FIXTURE_URL", None)
    monkeypatch.setattr(bench, "FIXTURE_SHA256", None)
    with pytest.raises(Exception, match="pass a video"):
        bench.fetch_fixture()


def test_fixture_download_checks_sha(tmp_path):
    src = tmp_path / "f.mp4"
    src.write_bytes(b"clip bytes")
    good = bench.sha256_file(src)
    got = bench.fetch_fixture(src.as_uri(), good, tmp_path / "cache")
    assert got.read_bytes() == b"clip bytes"
    assert bench.fetch_fixture(src.as_uri(), good, tmp_path / "cache") == got  # cached
    with pytest.raises(Exception, match="sha256"):
        bench.fetch_fixture(src.as_uri(), "0" * 64, tmp_path / "other")
    assert not list((tmp_path / "other").glob("*"))


def test_summarize_changes():
    def r(backend, p1, p2):
        return bench.RunResult(backend, 1, "v", p1, p1 * 4, p2, p2 * 4, 1000)

    s = bench.summarize([r("stock", 2, 10), r("stock", 3, 12), r("fast", 1, 5), r("fast", 1.5, 6)])
    assert s["stock"]["pass2_wall_s"] == {"min": 10, "median": 11}
    assert s["change_pct"]["pass2_wall_s_median"] == -50.0
    assert s["change_pct"]["both_wall_s_min"] == -50.0


def _ffmpeg_ok() -> str | None:
    try:
        ff.check(["vp9"], audio=False)
    except (ff.MissingFFmpeg, subprocess.CalledProcessError) as e:
        return str(e)
    return None


why = _ffmpeg_ok()


def make_clip(path: Path, seconds: int = 2):
    ff.run([*ff.FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s=320x180:r=24:d={seconds}",
            "-c:v", "libx264", "-preset", "ultrafast", "-qp", "0", "-pix_fmt", "yuv420p", str(path)])  # fmt: skip


def fast_available() -> bool:
    return bool(LIB) and vpxlib.classify(vpxlib.find_lib_dir())[0] is not None


@pytest.mark.ffmpeg
@pytest.mark.skipif(why is not None, reason=f"needs ffmpeg with libvpx: {why}")
def test_bench_incompatible_when_no_library(tmp_path, monkeypatch, capsys):
    clip = tmp_path / "c.mp4"
    make_clip(clip)
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv(vpxlib.ENV_DIR, str(empty))
    monkeypatch.setattr(vpxlib, "supported_platform", lambda: True)
    out = tmp_path / "b.json"
    assert cli.main(["bench", str(clip), "--json", str(out)]) == 0
    doc = json.loads(out.read_text())
    assert doc["result"] == "incompatible" and "no libvpx.so.12" in doc["reason"]
    assert "incompatible:" in capsys.readouterr().err
    assert str(tmp_path) not in out.read_text()


@pytest.mark.skipif(
    not fast_available(), reason="needs FIT4_LIBVPX_DIR pointing at the fast libvpx that this ffmpeg loads"
)
@pytest.mark.ffmpeg
def test_bench_runs_both_backends(tmp_path, capsys):
    clip = tmp_path / "c.mp4"
    make_clip(clip, 3)
    out = tmp_path / "b.json"
    rc = cli.main(
        ["bench", str(clip), "--json", str(out), "--rounds", "2", "--threads", "2", "--seconds", "2", "--kbps", "300"]
    )
    err = capsys.readouterr().err
    assert rc == 0, err
    doc = json.loads(out.read_text())
    assert doc["result"] == "ok" and len(doc["rounds"]) == 4
    assert "-fit4." in doc["versions"]["fast"] and "-fit4." not in doc["versions"]["stock"]
    assert {r["backend"] for r in doc["rounds"]} == {"stock", "fast"}
    assert doc["clip"]["name"] == "c.mp4" and str(tmp_path) not in out.read_text()
    for b in ("stock", "fast"):
        assert doc["quality"][b]["frames"] > 0 and doc["quality"][b]["xpsnr_yuv"] > 20
    assert "XPSNR" in err and "wall" in err


def test_scoring_failure_keeps_the_timings(tmp_path, monkeypatch, capsys):
    # The FFmpeg 7.1.x divide-by-zero in xpsnr used to cost the whole run: the JSON was written only after scoring.
    from fractions import Fraction

    from fit4.probe import Source

    clip = tmp_path / "c.mp4"
    clip.write_bytes(b"x")
    src = Source(clip, 320, 180, Fraction(24), 2.0, 48, False, "bt709", False, 1)
    monkeypatch.setattr(bench.ff, "check", lambda *a, **k: None)
    monkeypatch.setattr(bench, "probe", lambda p: src)
    monkeypatch.setattr(bench, "system_facts", dict)
    monkeypatch.setattr(bench.vpxlib, "find_lib_dir", lambda: tmp_path)
    monkeypatch.setattr(bench.vpxlib, "probe", lambda d: "v1.17.0")
    monkeypatch.setattr(bench.vpxlib, "classify", lambda d: ("v1.17.0-fit4.1", None))
    monkeypatch.setattr(bench.vpxlib, "make_env", lambda d: {})
    seen = []

    def fake_two_pass(src, cand, kbps, threads, work, tag, env):
        seen.append(json.loads(out.read_text())["rounds"] if out.exists() else [])
        path = work / f"{tag}.webm"
        path.write_bytes(b"0" * 1000)
        version = "v1.17.0-fit4.1" if tag.startswith("fast") else "v1.17.0"
        return bench.RunResult("", 0, version, 1.0, 2.0, 3.0, 4.0, 1000, path)

    def crash(*a, **k):
        raise subprocess.CalledProcessError(-8, ["ffmpeg"], stderr="Floating point exception")

    monkeypatch.setattr(bench, "run_two_pass", fake_two_pass)
    monkeypatch.setattr(bench.metrics, "score", crash)
    out = tmp_path / "b.json"
    assert cli.main(["bench", str(clip), "--json", str(out), "--rounds", "2"]) == 1
    assert [len(r) for r in seen] == [0, 1, 2, 3]  # each encode was on disk before the next began
    doc = json.loads(out.read_text())
    assert doc["result"] == "unscored" and len(doc["rounds"]) == 4 and "quality" not in doc
    assert doc["summary"]["change_pct"]["both_wall_s_median"] == 0.0
    assert "exit -8" in doc["quality_error"]
    err = capsys.readouterr().err
    assert "timings saved" in err and "both passes wall s" in err
