"""离线站位试验。只移动整人层，脚底接触影在车辆之前绘制。"""

from __future__ import annotations

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from .person import place_person

VERSION = "door-contact-v1"


def fingertip(person: Image.Image) -> tuple[int, int]:
    """F1 伸向画面右侧的手。只接受能从上身轮廓中分离的窄指尖。"""
    alpha = np.asarray(person.getchannel("A")) > 128
    h, w = alpha.shape
    y, x = np.where(alpha)
    reach = (y >= 0.36 * h) & (y <= 0.64 * h)
    chest = (y >= 0.32 * h) & (y <= 0.385 * h)
    if not reach.any() or not chest.any() or h < 180:
        raise ValueError("无法定位上身与手部")
    end = int(x[reach].max())
    tip = reach & (x >= end - max(2, round(0.005 * h)))
    row = round(float(np.median(y[tip])))
    if (
        end < 0.88 * w
        or end - x[chest].max() < 0.10 * h
        or not 0.39 * h <= row <= 0.61 * h
        or np.ptp(y[tip]) > 0.036 * h
    ):
        raise ValueError("没有可确认的 F1 伸手轮廓")
    # 从手指沿手臂回到躯干。拒绝游离噪点或孤立的窄饰物。
    strip = alpha[round(0.32 * h) : round(0.67 * h), end - round(0.14 * h) : end + 1]
    if not strip.size:
        raise ValueError("伸手轮廓过窄")
    _, components = cv2.connectedComponents(strip.astype("uint8"))
    at_tip = np.unique(components[:, -1])
    if len(at_tip[at_tip > 0]) != 1 or (components[:, 0] == at_tip.max()).sum() < 0.024 * h:
        raise ValueError("手部与衣袖不连贯")
    # 返回真实指尖像素。透明羽化可能令最后一列相对中位线偏移一两个像素。
    rows = y[reach & (x == end)]
    return end, int(rows[np.argmin(np.abs(rows - row))])


def _hip_x(person):
    a = np.asarray(person.getchannel("A"))
    xs = np.where(a[round(0.57 * len(a)) : round(0.63 * len(a))] > 128)[1]
    if not xs.size:
        raise ValueError("无法定位人物髋部")
    return round(float(np.median(xs)))


def _scaled(path, look_id, profile, size, height=None):
    """从原始整人图层一次等比采样。无 V4 站位时按手脚相对距离估算预览尺寸。"""
    with Image.open(path) as image:
        source = image.convert("RGBA")
    if not source.getchannel("A").getbbox():
        raise ValueError("人物透明图层为空")
    source = source.crop(source.getchannel("A").getbbox())
    h = size[1]
    if height is None and look_id == "F1":
        _, ty = fingertip(source)
        y1, y2 = profile["front_handle"][1::2]
        floor = sum(profile["frame"][1::2])
        height = (floor + 0.05 * h - (y1 + y2) / 2) / (1 - ty / source.height)
        height = round(float(np.clip(height, 0.64 * h, 0.75 * h)))
    elif height is None:
        height = round(0.638 * h)
    width = round(height * source.width / source.height)
    if width > size[0]:
        raise ValueError("人物姿势超出画幅")
    return source.resize((width, height), Image.Resampling.LANCZOS)


def checked_profile(manifest, model_id, variant):
    """站位与母版一一对应，校验后供整人试用和离线选片复用。"""
    data = manifest.get("door_contact", {})
    profile = data.get("anchors", {}).get(model_id)
    if (
        not profile
        or data.get("version") != VERSION
        or data["canvas"] != manifest["canvas"]
        or variant["draw_xywh"] != profile["frame"]
        or variant["source_box"] != profile["crop"]
    ):
        raise ValueError("缺少已标定的车门位置或车辆坐标发生变化")
    cx, cy, cw, ch = profile["frame"]
    floor = cy + ch
    left, upper, right, lower = profile["front_handle"]
    near, far = profile["rear_panel"]
    if not (
        cx < left < right <= near < far < profile["rear_hub_x"] < cx + cw and cy < upper < lower < floor
    ):
        raise ValueError("车门标注不在有效范围")
    return profile


