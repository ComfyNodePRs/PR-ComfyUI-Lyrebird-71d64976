import json

import numpy as np
import pytest

from lyrebird import engine, presets
from tests.signals import SR, voiced_tone


@pytest.fixture(autouse=True)
def user_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("LYREBIRD_USER_DIR", str(tmp_path / "user"))
    return tmp_path / "user"


def test_builtin_library_loads_37_valid_presets():
    builtin = presets.list_presets()["builtin"]
    assert len(builtin) == 37
    assert all(p["builtin"] and p["params"] for p in builtin)
    assert {p["category"] for p in builtin} == {
        "Creatures", "Characters", "Sci-fi", "Spooky", "Devices", "Places", "Fun"}


def test_every_builtin_renders_clean():
    x = voiced_tone(2.0)
    analysis = engine.analyse(x, SR)
    for p in presets.list_presets()["builtin"]:
        out = engine.render(x, SR, p["params"], analysis=analysis)
        assert out.shape[0] == 1, p["name"]
        assert np.all(np.isfinite(out)), p["name"]
        assert np.abs(out).max() < 1.0, p["name"]


@pytest.mark.parametrize("name,slug", [
    ("My Dragon", "my-dragon"), ("  Robot + Monster 30%  ", "robot-monster-30"),
    ("Ñandú voz", "nandu-voz"), ("../../etc/passwd", "etc-passwd"),
    ("Aux", "aux-preset"), ("COM1", "com1-preset"), ("nul", "nul-preset"), ("LPT9", "lpt9-preset"),
    ("console", "console"), ("com10", "com10"),
])
def test_slugify(name, slug):
    assert presets.slugify(name) == slug


def test_emoji_only_name_gets_stable_hash_slug():
    assert presets.slugify("🐉") == presets.slugify("🐉")
    assert presets.slugify("🐉").startswith("preset-")


@pytest.mark.parametrize("bad", ["", "   ", "x" * 65, "tab\there", None, 42])
def test_bad_names_rejected(bad):
    with pytest.raises(presets.PresetError) as exc:
        presets.clean_name(bad)
    assert exc.value.status == 400


def test_save_clamps_params_drops_unknown_and_stores_compact(user_dir):
    saved = presets.save_user("Mine 1", "🐺", {"pitch_st": 99, "junk": 1, "robot": 0.0}, based_on="Dragon")
    assert saved["params"] == {"pitch_st": 24.0}
    assert saved["based_on"] == "Dragon" and saved["category"] == "Mine" and not saved["builtin"]
    on_disk = json.loads((user_dir / "mine-1.json").read_text(encoding="utf-8"))
    assert on_disk["name"] == "Mine 1"


def test_builtin_name_clash_is_409_and_builtin_overwrite_is_403():
    with pytest.raises(presets.PresetError) as exc:
        presets.save_user("dragon", "🐉", {})
    assert exc.value.status == 409
    with pytest.raises(presets.PresetError) as exc:
        presets.save_user("Dragon", "🐉", {}, overwrite=True)
    assert exc.value.status == 403


def test_existing_user_preset_needs_overwrite_flag():
    presets.save_user("Deep", "⭐", {"pitch_st": -5})
    with pytest.raises(presets.PresetError) as exc:
        presets.save_user("deep", "⭐", {"pitch_st": -6})
    assert exc.value.status == 409
    assert presets.save_user("Deep", "⭐", {"pitch_st": -6}, overwrite=True)["params"] == {"pitch_st": -6.0}


def test_delete_rules(user_dir):
    presets.save_user("Temp", "⭐", {})
    presets.delete_user("temp")
    assert not (user_dir / "temp.json").exists()
    for slug, status in (("dragon", 403), ("nope", 404), ("../x", 400)):
        with pytest.raises(presets.PresetError) as exc:
            presets.delete_user(slug)
        assert exc.value.status == status


def test_invalid_user_file_is_skipped_not_fatal(user_dir):
    user_dir.mkdir(parents=True)
    (user_dir / "broken.json").write_text("{not json", encoding="utf-8")
    (user_dir / "noname.json").write_text('{"params": {}}', encoding="utf-8")
    presets.save_user("Good", "⭐", {})
    assert [p["name"] for p in presets.list_presets()["user"]] == ["Good"]


def test_slug_clash_names_the_preset_that_owns_the_file():
    presets.save_user("Robot 2", "⭐", {})
    with pytest.raises(presets.PresetError, match='"Robot 2"') as err:
        presets.save_user("robot-2", "⭐", {})
    assert err.value.status == 409
