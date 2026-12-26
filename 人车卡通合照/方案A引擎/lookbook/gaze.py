"""沿用 F1 的轻微视线引导。F11 在镜像坐标下调用。只处理已缩放的透明人物副本，无法确认双眼时整对保留。"""
from hashlib import sha256
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from generation.travel_person import DETECTOR_SHA


def _landmarks(person, detector):
    if sha256(detector.read_bytes()).hexdigest() != DETECTOR_SHA:
        raise ValueError("单脸检测器版本不符")
    rgb = Image.new("RGB", person.size, (250, 250, 250))
    rgb.paste(person, mask=person.getchannel("A"))
    scale = 640 / person.height
    bgr = cv2.resize(np.asarray(rgb)[:, :, ::-1], (round(scale * person.width), 640),
                     interpolation=cv2.INTER_AREA)
    model = cv2.FaceDetectorYN.create(str(detector), "", bgr.shape[1::-1], .65, .3, 5000)
    _, faces = model.detect(bgr)
    if faces is None or len(faces) != 1 or faces[0, -1] < .85:
        return None
    return faces[0, 4:8].reshape(2, 2) / scale


def _iris(a, point, distance):
    """找近似圆形的深色区域。细睫毛、粗镜框、大面积暗区都不能直接当成瞳孔。"""
    x, y = np.rint(point).astype(int)
    h, w = a.shape[:2]
    r = round(.32 * distance)
    if min(x, y, w - x - 1, h - y - 1) < r:
        return None
    red = a[y-r:y+r+1, x-r:x+r+1, 0]
    dark = cv2.morphologyEx(np.uint8(red < 95), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    inside = cv2.distanceTransform(np.pad(dark, 1), cv2.DIST_L2, 5)[1:-1, 1:-1]
    radius, (i, j) = cv2.minMaxLoc(inside)[1::2]
    if not (.06 * distance <= radius <= .127 * distance and
            np.hypot(i-r, j-r) <= .17 * distance):
        return None
    return (x + i - r, y + j - r)


def _lid(a, center, d):
    """按眼距归一化拟合上眼睑。平直暗线和不连续轮廓不处理。"""
    x, y = center
    offsets = np.arange(-int(.17*d), int(.17*d)+1)
    height = round(.14*d)
    dark = a[y-height:y+2, x+offsets, 0] < 115
    good = dark.any(axis=0)
    if good.mean() < .80:
        return None
    u = offsets[good] / d
    v = (dark.argmax(axis=0)[good] - height) / d
    poly = np.polyfit(u, v, 2)
    if (.5 <= poly[0] <= 3.5 and abs(poly[1]) < .48 and -.13 < poly[2] < -.04
            and np.max(np.abs(np.polyval(poly, u) - v)) < .04):
        return poly
    return None


def _fade(value, start, end):
    t = np.clip((np.abs(value) - start) / (end - start), 0, 1)
    return (1 - t)**2 * (1 + 2*t)


def _redirect(a, points, finger):
    distance = np.linalg.norm(points[1] - points[0])
    if not 36 <= distance <= .18 * len(a) or points[0, 0] >= points[1, 0]:
        return None
    eyes = [_iris(a, p, distance) for p in points]
    if None in eyes:
        return None
    centers = np.array(eyes)
    delta = centers[1] - centers[0]
    d = np.linalg.norm(delta)
    if not .88 <= d / distance <= 1.12 or abs(delta[1]) > .24*d:
        return None
    axis = delta / d
    basis = np.array([axis, [-axis[1], axis[0]]])
    tx, ty = basis @ (finger - centers.mean(axis=0))
    # 仅限 F1 朝画面右下方伸手。眼睛转动有上限，不能靠拉伸去模拟转头。
    if not (tx > d and ty > d and .4 < ty/tx < 1.8):
        return None
    dx = .074 * min(1., tx/ty * .86)
    dy = .043 * min(1., ty/tx * 1.6)
    out = a.copy()
    r = round(.43*d)
    for (x, y), factor in zip(centers, (.72, 1.04)):
        if min(x, y, a.shape[1]-1-x, a.shape[0]-1-y) < r:
            return None
        ys, xs = np.mgrid[y-r:y+r+1, x-r:x+r+1]
        if a[ys, xs, 3].min() < 250:
            return None
        poly = _lid(a, (x, y), d)
        if poly is None:
            return None

        # 逆映射原有纹理。靠鼻侧行程较短，上睑随视线下移，眼角平滑衰减。
        u, v = basis @ np.stack([xs-x, ys-y]).reshape(2, -1) / d
        vt = v - dy*(1-.32*np.tanh(v*10))*_fade(v-dy*.5, 0, .24)*_fade(u, .09, .36)
        q = np.linspace(-.5, .5, 301)
        source = np.interp(u, q+dx*factor*_fade(q, .074, .259), q)
        ut = u + (source-u)*_fade(vt-.007, .052, .132)
        lid = np.polyval(poly, np.clip(u, -.19, .19)) - axis[1]*u
        shifted = np.polyval(poly, np.clip(ut, -.19, .19)) - axis[1]*ut
        vt += (shifted-lid)*_fade(vt-lid, .01, .10)
        sx, sy = (basis.T @ np.stack([ut, vt]) * d).reshape(2, *xs.shape)
        patch = cv2.remap(a, np.float32(sx+x), np.float32(sy+y), cv2.INTER_CUBIC)
        out[ys, xs, :3] = patch[:, :, :3]
    return Image.fromarray(out)


def toward_contact(person: Image.Image, finger: tuple, detector: Path):
    points = _landmarks(person, detector)
    result = None if points is None else _redirect(np.asarray(person), points, finger)
    if result is None:
        return person, {"applied": False, "reason": "uncertain_geometry"}
    return result, {"applied": True, "reason": "toward_handle"}
