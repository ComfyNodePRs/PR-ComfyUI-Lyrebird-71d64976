import json

import pytest

from lyrebird import engine


def test_schema_is_json_and_covers_every_stage():
    data = json.loads(json.dumps(engine.schema()))
    assert data["stages"] == engine.STAGES
    stages = {spec["stage"] for spec in data["params"].values()}
    assert stages == set(engine.STAGES)


def test_sanitize_fills_neutral_clamps_and_drops_unknown():
    p = engine.sanitize_params({"pitch_st": 99, "formant": 0.1, "nonsense": 5})
    assert p["pitch_st"] == 24
    assert p["formant"] == 0.5
    assert "nonsense" not in p
    assert p["gain_db"] == 0.0
    assert p["bypass"] == []


def test_sanitize_snaps_choices_and_bools_and_filters_bypass():
    p = engine.sanitize_params({"bitcrush_bits": 9, "reverse": 1, "bypass": ["grit", "bogus", "space"]})
    assert p["bitcrush_bits"] in (8, 10)
    assert p["reverse"] is True
    assert p["bypass"] == ["grit", "space"]


def test_sanitize_accepts_json_string_and_rejects_garbage():
    assert engine.sanitize_params('{"robot": 0.5}')["robot"] == 0.5
    assert engine.sanitize_params("")["robot"] == 0.0
    assert engine.sanitize_params({"robot": "loud"})["robot"] == 0.0
    assert engine.sanitize_params({"robot": float("nan")})["robot"] == 0.0
    assert engine.sanitize_params({"pitch_st": 10**400})["pitch_st"] == 0.0
    with pytest.raises(ValueError):
        engine.sanitize_params("[1, 2]")


def test_compact_keeps_only_non_neutral():
    p = engine.sanitize_params({"pitch_st": -7, "bypass": ["grit"]})
    assert engine.compact_params(p) == {"pitch_st": -7.0}


import numpy as np

from tests.signals import SR, voiced_tone

CEILING = 10 ** (-1 / 20)


def test_limit_caps_peaks_and_leaves_quiet_audio_alone():
    rng = np.random.default_rng(1)
    loud = (rng.standard_normal((2, SR)) * 0.6).astype(np.float32)
    assert np.abs(engine.limit(loud, SR)).max() <= CEILING + 1e-7
    quiet = (0.1 * np.sin(np.arange(SR) / 10)).astype(np.float32)[None]
    assert np.array_equal(engine.limit(quiet, SR), quiet)


def test_neutral_params_leave_audio_untouched():
    x = voiced_tone()
    assert np.allclose(engine.render(x, SR, {}), x, atol=1e-6)


def test_silent_and_empty_input_returned_unchanged():
    silent = np.zeros((1, SR), dtype=np.float32)
    assert np.array_equal(engine.render(silent, SR, {"drive_db": 20}), silent)
    empty = np.zeros((2, 0), dtype=np.float32)
    assert engine.render(empty, SR, {"echo_mix": 0.5}).shape == (2, 0)


@pytest.mark.parametrize("stage,params", [
    ("time", {"speed": 1.3}),
    ("tone", {"bass_db": 6, "low_cut_hz": 300}),
    ("grit", {"drive_db": 14, "ring_mix": 0.3, "ring_hz": 45}),
    ("modulation", {"chorus_mix": 0.5, "tremolo_depth": 0.4}),
    ("dynamics", {"compress": 0.7}),
    ("space", {"echo_mix": 0.3, "reverb_mix": 0.3}),
    ("output", {"gain_db": -6, "mix": 0.5}),
])
def test_bypassed_stage_equals_neutral_stage(stage, params):
    x = voiced_tone(1.0)
    base = {"compress": 0.4} if stage == "tone" else {"presence_db": 3}
    bypassed = engine.render(x, SR, {**base, **params, "bypass": [stage]})
    neutral = engine.render(x, SR, base)
    assert bypassed.shape == neutral.shape
    assert np.allclose(bypassed, neutral, atol=1e-6)


