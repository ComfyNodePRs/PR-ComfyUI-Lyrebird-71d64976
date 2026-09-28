import io

import numpy as np
import pytest
from aiohttp import web
from scipy.io import wavfile

from lyrebird import api
from tests.signals import SR, voiced_tone


@pytest.fixture
async def client(aiohttp_client, tmp_path, monkeypatch):
    monkeypatch.setenv("LYREBIRD_USER_DIR", str(tmp_path / "user"))
    api._cache.clear()
    app = web.Application()
    api.attach_routes(app)
    return await aiohttp_client(app)


async def test_schema(client):
    data = await (await client.get("/lyrebird/schema")).json()
    assert data["params"]["pitch_st"]["min"] == -24.0


async def test_presets_list_save_conflicts_delete(client):
    listed = await (await client.get("/lyrebird/presets")).json()
    assert len(listed["builtin"]) == 37 and listed["user"] == []

    ok = await client.post("/lyrebird/presets", json={"name": "Deep", "icon": "🐺", "params": {"pitch_st": -5}})
    assert ok.status == 200 and (await ok.json())["slug"] == "deep"

    assert (await client.post("/lyrebird/presets", json={"name": "deep", "params": {}})).status == 409
    assert (await client.post("/lyrebird/presets", json={"name": "Deep", "params": {}, "overwrite": True})).status == 200
    assert (await client.post("/lyrebird/presets", json={"name": "Robot", "params": {}})).status == 409
    assert (await client.post("/lyrebird/presets", json={"name": "Robot", "params": {}, "overwrite": True})).status == 403
    bad = await client.post("/lyrebird/presets", json={"name": "   ", "params": {}})
    assert bad.status == 400 and "error" in await bad.json()

    assert (await client.delete("/lyrebird/presets/robot")).status == 403
    assert (await client.delete("/lyrebird/presets/deep")).status == 200
    assert (await client.delete("/lyrebird/presets/deep")).status == 404


async def test_preview_and_input_404_before_run(client):
    assert (await client.post("/lyrebird/preview", json={"node_id": "3", "params": {}, "start": 0, "end": 1})).status == 404
    assert (await client.get("/lyrebird/input/3")).status == 404


async def test_preview_and_input_return_wav(client):
    api.run_fx("3", voiced_tone(2.0)[None], SR, {})
    r = await client.post("/lyrebird/preview", json={"node_id": "3", "params": {"drive_db": 8}, "start": 0.5, "end": 1.5})
    assert r.status == 200 and r.content_type == "audio/wav"
    sr, data = wavfile.read(io.BytesIO(await r.read()))
    assert sr == SR and data.shape[0] == SR

    r = await client.get("/lyrebird/input/3")
    sr, data = wavfile.read(io.BytesIO(await r.read()))
    assert data.shape[0] == 2 * SR


@pytest.mark.parametrize("body", [
    {"node_id": "3", "params": {}, "start": 2, "end": 1},
    {"node_id": "3", "params": {}, "start": "abc", "end": 1},
    {"node_id": "3", "params": [1, 2], "start": 0, "end": 1},
])
async def test_preview_bad_input_is_400(client, body):
    api.run_fx("3", voiced_tone(2.0)[None], SR, {})
    r = await client.post("/lyrebird/preview", json=body)
    assert r.status == 400 and (await r.json())["error"]


async def test_non_json_body_is_400(client):
    r = await client.post("/lyrebird/presets", data=b"not json")
    assert r.status == 400


async def test_preview_out_of_range_number_is_400_not_500(client):
    api.run_fx("3", voiced_tone(2.0)[None], SR, {})
    r = await client.post("/lyrebird/preview", json={"node_id": "3", "params": {}, "start": 0, "end": 10**400})
    assert r.status == 400 and (await r.json())["error"]


async def test_preview_out_of_range_param_is_clamped_to_neutral(client):
    api.run_fx("3", voiced_tone(2.0)[None], SR, {})
    r = await client.post("/lyrebird/preview",
                          json={"node_id": "3", "params": {"pitch_st": 10**400}, "start": 0, "end": 1})
    assert r.status == 200


async def test_presets_post_out_of_range_param_is_clamped_to_neutral(client):
    r = await client.post("/lyrebird/presets",
                          json={"name": "Huge", "params": {"pitch_st": 10**400}})
    assert r.status == 200
    assert "pitch_st" not in (await r.json())["params"]


async def test_preset_storage_errors_are_readable_json(client, monkeypatch):
    def fail(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(api.presets, "save_user", fail)
    monkeypatch.setattr(api.presets, "delete_user", fail)
    r = await client.post("/lyrebird/presets", json={"name": "Deep", "params": {}})
    assert r.status == 500 and "disk full" in (await r.json())["error"]
    r = await client.delete("/lyrebird/presets/deep")
    assert r.status == 500 and "disk full" in (await r.json())["error"]


async def test_preview_for_unknown_node_does_not_track_it(client):
    r = await client.post("/lyrebird/preview", json={"node_id": "ghost", "params": {}, "start": 0, "end": 1})
    assert r.status == 404 and "ghost" not in api._latest
