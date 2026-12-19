"""交付版海报左上题签。按实际字形边界排版，历史海报仍用原绘制路径。"""

from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw

import labeling

_ORIGIN = (40, 38)
_MAX_SIZE = (428, 107)
_SCALE = 3
_PAD_X = 19
_PAD_Y = 16


def _font(size):
    font, cjk = labeling._font(size * _SCALE)
    if not cjk:
        raise ValueError("交付题签需要中文字体，请检查 labeling.FONT_CANDIDATES")
    return font


@lru_cache(maxsize=160)
def _plate(model_name: str, color: str) -> Image.Image:
    """只在小画板上超采样。用车型全名的墨迹宽度决定字号和底板宽度。"""
    if any(not s.strip() or s.splitlines() != [s] for s in (model_name, color)):
        raise ValueError("题签需要完整的单行车型与车色")
    scale = _SCALE
    max_width = (_MAX_SIZE[0] - 2 * _PAD_X) * scale
    for size in range(34, 21, -1):
        title = _font(size)
        left, top, right, bottom = title.getbbox(model_name)
        if right - left <= max_width:
            break
    else:
        raise ValueError("车型全名超出题签安全区，请复核排版")

    small = _font(22)
    caption = "旅途留影"
    c0, c1, c2, c3 = small.getbbox(color)
    s0, s1, s2, s3 = small.getbbox(caption)
    pad = _PAD_X * scale
    gap = 28 * scale
    width = max(right - left, c2 - c0 + gap + s2 - s0) + 2 * pad
    title_y = _PAD_Y * scale
    row_y = title_y + bottom - top + 13 * scale
    row_h = max(c3 - c1, s3 - s1)
    height = row_y + row_h + _PAD_Y * scale
    w, h = (width + scale - 1) // scale, (height + scale - 1) // scale
    if w > _MAX_SIZE[0] or h > _MAX_SIZE[1]:
        raise ValueError("题签超出画面安全区，请复核排版")

    tile = Image.new("RGBA", (w * scale, h * scale))
    draw = ImageDraw.Draw(tile)
    draw.rounded_rectangle(
        (0, 0, tile.width - 1, tile.height - 1),
        radius=14 * scale,
        fill=(12, 43, 41, 201),
        outline=(245, 251, 240, 112),
        width=scale,
    )
    draw.text((pad - left, title_y - top), model_name, font=title, fill="#FFFEF8", stroke_width=1)
    mid = row_y + row_h // 2
    draw.text((pad - c0, mid - (c1 + c3) // 2), color, font=small, fill="#F8FAF3")
    split = pad + c2 - c0 + gap // 2
    radius = 3 * scale
    draw.polygon(
        [(split, mid - radius), (split + radius, mid), (split, mid + radius), (split - radius, mid)],
        fill="#F3C77C",
    )
    draw.text((split + gap // 2 - s0, mid - (s1 + s3) // 2), caption, font=small, fill="#D5EDE3")
    return tile.resize((w, h), Image.Resampling.LANCZOS)


def draw_title(canvas: Image.Image, model_name: str, color: str):
    """返回新画布、全幅透明度掩码和含端点矩形，与 compose._draw_title 一致。"""
    plate = _plate(model_name, color)
    x, y = _ORIGIN
    right, bottom = x + plate.width, y + plate.height
    if right > canvas.width or bottom > canvas.height:
        raise ValueError("画布不足以展示题签")
    result = canvas.convert("RGBA")
    result.alpha_composite(plate, (x, y))
    mask = np.zeros((canvas.height, canvas.width), dtype=np.uint8)
    mask[y:bottom, x:right] = np.asarray(plate.getchannel("A"))
    return result, mask, (x, y, right - 1, bottom - 1)
