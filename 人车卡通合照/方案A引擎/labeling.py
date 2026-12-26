"""AI 生成内容的显式角标与隐式元数据标识。

依据《人工智能生成合成内容标识办法》（2025-09-01 施行）：
  显式标识在图片上可被明显感知；隐式标识写入文件元数据，下载/导出后不得丢失。
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

import numpy as np
from PIL import Image, ImageDraw, ImageFont, PngImagePlugin

BADGE_TEXT = "AI 生成 · 创意海报"
FONT_CANDIDATES = [
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/SupplementalFonts/Songti.ttc",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
]


def _font(size: int):
    for path in FONT_CANDIDATES:
        try:
            return ImageFont.truetype(path, size), True
        except OSError:
            continue
    return ImageFont.load_default(), False


def draw_badge(img: Image.Image, text: str = BADGE_TEXT):
    """右下角绘制常驻角标，返回 (新图, 角标 alpha 掩码)。"""
    font, cjk = _font(22)
    label = text if cjk else "AI GENERATED"
    probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    box = probe.textbbox((0, 0), label, font=font)
    tw, th = box[2] - box[0], box[3] - box[1]
    pad_x, pad_y = 18, 11
    bw, bh = tw + pad_x * 2, th + pad_y * 2 + 4
    x1, y1 = img.width - 28, img.height - 28
    x0, y0 = x1 - bw, y1 - bh

    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    d.rounded_rectangle((x0, y0, x1, y1), radius=10, fill=(18, 24, 34, 205))
    d.text((x0 + pad_x, y0 + pad_y - box[1]), label, font=font, fill=(255, 255, 255, 255))

    mask = np.asarray(overlay.getchannel("A"), dtype=np.uint8)
    out = Image.alpha_composite(img.convert("RGBA"), overlay)
    return out, mask, (x0, y0, x1, y1)


def build_metadata(combo: dict, template_version: str = "方案A引擎/1.0") -> dict:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return {
        "AIGC": "1",
        "AIGC_Label": "AI生成",
        "AIGC_Producer": "鸿蒙智行「专属爱车」人车合照活动 · 方案A确定性合成引擎",
        "AIGC_ContentID": uuid.uuid4().hex,
        "AIGC_GeneratedAt": now,
        "AIGC_Pipeline": ("整个人物由模型生成，车辆与背景使用固定素材分层合成" if combo.get("person_source")
                          else "固定身体与车景，按头部来源分层合成"),
        "AIGC_TemplateVersion": template_version,
        "AIGC_Combination": json_dumps(combo),
        "AIGC_Disclaimer": "创意视觉，非实车实拍；车型来自已验收官方母版，不代表真实车辆配置或体验",
    }


def json_dumps(value) -> str:
    import json
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def save_png(img: Image.Image, path, metadata: dict) -> None:
    """保存 PNG 并把隐式标识写进 tEXt 块。"""
    info = PngImagePlugin.PngInfo()
    for key, value in metadata.items():
        info.add_text(key, str(value))
    img.convert("RGBA").save(path, "PNG", pnginfo=info, optimize=False)


def save_person_poster(composed, path, info, spec_version):
    """车身 QA 通过后，网页与评测沿用同一整人来源标识。"""
    metadata = build_metadata(composed.combo)
    metadata.update(AIGC_PersonSpecVersion=spec_version, AIGC_Provider=info["provider"],
                    AIGC_Model=info["model"], AIGC_PromptHash=info.get("sent_prompt_hash", info["prompt_hash"]))
    save_png(composed.image, path, metadata)


def read_metadata(path) -> dict:
    with Image.open(path) as image:
        return dict(image.info)