def place(path, manifest, look_id, model_id, variant):
    """沿用已定站位的等高人物。F1 平移到前门把手，M3 维持后门轻倚。"""
    if look_id not in ("F1", "M3"):
        raise ValueError("缺少已标定的车门位置或车辆坐标发生变化")
    profile = checked_profile(manifest, model_id, variant)
    w, h = manifest["canvas"]
    cx, cy, cw, ch = profile["frame"]
    floor = cy + ch
    left, upper, right, lower = profile["front_handle"]
    near, far = profile["rear_panel"]
    v4 = model_id in manifest["looks"][look_id]["适配"]
    report = {"version": VERSION, "v4": v4, "preview_only": not (v4 and variant["accepted"])}
    if v4:
        person, origin = place_person(path, manifest, look_id, model_id)
        x, y = origin
        report["original_xy"] = list(origin)
    else:
        person = _scaled(path, look_id, profile, (w, h))
    if look_id == "F1":
        fx, fy = fingertip(person)
        # 搭在横杆上半部，右侧留出抓握余量。连体把手的标定框仅取前门侧。
        tx = round(left + 0.53 * (right - left))
        ty = round(upper + 0.32 * (lower - upper))
        # 手抬得高时，平移到较低的门把可能把鞋推出落地区。只允许小幅整人等比调整。
        dy = person.height - fy
        if not 0.012 * h <= ty + dy - floor <= 0.095 * h:
            feet = np.clip(ty + dy, floor + 0.02 * h, floor + 0.088 * h)
            factor = (feet - ty) / dy
            if abs(factor - 1) > 0.10:
                raise ValueError("触车需要过大缩放，需人工复核")
            report["original_height"] = person.height
            person = _scaled(path, look_id, profile, (w, h), round(factor * person.height))
            fx, fy = fingertip(person)
        x, y = tx - fx, ty - fy
        mask = Image.new("L", (right - left, lower - upper))
        mask.paste(person.getchannel("A"), (x - left, y - upper))
        grip = np.asarray(mask) >= 128
        visible = 1 - float(grip.mean())
        if not 0.45 <= visible < 1:
            raise ValueError("前门把手接触或可见性异常")
        report.update(handle=[left, upper, right, lower], finger=[tx, ty], visible=round(visible, 4))
    else:
        hip = _hip_x(person)
        if not v4:
            # 交叉的鞋尖会偏向后轮，窄门车型在后门内向前让出轮毂。
            belt = np.asarray(person.getchannel("A"))[round(0.69 * person.height) :] > 128
            if not belt.any():
                raise ValueError("无法定位鞋尖")
            safe = profile["rear_hub_x"] - round(0.01 * w) - int(np.where(belt)[1].max())
            x = min(round((near + far) / 2) - hip, safe)
            y = floor + round(0.023 * h) - person.height
        if not near <= x + hip <= far:
            raise ValueError("髋部未落在后门支撑区域")
        report.update(hip_x=x + hip, rear_panel=[near, far])
    bottom = y + person.height
    if (
        x < 0
        or x + person.width > w
        or y < 0.05 * h
        or bottom > 0.91 * h
        or not 0.012 * h <= bottom - floor <= 0.095 * h
    ):
        raise ValueError("触车后站位超出画幅或鞋底偏离地面，需人工复核")
    report.update(xy=[x, y], size=list(person.size), foot_y=bottom)
    return person, (x, y), report


def draw_ground(canvas, car, origin, person, position, *, include_car):
    """接地影只落在地面，车层的羽化边缘也不透入新影子。"""
    shade = Image.new("RGBA", canvas.size)
    if include_car:
        _preview_car_shadow(shade, car, origin)
    _ground_contact(shade, person, position)
    occupied = car.getchannel("A").point([0] + [255] * 255)
    shade.paste((0, 0, 0, 0), origin, occupied)
    canvas.alpha_composite(shade)


