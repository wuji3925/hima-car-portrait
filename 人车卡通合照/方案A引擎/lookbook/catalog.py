"""独立登记的 4:3 空景、虚构整人样张。"""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image

import build_manifest as mf
import compose

ROOT = mf.HIMA / "旅行新刊_V1"
EDITION = "travel-01"


def read_index():
    config = json.loads((ROOT / "索引.json").read_text(encoding="utf-8"))
    if config["edition"] != EDITION or config["scope"] != "preview-only":
        raise ValueError("旅行新刊仅供离线评审")
    return config


def asset(root: Path, item: dict, role: str):
    entry = item["asset"]
    path = (root / entry["path"]).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError("素材越界")
    digest = mf.sha256(path)
    if digest != entry["sha256"]:
        raise compose.AssetTamperedError(f"新刊素材需复核 {entry['path']}")
    with Image.open(path) as image:
        if list(image.size) != entry["size"] or image.mode != ("RGB" if role == "scene" else "RGBA"):
            raise ValueError("空景或人物规格不符")
        source = image.copy()
    return source, {"role": role, "path": entry["path"], "expected": digest, "actual": digest, "ok": True}


def existing(entry: dict, role: str):
    check = compose._check(entry, role)
    if not check["ok"]:
        raise compose.AssetTamperedError(f"原库素材需复核 {check['path']}")
    return check
