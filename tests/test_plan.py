"""Which encodes the default sweep picks (pure), and its measurements on a real short clip."""

import math
from fractions import Fraction

import pytest
from test_e2e import make_clip, why

from fit4 import ff, plan
from fit4.encode import Candidate
from fit4.plan import Facts, first_round, lower_rates, taller
from fit4.probe import probe

HEIGHTS = (1080, 900, 720, 540)


def cand(codec, h, fps=60):
    return Candidate(codec, h, Fraction(fps))


GRID = [cand(c, h, f) for c in ("x264", "vp9") for h in HEIGHTS for f in (60, 30)]
VP9_ONLY = [c for c in GRID if c.codec == "vp9"]
X264_ONLY = [c for c in GRID if c.codec == "x264"]


def fit(*ratios, **kw):
    return Facts(fit=dict(zip(HEIGHTS, ratios)), **kw)


def test_roomy_budget_encodes_both_codecs_at_full_height():
    assert list(first_round(fit(3.0, 4.0, 5.0, 8.0), GRID)) == [cand("vp9", 1080), cand("x264", 1080)]


def test_a_height_that_cannot_fit_is_never_encoded():
    assert list(first_round(fit(1.0, 1.3, 2.4, 4.0), GRID)) == [cand("vp9", 720), cand("x264", 720)]


def test_a_doubtful_height_gets_a_lower_one_beside_it():
    # The stand-in is the first height that is sure to fit, not merely the next one down.
    assert list(first_round(fit(1.7, 1.8, 2.5, 4.0), GRID)) == [
        cand("vp9", 1080), cand("vp9", 720), cand("x264", 720),
    ]  # fmt: skip
    assert list(first_round(fit(1.0, 1.1, 1.7, 1.9), VP9_ONLY)) == [cand("vp9", 720), cand("vp9", 540)]


def test_nothing_fits():
    assert list(first_round(fit(0.3, 0.5, 0.8, 1.2), GRID)) == [cand("x264", 540)]
    assert list(first_round(fit(0.3, 0.5, 0.8, 1.2), VP9_ONLY)) == [cand("vp9", 540)]


def test_a_capped_height_without_extra_detail_is_dropped():
    f = fit(9.2, 9.4, 12.0, 20.0)
    f.detail = {1080: 46.0, 900: 46.1, 720: 41.0, 540: 38.0}
    assert list(first_round(f, GRID)) == [cand("vp9", 900), cand("x264", 900)]
    f.detail[900] = 45.4
    assert next(iter(first_round(f, GRID))) == cand("vp9", 1080)


def test_x264_only_takes_the_best_predicted_and_a_close_second():
    f = Facts(x264={1080: 24.3, 900: 27.0, 720: 30.3, 540: 30.6})
    assert list(first_round(f, X264_ONLY)) == [cand("x264", 540), cand("x264", 720)]
    f.x264[720] = 29.0
    assert list(first_round(f, X264_ONLY)) == [cand("x264", 540)]


def test_a_score_near_its_heights_ceiling_calls_for_the_tallest():
    # Measured on three screen recordings and a game capture.
    screen = Facts(detail={1080: 38.4, 900: 35.7, 720: 33.2, 540: 30.0})
    assert list(taller(screen, GRID, cand("x264", 720), 32.5)) == [cand("x264", 1080), cand("vp9", 1080)]
    screen2 = Facts(detail={1080: 60.0, 900: 39.3, 720: 35.0, 540: 31.3})  # 900p measured 2.4 dB worse than 1080p
    assert taller(screen2, GRID, cand("x264", 540), 30.57).keys() == {cand("x264", 1080), cand("vp9", 1080)}
    screen3 = Facts(detail={1080: 60.0, 900: 42.4, 720: 38.8, 540: 35.1})
    assert taller(screen3, GRID, cand("vp9", 720), 32.3).keys() == {cand("x264", 1080), cand("vp9", 1080)}
    game = Facts(detail={1080: 60.0, 900: 53.7, 720: 51.1, 540: 47.6})
    assert taller(game, GRID, cand("vp9", 720), 33.8) == {}
    assert taller(screen, GRID, cand("vp9", 1080), 33.0) == {}
    assert taller(Facts(), GRID, cand("vp9", 720), 33.0) == {}


def test_half_rate_needs_a_judder_ceiling_well_above_the_leader():
    f = Facts(judder={"30": 38.0})
    lead = cand("vp9", 720)
    assert lower_rates(f, GRID, lead, 36.0) == {}
    assert list(lower_rates(f, GRID, lead, 35.0)) == [cand("x264", 720, 30), cand("vp9", 720, 30)]
    assert lower_rates(Facts(), GRID, lead, 35.0) == {}
    f.judder["30"] = math.inf  # every second frame is a duplicate
    assert len(lower_rates(f, GRID, lead, 60.0)) == 2


@pytest.mark.ffmpeg
@pytest.mark.skipif(why is not None, reason=f"needs a full ffmpeg: {why}")
@pytest.mark.parametrize("codecs", [("x264", "vp9"), ("x264",)])
def test_measure(tmp_path, codecs):
    clip = tmp_path / "c.mp4"
    make_clip(clip, audio=False, seconds=6)
    src = probe(clip)
    cands = [Candidate(c, h, src.fps / d) for c in codecs for h in (180, 144) for d in (1, 2)]
    f = plan.measure(src, cands, 150_000, False, tmp_path / "w", 4)
    assert set(f.fit if "vp9" in codecs else f.x264) == {180, 144}
    if "vp9" in codecs:
        assert 0 < f.fit[180] < f.fit[144]
    assert 5 < f.judder["12"] < 60 and f.detail[max(f.detail)] > 40
    assert not list((tmp_path / "w").glob("reel.*"))


@pytest.mark.ffmpeg
@pytest.mark.skipif(why is not None, reason=f"needs a full ffmpeg: {why}")
def test_judder_tells_doubled_frames_from_motion(tmp_path):
    clip = tmp_path / "c.mp4"
    make_clip(clip, audio=False)
    doubled = tmp_path / "d.mp4"
    ff.run([*ff.FFMPEG, "-v", "error", "-i", str(clip), "-vf", "fps=48", "-c:v", "libx264", "-qp", "0", str(doubled)])
    _, real = plan.whole_clip(probe(clip), [Fraction(12)], tmp_path, 4)
    _, fake = plan.whole_clip(probe(doubled), [Fraction(24)], tmp_path, 4)
    assert fake["24"] >= 60 > real["12"]


@pytest.mark.ffmpeg
@pytest.mark.skipif(why is not None, reason=f"needs a full ffmpeg: {why}")
def test_detail_ceiling_falls_with_height(tmp_path):
    clip = tmp_path / "c.mp4"
    make_clip(clip, audio=False)
    src = probe(clip)
    d = plan.detail_ceilings(src, src, [144, 90])
    assert d[144] > d[90] > 10
