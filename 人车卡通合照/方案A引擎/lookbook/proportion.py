"""#17 双尺度复核与 neck-fit-v3，用于去除透明留边的火山整人层。"""

from hashlib import sha256
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from generation.travel_person import DETECTOR_SHA

from .neck_fit import _join

VERSION = "neck-fit-v3"


def _measure(bgr, model_path, height):
    zoom = height / bgr.shape[0]
    image = cv2.resize(bgr, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_AREA)
    detector = cv2.FaceDetectorYN.create(str(model_path), "", image.shape[1::-1], 0.65, 0.3, 5000)
    _, faces = detector.detect(image)
    if faces is None or len(faces) != 1:
        return None
    face = faces[0]
    # 沿用 12 月 19 日的口径。检测框下缘近似下巴位置，不能直接理解为解剖尺寸。
    bottom = float(face[1] + face[3])
    if not 0 < bottom < height:
        return None
    return round(100 * bottom / height, 2)


def band(value):
    if value is None:
        return "unmeasured"
    if value < 30:
        return "small"
    return "large" if value > 34 else "in_range"


def measure(layer: Image.Image, model_path: Path):
    if sha256(model_path.read_bytes()).hexdigest() != DETECTOR_SHA:
        raise ValueError("单脸检测器版本不符")
    if layer.mode != "RGBA" or layer.getchannel("A").getextrema() != (0, 255):
        raise ValueError("需要有透明背景的整人图层")
    rgba = np.asarray(layer.crop(layer.getchannel("A").getbbox()))
    alpha = rgba[:, :, 3:] / 255.0
    bgr = (rgba[:, :, 2::-1] * alpha + (1 - alpha) * 250).astype("uint8")
    primary = _measure(bgr, model_path, 640)
    secondary = _measure(bgr, model_path, 960)
    return {
        "percent_640": primary,
        "percent_960": secondary,
        "band": band(primary),
        "agreement": (primary is not None and secondary is not None and band(primary) == band(secondary)),
    }


def _reliable(reading):
    low, high = reading["percent_640"], reading["percent_960"]
    return low is not None and high is not None and abs(low - high) <= 2


def fit_person(layer, detector_path):
    before = measure(layer, detector_path)
    if not _reliable(before):
        raise ValueError("两档头部测量无法确认")
    report = dict(version=VERSION, before=before, review="待复核")
    if before["agreement"] and before["band"] == "in_range":
        return layer.copy(), dict(report, after=before, adjusted=False)
    source = layer.crop(layer.getchannel("A").getbbox())
    height = round(source.height * before["percent_640"] / 100)
    target = 0.32
    for _ in range(3):
        result, geometry = _join(source, height, target)
        after = measure(result, detector_path)
        if not _reliable(after):
            break
        if after["agreement"] and after["band"] == "in_range":
            return result, dict(report, after=after, adjusted=True, **geometry)
        # 只从原始图层重新计算几何，不重复重采样，也不重试模型。
        target += 0.32 - (after["percent_640"] + after["percent_960"]) / 200
    raise ValueError("头身比例复核未通过")
