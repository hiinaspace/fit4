"""One-shot floor try with a bounded correction (PREREG-fast4.md), with a fake encoder (no ffmpeg)."""

from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace as NS

from fit4 import cli, search
from fit4.encode import Candidate
from fit4.probe import Source

LIMIT = 100_000


def src():
    return Source(path=Path("x.mp4"), width=1280, height=720, fps=Fraction(30), duration=10.0, nb_frames=300,
                  full_range=False, colorspace="bt709", has_audio=False, size=1)  # fmt: skip


def fake_encoder(monkeypatch, over_first):
    """Size follows the bitrate linearly; the first encode lands `over_first` over the limit."""
    sizes, st = [], {}

    def fake(_src, cand, kbps, out, *, final, threads, audio, cache=None, vp9_overrides=None):
        if not sizes:
            st["scale"] = LIMIT * (1 + over_first) / kbps
        size = int(kbps * st["scale"])
        sizes.append(size)
        out.write_bytes(b"x")
        return size

    monkeypatch.setattr(search, "encode_once", fake)
    monkeypatch.setattr(search, "score", lambda *a, **k: NS(xpsnr_yuv=33.0, ssim_y=0.9))
    return sizes


def run(tmp_path, over):
    return search.run_finals(src(), [Candidate("vp9", 720, Fraction(30))], LIMIT, tmp_path, budget=4, audio=False,
                             low=0.97, max_rounds=3, extra_rounds=0, width=1, log=lambda m: None,
                             abandon_over=over)  # fmt: skip


def test_overshoot_within_the_bound_gets_corrected(tmp_path, monkeypatch):
    sizes = fake_encoder(monkeypatch, 0.163)  # d02's first try
    got = run(tmp_path, cli.FLOOR_TRY_MAX_OVER)
    assert len(sizes) > 1 and len(got) == 1 and got[0].enc.size <= LIMIT


def test_overshoot_beyond_the_bound_stops_after_one_encode(tmp_path, monkeypatch):
    sizes = fake_encoder(monkeypatch, 0.20)
    assert run(tmp_path, cli.FLOOR_TRY_MAX_OVER) == [] and len(sizes) == 1


def test_without_the_bound_the_same_overshoot_is_corrected(tmp_path, monkeypatch):
    sizes = fake_encoder(monkeypatch, 0.20)
    assert len(run(tmp_path, None)) == 1 and len(sizes) > 1


def test_first_try_in_band_is_one_encode(tmp_path, monkeypatch):
    sizes = fake_encoder(monkeypatch, -0.02)
    assert len(run(tmp_path, cli.FLOOR_TRY_MAX_OVER)) == 1 and len(sizes) == 1


def test_floor_try_passes_the_bound_and_round_cap(tmp_path, monkeypatch):
    seen = {}
    lead = NS(cand=Candidate("vp9", 540, Fraction(60)), score=NS(primary=33.0))
    tall = Candidate("vp9", 1080, Fraction(60))
    monkeypatch.setattr(cli.preflight, "audio_kbps_for", lambda s, a: {})
    monkeypatch.setattr(cli.prune, "floor_ratio", lambda *a: 1.53)
    monkeypatch.setattr(cli, "log", lambda m: None)
    monkeypatch.setattr(cli, "run_finals", lambda *a, **k: seen.update(k) or [])
    s = NS(fps=Fraction(60))
    assert cli.floor_try(s, [lead], [tall], None, LIMIT, tmp_path, NS(budget=4), False, None) == [lead]
    assert seen["abandon_over"] == 0.17 and seen["max_rounds"] == 3 and seen["extra_rounds"] == 0
