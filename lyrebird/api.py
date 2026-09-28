"""Live-loop cache and HTTP routes for ComfyUI-Lyrebird.

At import time (when ComfyUI scans custom_nodes) this module adds its routes to
PromptServer's route table. Tests mount the same routes with ``attach_routes(app)``.
"""
from __future__ import annotations

import asyncio
import functools
import io
import json
import logging
import threading
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import numpy as np
from aiohttp import web
from scipy.io import wavfile

from lyrebird import engine, presets

log = logging.getLogger("lyrebird")

CACHE_S = 30.0
MIN_REGION_S = 0.05
CACHE_NODES = 4
# ponytail: execute-time analysis is kept for the loop's default 10 s region only; other regions are analysed on demand.
ANALYSIS_S = 10.0


@dataclass
class _Entry:
    audio: np.ndarray
    sr: int
    analysis: tuple[int, int, engine.Analysis] | None
    voice: tuple | None = None


_cache: OrderedDict[str, _Entry] = OrderedDict()
_lock = threading.Lock()


def cached(node_id) -> _Entry | None:
    with _lock:
        entry = _cache.get(str(node_id))
        if entry is not None:
            _cache.move_to_end(str(node_id))
        return entry


def _store(node_id: str, entry: _Entry) -> None:
    with _lock:
        _cache[node_id] = entry
        _cache.move_to_end(node_id)
        while len(_cache) > CACHE_NODES:
            evicted, _ = _cache.popitem(last=False)
            _latest.pop(evicted, None)


def _compact(a: engine.Analysis) -> engine.Analysis:
    # Copies, so the cache doesn't pin the whole clip's arrays through region() views.
    return engine.Analysis(*[[x.astype(np.float32) for x in xs] for xs in (a.f0, a.sp, a.ap)])


def run_fx(node_id, waveform: np.ndarray, sr: int, params) -> np.ndarray:
    p = engine.sanitize_params(params)
    waveform = np.asarray(waveform, dtype=np.float32)
    head = waveform[0]
    n = min(head.shape[1], int(CACHE_S * sr))
    full = None
    if engine.stage_on(p, "voice") and np.any(head):
        full = engine.analyse(head, sr)
    if n > 0:
        if node_id is not None:
            analysis = None
            if full is not None:
                m = min(n, int(ANALYSIS_S * sr))
                analysis = (0, m, _compact(full.region(0, m / sr)))
            _store(str(node_id), _Entry(np.array(head[:, :n]), sr, analysis))
    elif node_id is not None:
        with _lock:
            _cache.pop(str(node_id), None)
    outs = [engine.render(item, sr, p, analysis=full if i == 0 else None)
            for i, item in enumerate(waveform)]
    width = max(o.shape[1] for o in outs)
    return np.stack([engine._pad_to(o, width) for o in outs])


def preview(node_id, params, start, end) -> tuple[np.ndarray, int]:
    entry = cached(node_id)
    if entry is None:
        raise KeyError(node_id)
    total = entry.audio.shape[1] / entry.sr
    try:
        start = min(max(0.0, float(start)), total)
        end = min(max(start, float(end)), total, start + CACHE_S)
    except OverflowError as exc:
        raise ValueError("Loop region values are out of range.") from exc
    if end - start < MIN_REGION_S:
        raise ValueError("The loop region is empty; drag a longer region on the waveform.")
    a, b = int(start * entry.sr), int(end * entry.sr)
    dry = entry.audio[:, a:b]
    p = engine.sanitize_params(params)
    key = (a, b, json.dumps({k: p[k] for k in engine.VOICE_KEYS}), "voice" in p["bypass"])
    voice = entry.voice
    if voice is not None and voice[0] == key:
        voiced = voice[1]
    else:
        analysis = None
        if engine.stage_on(p, "voice"):
            if entry.analysis is None or not entry.analysis[0] <= a < b <= entry.analysis[1]:
                entry.analysis = (a, b, _compact(engine.analyse(dry, entry.sr)))
            lo, _, full = entry.analysis
            analysis = full.region((a - lo) / entry.sr, (b - lo) / entry.sr)
        voiced = engine.render_voice(dry, entry.sr, p, analysis)
        entry.voice = (key, voiced)
    return engine.render_fx(voiced, dry, entry.sr, p, loop=True), entry.sr


