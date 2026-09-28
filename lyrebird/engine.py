"""Voice FX engine: the parameter table and a pure render function."""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from fractions import Fraction

import numpy as np
import pyworld as pw
from pedalboard import (Bitcrush, Chorus, Compressor, Delay, Distortion, Gain, HighShelfFilter,
                        LowShelfFilter, PeakFilter, Pedalboard, Reverb, time_stretch)
from scipy.ndimage import minimum_filter1d, uniform_filter1d
from scipy.signal import butter, resample_poly, sosfilt

STAGES = ["voice", "time", "tone", "grit", "modulation", "dynamics", "space", "output"]


def _f(stage, lo, hi, step, neutral, blend="linear", modifier=False):
    spec = {"stage": stage, "min": lo, "max": hi, "step": step, "neutral": neutral, "blend": blend}
    if modifier:
        spec["modifier"] = True
    return spec


PARAMS: dict[str, dict] = {
    "pitch_st": _f("voice", -24.0, 24.0, 0.5, 0.0),
    "formant": _f("voice", 0.5, 2.0, 0.01, 1.0, blend="ratio"),
    "robot": _f("voice", 0.0, 1.0, 0.01, 0.0),
    "breath": _f("voice", 0.0, 1.0, 0.01, 0.0),
    "vibrato_depth": _f("voice", 0.0, 1.0, 0.01, 0.0),
    "vibrato_rate": _f("voice", 0.0, 10.0, 0.1, 5.0, modifier=True),
    "speed": _f("time", 0.5, 2.0, 0.01, 1.0, blend="ratio"),
    "reverse": {"stage": "time", "kind": "bool", "neutral": False, "blend": "discrete"},
    "stretch": _f("time", 0.5, 2.0, 0.01, 1.0, blend="ratio"),
    "bass_db": _f("tone", -18.0, 18.0, 0.5, 0.0),
    "presence_db": _f("tone", -18.0, 18.0, 0.5, 0.0),
    "treble_db": _f("tone", -18.0, 18.0, 0.5, 0.0),
    "low_cut_hz": _f("tone", 0.0, 1000.0, 10.0, 0.0),
    "high_cut_hz": _f("tone", 1000.0, 20000.0, 100.0, 20000.0),
    "drive_db": _f("grit", 0.0, 40.0, 0.5, 0.0),
    "bitcrush_bits": {"stage": "grit", "kind": "choice", "choices": [16, 12, 10, 8, 6, 4],
                      "neutral": 16, "blend": "discrete"},
    "ring_mix": _f("grit", 0.0, 1.0, 0.01, 0.0),
    "ring_hz": _f("grit", 0.0, 500.0, 1.0, 0.0, modifier=True),
    "chorus_mix": _f("modulation", 0.0, 1.0, 0.01, 0.0),
    "tremolo_depth": _f("modulation", 0.0, 1.0, 0.01, 0.0),
    "chorus_rate": _f("modulation", 0.1, 5.0, 0.1, 1.0, modifier=True),
    "tremolo_rate": _f("modulation", 0.0, 20.0, 0.1, 5.0, modifier=True),
    "compress": _f("dynamics", 0.0, 1.0, 0.01, 0.0),
    "echo_mix": _f("space", 0.0, 1.0, 0.01, 0.0),
    "reverb_mix": _f("space", 0.0, 1.0, 0.01, 0.0),
    "echo_ms": _f("space", 0.0, 1500.0, 10.0, 250.0, modifier=True),
    "echo_feedback": _f("space", 0.0, 0.9, 0.01, 0.3, modifier=True),
    "reverb_size": _f("space", 0.0, 1.0, 0.01, 0.5, modifier=True),
    "reverb_damping": _f("space", 0.0, 1.0, 0.01, 0.5, modifier=True),
    "mix": _f("output", 0.0, 1.0, 0.01, 1.0),
    "gain_db": _f("output", -24.0, 24.0, 0.5, 0.0),
}

VOICE_KEYS = [k for k, s in PARAMS.items() if s["stage"] == "voice"]


def schema() -> dict:
    return {"stages": STAGES, "params": PARAMS}


def _coerce(spec: dict, value):
    kind = spec.get("kind")
    if kind == "bool":
        return value is True or (isinstance(value, (int, float)) and value == 1)
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return spec["neutral"]
    if not math.isfinite(value):
        return spec["neutral"]
    if kind == "choice":
        return min(spec["choices"], key=lambda c: abs(c - value))
    return min(spec["max"], max(spec["min"], value))


def sanitize_params(raw) -> dict:
    if isinstance(raw, str):
        raw = json.loads(raw) if raw.strip() else {}
    if not isinstance(raw, dict):
        raise ValueError("params must be a JSON object")
    out = {key: _coerce(spec, raw.get(key, spec["neutral"])) for key, spec in PARAMS.items()}
    bypass = raw.get("bypass")
    out["bypass"] = [s for s in STAGES if isinstance(bypass, list) and s in bypass]
    return out


def compact_params(p: dict) -> dict:
    return {k: p[k] for k, spec in PARAMS.items() if p[k] != spec["neutral"]}