def test_speed_and_reverse_change_length_and_order():
    x = voiced_tone(1.0)
    fast = engine.render(x, SR, {"speed": 2.0})
    assert abs(fast.shape[1] - SR // 2) <= 2
    rev = engine.render(x, SR, {"reverse": True})
    assert np.allclose(rev[:, ::-1], x, atol=1e-6)


def test_speed_with_mix_keeps_wet_and_dry_on_one_timeline():
    x = voiced_tone(1.0)
    out = engine.render(x, SR, {"speed": 2.0, "mix": 0.5})
    assert abs(out.shape[1] - SR // 2) <= 64


def test_reverse_with_mix_stays_reversed():
    x = voiced_tone(1.0)
    out = engine.render(x, SR, {"reverse": True, "mix": 0.5})
    assert np.allclose(out[:, ::-1], x, atol=1e-6)


def test_stretch_changes_length_by_stretch_factor():
    x = voiced_tone(1.0)
    out = engine.render(x, SR, {"stretch": 1.5})
    expected = x.shape[1] / 1.5
    assert abs(out.shape[1] - expected) <= 0.02 * expected


def test_reverb_tail_rings_out_until_silent():
    out = engine.render(voiced_tone(1.0), SR, {"reverb_size": 1, "reverb_damping": 0.2, "reverb_mix": 0.5})
    assert out.shape[1] > 5 * SR
    assert np.abs(out[:, -SR // 10:]).max() < 1e-3


def test_short_tail_skips_the_long_render(monkeypatch):
    lengths, real = [], engine.Pedalboard
    monkeypatch.setattr(engine, "Pedalboard", lambda fx: lambda x, sr: lengths.append(x.shape[1]) or real(fx)(x, sr))
    x = voiced_tone(1.0)
    engine.render(x, SR, {"reverb_mix": 0.3, "reverb_size": 0.2})
    assert lengths == [x.shape[1] + engine.TAIL_S * SR]


def test_sparse_echo_is_not_cut_between_repeats():
    x = voiced_tone(0.1)
    out = engine.render(x, SR, {"echo_mix": 0.5, "echo_ms": 1500, "echo_feedback": 0.5})
    assert out.shape[1] > x.shape[1] + 3 * int(1.5 * SR)


def test_endless_echo_is_capped_and_faded_out():
    x = voiced_tone(1.5)
    out = engine.render(x, SR, {"echo_mix": 1, "echo_ms": 1500, "echo_feedback": 0.9})
    assert out.shape[1] <= x.shape[1] + engine.TAIL_MAX_S * SR
    assert np.abs(out[:, -SR // 100:]).max() < 1e-3


def test_neutral_or_fully_bypassed_render_is_bit_exact_at_full_scale():
    x = np.sin(np.arange(SR) / 10).astype(np.float32)[None]
    assert np.array_equal(engine.render(x, SR, {}), x)
    everything = {"gain_db": 12, "drive_db": 20, "mix": 0.3, "pitch_st": 5, "bypass": engine.STAGES}
    assert np.array_equal(engine.render(x, SR, everything), x)


LOOP_SPACE = {"echo_mix": 0.8, "echo_ms": 400, "echo_feedback": 0.9, "reverb_mix": 0.8, "reverb_size": 1.0}


def test_loop_render_folds_space_tail_into_the_loop_under_the_ceiling():
    x = 0.9 * np.sin(2 * np.pi * 220 * np.arange(SR) / SR).astype(np.float32)[None]
    out = engine.render_fx(x, x, SR, engine.sanitize_params(LOOP_SPACE), loop=True)
    assert out.shape == x.shape
    assert np.abs(out).max() <= CEILING + 1e-7


def test_loop_render_keeps_the_time_stage_length():
    x = voiced_tone(1.0)
    out = engine.render_fx(x, x, SR, engine.sanitize_params({**LOOP_SPACE, "speed": 0.5}), loop=True)
    assert out.shape[1] == 2 * x.shape[1]
    assert np.abs(out).max() <= CEILING + 1e-7


def test_output_never_exceeds_ceiling():
    out = engine.render(voiced_tone(1.0), SR, {"gain_db": 24, "drive_db": 30})
    assert np.abs(out).max() <= CEILING + 1e-7


def test_stereo_48k_keeps_channels_and_survives_high_cut_above_nyquist():
    x = voiced_tone(1.0, sr=48000, channels=2)
    assert engine.render(x, 48000, {"chorus_mix": 0.5, "bass_db": 4}).shape[0] == 2
    low = voiced_tone(0.5, sr=16000)
    assert np.all(np.isfinite(engine.render(low, 16000, {"high_cut_hz": 12000})))


def test_short_clip_renders():
    x = voiced_tone(0.1)
    out = engine.render(x, SR, {"reverb_mix": 0.4, "drive_db": 6})
    assert out.shape[0] == 1 and out.shape[1] >= x.shape[1]


def test_nan_output_raises(monkeypatch):
    monkeypatch.setattr(engine, "_grit", lambda x, sr, p: x * np.nan)
    with pytest.raises(ValueError, match="NaN"):
        engine.render(voiced_tone(0.5), SR, {"drive_db": 10})


from tests.signals import centroid, median_f0


def test_pitch_up_12_doubles_f0():
    x = voiced_tone()
    out = engine.render(x, SR, {"pitch_st": 12})
    assert median_f0(out) == pytest.approx(2 * median_f0(x), rel=0.05)


def test_formant_moves_centroid_but_keeps_f0():
    x = voiced_tone()
    analysis = engine.analyse(x, SR)
    near_neutral = engine.render(x, SR, {"formant": 1.01}, analysis=analysis)
    bigger = engine.render(x, SR, {"formant": 1.4}, analysis=analysis)
    assert centroid(bigger) > centroid(near_neutral) * 1.2
    assert median_f0(bigger) == pytest.approx(median_f0(x), rel=0.05)


def test_voice_stage_passes_through_when_f0_is_all_zero():
    x = voiced_tone(0.5)
    a = engine.analyse(x, SR)
    unvoiced = engine.Analysis([np.zeros_like(a.f0[0])], a.sp, a.ap)
    p = engine.sanitize_params({"pitch_st": 7})
    assert np.array_equal(engine.render_voice(x, SR, p, unvoiced), x)


def test_robot_flattens_pitch_variation():
    x = voiced_tone()
    out = engine.render(x, SR, {"robot": 1.0})
    f0, _ = __import__("pyworld").harvest(out[0].astype(np.float64), SR, frame_period=5.0)
    voiced = f0[f0 > 0]
    assert np.std(np.log(voiced)) < 0.01


def test_region_slices_frames():
    x = voiced_tone(2.0)
    a = engine.analyse(x, SR)
    r = a.region(0.5, 1.5)
    assert len(r.f0[0]) == 200
    assert r.sp[0].shape[1] == a.sp[0].shape[1]
