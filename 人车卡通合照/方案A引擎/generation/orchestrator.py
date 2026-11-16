"""生成编排器：业务层唯一入口。

流程固定，与供应商无关：
  look spec → 三段式提示词 + 参考图 → Provider 降级链 → 输出验收
  → 归一化/锚点对齐 → HeadAsset（带完整溯源）

上层（head_pipeline / App / 合成）只调用 generate_head()，
换 API 时这里一行都不用改。
"""
from __future__ import annotations

import base64
import io
import time
from typing import Any

from PIL import Image

from . import registry, specs, validator
from .contracts import (GenerationError, GenerationRequest, HeadAsset,
                        ReferenceImage)


def _photo_data_url(photo_bytes: bytes) -> str:
    import head_pipeline as hp
    im = hp.decode_photo(photo_bytes)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=90)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def _file_data_url(path) -> str:
    return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode()


def style_reference_enabled() -> bool:
    """是否把「该套穿搭示例头部」作为画风参考图送进模型。

    默认关闭：实测示例头部会把自带的眼镜、卷发、脸型一起搬到用户脸上，
    而且显式文字禁令压不住（详细对照见 look_specs 与 HANDOFF）。
    """
    cfg = registry.load_config()
    return str(cfg.get("style_reference", "off")).lower() in ("on", "true", "1", "auto")


def build_request(photo_bytes: bytes, look_id: str, *, attempt: int = 1,
                  manual_box=None, extra_parameters: dict | None = None,
                  prompt: str | None = None, prompt_hash: str | None = None) -> GenerationRequest:
    spec = specs.get_spec(look_id)
    use_style = style_reference_enabled()
    if prompt is None or prompt_hash is None:
        prompt, prompt_hash = specs.assemble_prompt(spec, with_style_ref=use_style)
    style_path = specs.style_reference_path(spec)
    refs = [ReferenceImage(_photo_data_url(photo_bytes), "identity", "user_upload")]
    if use_style:
        refs.append(ReferenceImage(_file_data_url(style_path), "style_pose",
                                   str(style_path.name)))
    metadata = {
        "target_size": specs.target_size(spec),
        "manual_box": manual_box,
        "look_name": spec["name"],
        "spec_reviewed": bool(spec.get("reviewed")),
    }
    # 横向锚点逐套不同（M1 偏右、F1 偏左），从该套示例头部量出来给 Provider 用
    try:
        import head_pipeline as hp
        metadata["head_anchor_x"] = hp.reference_head_geometry(style_path)["x_center"]
    except Exception:
        metadata["head_anchor_x"] = None
    if use_style:
        metadata["style_reference_path"] = str(style_path)
    return GenerationRequest(
        prompt=prompt, prompt_hash=prompt_hash, references=refs,
        photo_bytes=photo_bytes, look_id=look_id,
        spec_version=specs.spec_version(), output=specs.default_output(),
        parameters=dict(extra_parameters or {}), attempt=attempt,
        metadata=metadata,
    )


def _finish(raw, req: GenerationRequest, verdict: dict, spec: dict,
            *, degraded: bool, failures: list[dict], attempt: int) -> HeadAsset:
    already = bool(raw.parameters.get("already_normalized"))
    if already:
        head = raw.image
    else:
        import head_pipeline as hp
        head = hp.normalize_head(raw.image, req.metadata["target_size"],
                                 dst_bbox_center_x=req.metadata.get("head_anchor_x"))

    provenance = {
        "spec_version": req.spec_version,
        "look_id": req.look_id,
        "look_name": spec["name"],
        "spec_reviewed": spec.get("reviewed", False),
        "prompt_hash": req.prompt_hash,
        "prompt_chars": len(req.prompt),
        "provider": raw.provider,
        "provider_version": registry.load_config()["providers"][raw.provider].get("version", "1.0"),
        "model": raw.model,
        "response_ref": raw.response_ref,
        "alpha_source": raw.parameters.get("alpha_source"),
        "attempt": attempt,
        "attempts_failed": len(failures),
        "degraded": degraded,
        "fallback_reason": failures[0]["error"] if failures else None,
        "latency_ms": raw.latency_ms,
        "output_size": list(head.size),
        "synthetic": bool(raw.parameters.get("synthetic")),
        "alignment": raw.parameters.get("alignment", "geometric (provider output)"),
        "validation": verdict["stats"],
    }
    diagnostics = {
        "used_mode": "npr" if raw.provider in ("npr", "mock") else "ai",
        "provider": raw.provider,
        "model": raw.model,
        "prompt_hash": req.prompt_hash,
        "spec_version": req.spec_version,
        "spec_reviewed": spec.get("reviewed", False),
        "alignment": provenance["alignment"],
        "segmentation": raw.parameters.get("segmentation_fallback", None),
        "segmentation_note": (
            "GrabCut + 人脸锚点" if raw.provider == "npr" else "按服务输出和成品背景处理透明通道"
        ),
        "final_validation": {"ok": verdict["ok"], "reasons": verdict["reasons"],
                             **verdict["stats"]},
        "fallback_reason": provenance["fallback_reason"],
        "failures": failures,
        "degraded": degraded,
    }
    return HeadAsset(image=head, raw=raw.image,
                     provenance=provenance, diagnostics=diagnostics)


def generate_head(photo_bytes: bytes, look_id: str, *,
                  provider_override: str | None = None,
                  allow_fallback: bool = True,
                  manual_box: list[float] | None = None,
                  extra_parameters: dict[str, Any] | None = None) -> HeadAsset:
    spec = specs.get_spec(look_id)
    prompt, prompt_hash = specs.assemble_prompt(spec, with_style_ref=style_reference_enabled())
    chain = ([{"provider": provider_override, "max_attempts": 1}]
             if provider_override else registry.chain())
    failures: list[dict] = []
    attempt_no = 0

    def try_provider(name: str, attempts: int, degraded: bool):
        nonlocal attempt_no
        provider = registry.get_provider(name)
        if not provider.available():
            failures.append({"provider": name, "stage": "available",
                             "error": "缺少凭证或依赖，已跳过"})
            return None
        for _ in range(max(1, attempts)):
            attempt_no += 1
            req = build_request(photo_bytes, look_id, attempt=attempt_no,
                                manual_box=manual_box,
                                extra_parameters=extra_parameters,
                                prompt=prompt, prompt_hash=prompt_hash)
            try:
                raw = provider.generate(req)
                verdict = validator.validate(raw, spec)
                if not verdict["ok"]:
                    raise GenerationError("；".join(verdict["reasons"]))
                return _finish(raw, req, verdict, spec, degraded=degraded,
                               failures=list(failures), attempt=attempt_no)
            except Exception as exc:
                failures.append({"provider": name, "attempt": attempt_no,
                                 "stage": "generate/validate",
                                 "error": str(exc)[:220]})
        return None

    for item in chain:
        asset = try_provider(item["provider"], int(item.get("max_attempts", 1)), False)
        if asset:
            return asset

    if allow_fallback:
        asset = try_provider(registry.fallback_name(), 1, True)
        if asset:
            return asset
    raise GenerationError("全部生成通道失败：" + "；".join(
        f"{f['provider']}:{f['error']}" for f in failures[-4:]))


def list_providers() -> list[dict]:
    return registry.list_providers()
