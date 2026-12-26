"""让天空和车身保持原样，文字只在地面最下端。"""
from __future__ import annotations

from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFont

import labeling

SIZE = (1252, 939)
START = 766
TITLE_XY = (0, 797)
CAPTION_XY = (478, 833)
PAPER = "#fffaf0"


@lru_cache(maxsize=32)
def font(family, size):
    names = {"display": ("Supplemental/Songti", 0),
             "sans": ("Hiragino Sans GB", 2),
             "latin": ("Avenir Next", 2),
             "number": ("Supplemental/Baskerville", 2)}
    name, index = names[family]
    try:
        return ImageFont.truetype("/System/Library/Fonts/" + name + ".ttc", size, index)
    except OSError:
        for face in ("NotoSansCJK-Bold.ttc", "SourceHanSansSC-Regular.otf", "msyh.ttc"):
            try:
                return ImageFont.truetype(face, size)
            except OSError:
                pass
        result, cjk = labeling._font(size)
        if not cjk:
            raise ValueError("选片题签需要可用中文字体")
        return result


def line(pen, xy, text, face, fill=PAPER, tracking=0):
    x, y = xy
    for char in text:
        pen.text((round(x), y), char, fill, font=face, anchor="lm")
        x += face.getlength(char) + tracking
    return x


@lru_cache(maxsize=1)
def shade():
    band = Image.new("RGBA", (SIZE[0], SIZE[1] - START), (15, 25, 43))
    t = np.linspace(0, 1, band.height)
    opacity = np.uint8(182 * (1 - (1 - t) ** 2))
    band.putalpha(Image.fromarray(np.tile(opacity[:, None], (1, band.width))))
    return band


def title(scene_id, meta):
    band = Image.new("RGBA", (590, 134))
    pen = ImageDraw.Draw(band)
    n = int(scene_id[1:])
    number = n - 10 if n > 10 else n + 12
    line(pen, (49, 53), meta["title"], font("display", 58), tracking=4)
    end = line(pen, (53, 103), meta["place"], font("sans", 21), tracking=4)
    end = line(pen, (end + 14, 105), " / ", font("number", 23), fill="#fff8e2")
    line(pen, (end + 14, 104), meta["en"], font("latin", 17), tracking=3)
    # 红色小方章，与角上的 AI 标识留出距离。
    cx = 49 + len(meta["title"]) * 62 + 11
    pen.rounded_rectangle([cx, 33, cx + 42, 75], 6, "#cf432e")
    pen.text((cx + 21, 53), f"{number:02}", fill=PAPER, font=font("number", 26), anchor="mm")
    return band


def caption(model, color):
    label = Image.new("RGBA", (730, 90))
    pen = ImageDraw.Draw(label)
    text = f"{model}  ·  {color}"
    face = font("sans", 25)
    if face.getlength(text) > 700:
        raise ValueError("车型名称超出题签")
    pen.text((720, 27), text, font=face, fill=PAPER, anchor="rm")
    pen.text((720, 67), labeling.BADGE_TEXT, font=font("sans", 19), fill="#ecece8", anchor="rm")
    return label


@lru_cache(maxsize=1)
def mark():
    image, _, _ = labeling.draw_badge(Image.new("RGBA", SIZE))
    return (image.crop(image.getbbox()), image.getbbox()[:2])


def overlays(scene_id, scene, model, color, signed):
    if signed:
        yield shade(), (0, START)
        yield title(scene_id, scene), TITLE_XY
        yield caption(model, color), CAPTION_XY
    else:
        yield mark()
