"""ComfyUI nodes. A thin schema and tensor wrapper around cleanup and api.run_fx."""
from __future__ import annotations

import numpy as np
import torch
from comfy_api.latest import IO

from lyrebird import api, cleanup


def _audio(waveform: np.ndarray, sr: int) -> dict:
    return {"waveform": torch.from_numpy(np.ascontiguousarray(waveform)), "sample_rate": sr}


class LyrebirdVoiceCleanup(IO.ComfyNode):
    @classmethod
    def define_schema(cls):
        return IO.Schema(
            node_id="LyrebirdVoiceCleanup",
            display_name="Voice Cleanup",
            category="audio/Lyrebird",
            description="Tidy a raw voice recording: rumble, hum, noise, gate, sibilance, loudness.",
            inputs=[
                IO.Audio.Input("audio"),
                IO.Int.Input("high_pass_hz", default=80, min=0, max=200,
                             tooltip="Removes rumble below this frequency. 0 = off."),
                IO.Combo.Input("hum_removal", options=list(cleanup.HUM), default="off",
                               tooltip="Notches out mains hum and its harmonics."),
                IO.Float.Input("noise_reduction", default=0.5, min=0.0, max=1.0, step=0.01,
                               tooltip="How much background noise to remove."),
                IO.Float.Input("gate_threshold_db", default=-80.0, min=-80.0, max=-20.0, step=1.0,
                               tooltip="Silences audio quieter than this. -80 = off."),
                IO.Float.Input("de_ess", default=0.0, min=0.0, max=1.0, step=0.01,
                               tooltip="Tames harsh 's' and 'sh' sounds."),
                IO.Combo.Input("normalize_lufs", options=list(cleanup.LUFS), default="-16",
                               tooltip="Target loudness in LUFS, with a -1 dBFS peak limit."),
            ],
            outputs=[IO.Audio.Output()],
        )

    @classmethod
    def execute(cls, audio, high_pass_hz, hum_removal, noise_reduction, gate_threshold_db,
                de_ess, normalize_lufs) -> IO.NodeOutput:
        sr = int(audio["sample_rate"])
        out = np.stack([
            cleanup.cleanup(item, sr, high_pass_hz, hum_removal, noise_reduction,
                            gate_threshold_db, de_ess, normalize_lufs)
            for item in audio["waveform"].cpu().float().numpy()])
        return IO.NodeOutput(_audio(out, sr))


class LyrebirdVoiceFX(IO.ComfyNode):
    # Makes ComfyUI replay the cached live-loop key when it skips this node. A plain attribute, not
    # Schema(has_intermediate_output=...), so ComfyUI < 0.19 still loads the node.
    HAS_INTERMEDIATE_OUTPUT = True

    @classmethod
    def define_schema(cls):
        return IO.Schema(
            node_id="LyrebirdVoiceFX",
            display_name="Voice FX",
            category="audio/Lyrebird",
            description="Voice changer with presets, blending and a live preview loop.",
            inputs=[
                IO.Audio.Input("audio"),
                IO.String.Input("params", default="{}", tooltip="Effect settings as JSON. Edited by the panel."),
            ],
            outputs=[IO.Audio.Output()],
            hidden=[IO.Hidden.unique_id, IO.Hidden.extra_pnginfo],
        )

    @classmethod
    def execute(cls, audio, params) -> IO.NodeOutput:
        sr = int(audio["sample_rate"])
        workflow = (cls.hidden.extra_pnginfo or {}).get("workflow") or {}
        key = f"{workflow['id']}:{cls.hidden.unique_id}" if workflow.get("id") else str(cls.hidden.unique_id)
        out = api.run_fx(key, audio["waveform"].cpu().float().numpy(), sr, params)
        return IO.NodeOutput(_audio(out, sr), ui={"lyrebird": [{"id": key}]})
