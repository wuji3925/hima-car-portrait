"""给新刊原站位装配独立的自拍人物层。所有坐标都来自 prepare 后的对应母版。"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache

import cv2
import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

from . import catalog, layout

PADDING = 14


@lru_cache(maxsize=1)
def fittings():
    data = json.loads((catalog.ROOT / "自拍定位.json").read_text("utf-8"))
    looks = catalog.read_index()["looks"]
    if set(data) != set(looks) or any(v["asset"] != looks[k]["asset"]["sha256"] for k, v in data.items()):
        raise ValueError("自拍站位与新刊人物版本不符")
    return data


def _piece(figure, outline, *, remove=False):
    mask = Image.new("L", figure.size, 255 if remove else 0)
    ImageDraw.Draw(mask).polygon([tuple(point) for point in outline], fill=0 if remove else 255)
    part = figure.copy()
    part.putalpha(ImageChops.multiply(figure.getchannel("A"), mask.filter(ImageFilter.GaussianBlur(1.25))))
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
    hand = layout.scaled(_piece(image, spec["hand"]), height) if "hand" in spec else None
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
        raw = cv2.resize((label == 2).astype("uint8"), (side, side), interpolation=cv2.INTER_NEAREST)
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
    patch = np.asarray(head.image)[y + 22 : y + 49, x - 54 : x + 54, :3]
    mid = np.median(patch, axis=(0, 1))
    ratio = np.clip(mid / [239, 179, 149], 0.33, 1.12)
    rgb = np.clip(np.rint(ratio[:, None] * np.arange(256)), 0, 255).astype("uint8")
    lut = rgb.flatten().tolist() + list(range(256))
    return lambda layer, mask: Image.composite(layer.point(lut), layer, mask)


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
            layer = layer.resize((width + 2 * PADDING, height), Image.Resampling.LANCZOS)
        return layer, (position[0] - PADDING, position[1])


def dress(book, head, masks):
    """在答题期间完成十二套适配。并不预选车型、取景或穿搭。"""
    tone = tone_adjustment(head)
    rgba = np.asarray(head.image)
    chin = int(head.parameters["chin"])
    alpha = rgba[:, :, 3]
    y, x = np.where(alpha > 150)
    if not len(y) or chin - y.min() < 90:
        raise ValueError("请换一张完整的正脸照")
    # 以面部最下方的中心对齐颈部。长发不参与下巴位置估计。
    eye_x = head.parameters["eyes"][0]
    jaw = x[(y >= chin - 9) & (y <= chin) & (abs(x - eye_x) < 0.22 * (chin - y.min()))]
    anchor = np.mean(jaw) if len(jaw) else eye_x
    # 预乘透明度，避免发丝边缘把背景色插值进来。
    premul = rgba.copy()
    premul[:, :, :3] = np.round(rgba[:, :, :3] * (alpha[:, :, None] / 255)).astype(np.uint8)
    hull = cv2.convexHull(np.column_stack((x, y)).astype("float32"))
    layers = {}
    for key, spec in fittings().items():
        base, hand, scale = uniform(book, key)
        width, height = base.size
        target = (round(spec["chin"][0] * scale) + PADDING, round(spec["chin"][1] * scale))
        size = (width + 2 * PADDING, height)
        # 倾角跟随肩线，发顶和两侧留出安全边界。
        factor = spec["height"] * scale / (chin - y.min())
        mat = cv2.getRotationMatrix2D((float(anchor), chin), -spec["roll"], float(factor))
        mat[:, 2] += np.asarray(target) - (anchor, chin)
        ext = cv2.transform(hull, mat)[:, 0, :] - target
        sy = min(1.0, (target[1] - 2) / -ext[:, 1].min())
        sx = min(sy, (target[0] - 2) / -ext[:, 0].min(), (size[0] - target[0] - 2) / ext[:, 0].max())
        mat[:, 2] -= target
        mat[0] *= sx
        mat[1] *= sy
        mat[:, 2] += target
        fitted = cv2.warpAffine(premul, mat, size, flags=cv2.INTER_LINEAR)
        face = Image.fromarray(fitted, "RGBa").convert("RGBA")
        shadow = Image.new("RGBA", size, (87, 39, 26, 0))
        shadow.putalpha(face.getchannel("A").filter(ImageFilter.GaussianBlur(4)).point(lambda p: p * 0.26))
        combined = Image.new("RGBA", size)
        combined.paste(tone(base, masks[key]), (PADDING, 0))
        skin = combined.getchannel("A")
        combined.alpha_composite(shadow, (0, 6))
        combined.putalpha(skin)
        combined.alpha_composite(face)
        if hand is not None:
            # 只在头发或额头上恢复原手指，不能给手肘多画一层边。
            combined.alpha_composite(tone(hand, masks[key]), (PADDING, 0))
        layers[key] = combined
    return Cast(layers, head.provider, head.model)
