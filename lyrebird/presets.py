"""Preset files: read-only built-ins in the package, user presets in the ComfyUI user dir."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import tempfile
import unicodedata
from pathlib import Path

from lyrebird import engine

log = logging.getLogger("lyrebird")

BUILTIN_DIR = Path(__file__).resolve().parent.parent / "presets"
NAME_MAX = 64
ICON_MAX = 16
SLUG_RE = re.compile(r"[a-z0-9-]{1,80}")
WINDOWS_RESERVED = {"con", "prn", "aux", "nul", *(f"{p}{i}" for p in ("com", "lpt") for i in range(1, 10))}


class PresetError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def user_dir() -> Path:
    env = os.environ.get("LYREBIRD_USER_DIR")
    if env:
        return Path(env)
    try:
        import folder_paths  # type: ignore
        return Path(folder_paths.get_user_directory()) / "lyrebird" / "presets"
    except ImportError:
        return Path(tempfile.gettempdir()) / "lyrebird" / "presets"


def slugify(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name).strip("-")[:80]
    if slug in WINDOWS_RESERVED:
        return slug + "-preset"
    return slug or "preset-" + hashlib.sha1(name.strip().lower().encode()).hexdigest()[:8]


def clean_name(raw) -> str:
    if not isinstance(raw, str):
        raise PresetError(400, "A preset name is required.")
    name = raw.strip()
    if not 1 <= len(name) <= NAME_MAX:
        raise PresetError(400, f"Names are 1–{NAME_MAX} characters.")
    if any(unicodedata.category(c) == "Cc" for c in name):
        raise PresetError(400, "Names can't contain control characters.")
    return name


def _clean_icon(raw) -> str:
    return raw if isinstance(raw, str) and 1 <= len(raw) <= ICON_MAX else "⭐"


def _read(path: Path, builtin: bool) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        name = clean_name(data["name"])
        params = engine.compact_params(engine.sanitize_params(data.get("params", {})))
    except (OSError, ValueError, KeyError, TypeError, PresetError) as exc:
        log.warning("lyrebird: skipping invalid preset %s: %s", path.name, exc)
        return None
    preset = {"slug": path.stem, "name": name,
              "category": str(data.get("category", "Mine")) if builtin else "Mine",
              "icon": _clean_icon(data.get("icon")), "params": params, "builtin": builtin}
    if not builtin and isinstance(data.get("based_on"), str):
        preset["based_on"] = data["based_on"][:140]
    return preset


def _scan(folder: Path, builtin: bool) -> list[dict]:
    if not folder.is_dir():
        return []
    return [p for f in sorted(folder.glob("*.json")) if (p := _read(f, builtin))]


def list_presets() -> dict:
    return {"builtin": _scan(BUILTIN_DIR, True), "user": _scan(user_dir(), False)}


def save_user(name, icon, params, based_on=None, overwrite: bool = False) -> dict:
    name = clean_name(name)
    slug = slugify(name)
    if any(b["name"].lower() == name.lower() or b["slug"] == slug for b in _scan(BUILTIN_DIR, True)):
        raise PresetError(403 if overwrite else 409, "Built-ins are read-only, so pick another name.")
    folder = user_dir()
    path = folder / f"{slug}.json"
    if path.exists() and not overwrite:
        existing = (_read(path, False) or {}).get("name", name)
        raise PresetError(409, f'You already have "{existing}". Save with overwrite to replace it.')
    data = {"name": name, "category": "Mine", "icon": _clean_icon(icon),
            "params": engine.compact_params(engine.sanitize_params(params))}
    if isinstance(based_on, str) and based_on.strip():
        data["based_on"] = based_on.strip()[:140]
    folder.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
    return _read(path, False)


def delete_user(slug: str) -> None:
    if not isinstance(slug, str) or not SLUG_RE.fullmatch(slug):
        raise PresetError(400, "Invalid preset id.")
    path = user_dir() / f"{slug}.json"
    if path.exists():
        path.unlink()
        return
    if (BUILTIN_DIR / f"{slug}.json").exists():
        raise PresetError(403, "Built-ins are read-only.")
    raise PresetError(404, "No such preset.")
