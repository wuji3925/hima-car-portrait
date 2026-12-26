"""将绘制好的肖像与每套造型连同颈肩再画一遍。写回范围只限人物内部。"""

import cv2
import numpy as np
from PIL import Image

from .personal import PADDING, fittings, uniform


def _align(image, painting):
    # 低强度重绘仍可能改变眼镜、下颌和衣领位置。以第一遍的轮廓为准，限制位移。
    source = np.asarray(image)
    result = np.asarray(painting)
    gray = cv2.cvtColor(source, cv2.COLOR_RGB2GRAY)
    other = cv2.cvtColor(result, cv2.COLOR_RGB2GRAY)
    offsets = cv2.calcOpticalFlowFarneback(gray, other, None, 0.5, 3, 21, 4, 5, 1.1, 0)
    rows, cols = np.indices(gray.shape, dtype=np.float32)
    moves = cv2.GaussianBlur(np.clip(offsets, -12, 12), (0, 0), 2.0)
    aligned = cv2.remap(
        result, cols + moves[:, :, 0], rows + moves[:, :, 1], cv2.INTER_CUBIC
    )
    # 保留首遍肤色、发色和光线，减轻模型额外添加的装饰或夸张腮红。
    delta = aligned.astype("float32") - source
    strength = np.clip(1.5 - np.max(abs(delta), axis=2) / 88, 0, 1)
    strength = cv2.GaussianBlur(strength, (0, 0), 1.3)
    balanced = delta - 0.36 * cv2.GaussianBlur(delta, (0, 0), 9)
    pixels = np.clip(source + 0.84 * strength[:, :, None] * balanced, 0, 255)
    return Image.fromarray(np.rint(pixels).astype("uint8"))


def finish(book, look, layer, render):
    spec = fittings()[look]
    _, hand, scale = uniform(book, look)
    h = spec["height"] * scale
    x, y = spec["chin"][0] * scale + PADDING, spec["chin"][1] * scale
    side = round(h * 1.88)
    left = round(x - side / 2)
    top = -25
    region = layer.crop((left, top, left + side, top + side))
    frame = Image.new("RGB", region.size, "#e5ddcc")
    frame.paste(region, mask=region.getchannel("A"))
    image = frame.resize((384, 384), Image.Resampling.LANCZOS)
    result = render(image)
    if result.size != image.size or result.mode != "RGB":
        raise ValueError("肖像精绘画幅不符")
    painted = _align(image, result).resize(region.size, Image.Resampling.LANCZOS)
    patch = Image.new("RGBA", layer.size)
    patch.paste(painted, (left, top))

    # 不改半透明边缘、前景手臂和领口以下。下颌处保留成对的投影和肤色过渡。
    alpha = np.asarray(layer.getchannel("A"))
    inside = cv2.distanceTransform((alpha >= 245).astype("uint8"), cv2.DIST_L2, 5)
    v, u = np.ogrid[: layer.height, : layer.width]
    extent = np.clip((y + h * 0.21 - v) / (h * 0.18), 0, 1)
    bounds = np.clip((0.72 * h - np.abs(u - x)) / (0.12 * h), 0, 1)
    weight = extent * bounds * np.clip((inside - 1) / 4, 0, 1)
    # 眼神已在摆姿时确定。保留瞳孔高光、镜框和眉眼的个人特征，避免二次描画引入斜视。
    vertical = (v - y) / h - np.tan(np.deg2rad(spec["roll"])) * (u - x) / h
    eyes = np.exp(-(((vertical + 0.48) / 0.14) ** 4 + ((u - x) / (h * 0.36)) ** 6))
    smile = np.exp(-(((vertical + 0.19) / 0.087) ** 4 + ((u - x) / (h * 0.205)) ** 4))
    weight *= (1 - 0.84 * eyes) * (1 - 0.33 * smile)
    if hand is not None:
        blocked = cv2.dilate(
            np.asarray(hand.getchannel("A")), np.ones((5, 5), np.uint8)
        )
        weight[:, PADDING:-PADDING] *= 1 - blocked / 255
    patch.putalpha(layer.getchannel("A"))
    return Image.composite(
        patch, layer, Image.fromarray(np.rint(weight * 255).astype("uint8"))
    )
