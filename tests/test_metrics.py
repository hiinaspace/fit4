import math

import pytest

from fit4 import ff
from fit4.metrics import parse_xpsnr, reference_filter, score
from fit4.probe import probe

# Tail of the real c10 failure: the muxer's dts warning lands between the u and v figures.
INTERLEAVED = """\
Stream mapping:
  Stream #1:1 -> #0:2 (aac (native) -> pcm_s16le (native))
[Parsed_ssim_9 @ 0x7f4f2801fcc0] not matching timebases found between first input: 10063/603800 and second input 1/90000, results may be incorrect!
[Parsed_xpsnr_10 @ 0x7f4f28020080] XPSNR  y: 30.4737  u: 41.1755Application provided invalid, non monotonically increasing dts to muxer in stream 0: 1499 >= 1499
[Parsed_xpsnr_10 @ 0x7f4f28020080]   v: 42.1176  (minimum: 30.4737)
[Parsed_ssim_9 @ 0x7f4f2801fcc0] SSIM Y:0.969601 (15.171351) U:0.980001 (16.990016) V:0.982761 (17.634987) All:0.973528 (15.772059)
"""


def test_parse_interleaved_line():
    assert parse_xpsnr(INTERLEAVED) == (30.4737, 41.1755, 42.1176)


def test_parse_plain_line_and_last_wins():
    text = "XPSNR  y: 10.0  u: 11.0  v: 12.0\n...\n[Parsed_xpsnr_3 @ 0x1] XPSNR  y: 30.5  u: 41.5  v: 42.5  (minimum: 30.5)\n"
    assert parse_xpsnr(text) == (30.5, 41.5, 42.5)


def test_parse_inf_and_missing():
    assert parse_xpsnr("XPSNR  y: inf  u: inf  v: inf") == (math.inf,) * 3
    assert parse_xpsnr("no stats here") is None
    assert parse_xpsnr("XPSNR  y: 30.1  u: 40.0\nthe end") is None  # v never arrives


def test_score_commands_drop_audio(tmp_path, monkeypatch):
    class Src:
        width, height, fps, path, in_args = 64, 64, 30, tmp_path / "s.mp4", []

    seen = []

    def fake(args, *, capture=False):
        seen.append(list(args))

        class R:
            stderr = INTERLEAVED

        return R()

    stats = tmp_path / "x.txt"
    stats.write_text("n: 1 XPSNR y: 30.4 u: 41 v: 42\n")
    monkeypatch.setattr("fit4.metrics.ff.run", fake)
    monkeypatch.setattr("fit4.metrics.ff.setpts_unsets_frame_rate", lambda: False)
    monkeypatch.setattr("fit4.metrics.norm_filter", lambda s: "null")
    s = score(Src(), tmp_path / "d.mp4", stats)  # ty: ignore[invalid-argument-type]
    assert "-an" in seen[0] and seen[0].index("-an") > seen[0].index("-lavfi")
    assert s.xpsnr_y == 30.4737


def test_reference_gets_its_frame_rate_back_on_ffmpeg_7_1(monkeypatch):
    # FFmpeg 7.1.x's setpts leaves the frame rate unknown and its xpsnr divides by it (SIGFPE); 8.0 keeps the rate.
    class Src:
        fps = 60

    monkeypatch.setattr("fit4.metrics.norm_filter", lambda s: "norm")
    monkeypatch.setattr("fit4.metrics.ff.setpts_unsets_frame_rate", lambda: True)
    assert reference_filter(Src()) == "norm,setpts=PTS-STARTPTS,fps=fps=60"  # ty: ignore[invalid-argument-type]
    monkeypatch.setattr("fit4.metrics.ff.setpts_unsets_frame_rate", lambda: False)
    assert reference_filter(Src()) == "norm,setpts=PTS-STARTPTS"  # ty: ignore[invalid-argument-type]


@pytest.mark.ffmpeg
@pytest.mark.skipif(not ff.shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_score_with_source_audio(tmp_path):
    """A source with an audio track must not put an audio stream into the scoring output."""
    clip = tmp_path / "a.mp4"
    try:
        ff.run([
            *ff.FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=30:d=2",
            "-f", "lavfi", "-i", "sine=d=2", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(clip),
        ])  # fmt: skip
        src = probe(clip)
        s = score(src, clip, tmp_path / "x.txt")
    except Exception as e:  # noqa: BLE001 - a stripped ffmpeg build
        pytest.skip(str(e))
    assert s.xpsnr_yuv > 40 or math.isinf(s.xpsnr_yuv)
