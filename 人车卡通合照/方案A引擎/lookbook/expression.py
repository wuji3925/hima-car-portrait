"""新刊十二个动作的肖像朝向。坐标以颏点为原点、发顶至下巴距离为单位。"""

from __future__ import annotations

import math

import cv2
import numpy as np
from PIL import Image


def _pupils(image, center, distance):
    """沿用 #17 深色瞳孔半径检查。镜框、反光、侧视等干扰过大时保留原双眼。"""
    r = round(distance * 0.21)
    if not 8 < r < 50:
        return ()
    points = []
    for side in (-0.5, 0.5):
        x = round(center[0] + side * distance)
        y = center[1]
        patch = image[y - r : y + r + 1, x - r : x + r + 1]
        if patch.shape[:2] != (2 * r + 1,) * 2 or patch[:, :, 3].min() < 248:
            return ()
        ink = (patch[:, :, 0] < 96).astype("uint8")
        solid = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
        spread = cv2.distanceTransform(np.pad(solid, 1), cv2.DIST_L2, 5)[1:-1, 1:-1]
        radius, (px, py) = cv2.minMaxLoc(spread)[1::2]
        if not (
            0.045 * distance <= radius <= 0.14 * distance
            and math.hypot(px - r, py - r) < 0.14 * distance
        ):
            return ()
        points.append((x + px - r, y + py - r))
    dx, dy = np.subtract(points[1], points[0])
    if abs(dx - distance) > 0.12 * distance or abs(dy) > 0.13 * distance:
        return ()
    return points


def _relief(u, v):
    # 头颅近似椭球，鼻尖与两颊略凸，发尾离开脸部后回到肩后。
    oval = 0.32 * np.exp(-((u / 0.43) ** 2 + ((v + 0.40) / 0.49) ** 2))
    nose = 0.04 * np.exp(-((u / 0.105) ** 2 + ((v + 0.285) / 0.105) ** 2))
    return oval + nose


class Portrait:
    def __init__(self, painted):
        rgba = np.asarray(painted.image)
        alpha = rgba[:, :, 3]
        y, x = np.where(alpha > 150)
        self.chin = int(painted.parameters["chin"])
        eyes = painted.parameters["eyes"]
        if not len(y) or self.chin - y.min() < 90:
            raise ValueError("请换一张完整的正脸照")
        self.h = int(self.chin - y.min())
        self.long_hair = y.max() > self.chin + 0.13 * self.h
        jaw = x[
            (y >= self.chin - 9) & (y <= self.chin) & (abs(x - eyes[0]) < 0.21 * self.h)
        ]
        self.x = float(np.mean(jaw)) if len(jaw) else eyes[0]
        self.d = painted.parameters.get("distance", 0)
        self.pupils = _pupils(rgba, eyes, self.d)

        # 统一摄影棚左上方的发丝轮廓光，保持皮肤纹理。预乘后取样避免浅色背景串边。
        rows, cols = np.indices(alpha.shape, dtype=np.float32)
        rim = cv2.distanceTransform((alpha > 128).astype("uint8"), cv2.DIST_L2, 5)
        side = np.clip(0.33 + (self.x - cols + eyes[1] - rows) / self.h, 0, 1)
        fill = rgba[:, :, :3].astype("float32")
        feather = np.exp(-rim / (0.022 * self.h)) * side * (1 - fill[:, :, 0] / 300)
        fill += feather[:, :, None] * np.float32([202, 149, 75])
        fill += (side[:, :, None] - 0.35) * np.float32([17, 11, 3])
        self.ink = rgba.copy()
        self.ink[:, :, :3] = np.rint(
            np.clip(fill, 0, 255) * (alpha[:, :, None] / 255)
        ).astype("uint8")
        hull = cv2.convexHull(np.column_stack((x, y)).astype("float32"))[:, 0]
        self.u, self.v = ((hull - (self.x, self.chin)) / self.h).T

    def place(self, spec, target, height, size):
        """由新刊姿态决定朝向，肩颈锚点、手势和车门接触坐标不随肖像改变。"""
        yaw, pitch = map(math.radians, spec["turn"])
        roll = math.radians(spec["roll"])
        dx, dy = math.sin(yaw) * 1.08, math.sin(pitch) * 0.91
        c, s = math.cos(roll), math.sin(roll)
        # 映射颏点附近的转轴。约束外沿，避免倾斜后发髻被画框裁掉。
        u, v = self.u, self.v
        z = _relief(u, v) - 0.12
        a, b = u + dx * z, v + dy * z
        left, top = target
        width, bound = size
        xx, yy = a * c - b * s, a * s + b * c
        sy = min(height, (top - 2) / -yy.min())
        sx = min(sy * 1.025, (left - 2) / -xx.min(), (width - left - 2) / xx.max())

        rows, cols = np.indices(
            (min(bound, top + round(height * 0.53)), width), dtype=np.float32
        )
        xx, yy = (cols - left) / float(sx), (rows - top) / float(sy)
        a, b = xx * c + yy * s, yy * c - xx * s
        u, v = a, b
        for _ in range(4):
            z = _relief(u, v) - 0.12
            u, v = a - dx * z, b - dy * z
        if self.long_hair:
            # 原照里的长发沿真人肩线外扩。按插画人物较窄的肩距让发梢向内垂落，避开下巴。
            fall = np.clip((v + 0.16) / 0.46, 0, 1)
            fall = fall**2 * (3 - 2 * fall) * np.clip((abs(u) - 0.16) / 0.19, 0, 1)
            v = v + fall * (0.095 + 0.9 * (np.abs(u) - 0.28) ** 2)
            u = u * (1 + 0.49 * fall)
        x, y = self.x + u * self.h, self.chin + v * self.h
        for px, py in self.pupils:
            radius = ((x - px) / (0.18 * self.d)) ** 2 + (
                (y - py) / (0.124 * self.d)
            ) ** 2
            move = np.exp(-(radius**2)) * self.d
            x -= move * dx * 0.084
            y -= move * dy * 0.092
        fitted = cv2.remap(self.ink, x, y, cv2.INTER_LINEAR)
        layer = Image.new("RGBA", size)
        layer.paste(Image.fromarray(fitted, "RGBa").convert("RGBA"))
        return layer
