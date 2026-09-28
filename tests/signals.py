"""Synthetic signals, so tests need no audio fixtures."""
from __future__ import annotations

import numpy as np
import pyworld as pw

SR = 44100


def voiced_tone(seconds: float = 2.0, f0: float = 150.0, sr: int = SR, channels: int = 1) -> np.ndarray:
    """A harmonic series with a 5 Hz vibrato on f0, shaped [C, T] float32."""
    t = np.arange(int(seconds * sr)) / sr
    f = f0 * 2 ** (0.3 * np.sin(2 * np.pi * 5 * t) / 12)
    phase = 2 * np.pi * np.cumsum(f) / sr
    x = sum(np.sin(k * phase) / k for k in range(1, 20)) * 0.2
    return np.tile(x.astype(np.float32), (channels, 1))


def median_f0(x: np.ndarray, sr: int = SR) -> float:
    f0, _ = pw.harvest(np.ascontiguousarray(x[0], dtype=np.float64), sr, frame_period=5.0)
    return float(np.median(f0[f0 > 0]))


def centroid(x: np.ndarray, sr: int = SR) -> float:
    mag = np.abs(np.fft.rfft(x[0]))
    freqs = np.fft.rfftfreq(x.shape[1], 1 / sr)
    return float((mag * freqs).sum() / mag.sum())


def rms_db(x: np.ndarray) -> float:
    return float(20 * np.log10(np.sqrt(np.mean(np.square(x))) + 1e-12))
