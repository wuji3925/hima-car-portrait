"""按车门锚点放置整人。车辆的裁框、绘制框、角度都不可变。"""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from generation import door_contact
from . import neck_fit


def prepare(image, spec):
    # 仅裁掉透明边。整人原件保留原始 alpha，包括发丝。
    box = image.getchannel("A").point([0] * 12 + [255] * 244).getbbox()
    if not box:
        raise ValueError("缺少可见人物")
    person = image.crop(box)
    # 仅用于已登记的插画样张，人工标定的头高不适用于新自拍。
    if spec.get("measured_head"):
        person, _ = neck_fit._join(person, spec["measured_head"], .325)
    return person


def scaled(person, h):
    return person.resize((round(h * person.width / person.height), h), Image.Resampling.LANCZOS)


def left_finger(person):
    # 左伸手的开门造型，指腹在身体中段最左端，范围由这张锁定的图层决定。
    y, x = np.where(np.asarray(person.getchannel("A")) > 128)
    waist = (y > person.height * .42) & (y < person.height * .56)
    if not waist.any():
        raise ValueError("没有左侧伸手轮廓")
    finger = int(x[waist].min())
    tip = y[waist & (x == finger)]
    if np.ptp(tip) > .03 * person.height:
        raise ValueError("无法确认指尖")
    return finger, int(np.median(tip))


def at_handle(source, spec, profile, floor):
    left, top, right, bottom = profile["front_handle"]
    _, tip = left_finger(source)
    tx = round(left + .60 * (right - left))
    ty = round(top + .33 * (bottom - top))
    # 根据指尖与脚底的相对高度反算人物身高，允许自然的前后景深。
    dy = 1 - tip / source.height
    h = round(np.clip(spec["height"], (floor + 22 - ty) / dy, (floor + 75 - ty) / dy))
    person = scaled(source, h)
    fx, fy = left_finger(person)
    pos = (tx - fx, ty - fy)
    mask = Image.new("L", (right - left, bottom - top))
    mask.paste(person.getchannel("A"), (pos[0] - left, pos[1] - top))
    visible = 1 - float((np.asarray(mask) >= 128).mean())
    if not .45 <= visible < .99 or not 555 <= h <= 708:
        raise ValueError(f"指尖接触或身高异常 {visible:.2f} / {h}")
    return person, pos, {"finger": [tx, ty], "handle": [left, top, right, bottom],
                         "handle_visible": round(visible, 4)}


def fit(source, spec, profile, size):
    w, h = size
    floor = sum(profile["frame"][1::2])
    if spec.get("contact") == "front_handle":
        person, (x, y), note = at_handle(source, spec, profile, floor)
    else:
        person = scaled(source, spec["height"])
        near, far = profile["rear_panel"]
        handle = sum(profile["front_handle"][::2]) / 2
        hip = door_contact._hip_x(person)
        # 0 为前门把手中点，1 为后门中点。蹲姿向前，裙摆和背包适当让出后轮。
        aim = round(handle + spec["depth"] * ((near + far) / 2 - handle))
        x = max(round(w * .525), min(w - person.width - 32, aim - hip))
        y = floor + spec["step"] - person.height
        if spec.get("contact") == "rear_panel" and not near <= x + hip <= far:
            raise ValueError("髋部偏离后门")
        note = {"hip_x": x + hip, "panel": [near, far]}
    if (x < w * .50 or x + person.width > w - 16 or y < .05 * h or
            not 12 <= y + person.height - floor <= 80):
        raise ValueError("人物偏离地面、车头保护区或画幅")
    note.update(xy=[x, y], size=list(person.size), foot=y + person.height)
    return person, (x, y), note


def vehicle_shade(size, car, origin, lock):
    """固定底影先于车层。只在低于车锁阈值的透明背景留影，避免底边出现亮点。"""
    canvas = Image.new("RGBA", size)
    door_contact._preview_car_shadow(canvas, car, origin)
    x, y = origin
    w, h = car.size
    f = y + h
    blur = Image.new("L", size)
    draw = ImageDraw.Draw(blur)
    draw.polygon([(x + int(.05*w), f - 60), (x + int(.12*w), f - 9),
                  (x + int(.43*w), f + 9), (x + int(.97*w), f - 29),
                  (x + w, f - 73), (x + int(.72*w), f - 119)], fill=92)
    shade = Image.new("RGBA", size, (33, 30, 50))
    shade.putalpha(blur.filter(ImageFilter.GaussianBlur(15)))
    canvas.alpha_composite(shade)
    covered = car.getchannel("A").point([0] * lock + [255] * (256 - lock))
    canvas.paste((0, 0, 0, 0), origin, covered)
    return canvas


def back_sole(person):
    """低蹲时远侧鞋底有时高于常规的 6% 检测带。仅为明确分离的第二只鞋补接触影。"""
    h = person.height
    alpha = np.asarray(person.getchannel("A")) > 128
    xs = np.flatnonzero(alpha[-round(0.12 * h):].any(axis=0))
    groups = [g for g in np.split(xs, np.where(np.diff(xs) > 0.02 * h)[0] + 1)
              if len(g) >= 0.055 * h]
    if len(groups) != 2:
        return None
    for group in groups:
        base = h - np.argmax(alpha[::-1, group], axis=0)
        line = int(base.max())
        if not round(0.06 * h) <= h - line <= 0.105 * h:
            continue
        points = group[base >= line - 0.014 * h]
        if 0.055 * h <= np.ptp(points) <= 0.27 * h:
            return int(points[0]), int(points[-1]), line
    return None


def foot_shade(size, car, origin, person, pose, *, recessed=None):
    """人物的影子只落在车层之外，包括透明边缘。"""
    canvas = Image.new("RGBA", size)
    door_contact.draw_ground(canvas, car, origin, person, pose, include_car=False)
    x, y = origin
    w, h = car.size
    blur = Image.new("L", size)
    draw = ImageDraw.Draw(blur)
    px, py = pose
    a = np.asarray(person.getchannel("A"))
    sole = np.where(a[-round(person.height * .033):] > 128)[1]
    stop = py + person.height
    draw.ellipse((px + int(sole.min()) - 14, stop - 31, px + int(sole.max()) + 99, stop + 6), fill=88)
    if recessed:
        left, right, row = recessed
        baseline = py + row
        support = Image.new("L", size)
        ImageDraw.Draw(support).ellipse(
            (px + left - 3, baseline - 5, px + right + 3, baseline + 3), fill=146)
        edge = support.filter(ImageFilter.GaussianBlur(max(1, person.height * 0.005)))
        # 切除车身及羽化区。车辆遮罩外才允许新增脚底接触影。
        edge.paste(0, (x, y, x + w, y + h), car.getchannel("A").point([0] + [255]*255))
        ground = Image.new("RGBA", size, (29, 19, 25))
        ground.putalpha(edge)
        canvas.alpha_composite(ground)
        draw.ellipse((px + left - 12, baseline - 19, px + right + 40, baseline + 7), fill=75)
    mask = blur.filter(ImageFilter.GaussianBlur(15))
    mask.paste(0, (x, y, x + w, y + h), car.getchannel("A").point([0] + [255]*255))
    shadow = Image.new("RGBA", size, (33, 30, 50))
    shadow.putalpha(mask)
    canvas.alpha_composite(shadow)
    return canvas