PREFIX = "/lyrebird"
_NO_INPUT = "Run the workflow once to enable live preview."

# One worker: previews queue instead of competing for CPU, and _latest lets a
# queued request that a newer one has superseded skip its render.
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="lyrebird-preview")
_latest: dict[str, int] = {}


def _err(status: int, message: str) -> web.Response:
    return web.json_response({"error": message}, status=status)


def _wav(audio: np.ndarray, sr: int) -> web.Response:
    buf = io.BytesIO()
    wavfile.write(buf, sr, (np.clip(audio, -1, 1).T * 32767).astype(np.int16))
    return web.Response(body=buf.getvalue(), content_type="audio/wav")


async def _body(request: web.Request) -> dict | None:
    try:
        data = await request.json()
    except (ValueError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


async def _schema(request):
    return web.json_response(engine.schema())


async def _presets_get(request):
    data = await asyncio.get_running_loop().run_in_executor(None, presets.list_presets)
    return web.json_response(data)


async def _presets_post(request):
    body = await _body(request)
    if body is None:
        return _err(400, "Expected a JSON object.")
    params = body.get("params") or {}
    if not isinstance(params, dict):
        return _err(400, "params must be an object.")
    save = functools.partial(presets.save_user, body.get("name"), body.get("icon"), params,
                             body.get("based_on"), body.get("overwrite") is True)
    try:
        saved = await asyncio.get_running_loop().run_in_executor(None, save)
    except presets.PresetError as exc:
        return _err(exc.status, str(exc))
    except OSError as exc:
        return _err(500, f"Could not write the preset file: {exc}")
    return web.json_response(saved)


async def _presets_delete(request):
    delete = functools.partial(presets.delete_user, request.match_info["slug"])
    try:
        await asyncio.get_running_loop().run_in_executor(None, delete)
    except presets.PresetError as exc:
        return _err(exc.status, str(exc))
    except OSError as exc:
        return _err(500, f"Could not delete the preset file: {exc}")
    return web.json_response({"ok": True})


async def _preview(request):
    body = await _body(request)
    if body is None:
        return _err(400, "Expected a JSON object.")
    node_id = str(body.get("node_id", ""))
    if node_id not in _cache:
        return _err(404, _NO_INPUT)
    seq = _latest[node_id] = _latest.get(node_id, 0) + 1

    def work():
        if _latest.get(node_id) != seq:
            return None
        return preview(node_id, body.get("params") or {}, body.get("start", 0), body.get("end", 10))

    try:
        result = await asyncio.get_running_loop().run_in_executor(_pool, work)
    except KeyError:
        return _err(404, _NO_INPUT)
    except (ValueError, TypeError) as exc:
        return _err(400, str(exc))
    if result is None:
        return web.Response(status=204)
    return _wav(*result)


async def _input(request):
    entry = cached(request.match_info["node_id"])
    if entry is None:
        return _err(404, _NO_INPUT)
    return _wav(entry.audio, entry.sr)


_ROUTES = [
    ("GET", "/schema", _schema),
    ("GET", "/presets", _presets_get),
    ("POST", "/presets", _presets_post),
    ("DELETE", "/presets/{slug}", _presets_delete),
    ("POST", "/preview", _preview),
    ("GET", "/input/{node_id}", _input),
]


def attach_routes(app: web.Application) -> None:
    for method, path, handler in _ROUTES:
        app.router.add_route(method, PREFIX + path, handler)


def _attach_to_promptserver() -> None:
    try:
        from server import PromptServer  # type: ignore
    except ImportError:
        log.debug("lyrebird: PromptServer not importable; skipping route attach")
        return
    # The routes table (not app.router) so ComfyUI also mounts them under /api,
    # which is what the frontend's api.fetchApi() calls.
    for method, path, handler in _ROUTES:
        PromptServer.instance.routes.route(method, PREFIX + path)(handler)


# Python's module cache prevents a double import; aiohttp rejects duplicate routes.
_attach_to_promptserver()