def _ground_contact(canvas, person, position):
    """只在着地鞋底下绘制软影。分开处理迈步的双脚和交叉站姿的承重脚。"""
    x, y = position
    h = person.height
    alpha = np.asarray(person.getchannel("A")) > 128
    cols = np.flatnonzero(alpha[-round(0.06 * h) :].any(axis=0))
    if not cols.size:
        raise ValueError("无法定位鞋底")
    shadow = Image.new("L", canvas.size)
    pen = ImageDraw.Draw(shadow)
    for part in np.split(cols, np.where(np.diff(cols) > 0.025 * h)[0] + 1):
        if len(part) < 0.04 * h:
            continue
        base = h - np.argmax(alpha[::-1, part], axis=0)
        sole = part[base >= base.max() - 0.014 * h]
        line = int(y + base.max())
        mid = x + (int(sole[0]) + int(sole[-1])) / 2
        radius = max(0.04 * h, 0.60 * (sole[-1] - sole[0]))
        pen.ellipse((mid - radius, line - 0.009 * h, mid + radius, line + 0.005 * h), fill=156)
    if not shadow.getbbox():
        raise ValueError("鞋底接触面积不足")
    core = shadow.filter(ImageFilter.GaussianBlur(0.003 * h))
    soft = shadow.filter(ImageFilter.GaussianBlur(0.014 * h))
    combined = np.clip(np.asarray(core, dtype=float) + 1.7 * np.asarray(soft), 0, 190)
    layer = Image.new("RGBA", canvas.size, (29, 19, 25, 0))
    layer.putalpha(Image.fromarray(combined.astype("uint8")))
    canvas.alpha_composite(layer)


def _preview_car_shadow(canvas, car, position):
    """没有 V4 落影的车型，在车层下方按轮胎最低点铺设接地影。"""
    x, y = position
    w, h = car.size
    alpha = np.asarray(car.getchannel("A")) > 128
    edge = np.where(alpha.any(axis=0), h - np.argmax(alpha[::-1], axis=0), 0)
    points = []
    for left, right in ((0.03, 0.26), (0.28, 0.62), (0.78, 0.985)):
        a, b = round(w * left), round(w * right)
        height = int(edge[a:b].max())
        if height < 0.80 * h:
            raise ValueError("无法确定轮胎落点")
        mid = int(np.median(np.flatnonzero(edge[a:b] >= height - 0.008 * h)))
        points.append((x + a + mid, y + height))
    soft = Image.new("L", canvas.size)
    draw = ImageDraw.Draw(soft)
    front, middle, rear = points
    draw.polygon(
        [
            (front[0] - 0.07 * w, front[1] - 0.025 * w),
            (middle[0], middle[1]),
            (rear[0] + 0.055 * w, rear[1]),
            (rear[0] - 0.01 * w, rear[1] - 0.078 * w),
            (front[0], front[1] - 0.068 * w),
        ],
        fill=102,
    )
    for px, py in points:
        draw.ellipse((px - 0.09 * w, py - 0.014 * w, px + 0.09 * w, py + 0.013 * w), fill=122)
    sharp = Image.new("L", canvas.size)
    for px, py in points:
        ImageDraw.Draw(sharp).ellipse(
            (px - 0.055 * w, py - 0.006 * w, px + 0.055 * w, py + 0.004 * w), fill=140
        )
    layer = Image.new("RGBA", canvas.size, (21, 18, 24, 0))
    layer.putalpha(
        Image.fromarray(
            np.maximum(
                np.asarray(soft.filter(ImageFilter.GaussianBlur(0.012 * w))),
                np.asarray(sharp.filter(ImageFilter.GaussianBlur(0.002 * w))),
            )
        )
    )
    canvas.alpha_composite(layer)
