"""给新刊原站位装配独立的自拍人物层。所有坐标都来自 prepare 后的对应母版。"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache

import cv2
import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

from . import catalog, layout
from .expression import Portrait

PADDING = 14


@lru_cache(maxsize=1)
def fittings():
    data = json.loads((catalog.ROOT / "自拍定位.json").read_text("utf-8"))
    looks = catalog.read_index()["looks"]
    if set(data) != set(looks) or any(
        v["asset"] != looks[k]["asset"]["sha256"] for k, v in data.items()
    ):
        raise ValueError("自拍站位与新刊人物版本不符")
    return data


def _piece(figure, outline, *, remove=False):
    mask = Image.new("L", figure.size, 255 if remove else 0)
    ImageDraw.Draw(mask).polygon(
        [tuple(point) for point in outline], fill=0 if remove else 255
    )
    part = figure.copy()
    part.putalpha(
        ImageChops.multiply(
            figure.getchannel("A"), mask.filter(ImageFilter.GaussianBlur(1.25))
        )
    )
    return part


@lru_cache(maxsize=12)
def uniform(book, key):
    """只缓存通用身体和遮挡手势。任何包含用户像素的图层都不能进入共享缓存。"""
    spec = fittings()[key]
    image, _ = book.subject(key)
    if list(image.size) != spec["prepared"]:
        raise ValueError("站位尺寸已变更，请复核接合线")
    height = book.looks[key]["layout"]["height"]
    edge = [[0, 0], *spec["cut"], [image.width, 0]]
    body = layout.scaled(_piece(image, edge, remove=True), height)
    hand = (
        layout.scaled(_piece(image, spec["hand"]), height) if "hand" in spec else None
    )
    return body, hand, height / image.height


def skin_masks(book, segment):
    """服务启动时只分析一次通用模板。限制上色范围，保留衣领、手套和鞋的原色。"""
    masks = {}
    for key in fittings():
        source = book.subject(key)[0]
        body = uniform(book, key)[0]
        sample = source.resize(body.size, Image.Resampling.LANCZOS)
        side = max(sample.size)
        photo = Image.new("RGB", (side, side), (224, 226, 216))
        x = (side - sample.width) // 2
        photo.paste(sample, (x, 0), sample)
        label = segment(np.asarray(photo)).argmax(axis=2)
        raw = cv2.resize(
            (label == 2).astype("uint8"), (side, side), interpolation=cv2.INTER_NEAREST
        )
        skin = raw[: body.height, x : x + body.width]
        rgb = np.asarray(sample)[:, :, :3]
        hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
        # 仅作用于母版中暖色的皮肤部分，排除误识别的包和袖口。
        warm = cv2.inRange(hsv, (0, 28, 69), (22, 165, 255))
        mask = cv2.GaussianBlur(warm * skin, (7, 7), 1.3)
        masks[key] = Image.fromarray(mask)
    return masks


def tone_adjustment(head):
    # 只在绘制时取面颊中间调给母版的手、颈和腿做相对调色。色值不随图片导出。
    x, y = head.parameters["eyes"]
    cheeks = np.asarray(head.image)[y + 16 : y + 44, x - 65 : x + 65, :3]
    mid = np.median(np.concatenate((cheeks[:, :31], cheeks[:, -31:])), axis=(0, 1))
    ratio = np.clip(mid / [238, 175, 141], 0.33, 1.12)
    # 保留服饰画师原有的明暗关系，避免把脸颊红晕带到手背和脚踝。
    ratio = 0.52 * ratio + 0.48 * np.mean(ratio)
    rgb = np.clip(np.rint(ratio[:, None] * np.arange(256)), 0, 255).astype("uint8")
    lut = rgb.flatten().tolist() + list(range(256))
    return lambda layer, mask: Image.composite(layer.point(lut), layer, mask)


def _behind_neck(face, target, height):
    """只在两边都有长发时补上颈后的暗部，肩膀、衣领和下巴均在其前面。"""
    x, y = target
    layer = np.asarray(face)
    alpha = layer[:, :, 3]
    band = alpha[y + round(0.04 * height) : y + round(0.11 * height)] > 160
    half = round(0.12 * height)
    if min(band[:, : x - half].sum(), band[:, x + half :].sum()) < height**2 * 0.003:
        return None
    rows, cols = np.ogrid[: face.height, : face.width]
    u = (cols - x) / height
    v = (rows - y) / height
    lock = (alpha > 185) & (abs(u) > 0.18) & (abs(v) < 0.095)
    if not lock.any():
        return None
    tint = np.median(layer[lock, :3], axis=0) * 0.72
    # 颈后是两侧发束之间的空间，不能横向越过任一侧的轮廓。
    visible = alpha > 168
    inside = (
        np.maximum.accumulate(visible, axis=1)
        & np.maximum.accumulate(visible[:, ::-1], axis=1)[:, ::-1]
    )
    bridge = inside & (abs(u) < 0.38) & (v > -0.18) & (v < 0.28 - 0.28 * u**2)
    shadow = Image.new("RGBA", face.size, tuple(map(int, tint)) + (0,))
    shadow.putalpha(
        Image.fromarray(cv2.GaussianBlur(bridge.astype("uint8") * 255, (7, 7), 1.4))
    )
    return shadow


@dataclass(frozen=True)
class Cast:
    layers: dict[str, Image.Image]
    provider: str
    model: str

    def place(self, look, template, position):
        layer = self.layers[look]
        width, height = template.size
        # F11 按车型指尖锚点改变身高。重复使用相同的缩放因子，保留原指腹。
        if layer.size != (width + 2 * PADDING, height):
            layer = layer.resize(
                (width + 2 * PADDING, height), Image.Resampling.LANCZOS
            )
        return layer, (position[0] - PADDING, position[1])


def dress(book, head, masks):
    """在答题期间完成十二套适配。并不预选车型、取景或穿搭。"""
    tone = tone_adjustment(head)
    portrait = Portrait(head)
    layers = {}
    for key, spec in fittings().items():
        base, hand, scale = uniform(book, key)
        width, height = base.size
        target = (
            round(spec["chin"][0] * scale) + PADDING,
            round(spec["chin"][1] * scale),
        )
        size = (width + 2 * PADDING, height)
        face = portrait.place(spec, target, spec["height"] * scale, size)
        shadow = Image.new("RGBA", size, (87, 39, 26, 0))
        shadow.putalpha(
            face.getchannel("A")
            .filter(ImageFilter.GaussianBlur(4))
            .point(lambda p: p * 0.26)
        )
        combined = Image.new("RGBA", size)
        combined.paste(tone(base, masks[key]), (PADDING, 0))
        skin = combined.getchannel("A")
        combined.alpha_composite(shadow, (0, 6))
        combined.putalpha(skin)
        behind = (
            _behind_neck(face, target, spec["height"] * scale)
            if portrait.long_hair
            else None
        )
        if portrait.long_hair:
            # 把长发梢放在衣领、肩线和道具后面，下巴保留在脖子之前。
            x, y = target
            rows, cols = np.ogrid[:height, : size[0]]
            h = spec["height"] * scale
            above = (0.065 - 0.45 * np.abs((cols - x) / h) - (rows - y) / h) / 0.055
            cover = 1 - np.asarray(skin) / 255 * (1 - np.clip(above, 0, 1))
            face.putalpha(
                Image.fromarray(
                    np.rint(cover * np.asarray(face.getchannel("A"))).astype("uint8")
                )
            )
        combined.alpha_composite(face)
        if hand is not None:
            # 只在头发或额头上恢复原手指，不能给手肘多画一层边。
            combined.alpha_composite(tone(hand, masks[key]), (PADDING, 0))
        layers[key] = (
            Image.alpha_composite(behind, combined) if behind is not None else combined
        )
    return Cast(layers, head.provider, head.model)
