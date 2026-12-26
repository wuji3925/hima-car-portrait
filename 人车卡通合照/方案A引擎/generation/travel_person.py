"""旅行人格 / 火山方舟。沿用 #17 的 H4.7 双图输入与 #20 的去头衣装。
只把去元数据的身份裁切与服装参考发送给模型。题目、车型和画面均在本机处理。
"""

from __future__ import annotations

import base64
import io
import json
import os
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

import head_pipeline as hp
from lookbook import catalog

from . import travel_tone
from .contracts import GenerationRequest, ReferenceImage, ValidationFailed
from .providers.http_json import HttpJsonProvider
from .trial_budget import TrialBudget

DETECTOR_SHA = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"
MODEL = "doubao-seedream-5-5-261028"
PROVIDER = "seedream55_person"
RECIPE = "h47-travel-1"
ENDPOINT = "https://ark.cn-beijing.volces.com/api/v3/images/generations"
OUTPUT = {"size": "1024x1536", "transparent": True, "format": "png"}
CONFIG = {
    "kind": "http_json",
    "model": MODEL,
    "endpoint": ENDPOINT,
    "auth_env": "ARK_API_KEY",
    "content_mode": "image_list",
    "timeout_seconds": 220,
    "person_output": OUTPUT,
    "payload_template": (
        '{"model":"${model}","prompt":${prompt_json},"image":${images},'
        '"size":"1024x1536","output_format":"png","response_format":"b64_json",'
        '"background":"transparent","watermark":false}'
    ),
    "response": {"kind": "b64", "path": "data.0.b64_json"},
}
# 参数是整数分。每张均按上限预占，不根据回执事后重置。
MIN_UNIT = 23
TEMPLATE = json.loads(Path(__file__).with_name("travel_h47.json").read_text(encoding="utf-8"))


def png(image):
    data = io.BytesIO()
    clean = image.copy()
    clean.info.clear()
    clean.save(data, "PNG")
    return data.getvalue()


def crop(data, detector):
    """与 #17 local_portrait.crop 相同的单人判断、扩框与上限，不改发型和俯仰。"""
    photo = hp.decode_photo(data)
    width, height = photo.size
    if min(width, height) < 110:
        raise ValueError("照片太小了，请选一张清晰的单人照")
    scale = min(1.0, 640 / max(width, height))
    bgr = cv2.resize(
        cv2.cvtColor(np.asarray(photo), cv2.COLOR_RGB2BGR),
        None,
        fx=scale,
        fy=scale,
        interpolation=cv2.INTER_AREA,
    )
    finder = cv2.FaceDetectorYN.create(str(detector), "", bgr.shape[1::-1], 0.65, 0.3, 5000)
    _, faces = finder.detect(bgr)
    if faces is not None and len(faces) > 1:
        raise ValueError("合照里有好几张脸，请选一张单人照")
    if faces is None or len(faces) != 1 or faces[0][-1] < 0.85:
        raise ValueError("没看清你的脸，试试光线均匀的正面照")
    face = tuple(round(float(v) / scale) for v in faces[0][:4])
    x, y, w, h = face
    if min(w, h) < 68 or not 0.015 <= w * h / (width * height) <= 0.60 or not 0.5 <= w / max(1, h) <= 2:
        raise ValueError("请换一张能看清脸和发型的近照")
    x, y, w, h = hp.expand_head_box(face, width, height, widen=0.45, above=0.75, below=0.65)
    cut = photo.crop((x, y, x + w, y + h))
    cut.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
    return png(cut)


def sections(look, spec):
    t = TEMPLATE
    if t["version"] != RECIPE or look not in t["head_view"]:
        raise ValueError("服装或绘制版本不匹配")
    fields = dict(
        t["shared"],
        head_view=t["head_view"][look],
        proportions=t["proportions"].get(look, t["proportions"]["standing"]),
        body=t["body_prefix"] + spec["body"] + t["body_suffix"].get(look, ""),
    )
    if look in t["fine"]["looks"]:
        fields.update(t["fine"]["fields"])
    if set(fields) != set(t["order"]) or len(fields) != 10:
        raise ValueError("人物提示词不完整")
    return {name: fields[name] for name in t["order"]}


def reference(data, role):
    return ReferenceImage("data:image/png;base64," + base64.b64encode(data).decode("ascii"), role)


@lru_cache(maxsize=12)
def wardrobe(look):
    spec = catalog.read_index()["looks"][look]
    source, _ = catalog.asset(catalog.ROOT, spec, "character")
    plate = catalog.body_plate(source, spec)
    prompt = "\n".join(sections(look, spec).values())
    encoded = png(plate)
    return prompt, reference(encoded, "style_pose"), sha256(encoded).hexdigest()


