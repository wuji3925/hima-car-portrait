"""方案 A 的确定性分层合成引擎。

契约：车层从已验收母版取用，只做裁切与等比缩放，绝不进入任何生成式处理；
当前使用整人层（person_override），历史头像实验保留 head_override。合成完成后保留一份「车层刚画完」
的参考快照，供 qa.verify 逐像素比对。

图层顺序：背景 → 落影 → 车层（拍参考快照）→ 人物（头+身体+领口）→ 版式 → AI 角标
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance

import build_manifest as mf
from labeling import _font, draw_badge

STUDIO_VERSION = "studio-v1"


class MissingFitError(ValueError):
    """V4 站位索引尚未为该车型提供人物/车辆矩形。"""


class AssetTamperedError(RuntimeError):
    """素材文件与真值包登记的哈希不一致。"""


@dataclass
class ComposeResult:
    image: Image.Image
    ref_rgb: np.ndarray
    car_alpha: np.ndarray
    overlay_alpha: np.ndarray
    combo: dict
    asset_checks: list[dict]
    fault: dict | None
    title_box: tuple


def _sha256(path: Path) -> str:
    import hashlib
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _check(entry: dict, role: str) -> dict:
    p = mf.resolve(entry)
    actual = _sha256(p) if p.exists() else None
    ok = bool(entry.get("sha256")) and actual == entry["sha256"]
    return {
        "role": role,
        "path": str(p.relative_to(mf.REPO)),
        "expected": entry.get("sha256"),
        "actual": actual,
        "ok": ok,
    }


def _paste_alpha(canvas: Image.Image, layer: Image.Image, xy: tuple[int, int]) -> np.ndarray:
    """贴一层并返回它在整张画布上的 alpha 分布。"""
    mask = Image.new("L", canvas.size, 0)
    mask.paste(layer.getchannel("A"), xy)
    canvas.alpha_composite(layer, xy)
    return np.asarray(mask, dtype=np.uint8)


def vehicle_layer(variant: dict) -> tuple[Image.Image, tuple[int, int]]:
    """两条渲染路径共享同一次母版裁切与采样。调用方须先检查哈希与准入。"""
    with Image.open(mf.resolve(variant["layer"])) as original:
        car = original.convert("RGBA").crop(tuple(variant["source_box"]))
    x, y, width, height = variant["draw_xywh"]
    return car.resize((width, height), Image.Resampling.LANCZOS), (x, y)


def background_layer(scene: dict) -> Image.Image:
    """沿用原背景索引的亮度和饱和度，不对合成后的整图做调色。"""
    with Image.open(mf.resolve(scene["file"])) as source:
        bg = source.convert("RGB")
    if scene.get("brightness", 1.0) != 1.0:
        bg = ImageEnhance.Brightness(bg).enhance(scene["brightness"])
    if scene.get("saturation", 1.0) != 1.0:
        bg = ImageEnhance.Color(bg).enhance(scene["saturation"])
    return bg.convert("RGBA")


def _normalize_head(path: Path, target: tuple[int, int]) -> Image.Image:
    """把外部 AI 生成的头部归一到示例头部框：等比缩放、底部对齐、水平居中。"""
    im = Image.open(path).convert("RGBA")
    bbox = im.getchannel("A").getbbox()
    if bbox:
        im = im.crop(bbox)
    tw, th = target
    scale = min(tw / im.width, th / im.height)
    im = im.resize(
        (max(1, round(im.width * scale)), max(1, round(im.height * scale))),
        Image.Resampling.LANCZOS,
    )
    out = Image.new("RGBA", target, (0, 0, 0, 0))
    out.alpha_composite(im, ((tw - im.width) // 2, th - im.height))
    return out


def _build_person(manifest: dict, look_id: str, head_override: Path | None):
    """按 V4 的头/身/领口分层拼出 836×1516 的完整人物层。"""
    look = manifest["looks"][look_id]
    head_frame = look["示例头部原图框"]
    body_frame = look["身体原图框"]
    head_w, head_h = head_frame[2] - head_frame[0], head_frame[3] - head_frame[1]
    body_w, body_h = body_frame[2] - body_frame[0], body_frame[3] - body_frame[1]

    mother = Image.open(mf.resolve(look["人物母图"])).convert("RGBA")
    W, H = mother.size

    if head_override:
        head = Image.open(head_override).convert("RGBA")
        # head_pipeline 已按模板人脸锚点对齐并输出到目标尺寸，不要二次归一破坏对齐。
        if head.size != (head_w, head_h):
            head = _normalize_head(head, (head_w, head_h))
    else:
        head = Image.open(mf.resolve(look["示例头部"])).convert("RGBA")
        if head.size != (head_w, head_h):
            head = head.resize((head_w, head_h), Image.Resampling.LANCZOS)

    # 领口接合线以下属于身体前层：头部在该区域的像素被裁掉，衣领自然盖住颈部。
    collar_img = Image.new("L", (W, H), 0)
    pts = [tuple(p) for p in look["领口接合线"]] + [(W, H), (0, H)]
    ImageDraw.Draw(collar_img).polygon(pts, fill=255)
    collar = np.asarray(collar_img, dtype=np.float32)

    hx, hy = head_frame[0], head_frame[1]
    full_alpha = np.zeros((H, W), dtype=np.float32)
    full_alpha[hy:hy + head_h, hx:hx + head_w] = np.asarray(
        head.getchannel("A"), dtype=np.float32
    )
    masked = np.clip(full_alpha * (255.0 - collar) / 255.0, 0, 255).astype(np.uint8)
    head.putalpha(Image.fromarray(masked[hy:hy + head_h, hx:hx + head_w], "L"))

    person = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    person.alpha_composite(head, (hx, hy))
    body = Image.open(mf.resolve(look["身体"])).convert("RGBA")
    if body.size != (body_w, body_h):
        body = body.resize((body_w, body_h), Image.Resampling.LANCZOS)
    person.alpha_composite(body, (body_frame[0], body_frame[1]))
    return person


def _paste_separate_person(
    canvas: Image.Image,
    manifest: dict,
    look_id: str,
    fit: dict,
    head_override: Path | None,
) -> np.ndarray:
    """M3 这类独立头/身矩形 schema：头与身各自缩放贴到画布，身体后画以盖住颈部。"""
    look = manifest["looks"][look_id]
    hr, br = fit["示例头部矩形"], fit["身体矩形"]
    head = Image.open(mf.resolve(look["示例头部"])).convert("RGBA")
    if head_override:
        head = Image.open(head_override).convert("RGBA")
    # separate schema 的 hr 是画布上的最终头部矩形，等比缩放不改变已对齐的相对锚点。
    if head.size != (hr[2], hr[3]):
        head = head.resize((hr[2], hr[3]), Image.Resampling.LANCZOS)
    head_alpha = _paste_alpha(canvas, head, (hr[0], hr[1]))

    body = Image.open(mf.resolve(look["身体"])).convert("RGBA")
    body = body.resize((br[2], br[3]), Image.Resampling.LANCZOS)
    body_alpha = _paste_alpha(canvas, body, (br[0], br[1]))
    return np.maximum(head_alpha, body_alpha)


def _draw_title(canvas: Image.Image, model_name: str, color: str):
    font, cjk = _font(30)
    small, _ = _font(19)
    title = model_name if cjk else "HIMA"
    subtitle = f"{color} · 和心动车型，合个影" if cjk else color
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    d.rounded_rectangle((40, 38, 470, 138), radius=12, fill=(16, 22, 32, 150))
    d.text((60, 50), title, font=font, fill=(255, 255, 255, 255))
    d.text((60, 96), subtitle, font=small, fill=(226, 232, 240, 255))
    mask = np.asarray(overlay.getchannel("A"), dtype=np.uint8)
    out = Image.alpha_composite(canvas, overlay)
    return out, mask, (40, 38, 470, 138)


def compose(
    manifest: dict,
    *,
    model_id: str,
    color: str,
    look_id: str,
    background: str,
    head_override: Path | None = None,
    person_override: Path | None = None,
    allow_unreviewed: bool = False,
    inject_fault: bool = False,
    door_contact: bool = False,
    studio_detector: Path | None = None,
) -> ComposeResult:
    vehicle = manifest["vehicles"].get(model_id)
    if not vehicle:
        raise KeyError(f"真值包中没有车型 {model_id}")
    variant = vehicle["variants"].get(color)
    if not variant:
        raise KeyError(f"{vehicle['model']} 没有车色 {color}")
    if not variant["accepted"] and not allow_unreviewed:
        raise ValueError(
            f"车色「{color}」状态为「{variant['status']}」，尚未验收；"
            "POC 可加 --allow-unreviewed，线上不得放行"
        )
    look = manifest["looks"].get(look_id)
    if not look:
        raise KeyError(f"真值包中没有穿搭 {look_id}")
    scene = manifest["backgrounds"].get(background)
    if not scene:
        raise KeyError(f"真值包中没有背景 {background}")
    fit = look["适配"].get(model_id)
    if studio_detector is not None and not door_contact:
        raise ValueError("交付模式需要启用车门交互")
    if door_contact and (not person_override or head_override or look_id not in ("M3", "F1")):
        raise ValueError("车门交互仅支持 F1 或 M3 的整人图层")
    if not fit and not (door_contact and allow_unreviewed):
        raise MissingFitError(
            f"「{look_id} {look['名称']}」尚未为 {model_id} 提供站位参数。"
            "V4 索引目前只覆盖 3 款代表车型，其余车型需补车辆矩形/人物矩形后才能出图。"
        )

    checks = [
        _check(variant["layer"], "vehicle_master"),
        _check(look["身体"], "body_layer"),
        _check(scene["file"], "background"),
    ]
    for optional, role in (
        (look.get("人物母图"), "person_mother"),
        (look.get("示例头部"), "sample_head"),
    ):
        if optional and optional["exists"]:
            checks.append(_check(optional, role))
    shadow_entry = (
        manifest.get("auxiliary", {}).get("落影", {}).get(f"{look_id}_{model_id}")
    )
    if shadow_entry and shadow_entry["exists"]:
        checks.append(_check(shadow_entry, "ground_shadow"))
    if head_override:
        checks.append({
            "role": "ai_head_override",
            "path": str(head_override),
            "expected": None,
            "actual": _sha256(head_override),
            "ok": True,
        })
    if manifest["rules"]["car_lock"]["require_sha256_match"] and not all(
        c["ok"] for c in checks
    ):
        raise AssetTamperedError(
            "素材与真值包不一致：" + ", ".join(c["path"] for c in checks if not c["ok"])
        )

    W, H = manifest["canvas"]
    canvas = background_layer(scene)

    # 落影在车之前绘制，不进入车锁定区的比较。
    if shadow_entry and shadow_entry["exists"]:
        shadow = Image.open(mf.resolve(shadow_entry)).convert("RGBA")
        a = np.asarray(shadow.getchannel("A"), dtype=np.float32)
        a = np.clip(a * float(scene.get("shadowStrength", 1.0)), 0, 255).astype(np.uint8)
        shadow.putalpha(Image.fromarray(a, "L"))
        canvas.alpha_composite(shadow)

    # ---- 车层：唯一的「不可变层」----
    car, (cx, cy) = vehicle_layer(variant)
    contact = None
    if door_contact:
        from generation.door_contact import draw_ground, place
        person, position, contact = place(person_override, manifest, look_id, model_id, variant)
        if studio_detector is not None:
            gaze = {"applied": False, "reason": "pose_preserved"}
            if look_id == "F1":
                from generation.gaze import toward_contact
                finger = tuple(p - offset for p, offset in zip(contact["finger"], position))
                person, gaze = toward_contact(person, finger, studio_detector)
        draw_ground(canvas, car, (cx, cy), person, position,
                    include_car=not (shadow_entry and shadow_entry["exists"]))
    car_alpha = _paste_alpha(canvas, car, (cx, cy))
    ref_rgb = np.asarray(canvas.convert("RGB"), dtype=np.uint8).copy()

    # ---- 人物层：唯一允许 AIGC 的区域 ----
    if person_override:
        if not door_contact:
            from generation.person import place_person
            person, position = place_person(person_override, manifest, look_id, model_id)
        person_alpha = _paste_alpha(canvas, person, position)
        checks.append({"role": "generated_person", "path": str(person_override),
                       "actual": _sha256(person_override), "expected": None, "ok": True})
    elif look["分层模式"] == "separate":
        person_alpha = _paste_separate_person(
            canvas, manifest, look_id, fit, head_override
        )
    else:
        person = _build_person(manifest, look_id, head_override)
        px, py, pw, ph = fit["人物矩形"]
        person = person.resize((pw, ph), Image.Resampling.LANCZOS)
        person_alpha = _paste_alpha(canvas, person, (px, py))

    # ---- 版式层与 AI 显式标识：全部后期叠加 ----
    draw_title = _draw_title
    if studio_detector is not None:
        from generation.poster_title import draw_title
    canvas, title_mask, title_box = draw_title(canvas, vehicle["model"], color)
    canvas, badge_mask, _ = draw_badge(canvas)

    overlay = np.maximum.reduce([person_alpha, title_mask, badge_mask])

    fault = None
    if inject_fault:
        # 人物站位可变，注入点必须确实位于未覆盖的车身上。
        yy, xx = np.where((car_alpha >= manifest["rules"]["car_lock"]["alpha_threshold"]) & (overlay == 0))
        if not len(xx):
            raise ValueError("没有可供故障注入的车身保护区")
        left = xx < int(W * 0.48)
        if left.any():
            yy, xx = yy[left], xx[left]
        idx = len(xx) // 2
        px, py = int(xx[idx]), int(yy[idx])
        arr = np.asarray(canvas.convert("RGB"), dtype=np.uint8).copy()
        original = int(arr[py, px, 0])
        arr[py, px, 0] = 255 if original < 218 else 0
        canvas = Image.fromarray(arr, "RGB").convert("RGBA")
        fault = {"injected": True, "pixel": [px, py], "before": original,
                 "after": int(arr[py, px, 0]),
                 "purpose": "验证 QA 闸门能拒收被改动过的车层"}

    combo = {
        "model_id": model_id,
        "model": vehicle["model"],
        "color": color,
        "variant_status": variant["status"],
        "look": f"{look_id} {look['名称']}",
        "background": background,
        "person_source": "生成整人图层" if person_override else None,
        "head_source": ("随整人生成" if person_override else "个性化头部" if head_override else "示例头部（非 AI 生成）"),
        "canvas": [W, H],
        "vehicle_sha256": checks[0]["actual"],
        "template_version": "方案A引擎/1.0",
        "fault_injected": inject_fault,
    }
    if contact:
        combo["door_contact"] = contact
    if studio_detector is not None:
        combo.update(studio=STUDIO_VERSION, gaze=gaze)
    return ComposeResult(
        image=canvas,
        ref_rgb=ref_rgb,
        car_alpha=car_alpha,
        overlay_alpha=overlay,
        combo=combo,
        asset_checks=checks,
        fault=fault,
        title_box=title_box,
    )
