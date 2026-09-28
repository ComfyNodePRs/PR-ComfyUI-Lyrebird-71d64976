import numpy as np
import pytest
from scipy.signal import stft

from lyrebird import api, engine
from tests.signals import SR, voiced_tone


@pytest.fixture(autouse=True)
def clean_cache():
    api._cache.clear()
    yield
    api._cache.clear()


def _batch(seconds=3.0):
    return voiced_tone(seconds)[None]


def test_preview_without_run_raises_keyerror():
    with pytest.raises(KeyError):
        api.preview("7", {}, 0, 1)


def test_non_voice_preview_equals_render_of_region():
    api.run_fx("7", _batch(), SR, {})
    p = {"drive_db": 10, "bass_db": 5}
    out, sr = api.preview("7", p, 0.5, 1.5)
    expected = engine.render(voiced_tone(3.0)[:, int(0.5 * SR):int(1.5 * SR)], SR, p)
    assert sr == SR and np.allclose(out, expected, atol=1e-6)


def test_voice_preview_matches_full_render_spectrally():
    x = _batch()
    p = {"pitch_st": 5, "formant": 1.2}
    full = api.run_fx("7", x, SR, p)[0]
    out, _ = api.preview("7", p, 0.5, 1.5)
    a, b, edge = int(0.5 * SR), int(1.5 * SR), int(0.05 * SR)
    mag = lambda z: np.log1p(np.abs(stft(z, SR, nperseg=1024)[2]))
    corr = np.corrcoef(mag(full[0, a + edge:b - edge]).ravel(), mag(out[0, edge:-edge]).ravel())[0, 1]
    assert corr > 0.95


def test_non_voice_change_reuses_cached_voice_output(monkeypatch):
    api.run_fx("7", _batch(), SR, {})
    calls = []
    real = engine.render_voice
    monkeypatch.setattr(engine, "render_voice", lambda *a, **k: calls.append(1) or real(*a, **k))
    api.preview("7", {"pitch_st": 3}, 0, 1)
    api.preview("7", {"pitch_st": 3, "drive_db": 8}, 0, 1)
    assert len(calls) == 1
    api.preview("7", {"pitch_st": 4, "drive_db": 8}, 0, 1)
    assert len(calls) == 2


def test_new_execute_replaces_cached_input_and_analysis():
    api.run_fx("7", _batch(), SR, {"pitch_st": 2})
    first = api.cached("7")
    api.run_fx("7", voiced_tone(2.0, f0=220.0)[None], SR, {"pitch_st": 2})
    second = api.cached("7")
    assert second is not first
    assert second.audio.shape[1] == 2 * SR
    assert second.analysis[2] is not first.analysis[2]


def test_long_input_renders_fully_but_caches_30s_and_clamps_region():
    x = np.tile(voiced_tone(1.0), (1, 32))[None]
    out = api.run_fx("7", x, SR, {"bass_db": 3})
    assert out.shape[2] == x.shape[2]
    assert api.cached("7").audio.shape[1] == int(api.CACHE_S * SR)
    clip, _ = api.preview("7", {}, 29.5, 45.0)
    assert clip.shape[1] == int(0.5 * SR)


@pytest.mark.parametrize("start,end", [(2.0, 1.0), (-5, -1), ("abc", 1)])
def test_bad_regions_raise_valueerror(start, end):
    api.run_fx("7", _batch(), SR, {})
    with pytest.raises(ValueError):
        api.preview("7", {}, start, end)


def test_cached_input_is_a_copy_not_a_view_of_the_batch():
    x = np.tile(voiced_tone(1.0), (1, 40))[None]
    api.run_fx("7", x, SR, {})
    assert not np.shares_memory(api.cached("7").audio, x)


def test_batch_renders_every_item_and_caches_item_zero():
    a, b = voiced_tone(1.0), voiced_tone(1.0, f0=220.0)
    out = api.run_fx("7", np.stack([a, b]), SR, {"echo_mix": 0.4})
    assert out.shape[0] == 2 and out.shape[1] == 1
    assert np.array_equal(api.cached("7").audio, a)


