"""离线复测已裁去透明边缘的整人图层。只估计画面比例，不评价身份。"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from .local_portrait import DETECTOR_SHA


def _measure(bgr, model_path, height):
    zoom = height / bgr.shape[0]
    image = cv2.resize(bgr, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_AREA)
    detector = cv2.FaceDetectorYN.create(str(model_path), "", image.shape[1::-1], .65, .3, 5000)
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
    alpha = rgba[:, :, 3:] / 255.
    bgr = (rgba[:, :, 2::-1] * alpha + (1 - alpha) * 250).astype("uint8")
    primary = _measure(bgr, model_path, 640)
    secondary = _measure(bgr, model_path, 960)
    return {"percent_640": primary, "percent_960": secondary,
            "band": band(primary), "agreement": (primary is not None and secondary is not None
                                                and band(primary) == band(secondary))}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--detector", type=Path, required=True)
    parser.add_argument("layers", type=Path, nargs="+")
    args = parser.parse_args()
    for index, path in enumerate(args.layers, 1):
        with Image.open(path) as layer:
            print(json.dumps(dict(index=index, **measure(layer, args.detector))))
