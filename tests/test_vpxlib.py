import subprocess
import sys
from fractions import Fraction
from pathlib import Path

import pytest

from fit4 import cli, encode, ff, vpxlib
from fit4.encode import Candidate
from fit4.probe import BadInput, Source

SRC = Source(
    path=Path("x.mp4"), width=1280, height=720, fps=Fraction(30), duration=20.0, nb_frames=600,
    full_range=False, colorspace="bt709", has_audio=False, size=3_000_000, video_codec="h264",
)  # fmt: skip
VP9 = Candidate("vp9", 720, Fraction(30))
X264 = Candidate("x264", 720, Fraction(30))
FAST = vpxlib.Backend("fast", "v1.17.0-fit4.1", None, {"LD_LIBRARY_PATH": "/fast"})


@pytest.fixture
def fastdir(tmp_path):
    (tmp_path / "libvpx.so.12").write_bytes(b"")
    return tmp_path


@pytest.fixture(autouse=True)
def reset_backend():
    vpxlib.configure(vpxlib.STOCK, "auto")
    yield
    vpxlib.configure(vpxlib.STOCK, "auto")


def test_parse_version():
    err = "x\n[libvpx-vp9 @ 0x5e7322a0fa80] v1.17.0-fit4.1\n[libvpx-vp9 @ 0x5e] Neither bitrate\n"
    assert vpxlib.parse_version(err) == "v1.17.0-fit4.1"
    assert vpxlib.parse_version("[libvpx-vp9 @ 0x55d7037cfa80] v1.17.0\n") == "v1.17.0"
    assert vpxlib.parse_version("[libx264 @ 0x55] using SAR=1/1\n") is None
    assert vpxlib.is_fast("v1.17.0-fit4.1") and not vpxlib.is_fast("v1.17.0") and not vpxlib.is_fast(None)


def fake(monkeypatch, lib_dir, version):
    monkeypatch.setattr(vpxlib, "find_lib_dir", lambda: lib_dir)
    calls = []

    def probe(d):
        calls.append(d)
        return version

    monkeypatch.setattr(vpxlib, "probe", probe)
    return calls


def test_select_auto_fast(monkeypatch, fastdir):
    calls = fake(monkeypatch, fastdir, "v1.17.0-fit4.1")
    b = vpxlib.select("auto")
    assert (b.name, b.version, b.reason) == ("fast", "v1.17.0-fit4.1", None)
    assert b.env is not None and b.env["LD_LIBRARY_PATH"].startswith(str(fastdir))
    assert calls == [fastdir]


@pytest.mark.parametrize(
    "lib,ver,reason",
    [
        (None, None, "no fast library installed"),
        ("dir", "v1.17.0", "this ffmpeg did not load it (reported v1.17.0)"),
        ("dir", None, "probe encode failed"),
    ],
)
def test_select_auto_stock(monkeypatch, fastdir, lib, ver, reason):
    fake(monkeypatch, fastdir if lib == "dir" else None, ver)
    b = vpxlib.select("auto")
    assert (b.name, b.env, b.reason) == ("stock", None, reason)
    with pytest.raises(BadInput, match="--libvpx fast: " + reason.replace("(", r"\(").replace(")", r"\)")):
        vpxlib.select("fast")


def test_missing_library_file_is_named(tmp_path):
    assert vpxlib.classify(tmp_path) == (None, "no libvpx.so.12 in the fast library directory")


def test_select_fast_and_stock(monkeypatch, fastdir):
    fake(monkeypatch, fastdir, "v1.17.0-fit4.1")
    assert vpxlib.select("fast").name == "fast"
    calls = fake(monkeypatch, fastdir, "v1.17.0-fit4.1")
    b = vpxlib.select("stock")
    assert (b.name, b.env, b.reason) == ("stock", None, None) and calls == []


def test_env_prepends_and_leaves_parent_alone(monkeypatch):
    FASTDIR = Path("/fast")
    monkeypatch.setenv("LD_LIBRARY_PATH", "/old")
    env = vpxlib.make_env(FASTDIR)
    assert env["LD_LIBRARY_PATH"] == "/fast:/old"
    import os

    assert os.environ["LD_LIBRARY_PATH"] == "/old"
    monkeypatch.delenv("LD_LIBRARY_PATH")
    assert vpxlib.make_env(FASTDIR)["LD_LIBRARY_PATH"] == "/fast"
    assert "LD_LIBRARY_PATH" not in os.environ


def test_find_lib_dir_env_override(monkeypatch, tmp_path):
    monkeypatch.setenv(vpxlib.ENV_DIR, str(tmp_path))
    monkeypatch.setattr(vpxlib, "supported_platform", lambda: True)
    assert vpxlib.find_lib_dir() == tmp_path
    monkeypatch.setattr(vpxlib, "supported_platform", lambda: False)
    assert vpxlib.find_lib_dir() is None
    monkeypatch.setattr(vpxlib, "supported_platform", lambda: True)
    monkeypatch.delenv(vpxlib.ENV_DIR)
    monkeypatch.setitem(sys.modules, "libvpx_fit4", None)  # import fails
    assert vpxlib.find_lib_dir() is None


def test_first_pass_key_differs_by_backend():
    stock = encode.first_pass_key(SRC, VP9, False, 4)
    vpxlib.configure(FAST, "auto")
    fast = encode.first_pass_key(SRC, VP9, False, 4)
    assert stock != fast
    assert encode.first_pass_key(SRC, X264, False, 4) == (
        vpxlib.configure(vpxlib.STOCK, "auto") or encode.first_pass_key(SRC, X264, False, 4)
    )


