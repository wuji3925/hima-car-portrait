"""统一的生图输出验收。所有 Provider 的产物过同一把尺子。

判定不看「好不好看」，只看「能不能安全拼接」：
真实透明通道、主体存在、宽高比合理、不是带背景的伪透明图。
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from . import specs
from .contracts import RawGeneration


def validate(raw: RawGeneration, spec: dict) -> dict:
    rules = specs.validator_rules(spec)
    im = raw.image
    reasons: list[str] = []
    if im.mode != "RGBA":
        reasons.append(f"图像模式为 {im.mode}，应为 RGBA")
        im = im.convert("RGBA")
    a = np.asarray(im.getchannel("A"), dtype=np.uint8)
    opaque = a > 200
    semitrans = (a >= 8) & (a <= 200)
    coverage = float(opaque.mean())
    semi_ratio = float(semitrans.mean())
    bbox = Image.fromarray(a).getbbox()
    ratio = (bbox[2] - bbox[0]) / max(1, bbox[3] - bbox[1]) if bbox else 0.0

    if coverage < rules["alpha_coverage_min"]:
        reasons.append(f"主体过小或为空（{coverage:.3f}）")
    if coverage > rules["alpha_coverage_max"]:
        reasons.append(f"缺少真实透明背景（{coverage:.3f}）")
    if not (rules["aspect_min"] <= ratio <= rules["aspect_max"]):
        reasons.append(f"头部宽高比异常 {ratio:.2f}")
    if semi_ratio > rules["semitrans_max"]:
        reasons.append(f"半透明区域过多 {semi_ratio:.3f}")
    if min(im.size) < 64:
        reasons.append(f"输出尺寸过小 {im.size}")
    corners = [int(a[0, 0]), int(a[0, -1]), int(a[-1, 0]), int(a[-1, -1])]
    if all(c > 200 for c in corners):
        reasons.append("四角均不透明，疑似未去背的伪透明图")

    stats = {
        "size": list(im.size),
        "alpha_coverage": round(coverage, 4),
        "semitrans_ratio": round(semi_ratio, 4),
        "bbox": list(bbox) if bbox else None,
        "aspect_ratio": round(ratio, 3),
        "corner_alpha": corners,
    }
    return {"ok": not reasons, "reasons": reasons, "stats": stats,
            "rules": rules, "provider": raw.provider, "model": raw.model}
