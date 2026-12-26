"""独立登记的 4:3 空景、虚构整人样张与去头参考。"""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw

import build_manifest as mf
import compose
from generation import poster_prompts

ROOT = mf.HIMA / "旅行新刊_V1"
EDITION = "travel-01"
BASE_PROMPT = "h47-paint-v1"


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


def prompt(look: str, spec: dict):
    """只提供服装/动作的增量。保留原始自拍的朝向、神情、五官、发型和佩戴物。"""
    blocks = poster_prompts.sections(BASE_PROMPT, "F1" if look.startswith("F") else "M3")
    blocks["body"] = "按图2复现颈部以下的服装、动作和受力关系。" + spec["body"]
    return blocks


def body_plate(image, spec):
    """沿用 T03 白底 768×1152，遮掉整颗头及发梢。只对登记的虚构人物用标定线。"""
    w, h = image.size
    alpha = image.getchannel("A")
    cut = [tuple(pt) for pt in spec["cut"]]
    if cut[0][0] != 0 or cut[-1][0] != w or any(y < 0 or y > h for x, y in cut):
        raise ValueError("衣领边界与实际母图不符")
    ImageDraw.Draw(alpha).polygon([(0, 0), (w, 0), *reversed(cut)], 0)
    body = image.copy()
    body.putalpha(alpha)
    scale = min(1040 / h, 720 / w)
    body = body.resize((round(w * scale), round(h * scale)), Image.Resampling.LANCZOS)
    plate = Image.new("RGB", (768, 1152), "white")
    plate.paste(body, ((768 - body.width) // 2, (1152 - body.height) // 2), body.getchannel("A"))
    return plate