def test_env_only_for_vp9():
    vpxlib.configure(FAST, "auto")
    assert vpxlib.env_for("vp9") == FAST.env and vpxlib.env_for("x264") is None


def boom(cmd="ffmpeg"):
    return subprocess.CalledProcessError(1, [cmd], "", "libvpx exploded\n")


def test_guard_falls_back_once_in_auto():
    logs = []
    vpxlib.configure(FAST, "auto", logs.append)
    seen = []

    def fn():
        seen.append(vpxlib.current().name)
        if vpxlib.current().name == "fast":
            raise boom()
        return 7

    assert vpxlib.guard("vp9", fn) == 7
    assert seen == ["fast", "stock"]
    assert len(logs) == 1 and "switching to stock" in logs[0]
    rec = vpxlib.record()
    assert rec["backend"] == "stock" and rec["fell_back"] is True and rec["version"] == "v1.17.0-fit4.1"
    assert "libvpx exploded" in str(rec["reason"])
    assert vpxlib.guard("vp9", lambda: 1) == 1 and len(logs) == 1  # later calls just run


def test_guard_stock_failure_is_not_retried_and_fast_mode_raises():
    vpxlib.configure(FAST, "fast")
    n = []
    with pytest.raises(subprocess.CalledProcessError):
        vpxlib.guard("vp9", lambda: n.append(1) or (_ for _ in ()).throw(boom()))
    assert n == [1] and vpxlib.current().name == "fast"
    vpxlib.configure(vpxlib.STOCK, "auto")
    with pytest.raises(subprocess.CalledProcessError):
        vpxlib.guard("vp9", lambda: (_ for _ in ()).throw(boom()))
    with pytest.raises(subprocess.CalledProcessError):  # x264 is never guarded
        vpxlib.configure(FAST, "auto")
        vpxlib.guard("x264", lambda: (_ for _ in ()).throw(boom()))
    assert vpxlib.current().name == "fast"


def test_encode_once_redoes_both_passes_on_stock(monkeypatch, tmp_path):
    vpxlib.configure(FAST, "auto")
    calls = []

    def fake_run(args, *, capture=False, env=None):
        pass_no = args[args.index("-pass") + 1]
        calls.append((pass_no, env is not None))
        prefix = Path(args[args.index("-passlogfile") + 1])
        if pass_no == "1":
            assert not list(prefix.parent.glob(prefix.name + "*")), "stale logs from the failed attempt"
            Path(str(prefix) + "-0.log").write_text("stats")
        elif env is not None:
            raise boom()
        else:
            Path(args[-1]).write_bytes(b"x" * 10)
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(ff, "run", fake_run)
    out = tmp_path / "o.webm"
    assert encode.encode_once(SRC, VP9, 500, out, final=False, threads=2, audio=False) == 10
    assert calls == [("1", True), ("2", True), ("1", False), ("2", False)]
    assert not list(tmp_path.glob("o.2pass*"))
    assert vpxlib.record()["fell_back"] is True


def test_encode_once_cache_keys_by_backend(monkeypatch, tmp_path):
    vpxlib.configure(FAST, "auto")
    ran = []

    def fake_run(args, *, capture=False, env=None):
        if args[args.index("-pass") + 1] == "1":
            ran.append(env is not None)
            Path(str(args[args.index("-passlogfile") + 1]) + "-0.log").write_text("s")
        elif env is not None:
            raise boom()
        else:
            Path(args[-1]).write_bytes(b"x")
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(ff, "run", fake_run)
    cache = encode.FirstPassCache(tmp_path / "fp")
    encode.encode_once(SRC, VP9, 500, tmp_path / "o.webm", final=False, threads=2, audio=False, cache=cache)
    assert ran == [True, False]  # fast stats were not reused for the stock pass 2
    assert cache.runs == 2


def test_cli_help_lists_libvpx_and_bench(capsys):
    with pytest.raises(SystemExit):
        cli.main(["--help"])
    out = capsys.readouterr().out
    assert "--libvpx" in out and "fit4 bench" in out


def test_results_record_shape():
    vpxlib.configure(FAST, "auto")
    assert vpxlib.record() == {"backend": "fast", "version": "v1.17.0-fit4.1", "reason": None, "fell_back": False}
    assert "fast libvpx v1.17.0-fit4.1" in vpxlib.describe()
    vpxlib.configure(vpxlib.Backend("stock", None, "probe encode failed", None), "auto")
    assert vpxlib.describe() == "VP9 encoder: stock libvpx (probe encode failed)"
    assert vpxlib.describe(vpxlib.Backend("stock", None, vpxlib.NO_LIB, None)) == "VP9 encoder: stock libvpx"


def _ffmpeg_ok() -> bool:
    try:
        ff.check(["vp9"], audio=False)
    except (ff.MissingFFmpeg, subprocess.CalledProcessError):
        return False
    return True


@pytest.mark.ffmpeg
@pytest.mark.skipif(not _ffmpeg_ok(), reason="needs ffmpeg with libvpx")
def test_real_encode_reports_a_different_version_per_backend():
    lib = vpxlib.find_lib_dir() if vpxlib.ENV_DIR in __import__("os").environ else None
    fast = vpxlib.probe(lib) if lib else None
    if not vpxlib.is_fast(fast):
        pytest.skip("FIT4_LIBVPX_DIR not set to a fast libvpx that this ffmpeg loads")
    stock = vpxlib.probe(None)
    assert stock and not vpxlib.is_fast(stock) and fast != stock
