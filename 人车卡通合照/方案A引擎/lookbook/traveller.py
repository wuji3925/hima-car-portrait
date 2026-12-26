"""把新回传的完整人物放进旅行车景。只缓存当前照片的绘制，不替换脸或四肢。"""

from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

from generation import travel_person
from generation.contracts import ValidationFailed

from . import gaze, layout, proportion

# 表中是新刊十二处天气的环境补光。只作用于人物，车身、背景和透明边缘不变。
LIGHT = {
    "B11": (1.01, 1.0, 1.0),
    "B12": (0.97, 0.985, 1.05),
    "B13": (1.01, 1.0, 0.98),
    "B14": (0.90, 0.93, 1.035),
    "B15": (1.0, 1.01, 0.99),
    "B16": (1.015, 0.98, 0.94),
    "B17": (1.02, 0.99, 0.965),
    "B18": (1.02, 1.0, 0.99),
    "B19": (0.975, 0.995, 1.05),
    "B20": (1.01, 1.0, 1.02),
    "B21": (0.99, 0.91, 0.835),
    "B22": (1.0, 1.0, 1.015),
}


def illuminate(image, scene):
    return image.point([min(255, round(i * gain)) for gain in (*LIGHT[scene], 1.0) for i in range(256)])


def _tip(image):
    # 与 F1 方向相反。轮廓和触点由实际整人回图提取，模板坐标不能代用。
    a = np.asarray(image.getchannel("A")) > 128
    h, w = a.shape
    y, x = np.where(a)
    reach = (y >= 0.345 * h) & (y <= 0.635 * h)
    if not reach.any():
        raise ValueError("缺少手部轮廓")
    left = int(x[reach].min())
    near = y[reach & (x <= left + max(2, round(0.006 * h)))]
    row = round(float(np.median(near)))
    if not (0.35 * h < row < 0.63 * h and left < 0.18 * w and np.ptp(near) < 0.04 * h):
        raise ValueError("无法确认伸手动作")
    # 确认在指尖往右的一小段能找到连续手指。不能把飘动的衣角当成手指。
    columns = a[max(0, row - round(h * 0.033)) : row + round(h * 0.033), left : left + round(h * 0.055)]
    if not columns.any(axis=0).all():
        raise ValueError("手部轮廓不连贯")
    rows = y[reach & (x == left)]
    return left, int(rows[np.argmin(np.abs(rows - row))])


def _contact(source, spec, profile, size, detector):
    floor = sum(profile["frame"][1::2])
    left, top, right, bottom = profile["front_handle"]
    _, row = _tip(source)
    # 先解出让脚底位于近景的整体高度，再在把手可见区内寻找实际指腹的接触点。
    candidates = []
    for off_y in (0.30, 0.16, 0.52, 0.74):
        target_y = round(top + off_y * (bottom - top - 1))
        ratio = 1 - row / source.height
        height = round(
            np.clip(spec["height"], (floor + 18 - target_y) / ratio, (floor + 72 - target_y) / ratio)
        )
        if not 510 <= height <= 716:
            continue
        layer = layout.scaled(source, height)
        x, y = _tip(layer)
        for off_x in (0.61, 0.69, 0.78, 0.5, 0.86):
            tx = round(left + off_x * (right - left - 1))
            px, py = tx - x, target_y - y
            if not (
                size[0] * 0.50 < px
                and px + layer.width <= size[0] - 16
                and py > size[1] * 0.05
                and 12 <= py + height - floor <= 80
            ):
                continue
            mask = Image.new("L", (right - left, bottom - top))
            mask.paste(layer.getchannel("A"), (px - left, py - top))
            visible = 1 - float((np.asarray(mask) >= 128).mean())
            if 0.48 <= visible < 0.996:
                score = abs(height - spec["height"]) * 0.05 + abs(visible - 0.71) + abs(off_y - 0.3) * 0.3
                candidates.append((score, layer, (px, py), (x, y), visible))
    if not candidates:
        raise ValueError("无法同时满足落地和触车")
    _, layer, (px, py), (x, y), visible = min(candidates, key=lambda c: c[0])
    # #17 视线只向右下方微调。镜像后再镜像回来，目光不稳定就保持原画。
    mirrored, look = gaze.toward_contact(ImageOps.mirror(layer), (layer.width - 1 - x, y), detector)
    layer = ImageOps.mirror(mirrored)
    return (
        layer,
        (px, py),
        dict(
            xy=[px, py],
            size=list(layer.size),
            foot=py + layer.height,
            handle=[left, top, right, bottom],
            finger=[px + x, py + y],
            handle_visible=round(visible, 4),
            gaze=look,
        ),
    )


@dataclass
class Traveller:
    look: str
    layer: Image.Image
    detector: Path
    geometry: dict
    refine: bool = True
    provider = travel_person.PROVIDER
    model = travel_person.MODEL

    @classmethod
    def prepare(cls, raw, look, detector):
        # 只处理同一张回图。遮阳手臂穿过头部、蹲姿腿部折叠，不能按站姿分界。
        if look in ("F6", "M10"):
            report = {"adjusted": False, "reason": "raised_hand" if look == "F6" else "crouch"}
        else:
            try:
                fixed, report = proportion.fit_person(raw, detector)
                raw = fixed
            except (ValueError, cv2.error):
                report = {"adjusted": False, "reason": "preserve_continuous_original"}
        # 明显缺失头部或包含多人的结果不得冒充个人合照。卡通脸用两档复核。
        if "before" not in report:
            measure = proportion.measure(raw, detector)
            if all(measure[f"percent_{h}"] is None for h in (640, 960)):
                raise ValidationFailed("未确认完整人物")
            report["before"] = report["after"] = measure
        return cls(look, raw, detector, report)

    def thumbnail(self):
        thumb = self.layer.copy()
        thumb.thumbnail((240, 300), Image.Resampling.LANCZOS)
        out = io.BytesIO()
        thumb.save(out, "WEBP", quality=89)
        return out.getvalue()

    def place_whole(self, look, spec, profile, size, scene, *, model=None):
        if look != self.look:
            raise ValueError("人物与动作编号不符")
        if spec.get("contact") == "front_handle":
            layer, pos, note = _contact(self.layer, spec, profile, size, self.detector)
        else:
            # 只在整人回图上微调站位，不修改场景、车身、原画或索引。refine=False 可复核原站位。
            adjusted = spec
            if self.refine and look == "M10":
                # 低蹲向后门挪一点，让开前轮；保留原来的前景脚底线。
                adjusted = {**spec, "height": round(spec["height"] * 0.944), "depth": 0.42}
            if self.refine and look == "F6":
                # 减少遮阳手肘与后视镜的重叠，不缩小人物。
                # G9 的方形镜壳更高，抬肘需要单独让开。其余车保留后轮空间。
                adjusted = {**spec, "depth": 1.44 if model == "stelato-g9" else 0.95}
            layer, pos, note = layout.fit(self.layer, adjusted, profile, size)
            if adjusted is not spec:
                note["layout_revision"] = "travel-4.1"
                if look == "M10":
                    contact = layout.back_sole(layer)
                    if contact:
                        note["back_sole"] = list(contact)
        note["fit"] = self.geometry
        return illuminate(layer, scene), pos, note
