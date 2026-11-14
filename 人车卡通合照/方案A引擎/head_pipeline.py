"""上传照片 → 可拼接的卡通头部。

架构判断（见「传统卡通化与AI生图_研究与约束方案.md」）：
  「定位、裁切、抠图、羽化、归一化、领口接合、色调衔接」全部是确定性几何问题，
  交给传统 CV，不交给生成模型；AI 只允许替换「卡通化」这一步的输出。
  这样无论走本地 NPR 还是云端 AI，后续合成与 QA 链路完全相同。

两条卡通化通道：
  npr —— 本地传统非真实感渲染（双边滤波 + 色阶量化 + 边缘描线），零密钥、零成本、确定性
  ai  —— 百炼多参考图编辑，输出孤立透明头部；未配置凭证或验收失败时自动降级到 npr
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

ENGINE = Path(__file__).resolve().parent
APP_ASSETS = ENGINE / "app" / "assets"
STYLE_REFERENCE = ENGINE.parent / "首轮可切换样张" / "制作" / "风格与朝向.png"

# 三段式约束：不可变项 → 允许变项 → 禁止项。文字不写在图上，只作为模型指令。
AI_PROMPT = (
    "图一提供本人特征，图二只提供精致 3D 卡通公仔的画风与头部朝向。"
    "【不可变】严格保持图一本人的脸型、眉眼间距与形状、鼻形、嘴形、发际线与发型轮廓、"
    "原有眼镜；不改变年龄感、性别特征，不增删五官，不美化成通用脸。"
    "【允许变化】把皮肤与头发转为图二那种赛璐珞平涂、圆润脸颊、成束头发与玩偶质感；"
    "头与视线向画面左侧约 35 度，轻微闭嘴笑，左上方暖光。"
    "【禁止】不要肩膀、衣服、底座、第二张脸、文字、水印、边框或任何背景；"
    "输出完整头部与一小段窄脖子，四周留白，必须是真实透明通道的 PNG。"
)


class AIServiceUnavailable(RuntimeError):
    pass


class HeadValidationError(RuntimeError):
    pass


@dataclass
class HeadResult:
    image: Image.Image            # 已归一化到目标框的透明 RGBA
    preview: Image.Image          # 卡通化后、归一化前的预览（给用户看效果）
    diagnostics: dict


def _cascade():
    try:
        bundled = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
        if bundled.exists():
            return cv2.CascadeClassifier(str(bundled))
    except AttributeError:
        pass
    local = APP_ASSETS / "haarcascade_frontalface_default.xml"
    return cv2.CascadeClassifier(str(local)) if local.exists() else None


def decode_photo(data: bytes, max_pixels: int = 40_000_000) -> Image.Image:
    try:
        im = Image.open(io.BytesIO(data))
    except Exception as exc:
        raise ValueError("无法读取这张照片，请选择 JPG 或 PNG。") from exc
    if im.width * im.height > max_pixels:
        raise ValueError("照片尺寸过大，请换一张或先压缩。")
    im = ImageOps.exif_transpose(im).convert("RGB")
    im.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
    return im


def detect_face(rgb: np.ndarray, manual_box: list[float] | None = None) -> tuple[int, int, int, int]:
    """返回人脸框 (x, y, w, h)。manual_box 为前端传入的归一化 [x,y,w,h]。"""
    h, w = rgb.shape[:2]
    if manual_box and len(manual_box) == 4 and all(0 <= v <= 1 for v in manual_box):
        x, y, bw, bh = manual_box
        return (int(x * w), int(y * h), max(24, int(bw * w)), max(24, int(bh * h)))
    det = _cascade()
    if det is not None and not det.empty():
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        gray = cv2.equalizeHist(gray)
        faces = det.detectMultiScale(gray, scaleFactor=1.12, minNeighbors=5, minSize=(48, 48))
        if len(faces):
            # 取面积最大的人脸；过小或过大的框通常是误检，退回中心框。
            faces = sorted(faces, key=lambda f: f[2] * f[3], reverse=True)
            fx, fy, fw, fh = (int(v) for v in faces[0])
            area = (fw * fh) / float(w * h)
            if 0.015 <= area <= 0.60 and 0.5 <= fw / max(1, fh) <= 2.0:
                return (fx, fy, fw, fh)
    # 无检测 / 误检时给一个偏保守的中心框，前端仍可手动调整
    bw, bh = int(w * 0.36), int(h * 0.36)
    return ((w - bw) // 2, int(h * 0.20), bw, bh)


def expand_head_box(face, width: int, height: int) -> tuple[int, int, int, int]:
    """由人脸框外扩出含头发、耳朵与颈部的头部区域。"""
    x, y, w, h = face
    # 宽裕外扩：保证头发、下巴和一段脖子都在裁剪框内。
    # 人脸框若来自中心兜底（偏上且偏扁），向下外扩不足会直接切掉下半张脸。
    left = int(x - 0.40 * w)
    right = int(x + w + 0.40 * w)
    top = int(y - 0.80 * h)
    bottom = int(y + h + 1.20 * h)
    left, top = max(0, left), max(0, top)
    right, bottom = min(width, right), min(height, bottom)
    return (left, top, max(32, right - left), max(32, bottom - top))


def grabcut_alpha(crop: np.ndarray, face_in_crop=None) -> tuple[np.ndarray, bool]:
    """GrabCut + 形态学 + 最大连通区 + 羽化；返回 (alpha, 是否用了几何兜底)。

    用「人脸框作前景种子」初始化，而不是矩形初始化：浅色皮肤贴近白底时，
    矩形初始化常把下半张脸判成背景，这是拼接时最典型的裁脸事故。
    """
    h, w = crop.shape[:2]
    if h < 32 or w < 32:
        raise ValueError("裁剪区域过小，请把人脸框调大。")
    mask = np.full((h, w), cv2.GC_PR_BGD, np.uint8)
    mask[:2, :] = mask[-2:, :] = cv2.GC_BGD
    mask[:, :2] = mask[:, -2:] = cv2.GC_BGD
    if face_in_crop:
        fx, fy, fw, fh = face_in_crop
        fx, fy = max(0, int(fx)), max(0, int(fy))
        x2, y2 = min(w, fx + int(fw)), min(h, fy + int(fh))
        mask[fy:y2, fx:x2] = cv2.GC_PR_FGD
        cx, cy = (fx + x2) // 2, (fy + y2) // 2
        iw, ih = max(3, int((x2 - fx) * 0.30)), max(3, int((y2 - fy) * 0.30))
        mask[max(0, cy - ih):min(h, cy + ih), max(0, cx - iw):min(w, cx + iw)] = cv2.GC_FGD
    else:
        cv2.ellipse(mask, (w // 2, int(h * 0.48)), (int(w * 0.30), int(h * 0.34)),
                    0, 0, 360, cv2.GC_FGD, -1)
    bgd = np.zeros((1, 65), np.float64)
    fgd = np.zeros((1, 65), np.float64)
    cv2.grabCut(crop, mask, None, bgd, fgd, 6, cv2.GC_INIT_WITH_MASK)
    alpha = np.where((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
    alpha = cv2.morphologyEx(alpha, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, labels, stats, _ = cv2.connectedComponentsWithStats(alpha, 8)
    if n > 1:
        keep = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        alpha = np.where(labels == keep, 255, 0).astype(np.uint8)
    alpha = cv2.GaussianBlur(alpha, (5, 5), 0.9)
    # 上线兜底：GrabCut 在低对比、大面积纯色或误检区域可能把整块判成背景。
    # 此时退化为带软边的椭圆几何掩膜，保证任何照片都能产出可拼接主体。
    if (alpha > 200).mean() < 0.06:
        soft = np.zeros((h, w), np.uint8)
        cv2.ellipse(soft, (w // 2, int(h * 0.48)),
                    (int(w * 0.46), int(h * 0.47)), 0, 0, 360, 255, -1)
        alpha = cv2.GaussianBlur(soft, (0, 0), max(2, w * 0.012))
        return alpha, True
    return alpha, False


def cartoonize_npr(rgb: np.ndarray, alpha: np.ndarray, strength: float = 1.0) -> np.ndarray:
    """传统 NPR 卡通化：保边平滑 → 色阶量化 → 边缘描线 → 饱和度提升。

    这是「改写像素」而非「重画语义」：五官位置、脸型、发型轮廓与原图严格对应。
    """
    h, w = rgb.shape[:2]
    scale = min(1.0, 720 / max(h, w))
    small = cv2.resize(rgb, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else rgb.copy()

    # ① 迭代双边滤波：抹掉皮肤/头发的高频纹理，保留轮廓
    flat = small.copy()
    for _ in range(5):
        flat = cv2.bilateralFilter(flat, 9, 55, 9)

    # ② 色阶量化：连续渐变变成平涂色块
    step = max(16, int(34 / max(0.5, strength)))
    flat = np.clip(np.floor(flat.astype(np.float32) / step) * step, 0, 255).astype(np.uint8)

    # ③ 边缘描线；脸部中心弱化线条，避免五官变脏
    gray = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)
    gray = cv2.medianBlur(gray, 7)
    edge = cv2.Canny(gray, 55, 135)
    edge = cv2.dilate(edge, np.ones((2, 2), np.uint8), iterations=1)
    sh, sw = edge.shape[:2]
    soft = np.zeros((sh, sw), np.float32)
    cv2.ellipse(soft, (int(sw * .5), int(sh * .55)), (int(sw * .30), int(sh * .40)),
                0, 0, 360, 1.0, -1)
    soft = cv2.GaussianBlur(soft, (0, 0), sw * .08)
    # 传统 NPR 不认识「脸」，在五官上描线会糊成一团暗块；脸部中心大幅弱化描线。
    line = (0.72 * (1.0 - soft) + 0.09 * soft) * (edge.astype(np.float32) / 255.0)
    out = np.clip(flat.astype(np.float32) * (1.0 - line[..., None] * 0.70), 0, 255).astype(np.uint8)
    out = np.clip(out.astype(np.float32) * 1.06, 0, 255).astype(np.uint8)

    # ④ 轻度提饱和，贴近卡通公仔的明快色
    hsv = cv2.cvtColor(out, cv2.COLOR_RGB2HSV)
    hsv[..., 1] = np.clip(hsv[..., 1].astype(np.float32) * 1.16, 0, 255).astype(np.uint8)
    out = cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB)
    if scale < 1:
        out = cv2.resize(out, (w, h), interpolation=cv2.INTER_LINEAR)
    out[alpha < 8] = 0
    return out


def match_tone(rgb: np.ndarray, alpha: np.ndarray, reference: Image.Image | None) -> np.ndarray:
    """把卡通化头部的明度/色温拉到与固定身体一致的调性，减少拼接违和。"""
    if reference is None:
        return rgb
    ref = np.asarray(reference.convert("RGBA"))
    m = ref[..., 3] > 200
    src_m = alpha > 128
    if m.sum() < 1000 or src_m.sum() < 1000:
        return rgb
    out = rgb.astype(np.float32)
    for c in range(3):
        s = rgb[..., c][src_m].astype(np.float32)
        r = ref[..., c][m].astype(np.float32)
        s10, s90 = np.percentile(s, [10, 90])
        r10, r90 = np.percentile(r, [10, 90])
        if s90 - s10 < 6:
            continue
        out[..., c] = np.clip((out[..., c] - s10) * (r90 - r10) / (s90 - s10) + r10, 0, 255)
    return out.astype(np.uint8)


def normalize_head(
    rgba: Image.Image,
    target: tuple[int, int],
    src_face_center: tuple[float, float] | None = None,
    src_face_width: float | None = None,
    dst_face_center: tuple[float, float] = (0.58, 0.52),
    dst_face_width_ratio: float = 0.42,
) -> Image.Image:
    """按「人脸锚点」对齐到模板头部框，而不是简单底部对齐。

    模板头部（V4 示例头部）是侧转 35°、脸部中心偏右约 58%/52% 的完整头。
    正面自拍若只做底部对齐 + 水平居中，脸会落在错误位置并且下巴被领口线切掉。
    这里以人脸中心为锚、以脸宽为尺度，把输入头部映射进模板坐标系。
    """
    tw, th = target
    im = rgba.copy()
    if src_face_center and src_face_width and src_face_width > 8:
        scale = min((tw * dst_face_width_ratio) / src_face_width,
                    th * 1.05 / max(1, im.height))
    else:
        bbox = im.getchannel("A").getbbox()
        if bbox:
            im = im.crop(bbox)
        scale = min(tw / im.width, th / im.height)
    im = im.resize((max(1, round(im.width * scale)), max(1, round(im.height * scale))),
                   Image.Resampling.LANCZOS)
    out = Image.new("RGBA", target, (0, 0, 0, 0))
    if src_face_center:
        dx = round(tw * dst_face_center[0] - src_face_center[0] * im.width)
        dy = round(th * dst_face_center[1] - src_face_center[1] * im.height)
    else:
        dx, dy = (tw - im.width) // 2, th - im.height
    out.alpha_composite(im, (dx, dy))
    return out


def validate_head(head: Image.Image) -> dict:
    """AI/本地输出的统一验收：不合格就降级或重试，绝不直接送到合成。"""
    a = np.asarray(head.getchannel("A"))
    opaque = a > 200
    semitrans = (a >= 8) & (a <= 200)
    coverage = float(opaque.mean())
    bbox = Image.fromarray(a).getbbox()
    ratio = (bbox[2] - bbox[0]) / max(1, bbox[3] - bbox[1]) if bbox else 0
    reasons = []
    if coverage < 0.03:
        reasons.append("主体过小或为空")
    if coverage > 0.92:
        reasons.append("缺少真实透明背景")
    if not (0.40 <= ratio <= 2.40):
        reasons.append(f"头部宽高比异常 {ratio:.2f}")
    if semitrans.mean() > 0.45:
        reasons.append("半透明区域过多，边缘可能不完整")
    return {
        "ok": not reasons,
        "reasons": reasons,
        "alpha_coverage": round(coverage, 4),
        "semitrans_ratio": round(float(semitrans.mean()), 4),
        "bbox": list(bbox) if bbox else None,
        "aspect_ratio": round(ratio, 3),
    }


def generate_ai_head(photo_bytes: bytes, look_reference: Image.Image | None = None) -> Image.Image:
    """【已取代，仅作迁移参考】早期直连百炼的实现。

    新代码统一走 generation.orchestrator.generate_head(photo_bytes, look_id)：
    提示词由穿搭规格组装，Provider 可替换，输出过统一验收并带溯源。
    保留本函数只是为了让旧调用点与早期联调脚本仍可追溯。
    """
    token = os.getenv("DASHSCOPE_API_KEY", "")
    workspace = os.getenv("DASHSCOPE_WORKSPACE_ID", "")
    if not (token and workspace):
        raise AIServiceUnavailable("尚未配置百炼凭证，已自动使用本地卡通化。")

    photo = decode_photo(photo_bytes)
    buf = io.BytesIO()
    photo.save(buf, "JPEG", quality=90)
    user = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    if look_reference is not None:
        sb = io.BytesIO()
        look_reference.convert("RGBA").save(sb, "PNG")
        style = "data:image/png;base64," + base64.b64encode(sb.getvalue()).decode()
    elif STYLE_REFERENCE.exists():
        style = "data:image/png;base64," + base64.b64encode(STYLE_REFERENCE.read_bytes()).decode()
    else:
        raise AIServiceUnavailable("缺少风格参考图。")

    payload = {
        "model": "qwen-image-2.1-pro",
        "input": {"messages": [{"role": "user", "content": [
            {"image": user}, {"image": style}, {"text": AI_PROMPT},
        ]}]},
        "parameters": {"n": 1, "size": "1024*1024", "watermark": False},
    }
    url = ("https://" + workspace + ".cn-beijing.maas.aliyuncs.com"
           "/api/v1/services/aigc/multimodal-generation/generation")
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=220) as res:
        result = json.load(res)
    parts = result["output"]["choices"][0]["message"]["content"]
    output = next(p["image"] for p in parts if "image" in p)
    if not output.startswith("https://"):
        raise HeadValidationError("服务未返回可读取的图片。")
    with urllib.request.urlopen(output, timeout=60) as res:
        return Image.open(io.BytesIO(res.read(25_000_000))).convert("RGBA")


def prepare_head(
    photo_bytes: bytes,
    *,
    target_size: tuple[int, int],
    mode: str = "npr",
    manual_box: list[float] | None = None,
    reference_head: Image.Image | None = None,
    strength: float = 1.0,
    look_id: str | None = None,
) -> HeadResult:
    """完整管线：定位 → 裁切 → 抠图 → 卡通化 → 色调匹配 → 归一化 → 验收。

    mode='ai' 时委托 generation 编排器：按 look_id 取该套穿搭的专属提示词规格，
    走可替换的 Provider 链与统一验收；失败自动降级到本地 NPR。
    """
    photo = decode_photo(photo_bytes)
    if mode == "ai":
        if not look_id:
            raise ValueError("AI 通道需要 look_id 才能加载该套穿搭的生成规格")
        from generation import orchestrator
        asset = orchestrator.generate_head(photo_bytes, look_id, manual_box=manual_box)
        diag = dict(asset.diagnostics)
        diag.update({
            "photo_size": [photo.width, photo.height],
            "face_box": None,
            "head_box": None,
            "segmentation": diag.get("segmentation_note", "由生图服务输出透明头部"),
            "requested_mode": "ai",
            "target_size": list(asset.image.size),
            "provider": asset.provider,
            "prompt_hash": asset.provenance.get("prompt_hash"),
            "spec_version": asset.provenance.get("spec_version"),
            "spec_reviewed": asset.provenance.get("spec_reviewed"),
            "degraded": asset.degraded,
        })
        return HeadResult(image=asset.image,
                          preview=asset.raw or asset.image,
                          diagnostics=diag)
    rgb = np.asarray(photo)
    face = detect_face(rgb, manual_box)
    box = expand_head_box(face, photo.width, photo.height)
    x, y, w, h = box
    crop = rgb[y:y + h, x:x + w].copy()
    face_in_crop = (face[0] - x, face[1] - y, face[2], face[3])
    alpha, used_fallback = grabcut_alpha(crop, face_in_crop)
    src_center = ((face[0] + face[2] / 2 - x) / max(1, w),
                  (face[1] + face[3] / 2 - y) / max(1, h))

    diag = {
        "photo_size": [photo.width, photo.height],
        "face_box": list(face),
        "head_box": list(box),
        "segmentation": "椭圆几何软掩膜（GrabCut 兜底）" if used_fallback
                        else "GrabCut + 最大连通区 + 羽化",
        "segmentation_fallback": used_fallback,
        "requested_mode": mode,
        "used_mode": "npr",
        "fallback_reason": None,
    }

    cartoon_rgba = None
    if mode == "ai":
        try:
            raw = generate_ai_head(photo_bytes, reference_head)
            check = validate_head(raw)
            if not check["ok"]:
                raise HeadValidationError("；".join(check["reasons"]))
            cartoon_rgba = raw
            diag["used_mode"] = "ai"
            diag["ai_validation"] = check
        except (AIServiceUnavailable, HeadValidationError, urllib.error.URLError,
                OSError, KeyError, StopIteration, ValueError) as exc:
            diag["fallback_reason"] = str(exc)[:180]

    if cartoon_rgba is None:
        stylized = cartoonize_npr(crop, alpha, strength)
        stylized = match_tone(stylized, alpha, reference_head)
        cartoon_rgba = Image.fromarray(
            np.dstack([stylized, alpha]), "RGBA"
        )

    preview = cartoon_rgba.copy()
    if diag["used_mode"] == "ai":
        # AI 输出按参考图朝向生成，做等比几何归一；本地通道按人脸锚点对齐模板。
        head = normalize_head(cartoon_rgba, target_size)
        alignment = "geometric (AI output)"
    else:
        head = normalize_head(cartoon_rgba, target_size,
                              src_face_center=src_center, src_face_width=float(face[2]))
        alignment = "face-anchor to template (0.58, 0.52)"
    diag["alignment"] = alignment
    check = validate_head(head)
    diag["final_validation"] = check
    if not check["ok"]:
        raise HeadValidationError("头部验收未通过：" + "；".join(check["reasons"]))
    diag["target_size"] = list(target_size)
    return HeadResult(image=head, preview=preview, diagnostics=diag)


def photo_fingerprint(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
