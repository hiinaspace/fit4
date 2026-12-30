import json
import subprocess
from fractions import Fraction
from pathlib import Path

import pytest
from test_e2e import make_clip
from test_e2e import pytestmark as needs_ffmpeg

from fit4 import cli, ff, hwdec
from fit4.encode import norm_filter
from fit4.preflight import build_reel
from fit4.probe import BadInput, Source, probe, trim

SRC = Source(
    path=Path("x.mp4"), width=1280, height=720, fps=Fraction(30), duration=30.0, nb_frames=900,
    full_range=False, colorspace="bt709", has_audio=False, size=3_000_000, video_codec="hevc", hwaccel="cuda",
)  # fmt: skip
CMD = [*ff.FFMPEG, "-y", "-hwaccel", "cuda", "-ss", "1", "-i", "x.mp4", "out.mp4"]
CPU_CMD = [*ff.FFMPEG, "-y", "-ss", "1", "-i", "x.mp4", "out.mp4"]


@pytest.fixture(autouse=True)
def fresh():
    ff.reset_hwaccel()
    yield
    ff.reset_hwaccel()


@pytest.fixture
def calls(monkeypatch):
    """Every command run; a graphics-card one fails, as when the card has no memory left."""
    seen = []

    def fake(cmd, **kw):
        seen.append(cmd)
        if "-hwaccel" in cmd or "broken.mp4" in cmd:
            raise subprocess.CalledProcessError(187, cmd)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(ff.subprocess, "run", fake)
    return seen


def test_arguments():
    assert SRC.in_args == ["-hwaccel", "cuda"]
    assert trim(SRC, 2, 5).in_args == ["-hwaccel", "cuda", "-ss", "2.000", "-t", "5.000"]
    assert ff.without_hwaccel(CMD) == CPU_CMD


@needs_ffmpeg[0]
@needs_ffmpeg[1]
@pytest.mark.parametrize("pix_fmt", ["yuv420p", "yuvj420p", "yuv420p10le"])
def test_unpacking_changes_nothing(tmp_path, pix_fmt):
    """The filter for a card's frames gives the plain filter's pixels: from planar frames (a run that fell back to
    the CPU) and from the NV12 or P010 a card returns. bt601 in, so that the matrix is converted too."""
    raw = [*ff.FFMPEG, "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=5:d=1", "-vf"]
    src = Source(
        path=Path("x"), width=640, height=360, fps=Fraction(5), duration=1.0, nb_frames=5, pix_fmt=pix_fmt,
        full_range=pix_fmt == "yuvj420p", colorspace="smpte170m", has_audio=False, size=1,
    )  # fmt: skip
    rng = "pc" if src.full_range else "tv"
    start = f"scale=out_range={rng}:out_color_matrix=bt601,format={pix_fmt.replace('yuvj', 'yuv')}"
    packed = f"{start},format={'p010le' if '10' in pix_fmt else 'nv12'}"
    card = norm_filter(cli.replace(src, hwaccel="cuda"), 240)

    def md5(*filters):
        return ff.run([*raw, ",".join(filters), "-f", "md5", "-"], capture=True).stdout

    assert md5(start, norm_filter(src, 240)) == md5(start, card) == md5(packed, card)


def test_a_failure_moves_the_run_to_the_cpu(calls):
    said = []
    ff.reset_hwaccel(said.append)
    ff.run(CMD)
    ff.run(CMD)
    assert calls == [CMD, CPU_CMD, CPU_CMD]  # the second call does not try the card again
    assert len(said) == 1 and ff.hwaccel_failed()


def test_a_failure_that_is_not_the_cards_is_still_raised(calls):
    with pytest.raises(subprocess.CalledProcessError):
        ff.run([*CMD[:-1], "broken.mp4"])
    assert not ff.hwaccel_failed()


@pytest.mark.parametrize(
    ("gpu", "cpu", "why"),
    [
        (["a", "b"], ["a", "b"], None),
        (["a", "c"], ["a", "b"], "the graphics card's frames differ from the CPU's"),
        (["a"], ["a", "b"], "the graphics card's frames differ from the CPU's"),
        ([], [], "the graphics card's frames differ from the CPU's"),
        (None, ["a"], "no graphics card here can decode it"),
        (["a"], None, "the check failed on the CPU"),
    ],
)
def test_select(monkeypatch, gpu, cpu, why):
    def hashes(_src, gpu_side):
        got = gpu if gpu_side else cpu
        if got is None:
            raise subprocess.CalledProcessError(1, "ffmpeg")
        return got

    monkeypatch.setattr(hwdec, "frame_hashes", lambda src, gpu: hashes(src, gpu))
    assert hwdec.select("auto", SRC) == hwdec.Choice("" if why else "cuda", why)
    assert hwdec.select("cpu", SRC) == hwdec.Choice("")
    if why:
        with pytest.raises(BadInput, match="--decoder gpu"):
            hwdec.select("gpu", SRC)


@pytest.mark.parametrize("clip", [cli.replace(SRC, video_codec="h264"), cli.replace(SRC, nb_frames=90)])
def test_auto_does_not_try_clips_the_card_would_slow_down(monkeypatch, clip):
    tried = []
    monkeypatch.setattr(hwdec, "check", tried.append)
    assert not hwdec.select("auto", clip).hwaccel and not tried
    assert hwdec.select("gpu", clip).hwaccel and tried


@needs_ffmpeg[0]
@needs_ffmpeg[1]
def test_the_reel_is_read_with_the_chosen_decoder(tmp_path, monkeypatch):
    clip = tmp_path / "clip.mp4"
    make_clip(clip, audio=False)
    seen = []
    real = ff.run
    monkeypatch.setattr(ff, "run", lambda args, **kw: (seen.append(args), real(args, **kw))[1])
    src = probe(clip)
    build_reel(cli.replace(src, hwaccel="cuda"), [(0.0, 1.0), (1.5, 1.0)], tmp_path)
    reel = next(a for a in seen if "-filter_complex" in a)
    assert list(reel).count("-hwaccel") == 2


@needs_ffmpeg[0]
@needs_ffmpeg[1]
@pytest.mark.parametrize("break_card", [False, True])
def test_same_video_whatever_decodes(tmp_path, capsys, monkeypatch, break_card):
    """Real sweeps with and without the card. Without one here (or with it broken after the check) both use the CPU."""
    clip = tmp_path / "clip.mp4"
    make_clip(clip, audio=False)
    monkeypatch.setattr(hwdec, "not_worth_it", lambda _src: None)  # the test clip is small and h264
    if break_card:
        monkeypatch.setattr(hwdec, "check", lambda _src: None)
        monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "")
    streams = {}
    for mode in ("cpu", "auto"):
        out, work = tmp_path / f"{mode}.mp4", tmp_path / mode
        args = ["--limit", "120000", "--scales", "1", "--fps-divs", "1", "--codecs", "x264", "--work", str(work)]
        assert cli.main([str(clip), "-o", str(out), "--decoder", mode, *args]) == 0, capsys.readouterr().err
        md5 = [*ff.FFMPEG, "-v", "error", "-i", str(out), "-c", "copy", "-f", "md5", "-"]
        streams[mode] = ff.run(md5, capture=True).stdout
    assert streams["cpu"] == streams["auto"]
    rec = json.loads((tmp_path / "auto" / "results.json").read_text())["decoder"]
    if break_card:
        assert rec == {"hwaccel": "cuda", "reason": None, "fell_back": True}
        assert "redid that step on the CPU" in capsys.readouterr().err
    else:
        assert (rec["hwaccel"] is None) == bool(rec["reason"]) and not rec["fell_back"]
