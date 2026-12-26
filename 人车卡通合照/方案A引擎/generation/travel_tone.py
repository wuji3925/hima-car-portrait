"""按自拍的明暗为 T03 手部校色。只在绘制前处理虚构的衣装图，不修改回图中的人体。"""

import io
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

AREAS = json.loads(Path(__file__).with_suffix(".json").read_text(encoding="utf-8"))


def palette(photo, detector):
    # 两颊中间调，仅用于消除参考之间的色差，不保存读数或做人群判断。
    rgb = np.asarray(Image.open(io.BytesIO(photo)).convert("RGB"))
    model = cv2.FaceDetectorYN.create(str(detector), "", rgb.shape[1::-1], 0.75, 0.3, 5000)
    _, faces = model.detect(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
    if faces is None or len(faces) != 1:
        return None
    x, y, w, h = faces[0][:4]
    patches = [
        rgb[int(y + 0.46 * h) : int(y + 0.62 * h), int(x + l * w) : int(x + (l + 0.14) * w)]
        for l in (0.17, 0.69)
    ]
    if any(p.size < 30 for p in patches):
        return None
    sample = np.concatenate(patches, axis=1).reshape(-1, 3)
    mid = np.percentile(sample, 42, axis=0)
    # 衣装参考自带暖侧光。只在差异明显时校色，保留亮暗渐变。
    scale = np.clip(mid / np.array([229.0, 168.0, 128.0]), 0.40, 1.08)
    scale = 0.53 * scale + 0.47 * np.mean(scale)
    if np.mean(scale) > 0.80 or np.max(mid) < 60:
        return None
    return np.clip(scale**1.4, 0.43, 1.0)


def adapt(plate, look, gains):
    if gains is None or not AREAS["areas"][look]:
        return plate
    size = AREAS["size"]
    if plate.size != (size[0] * 3, size[1] * 3):
        raise ValueError("参考校色尺寸不符")
    region = Image.new("L", plate.size)
    for area in AREAS["areas"][look]:
        ImageDraw.Draw(region).polygon([c * 3 for c in area], 255)
    hsv = cv2.cvtColor(np.asarray(plate), cv2.COLOR_RGB2HSV)
    color = cv2.inRange(hsv, (0, 24, 76), (20, 176, 255))
    alpha = Image.fromarray(cv2.bitwise_and(np.asarray(region), color)).filter(
        ImageFilter.GaussianBlur(2.0)
    )
    lut = np.clip(np.rint(gains[:, None] * np.arange(256)), 0, 255).astype("uint8").flatten().tolist()
    corrected = Image.composite(plate.point(lut), plate, alpha)
    return corrected