def test_silent_and_empty_inputs_do_not_crash():
    api.run_fx("7", np.zeros((1, 1, SR), dtype=np.float32), SR, {"pitch_st": 5})
    assert api.run_fx("8", np.zeros((1, 1, 0), dtype=np.float32), SR, {}).shape == (1, 1, 0)
    assert api.cached("8") is None


def test_rerun_with_empty_audio_drops_cached_entry():
    api.run_fx("7", _batch(), SR, {})
    api.run_fx("7", np.zeros((1, 1, 0), dtype=np.float32), SR, {})
    assert api.cached("7") is None
    with pytest.raises(KeyError):
        api.preview("7", {}, 0, 1)


def test_preview_folds_tails_to_the_post_time_region_length():
    api.run_fx("7", _batch(), SR, {})
    out, _ = api.preview("7", {"reverb_mix": 0.6, "echo_mix": 0.5, "speed": 0.5}, 0.5, 1.5)
    assert out.shape[1] == 2 * SR


def _root_bytes(analysis):
    roots = {}
    for arr in (*analysis.f0, *analysis.sp, *analysis.ap):
        while arr.base is not None:
            arr = arr.base
        roots[id(arr)] = arr.nbytes
    return sum(roots.values())


def test_voice_run_caches_a_10s_float32_copy_not_a_view_of_the_whole_clip():
    x = np.tile(voiced_tone(1.0), (1, 90))[None]
    api.run_fx("7", x, SR, {"pitch_st": 3})
    lo, hi, a = api.cached("7").analysis
    frames, bins = a.sp[0].shape
    assert (lo, hi) == (0, int(api.ANALYSIS_S * SR))
    assert frames <= api.ANALYSIS_S * 1000 / engine.FRAME_MS + 1
    assert _root_bytes(a) <= frames * (1 + 2 * bins) * 4
    assert all(arr.dtype == np.float32 for arr in (*a.f0, *a.sp, *a.ap))


def _count_analyse(monkeypatch):
    calls = []
    real = engine.analyse
    monkeypatch.setattr(engine, "analyse", lambda *a, **k: calls.append(1) or real(*a, **k))
    return calls


def test_voice_off_execute_skips_analysis_and_preview_analyses_only_the_region(monkeypatch):
    calls = _count_analyse(monkeypatch)
    api.run_fx("7", _batch(), SR, {"reverb_mix": 0.3})
    assert calls == [] and api.cached("7").analysis is None
    api.preview("7", {"drive_db": 5}, 0, 1)
    assert calls == []
    api.preview("7", {"pitch_st": 3}, 0.5, 1.5)
    api.preview("7", {"pitch_st": 4}, 0.5, 1.5)
    api.preview("7", {"pitch_st": 4}, 0.75, 1.25)
    assert len(calls) == 1
    assert api.cached("7").analysis[:2] == (int(0.5 * SR), int(1.5 * SR))
    api.preview("7", {"pitch_st": 4}, 1.0, 2.0)
    assert len(calls) == 2


def test_region_outside_the_execute_analysis_is_analysed_on_demand(monkeypatch):
    x = np.tile(voiced_tone(1.0), (1, 12))[None]
    api.run_fx("7", x, SR, {"pitch_st": 3})
    calls = _count_analyse(monkeypatch)
    api.preview("7", {"pitch_st": 5}, 9.0, 10.0)
    assert calls == []
    out, _ = api.preview("7", {"pitch_st": 5}, 10.5, 11.5)
    assert len(calls) == 1 and out.shape[1] == SR


def test_voice_on_execute_analysis_is_reused_by_preview(monkeypatch):
    api.run_fx("7", _batch(), SR, {"pitch_st": 3})
    calls = _count_analyse(monkeypatch)
    api.preview("7", {"pitch_st": 5}, 0, 1)
    assert calls == []


def test_cache_keeps_the_four_most_recent_nodes():
    for node in "12345":
        api.run_fx(node, _batch(1.0), SR, {})
    assert api.cached("1") is None
    assert all(api.cached(n) is not None for n in "2345")


def test_preview_use_keeps_a_node_cached():
    for node in "1234":
        api.run_fx(node, _batch(1.0), SR, {})
    api.preview("1", {}, 0, 0.5)
    api.run_fx("5", _batch(1.0), SR, {})
    assert api.cached("1") is not None and api.cached("2") is None
