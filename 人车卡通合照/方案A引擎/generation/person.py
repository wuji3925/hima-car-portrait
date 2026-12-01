"""用母图控制全身造型，照片控制身份，生成后等比定位。"""
from __future__ import annotations

import json

import cv2
import numpy as np
from PIL import Image

import compose
from .paths import GENERATION


def specs():
    return json.loads((GENERATION / "person_specs.json").read_text(encoding="utf-8"))


def template(manifest, look_id):
    look = manifest["looks"][look_id]
    if look["分层模式"] == "combined":
        return compose._build_person(manifest, look_id, None)
    canvas = Image.new("RGBA", tuple(manifest["canvas"]))
    fit = look["适配"]["stelato-g9"]
    compose._paste_separate_person(canvas, manifest, look_id, fit, None)
    return canvas.crop(canvas.getchannel("A").getbbox())


def foot_center(image):
    a = np.asarray(image.getchannel("A"))
    rows, cols = np.where(a > 128)
    if not len(rows):
        raise ValueError("人物透明图层为空")
    return float(np.median(cols[rows > rows.max() - max(2, image.height * .055)]))


def place_person(path, manifest, look_id, model_id):
    fit = manifest["looks"][look_id]["适配"][model_id]
    target = Image.new("RGBA", tuple(manifest["canvas"]))
    if fit["rect_schema"] == "separate":
        compose._paste_separate_person(target, manifest, look_id, fit, None)
    else:
        source = template(manifest, look_id)
        x, y, w, h = fit["人物矩形"]
        target.alpha_composite(source.resize((w, h), Image.Resampling.LANCZOS), (x, y))
    bbox = target.getchannel("A").getbbox()
    full = Image.open(path).convert("RGBA")
    full = full.crop(full.getchannel("A").getbbox())
    height = bbox[3] - bbox[1]
    width = round(height * full.width / full.height)
    full = full.resize((width, height), Image.Resampling.LANCZOS)
    left = round(foot_center(target) - foot_center(full))
    if left < 0 or left + width > target.width:
        raise ValueError("人物姿势超出画幅，请重新生成")
    return full, (left, bbox[1])


def segment(image, *, crop=True):
    rgb = np.array(image.convert("RGB"))
    value = rgb.min(axis=2)
    mask = np.full(value.shape, cv2.GC_PR_FGD, np.uint8)
    mask[value > 235] = cv2.GC_PR_BGD
    mask[value > 251] = cv2.GC_BGD
    mask[value < 135] = cv2.GC_FGD
    mask[:3] = cv2.GC_BGD
    mask[-3:] = cv2.GC_BGD
    mask[:, :3] = cv2.GC_BGD
    mask[:, -3:] = cv2.GC_BGD
    cv2.grabCut(rgb, mask, None, np.zeros((1, 65)), np.zeros((1, 65)),
                5, cv2.GC_INIT_WITH_MASK)
    foreground = np.uint8((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(foreground)
    if count < 2:
        raise ValueError("人物未能从背景分离，请再试一次")
    alpha = np.uint8(labels == 1 + np.argmax(stats[1:, 4])) * 255
    image = image.convert("RGBA")
    image.putalpha(Image.fromarray(cv2.GaussianBlur(alpha, (3, 3), .65)))
    box = image.getchannel("A").getbbox()
    if not box or box[3] - box[1] < image.height * .5:
        raise ValueError("人物不完整，请重新生成")
    return image.crop(box) if crop else image