TAIL_S = 5
TAIL_MAX_S = 20
# Also the silence that ends a tail: longer than the longest echo gap (1.5 s).
TAIL_FADE_S = 2
SILENCE = 1e-4


def limit(x: np.ndarray, sr: int, ceiling_db: float = -1.0) -> np.ndarray:
    ceiling = 10 ** (ceiling_db / 20)
    peak = np.abs(x).max(axis=0)
    gain = np.minimum(1.0, ceiling / np.maximum(peak, 1e-12))
    width = max(3, int(sr * 0.005)) | 1
    gain = minimum_filter1d(gain, width, mode="nearest")
    gain = uniform_filter1d(gain, width // 2 | 1, mode="nearest")
    return np.clip(x * gain, -ceiling, ceiling).astype(np.float32)


def biquad(x: np.ndarray, sr: int, btype: str, hz: float) -> np.ndarray:
    sos = butter(2, hz, btype=btype, fs=sr, output="sos")
    return sosfilt(sos, x, axis=1).astype(np.float32)


def stage_on(p: dict, stage: str) -> bool:
    if stage in p["bypass"]:
        return False
    return any(p[k] != s["neutral"] for k, s in PARAMS.items()
               if s["stage"] == stage and not s.get("modifier"))


def _time(x, sr, p):
    if p["speed"] != 1.0:
        ratio = Fraction(1 / p["speed"]).limit_denominator(64)
        x = resample_poly(x, ratio.numerator, ratio.denominator, axis=1).astype(np.float32)
    if p["reverse"]:
        x = np.ascontiguousarray(x[:, ::-1])
    if p["stretch"] != 1.0:
        x = time_stretch(x, sr, stretch_factor=p["stretch"]).astype(np.float32)
    return x


def _tone(x, sr, p):
    x = Pedalboard([
        LowShelfFilter(cutoff_frequency_hz=150, gain_db=p["bass_db"]),
        PeakFilter(cutoff_frequency_hz=min(4000, sr * 0.45), gain_db=p["presence_db"], q=1.0),
        HighShelfFilter(cutoff_frequency_hz=min(8000, sr * 0.45), gain_db=p["treble_db"]),
    ])(x, sr)
    if p["low_cut_hz"] > 0:
        x = biquad(x, sr, "highpass", p["low_cut_hz"])
    if p["high_cut_hz"] < min(20000.0, sr / 2):
        x = biquad(x, sr, "lowpass", p["high_cut_hz"])
    return x


def _grit(x, sr, p):
    fx = []
    if p["drive_db"] > 0:
        fx.append(Distortion(drive_db=p["drive_db"]))
    if p["bitcrush_bits"] < 16:
        fx.append(Bitcrush(bit_depth=p["bitcrush_bits"]))
    if fx:
        x = Pedalboard(fx)(x, sr)
    if p["ring_mix"] > 0:
        carrier = np.cos(2 * np.pi * p["ring_hz"] * np.arange(x.shape[1]) / sr)
        x = (x * (1 - p["ring_mix"]) + x * carrier * p["ring_mix"]).astype(np.float32)
    return x


def _modulation(x, sr, p):
    if p["chorus_mix"] > 0:
        x = Chorus(rate_hz=p["chorus_rate"], mix=p["chorus_mix"])(x, sr)
    if p["tremolo_depth"] > 0:
        lfo = 0.5 * (1 + np.sin(2 * np.pi * p["tremolo_rate"] * np.arange(x.shape[1]) / sr))
        x = (x * (1 - p["tremolo_depth"] * lfo)).astype(np.float32)
    return x


def _dynamics(x, sr, p):
    c = p["compress"]
    return Pedalboard([
        Compressor(threshold_db=-40 * c, ratio=1 + 7 * c, attack_ms=5, release_ms=100),
        Gain(gain_db=12 * c),
    ])(x, sr)


def _space(x, sr, p):
    fx = []
    if p["echo_mix"] > 0:
        fx.append(Delay(delay_seconds=max(p["echo_ms"], 1.0) / 1000,
                        feedback=p["echo_feedback"], mix=p["echo_mix"]))
    if p["reverb_mix"] > 0:
        fx.append(Reverb(room_size=p["reverb_size"], damping=p["reverb_damping"],
                         wet_level=p["reverb_mix"], dry_level=1 - p["reverb_mix"]))
    board, fade = Pedalboard(fx), TAIL_FADE_S * sr
    for tail_s in (TAIL_S, TAIL_MAX_S):
        y = board(_pad_to(x, x.shape[1] + tail_s * sr), sr)
        loud = np.flatnonzero(np.abs(y).max(axis=0) > SILENCE)
        end = max(x.shape[1], loud[-1] + 1 if loud.size else 0)
        if end <= y.shape[1] - fade:
            return y[:, :end]
    y[:, -fade:] *= np.linspace(1, 0, fade, dtype=np.float32)
    return y


def _pad_to(x: np.ndarray, n: int) -> np.ndarray:
    return np.pad(x, ((0, 0), (0, n - x.shape[1])))


def render_fx(voiced: np.ndarray, dry: np.ndarray, sr: int, p: dict, loop: bool = False) -> np.ndarray:
    x = np.ascontiguousarray(voiced, dtype=np.float32)
    if not any(stage_on(p, s) for s in STAGES):
        return x
    for stage, fn in (("time", _time), ("tone", _tone), ("grit", _grit),
                      ("modulation", _modulation), ("dynamics", _dynamics)):
        if stage_on(p, stage):
            x = fn(x, sr, p)
    keep = x.shape[1]
    space = stage_on(p, "space")
    if space:
        x = _space(x, sr, p)
    if stage_on(p, "output"):
        if p["mix"] < 1.0:
            if stage_on(p, "time"):
                dry = _time(dry, sr, p)
            n = max(dry.shape[1], x.shape[1])
            x = (_pad_to(dry, n) * (1 - p["mix"]) + _pad_to(x, n) * p["mix"]).astype(np.float32)
        if p["gain_db"] != 0.0:
            x = Gain(gain_db=p["gain_db"])(x, sr)
    if not np.all(np.isfinite(x)):
        raise ValueError("Lyrebird: the render produced NaN/Inf samples; check the effect settings.")
    if loop and space:
        # The live loop repeats the region, so tails wrap onto its start, as they would on repeat.
        tail, x = x[:, keep:], x[:, :keep].copy()
        for i in range(0, tail.shape[1], keep):
            chunk = tail[:, i:i + keep]
            x[:, :chunk.shape[1]] += chunk
    return limit(x, sr)


FRAME_MS = 5.0


@dataclass
class Analysis:
    f0: list
    sp: list
    ap: list

    def region(self, start_s: float, end_s: float) -> "Analysis":
        a, b = int(start_s * 1000 / FRAME_MS), int(end_s * 1000 / FRAME_MS)
        return Analysis([x[a:b] for x in self.f0], [x[a:b] for x in self.sp], [x[a:b] for x in self.ap])


def analyse(audio: np.ndarray, sr: int) -> Analysis:
    f0s, sps, aps = [], [], []
    for channel in np.asarray(audio, dtype=np.float64):
        channel = np.ascontiguousarray(channel)
        f0, t = pw.harvest(channel, sr, frame_period=FRAME_MS)
        f0s.append(f0)
        sps.append(pw.cheaptrick(channel, f0, t, sr))
        aps.append(pw.d4c(channel, f0, t, sr))
    return Analysis(f0s, sps, aps)


def _warp(sp: np.ndarray, factor: float) -> np.ndarray:
    n = sp.shape[1]
    src = np.arange(n) / factor
    i0 = np.clip(np.floor(src).astype(int), 0, n - 1)
    i1 = np.minimum(i0 + 1, n - 1)
    frac = np.clip(src - i0, 0.0, 1.0)
    return sp[:, i0] * (1 - frac) + sp[:, i1] * frac


def _modify(f0, sp, ap, p):
    f0 = f0.copy()
    voiced = f0 > 0
    f0[voiced] *= 2 ** (p["pitch_st"] / 12)
    if p["robot"] > 0:
        log_f0 = np.log(f0[voiced])
        f0[voiced] = np.exp(log_f0 * (1 - p["robot"]) + np.median(log_f0) * p["robot"])
    if p["vibrato_depth"] > 0:
        t = np.arange(len(f0)) * FRAME_MS / 1000
        f0[voiced] *= 2 ** (p["vibrato_depth"] * np.sin(2 * np.pi * p["vibrato_rate"] * t[voiced]) / 12)
    if p["formant"] != 1.0:
        sp = _warp(sp, p["formant"])
    if p["breath"] > 0:
        ap = 1 - (1 - ap) * (1 - p["breath"])
    return np.ascontiguousarray(f0), np.ascontiguousarray(sp), np.ascontiguousarray(ap)


def render_voice(audio: np.ndarray, sr: int, p: dict, analysis: Analysis | None = None) -> np.ndarray:
    if not stage_on(p, "voice"):
        return audio
    analysis = analysis or analyse(audio, sr)
    out = np.empty_like(audio)
    for c in range(audio.shape[0]):
        f0 = np.asarray(analysis.f0[c], dtype=np.float64)
        if not np.any(f0 > 0):
            out[c] = audio[c]
            continue
        sp, ap = (np.asarray(x[c], dtype=np.float64) for x in (analysis.sp, analysis.ap))
        y = pw.synthesize(*_modify(f0, sp, ap, p), sr, FRAME_MS)
        y = y[:audio.shape[1]]
        out[c] = np.pad(y, (0, audio.shape[1] - len(y)))
    return out


def render(audio: np.ndarray, sr: int, params, analysis=None) -> np.ndarray:
    p = sanitize_params(params)
    audio = np.ascontiguousarray(audio, dtype=np.float32)
    if audio.shape[-1] == 0 or not np.any(audio):
        return audio
    return render_fx(render_voice(audio, sr, p, analysis), audio, sr, p)
