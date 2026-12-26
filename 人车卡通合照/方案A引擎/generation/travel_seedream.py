"""旅行新刊可选的云端头像。沿用 #17 单图协议，独立同意版本、提示词和账本。"""

from __future__ import annotations

import base64
import os
import re
import time
from dataclasses import replace
from hashlib import sha256

from PIL import Image

from .contracts import RawGeneration, ReferenceImage
from .providers.http_json import HttpJsonProvider
from .travel_portrait import TravelPortrait, prepare
from .trial_budget import TrialBudget

PROMPT = (
    "参考图是唯一的身份依据。请画一位本人的半写实旅行插画头像，居中、正视镜头、自然微笑。"
    "准确保留脸型、眼距、鼻唇、肤色、发际线、头发长度和分缝、眼镜及胡须。"
    "轻薄手绘色层，暖色柔光，发丝有体积，眼睛略微放大，五官保持真实比例，不套用统一娃娃脸。"
    "透明背景。只画从完整头顶到下巴及短短一段颈部，发尾自然落在颈侧，头高约占画面六成，四边留足空白。"
    "不要肩膀、服饰、手势、场景、车辆、气泡、文字和第二个人。"
)
MODEL = "doubao-seedream-5-5-261028"
CONFIG = {
    "kind": "http_json",
    "model": MODEL,
    "endpoint": "https://ark.cn-beijing.volces.com/api/v3/images/generations",
    "auth_env": "ARK_API_KEY",
    "content_mode": "image_list",
    "payload_template": (
        '{"model":"${model}","prompt":${prompt_json},"image":${image_or_images},'
        '"size":"1024x1536","output_format":"png","response_format":"b64_json",'
        '"background":"transparent","watermark":false}'
    ),
    "timeout_seconds": 150,
    "response": {"kind": "b64", "path": "data.0.b64_json"},
}


def budget(root, env):
    # 使用 #17 单图试用的预占下限。预占单价由本次操作人配置，不代表供应商报价。
    name, limit, unit = [env.get("HIMA_ROAD_" + k, "") for k in ("BUDGET_ID", "BUDGET_FEN", "UNIT_FEN")]
    if (
        not re.fullmatch("[A-Za-z0-9_-]{1,64}", name)
        or not all(re.fullmatch("[1-9][0-9]{0,8}", v) for v in (limit, unit))
        or not 18 <= int(unit) <= int(limit)
    ):
        raise ValueError("云端绘图需要独立的旅行试用编号、总额度与单次预占额")
    ledger = TrialBudget(root / name, max_fen=int(limit), max_calls=int(limit) // int(unit))
    return ledger, int(unit)


class CloudPortrait(TravelPortrait):
    def __init__(self, models, ledger_root):
        self.painter = HttpJsonProvider("seedream55-travel", CONFIG)
        if not self.painter.available():
            raise ValueError("未配置火山方舟绘图凭证")
        self.ledger, self.unit = budget(ledger_root, os.environ)
        super().__init__(models)
        self.name = self.painter.name
        self.version = "travel-seedream55-v1"

    def available(self):
        return self.painter.available()

    def reserve(self, request_id, req):
        # 同一任务仅在队列接收前预占一次。未知结果、断连、取消均不可重投。
        self.ledger.reserve(request_id, self.unit)
        req.metadata["reservation"] = request_id

    def generate(self, req):
        started = time.monotonic()
        if not req.metadata.pop("reservation", None):
            raise ValueError("缺少旅行试用额度")
        url = "data:image/png;base64," + base64.b64encode(req.photo_bytes).decode("ascii")
        painted = self.painter.generate(
            replace(
                req,
                prompt=PROMPT,
                prompt_hash=sha256(PROMPT.encode()).hexdigest(),
                spec_version=self.version,
                references=[ReferenceImage(url, "identity")],
                output={"size": "1024x1536", "transparent": True, "format": "png"},
                metadata={},
            )
        )
        raw = painted.image
        if raw.size != (1024, 1536) or raw.mode != "RGBA":
            raise ValueError("画幅不符合头像约定")
        # 保留云端笔触，只做对齐和分割。依然需要通过单脸检查，不再调用模型补画。
        base = Image.new("RGB", (1536, 1536), (238, 238, 238))
        base.paste(raw, (256, 0), raw)
        aligned = prepare(base, self.detector)
        image, anchors = self.isolate(aligned, paint=False)
        return RawGeneration(
            image, self.name, MODEL, int((time.monotonic() - started) * 1000), parameters=anchors
        )