def request(photo, look, detector):
    prompt, pose, plate_hash = wardrobe(look)
    gains = travel_tone.palette(photo, detector)
    if gains is not None and travel_tone.AREAS["areas"][look]:
        # 只缓存通用参考，这一步绝不进入共享缓存。
        raw = base64.b64decode(pose.data_url.split(",")[1], validate=True)
        with Image.open(io.BytesIO(raw)) as plate:
            colored = png(travel_tone.adapt(plate, look, gains))
        pose = reference(colored, "style_pose")
        plate_hash = sha256(colored).hexdigest()
    return GenerationRequest(
        prompt,
        sha256(prompt.encode()).hexdigest(),
        [reference(photo, "identity"), pose],
        photo,
        look,
        catalog.EDITION,
        dict(OUTPUT),
        {},
        metadata={
            "purpose": "full_person",
            "reference_mode": "T03",
            "prompt_version": RECIPE,
            "body_reference_hash": plate_hash,
        },
    )


def normalized(image, look):
    """#17 整人透明度、占比和裁边校验。低蹲按包围盒宽度另设下限。"""
    if image.size != (1024, 1536) or image.mode != "RGBA":
        raise ValidationFailed("人物画幅不符")
    alpha = np.asarray(image.getchannel("A"))
    visible = alpha > 32
    if not 0.025 < visible.mean() < 0.85 or not (alpha < 8).any():
        raise ValidationFailed("整人缺少透明背景")
    rows, cols = np.where(visible)
    h, w = np.ptp(rows), np.ptp(cols)
    squat = look == "M10" and w >= image.width * 0.48 and h >= image.height * 0.40
    if not squat and h < image.height * 0.5:
        raise ValidationFailed("人物过小")
    if min(rows.min(), cols.min(), image.width - 1 - cols.max(), image.height - 1 - rows.max()) < 5:
        raise ValidationFailed("人物触到画面边缘")
    if not 0.18 <= w / h <= 1.32:
        raise ValidationFailed("人物轮廓不完整")
    # 透明底上的极淡孤立点不能影响站姿、影子和头高测量。
    box = image.getchannel("A").point([0] * 12 + [255] * 244).getbbox()
    return image.crop(box)


class Atelier:
    """一个授权目录对应一次试用，进程重启仍用同一份 TrialBudget。"""

    def __init__(self, detector, ledger, *, max_fen, unit):
        self.detector = Path(detector)
        if sha256(self.detector.read_bytes()).hexdigest() != DETECTOR_SHA:
            raise ValueError("单脸检测器版本不匹配")
        if type(unit) != int or type(max_fen) != int or not MIN_UNIT <= unit <= max_fen or max_fen > 2000:
            raise ValueError("请核对总额度和单张预占金额")
        self.unit = unit
        self.provider = HttpJsonProvider(PROVIDER, CONFIG.copy())
        if not self.provider.available() or not os.getenv("ARK_API_KEY", "").strip():
            raise ValueError("未配置火山方舟凭证")
        self.ledger = TrialBudget(ledger, max_fen=max_fen, max_calls=max_fen // unit, initialize=False)
        versions = []
        for key in sorted(catalog.read_index()["looks"]):
            prompt, _, plate_hash = wardrobe(key)
            versions.append((key, sha256(prompt.encode()).hexdigest(), plate_hash))
        stamp = sha256(json.dumps([versions, travel_tone.AREAS]).encode()).hexdigest()[:16]
        self.consent = f"{MODEL}/{RECIPE}/T03/{stamp}/{unit}"

    def available(self):
        s = self.ledger.summary()
        return min(s["max_calls"] - s["calls"], (s["max_fen"] - s["fen"]) // self.unit)

    def reserve(self, op, photo, look):
        req = request(photo, look, self.detector)
        p = self.provider
        if (
            not p.available()
            or p._endpoint() != ENDPOINT
            or p.cfg["model"] != MODEL
            or [i.role for i in req.references] != ["identity", "style_pose"]
            or p.prompt(req) != req.prompt
        ):
            raise ValueError("人物绘制配置异常")
        p.validate_output(req)
        self.ledger.reserve("web/" + op, self.unit)
        req.metadata["reserved"] = True
        return req

    def draw(self, req):
        if not req.metadata.pop("reserved", False):
            raise ValueError("绘制需要新的预占")
        result = self.provider.generate(req)
        usage = result.parameters.get("usage", {})
        if (
            result.provider != PROVIDER
            or result.model != MODEL
            or usage.get("generated_images", 1) != 1
            or usage.get("input_images", 2) != 2
            or result.parameters.get("alpha_source") != "provider"
        ):
            raise ValidationFailed("整人输出与约定不符")
        return normalized(result.image, req.look_id)
