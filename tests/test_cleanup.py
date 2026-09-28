import numpy as np
import pyloudnorm as pyln

from lyrebird import cleanup
from tests.signals import SR, rms_db, voiced_tone

OFF = dict(high_pass_hz=0, hum_removal="off", noise_reduction=0.0,
           gate_threshold_db=-80.0, de_ess=0.0, normalize_lufs="off")


def _noisy_tone():
    rng = np.random.default_rng(0)
    t = np.arange(3 * SR) / SR
    tone = 0.3 * np.sin(2 * np.pi * 220 * t)
    tone[:SR] = 0
    return (tone + 0.02 * rng.standard_normal(len(t))).astype(np.float32)[None]


def test_noise_reduction_lowers_noise_floor_by_6_db():
    x = _noisy_tone()
    y = cleanup.cleanup(x, SR, **{**OFF, "noise_reduction": 1.0})
    assert rms_db(y[:, :SR]) <= rms_db(x[:, :SR]) - 6


def test_normalize_hits_target_lufs():
    x = _noisy_tone()
    y = cleanup.cleanup(x, SR, **{**OFF, "normalize_lufs": "-16"})
    assert abs(pyln.Meter(SR).integrated_loudness(y[0].astype(np.float64)) + 16) <= 0.5
    assert np.abs(y).max() <= 10 ** (-1 / 20) + 1e-7


def test_hum_removal_kills_60_hz():
    t = np.arange(2 * SR) / SR
    x = (0.3 * np.sin(2 * np.pi * 60 * t) + 0.1 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)[None]
    y = cleanup.cleanup(x, SR, **{**OFF, "hum_removal": "60 Hz"})
    band = lambda z: np.abs(np.fft.rfft(z[0, SR:]))[60]
    assert 20 * np.log10(band(y) / band(x)) <= -20


def test_all_off_is_identity():
    x = voiced_tone(1.0)
    assert np.array_equal(cleanup.cleanup(x, SR, **OFF), x)


def test_short_stereo_48k_clip_survives_every_stage():
    x = voiced_tone(0.1, sr=48000, channels=2)
    y = cleanup.cleanup(x, 48000, high_pass_hz=80, hum_removal="50 Hz", noise_reduction=0.5,
                        gate_threshold_db=-50.0, de_ess=0.5, normalize_lufs="-16")
    assert y.shape == x.shape and np.all(np.isfinite(y))


def test_silence_returned_unchanged():
    x = np.zeros((1, SR), dtype=np.float32)
    assert np.array_equal(cleanup.cleanup(x, SR), x)
