"""核验车型×新姿势、全部车色、经典空景。抽组实际合成，不宣称逐张人工审美。"""
from __future__ import annotations

import csv

import numpy as np
from PIL import Image

import build_manifest as mf


def source_reference(book, key, variant):
    # 独立回读原车层，直接按真值包几何等比采样。无人物、地影、题签。
    x, y, w, h = variant["draw_xywh"]
    with Image.open(mf.resolve(variant["layer"])) as im:
        raw = im.convert("RGBA").crop(variant["source_box"])
    if abs(raw.width * h / raw.height - w) > 2:
        raise ValueError("车辆裁框比例异常")
    vehicle = raw.resize((w, h), Image.Resampling.LANCZOS)
    canvas = book.scene(key)[0].copy()
    canvas.alpha_composite(vehicle, (x, y))
    mask = Image.new("L", book.size)
    mask.paste(vehicle.getchannel("A"), (x, y))
    return np.asarray(canvas)[:, :, :3], np.asarray(mask)


def check(book, key, look, mid, color, signed):
    result = book.render(key, look, mid, color, signed=signed)
    check = book.verify(result)["measurements"]
    variant = book.models[mid]["variants"][color]
    reference, alpha = source_reference(book, key, variant)
    if not np.array_equal(alpha, result.car_alpha):
        raise ValueError("整车轮廓或位置偏移")
    lock = book.manifest["rules"]["car_lock"]["alpha_threshold"]
    car = alpha >= lock
    if np.any(car & np.any(result.ref_rgb != reference, axis=-1)):
        raise ValueError("原始车辆锁定区变化")
    solo = book.render(key, None, mid, color, signed=signed)
    book.verify(solo)
    visible = (alpha > 0) & (result.overlay_alpha == 0)
    changed = np.any(np.asarray(solo.image) != np.asarray(result.image), axis=-1)
    if (visible & changed).any():
        raise ValueError("人物切换前后，可见车身发生变化")
    return dict(scene=key, model=mid, color=color, look=look, signed=int(signed),
                accepted=int(variant["accepted"]), master=variant["layer"]["sha256"],
                solo_visible=int(visible.sum()), solo_changed=int((visible & changed).sum()),
                **{k: check[k] for k in ("locked_pixels", "overlay_ratio", "mismatched_pixels")},
                handle_visible=result.combo["blocking"].get("handle_visible", ""))


def sweep(book, folder):
    results = []
    for mid, model in book.models.items():
        colors = list(model["variants"])
        used = set()
        for j, scene in enumerate(book.index["scenes"].values()):
            preset = scene["hero"]
            if mid == preset["model"]:
                a, b = j % len(colors), colors.index(preset["color"])
                colors[a], colors[b] = colors[b], colors[a]
        for j, (key, scene) in enumerate(book.index["scenes"].items()):
            preset = scene["hero"]
            color = colors[j % len(colors)]
            used.add(color)
            results.append(check(book, key, preset["look"], mid, color, signed=True))
        if used != set(colors):
            raise ValueError("有车色没有实际检查")
        print("verify", mid, len(results), flush=True)
    looks = list(book.looks)
    for i, key in enumerate(book.index["archive"]):
        mid = list(book.models)[i]
        results.append(check(book, key, looks[i], mid, next(iter(book.models[mid]["variants"])), signed=False))
    with (folder / "车辆逐像素复核.csv").open("w", newline="", encoding="utf-8-sig") as dst:
        writer = csv.DictWriter(dst, fieldnames=list(results[0]))
        writer.writeheader()
        writer.writerows(results)
    print("PASS", len(results), "max cover", max(row["overlay_ratio"] for row in results))
