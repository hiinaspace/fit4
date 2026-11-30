from fractions import Fraction
from types import SimpleNamespace as NS

from fit4 import cli, prune
from fit4.encode import Candidate

SRC = NS(fps=Fraction(60))


def trial(codec, h, db, fps=60):
    c = Candidate(codec, h, Fraction(fps))
    return NS(cand=c, score=NS(primary=db), enc=NS(path=NS(unlink=lambda **k: None)))


def setup(monkeypatch, screens, finals_out):
    """screens: dB of the screening encodes in call order; finals_out: dB of the finals in call order."""
    calls, scr, fin = [], list(screens), list(finals_out)

    def run_stage(name, src, cs, *a, **k):
        calls.append(("screen", cs[0].codec))
        return [trial(cs[0].codec, cs[0].height, scr.pop(0), cs[0].fps)]

    def run_final(src, cs, *a):
        calls.append(("final", cs[0].codec))
        return [trial(cs[0].codec, cs[0].height, fin.pop(0), cs[0].fps)]

    monkeypatch.setattr(cli, "run_stage", run_stage)
    monkeypatch.setattr(cli, "run_final_stage", run_final)
    monkeypatch.setattr(cli, "log", lambda m: None)
    cands = [Candidate(c, h, Fraction(f)) for c in ("x264", "vp9") for h in (1024, 720) for f in (60, 30)]
    return calls, cands


def run(cands, finals, src=SRC, margin=0.5):
    return cli.half_rate_check(src, finals, cands, 1, None, NS(budget=1), True, None, margin)


def test_far_ahead_half_rate_gets_final_and_wins(monkeypatch):
    calls, cands = setup(monkeypatch, [34.8, 34.7], [34.9])
    out = run(cands, [trial("x264", 1024, 31.05)])
    assert calls == [("screen", "x264"), ("final", "x264"), ("screen", "vp9")]  # vp9 screen 34.7 < 34.9 - 0.1
    best = max(out, key=lambda t: t.score.primary)
    assert best.cand.fps == 30 and best.cand.codec == "x264"


def test_vp9_half_rate_joins_when_close(monkeypatch):
    calls, cands = setup(monkeypatch, [34.8, 34.85], [34.9, 34.9])
    out = run(cands, [trial("x264", 1024, 31.05)])
    assert calls[-1] == ("final", "vp9") and len(out) == 3


def test_behind_by_more_than_margin_is_one_screen_only(monkeypatch):
    calls, cands = setup(monkeypatch, [34.4], [])
    out = run(cands, [trial("vp9", 1024, 35.0)])  # -0.6
    assert calls == [("screen", "x264")] and len(out) == 1


def test_within_margin_fires(monkeypatch):
    calls, cands = setup(monkeypatch, [34.6, 0.0], [34.0])
    run(cands, [trial("vp9", 1024, 35.0)])  # -0.4
    assert ("final", "x264") in calls


def test_nothing_to_do_for_half_rate_leader_or_slow_source(monkeypatch):
    calls, cands = setup(monkeypatch, [40.0], [41.0])
    assert len(run(cands, [trial("x264", 1024, 40.0, fps=30)])) == 1
    assert len(run(cands, [trial("x264", 1024, 40.0)], src=NS(fps=Fraction(15)))) == 1
    assert len(run(cands, [trial("x264", 1024, 40.0)], margin=-1)) == 1
    assert calls == []


def test_twin_already_a_final(monkeypatch):
    calls, cands = setup(monkeypatch, [40.0], [41.0])
    assert len(run(cands, [trial("x264", 1024, 40.0), trial("x264", 1024, 39.0, fps=30)])) == 2
    assert calls == []


# -- floor try --------------------------------------------------------------------------------


def floor(monkeypatch, ratios, got):
    calls = []
    monkeypatch.setattr(prune, "floor_ratio", lambda pf, c, limit, akb: ratios.get(c.height))
    monkeypatch.setattr(cli, "log", lambda m: None)

    def run_finals(src, cs, *a, **k):
        calls.append((cs[0].height, k["max_rounds"], k["extra_rounds"], k["width"]))
        return [trial("vp9", cs[0].height, got)] if got else []

    monkeypatch.setattr(cli, "run_finals", run_finals)
    return calls


def fl(finals, skipped):
    src = NS(fps=Fraction(60), has_audio=False)
    return cli.floor_try(src, finals, skipped, None, 1, None, NS(budget=3), False, None)


def test_floor_try_tallest_in_band_once(monkeypatch):
    calls = floor(monkeypatch, {1080: 1.88, 900: 1.6, 1440: 1.2, 540: 1.9}, 32.8)
    skipped = [Candidate("vp9", h, Fraction(60)) for h in (1440, 1080, 900, 540)]
    out = fl([trial("vp9", 720, 32.0)], skipped)
    assert calls == [
        (1080, cli.FLOOR_TRY_ROUNDS, 0, 1)
    ]  # 1440 is under the 1.5 bound, 540 is not taller than the 720p leader
    assert len(out) == 2 and max(out, key=lambda t: t.score.primary).cand.height == 1080


def test_floor_try_overshoot_is_dropped(monkeypatch):
    floor(monkeypatch, {1080: 1.88}, None)
    out = fl([trial("vp9", 720, 32.0)], [Candidate("vp9", 1080, Fraction(60))])
    assert len(out) == 1


def test_floor_try_needs_vp9_leader_full_rate_and_ratio(monkeypatch):
    calls = floor(monkeypatch, {1080: 1.88, 900: 2.2}, 33.0)
    sk = [
        Candidate("vp9", 1080, Fraction(60)),
        Candidate("vp9", 900, Fraction(60)),
        Candidate("vp9", 1080, Fraction(30)),
    ]
    assert len(fl([trial("x264", 720, 32.0)], sk)) == 1
    assert (
        len(fl([trial("vp9", 720, 32.0)], sk[1:])) == 1
    )  # 2.2 is above the floor rule; the 30 fps one is not full rate
    assert calls == []
