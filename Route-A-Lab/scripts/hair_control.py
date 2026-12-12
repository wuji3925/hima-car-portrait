"""Offline dark-hair study. The checked ROI and threshold are sample-specific."""

import argparse
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps


def extract(photo, box, limit):
    x, y, r, b = box
    if not (0 <= x < r <= photo.width and 0 <= y < b <= photo.height):
        raise ValueError("局部框超出输入")
    crop = photo.crop(box)
    rgb = np.asarray(crop)
    dark = (rgb.max(axis=2) < limit).astype("uint8")
    _, labels, stats, _ = cv2.connectedComponentsWithStats(dark)
    if len(stats) < 2:
        raise ValueError("没有候选")
    main = 1 + stats[1:, cv2.CC_STAT_AREA].argmax()
    if stats[main, cv2.CC_STAT_AREA] < dark.size * 0.05:
        raise ValueError("区域太小，需复核")
    mask = (labels == main).astype("uint8") * 255
    if mask[0].any() or mask[:, 0].any() or mask[:, -1].any():
        raise ValueError("检查是否切到发顶或两侧")
    outline = np.full_like(rgb, 255)
    edges = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]
    cv2.drawContours(outline, edges, -1, (28, 54, 55), 2)
    # Lower boundary in each column, only over the central forehead.
    center = np.where(mask.any(axis=0))[0]
    left, right = np.quantile(center, [0.18, 0.82]).astype(int)
    line = np.full_like(rgb, 255)
    points = [(x, np.flatnonzero(mask[:, x])[-1]) for x in range(left, right) if mask[:, x].any()]
    cv2.polylines(line, [np.int32(points)], False, (36, 82, 92), 3)
    return {
        "R1": crop,
        "mask": Image.fromarray(mask),
        "outline": Image.fromarray(outline),
        "hairline": Image.fromarray(line),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("photo", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--box", type=int, nargs=4, required=True)
    parser.add_argument("--limit", type=int, required=True)
    args = parser.parse_args()
    with Image.open(args.photo) as im:
        photo = ImageOps.exif_transpose(im).convert("RGB")
    images = extract(photo, args.box, args.limit)
    args.out.mkdir(mode=0o700, exist_ok=False)
    for name, im in images.items():
        im.info.clear()
        im.save(args.out / (name + ".png"))
