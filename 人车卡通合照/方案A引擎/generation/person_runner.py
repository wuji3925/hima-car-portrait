"""可恢复的人物调用。每个任务目录由单一工作进程持有。"""
import base64
import json
import time
from pathlib import Path

from PIL import Image, ImageOps, PngImagePlugin

from . import person, registry
from .paths import GENERATION
from .person_request import (digest, from_portrait_request, get_provider, normalize_person,
                             pending_review)
from .contracts import ProviderUnavailable, ValidationFailed


class UnconfirmedSubmission(RuntimeError):
    """可能已计费，缺少可查询编号。"""


def read_call_state(path):
    """只有尚未创建记录时允许新提交，损坏或不完整的记录一律待核对。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, RecursionError) as exc:
        raise UnconfirmedSubmission("无法读取调用状态") from exc
    if not isinstance(data, dict) or data.get("stage") not in ("submitting", "submitted", "ready"):
        raise UnconfirmedSubmission("无法识别调用状态")
    if data["stage"] == "submitted" and not data.get("remote_id"):
        raise UnconfirmedSubmission("缺少远程任务编号")
    return data


def write_state(path, info):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


class ComfyPerson:
    def __init__(self):
        self.client = registry.get_provider("comfyui")
        self.graph = json.loads((GENERATION / "workflows/qwen_image_edit_api.json").read_text())
        self.model = self.graph["7"]["inputs"]["unet_name"]

    @staticmethod
    def prompt(req):
        return req.prompt.replace("透明底", "纯白底").replace("透明背景", "纯白背景")

    def validate_output(self, req):
        if req.output != {"size": "1024x1536", "format": "png", "transparent": True}:
            raise ValidationFailed("当前本地人物画布不支持此输出规格")

    def submit(self, req, job):
        graph = self.graph
        for index, ref in enumerate(req.references):
            data = base64.b64decode(ref.data_url.split(",", 1)[1], validate=True)
            name = self.client._upload(f"{job}_{ref.role}.png", data)
            if index == 0:
                graph["1"]["inputs"]["image"] = name
            else:
                graph["20"] = {"class_type": "LoadImage", "inputs": {"image": name}}
                graph["21"] = {"class_type": "FluxKontextImageScale", "inputs": {"image": ["20", 0]}}
                for node in ("11", "12"):
                    graph[node]["inputs"]["image2"] = ["21", 0]
        # 保留 Windows 调试机已经验证的采样尺寸，取回后等比适配人物画布。
        width, height = 768, 1280
        graph["10"] = {"class_type": "EmptySD3LatentImage",
                       "inputs": {"width": width, "height": height, "batch_size": 1}}
        graph["11"]["inputs"]["prompt"] = self.prompt(req)
        graph["12"]["inputs"]["prompt"] = "extra limbs, duplicate person, text, watermark"
        graph["15"]["inputs"]["filename_prefix"] = "hima_person_" + job
        return self.client._submit(graph)

    def collect(self, remote_id):
        entry = self.client._wait(remote_id)
        layer = person.segment(self.client._fetch_image(entry), crop=False)
        return ImageOps.pad(layer, (1024, 1536), method=Image.Resampling.LANCZOS, color=(0, 0, 0, 0))


# 异步适配器提供 model、prompt、validate_output、submit 和 collect。
ASYNC_BACKENDS = {"comfyui": ComfyPerson}


def route_model(route):
    if route in ASYNC_BACKENDS:
        return ASYNC_BACKENDS[route]().model
    return get_provider(route).cfg["model"]


def request_key(req, route, model, provider):
    purpose = req.metadata["purpose"]
    actual_prompt = provider.prompt(req)
    key = {"provider": route, "model": model, "purpose": purpose, "look": req.look_id,
           "spec_version": req.spec_version, "reference_mode": req.metadata["reference_mode"],
           "prompt_version": req.metadata["prompt_version"], "prompt_hash": req.prompt_hash,
           "sent_prompt_hash": digest(actual_prompt.encode()),
           "inputs": [[r.role, digest(base64.b64decode(r.data_url.split(",", 1)[1]))] for r in req.references],
           "output": req.output}
    if "parent" in req.metadata:
        key["parent"] = req.metadata["parent"]
    return key


def reviewed_portrait(req, route, folder):
    """单独启动第二阶段，逐项复核第一阶段的请求、回图和人工结论。"""
    if req.metadata["purpose"] != "identity_portrait" or route in ASYNC_BACKENDS:
        raise ValidationFailed("只允许在线身份肖像进入第二阶段")
    provider = get_provider(route)
    key = request_key(req, route, provider.cfg["model"], provider)
    folder = Path(folder)
    info = json.loads((folder / "generation.json").read_text(encoding="utf-8"))
    if info.get("stage") != "ready" or any(info.get(k) != v for k, v in key.items()):
        raise ValidationFailed("肖像来源、自拍裁切、造型或模型不匹配")
    portrait = (folder / "portrait.png").read_bytes()
    review = json.loads((folder / "review.json").read_text(encoding="utf-8"))
    if digest(portrait) != info.get("result_sha256") or review.get("result_sha256") != digest(portrait):
        raise ValidationFailed("肖像文件与评审记录不匹配")
    for field, default in pending_review("identity_portrait").items():
        if default != "不适用" and review.get(field) != "通过":
            raise ValidationFailed("肖像的本人辨识、发型、配饰和画风需要逐项通过")
    source = {k: info[k] for k in ("provider", "model", "inputs", "prompt_version",
                                   "sent_prompt_hash", "result_sha256")}
    source["review_sha256"] = digest(json.dumps(review, sort_keys=True).encode())
    return from_portrait_request(portrait, req.look_id, source)


def run_person(req, route, folder, *, expected_model=None, before_submit=None):
    """同步服务直接生成；异步服务先持久化编号，再按编号获取结果。"""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    state = folder / "generation.json"
    raw_path = folder / "raw_person.png"
    purpose = req.metadata["purpose"]
    result = folder / {"full_person": "person.png", "identity_portrait": "portrait.png",
                       "bust_p1": "bust.png", "bust_p2": "bust.png"}[purpose]
    asynchronous = route in ASYNC_BACKENDS
    provider = ASYNC_BACKENDS[route]() if asynchronous else get_provider(route)
    model = provider.model if asynchronous else provider.cfg["model"]
    if expected_model is not None and model != expected_model:
        raise ValidationFailed("已选模型配置发生变化，请重新确认")
    provider.validate_output(req)
    key = request_key(req, route, model, provider)
    info = read_call_state(state)
    if info is None:
        if result.exists() and not raw_path.exists():
            raise UnconfirmedSubmission("已有结果无法核对来源")
        info = dict(key)
    else:
        if info["stage"] == "submitted" and not asynchronous:
            raise UnconfirmedSubmission("同步服务无法按编号恢复")
        if any(info.get(k) != v for k, v in key.items()):
            raise ValidationFailed("任务输入或模型版本已变化，不能复用旧调用")
        if info["stage"] == "ready" and result.is_file():
            if "result_sha256" in info and digest(result.read_bytes()) != info["result_sha256"]:
                raise ValidationFailed("已有输出内容发生变化")
            return result, info
    if not raw_path.exists():
        if info.get("stage") == "ready":
            raise ValidationFailed("已有回图丢失，停止重新提交")
        if info.get("stage") == "submitting":
            raise UnconfirmedSubmission("服务可能已接收任务，停止重复提交")
        start = time.monotonic()
        if asynchronous:
            if "remote_id" not in info:
                write_state(state, dict(info, stage="submitting"))
                info.update(remote_id=provider.submit(req, folder.name), stage="submitted")
                write_state(state, info)
            raw = provider.collect(info["remote_id"])
            info["alpha_source"] = "local_segmentation"
        else:
            if not provider.available():
                raise ProviderUnavailable("人物服务尚未配置")
            # Only a fresh synchronous submission consumes quota. Never charge local recovery.
            if before_submit is not None:
                before_submit()
            write_state(state, dict(info, stage="submitting"))
            response = provider.generate(req)
            raw = response.image
            info["alpha_source"] = response.parameters.get("alpha_source")
            if response.parameters.get("usage"):
                info["usage"] = response.parameters["usage"]
            if response.parameters.get("request_id"):
                info["request_id"] = response.parameters["request_id"]
        info["latency_ms"] = round((time.monotonic() - start) * 1000)
        # 将输出与其来源作为一个文件发布，保证两者能一起恢复。
        meta = PngImagePlugin.PngInfo()
        meta.add_text("generation", json.dumps(info))
        tmp = raw_path.with_suffix(".tmp")
        raw.save(tmp, "PNG", pnginfo=meta)
        tmp.replace(raw_path)
    with Image.open(raw_path) as raw:
        info = json.loads(raw.info["generation"])
        if any(info.get(k) != v for k, v in key.items()):
            raise ValidationFailed("人物图层来源不匹配")
        if raw.size != tuple(map(int, req.output["size"].split("x"))):
            raise ValidationFailed("服务回图尺寸与人物画布不一致")
        if purpose == "identity_portrait" and not raw.convert("RGBA").getchannel("A").getbbox():
            raise ValidationFailed("肖像回图为空")
        layer = normalize_person(raw) if purpose == "full_person" else raw.convert("RGBA")
    tmp = result.with_suffix(".tmp")
    layer.save(tmp, "PNG")
    tmp.replace(result)
    info.update(stage="ready", result_sha256=digest(result.read_bytes()))
    write_state(state, info)
    return result, info
