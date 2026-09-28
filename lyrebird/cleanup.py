"""Voice Cleanup: a fixed-order chain that tidies a raw recording."""
from __future__ import annotations

import numpy as np
import noisereduce as nr
import pyloudnorm as pyln
from pedalboard import Compressor, NoiseGate
from scipy.signal import butter, iirnotch, lfilter, sosfilt

from lyrebird import engine

HUM = {"off": None, "50 Hz": 50.0, "60 Hz": 60.0}
LUFS = {"off": None, "-14": -14.0, "-16": -16.0, "-19": -19.0, "-23": -23.0}
MIN_LOUDNESS_S = 0.4


def _de_ess(x, sr, amount):
    if sr / 2 <= 4500:
        return x
    sos = butter(2, [4000, min(9000, sr / 2 * 0.95)], btype="bandpass", fs=sr, output="sos")
    band = sosfilt(sos, x, axis=1).astype(np.float32)
    squashed = Compressor(threshold_db=-20 - 20 * amount, ratio=2 + 8 * amount,
                          attack_ms=1, release_ms=50)(band, sr)
    return (x - band + squashed).astype(np.float32)


def _normalize(x, sr, target):
    if x.shape[1] < int(MIN_LOUDNESS_S * sr):
        return x
    data = x.T.astype(np.float64)
    loudness = pyln.Meter(sr).integrated_loudness(data)
    if not np.isfinite(loudness):
        return x
    return engine.limit(pyln.normalize.loudness(data, loudness, target).T.astype(np.float32), sr)


def cleanup(audio, sr, high_pass_hz=80, hum_removal="off", noise_reduction=0.5,
            gate_threshold_db=-80.0, de_ess=0.0, normalize_lufs="-16") -> np.ndarray:
    x = np.ascontiguousarray(audio, dtype=np.float32)
    if x.shape[-1] == 0 or not np.any(x):
        return x
    if high_pass_hz > 0:
        x = engine.biquad(x, sr, "highpass", high_pass_hz)
    if HUM[hum_removal]:
        for k in range(1, 6):
            hz = HUM[hum_removal] * k
            if hz < sr / 2:
                b, a = iirnotch(hz, 30, fs=sr)
                x = lfilter(b, a, x, axis=1).astype(np.float32)
    if noise_reduction > 0:
        x = nr.reduce_noise(y=x, sr=sr, prop_decrease=noise_reduction).astype(np.float32)
    if gate_threshold_db > -80:
        x = NoiseGate(threshold_db=gate_threshold_db, ratio=10, attack_ms=1, release_ms=100)(x, sr)
    if de_ess > 0:
        x = _de_ess(x, sr, de_ess)
    if LUFS[normalize_lufs] is not None:
        x = _normalize(x, sr, LUFS[normalize_lufs])
    return x
