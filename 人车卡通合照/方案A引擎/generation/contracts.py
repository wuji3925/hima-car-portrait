"""生成子系统的稳定契约。

这里的类型对所有 Provider、所有穿搭、所有上层调用方保持一致。
生图 API 可以换，但这些类型不能随供应商变化——这是「稳定产出」的基础。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from PIL import Image


class GenerationError(Exception):
    """生成子系统基础异常。"""


class ProviderUnavailable(GenerationError):
    """缺少凭证或配置，该 Provider 本次不可用。"""


class TransportError(GenerationError):
    """网络/接口/响应解析失败。"""


class ValidationFailed(GenerationError):
    """生图结果未通过输出验收。"""


@dataclass(frozen=True)
class ReferenceImage:
    data_url: str
    role: str                 # identity | style_pose | auxiliary
    source: str = ""


@dataclass
class GenerationRequest:
    """传给任意 Provider 的唯一输入结构，不含任何供应商私有字段。"""
    prompt: str
    prompt_hash: str
    references: list[ReferenceImage]
    photo_bytes: bytes           # 原始上传照片；本地 Provider 与 HTTP Provider 共用
    look_id: str
    spec_version: str
    output: dict[str, Any]      # {"size": "1024x1024", "transparent": True, "format": "png"}
    parameters: dict[str, Any]  # 供应商透传参数（seed / size / strength ...）
    attempt: int = 1
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class RawGeneration:
    """Provider 的原始产出，统一为 RGBA 图像 + 溯源信息。"""
    image: Image.Image
    provider: str
    model: str
    latency_ms: int
    response_ref: str = ""
    parameters: dict[str, Any] = field(default_factory=dict)


@dataclass
class HeadAsset:
    """编排器交付给合成层的最终产物。"""
    image: Image.Image         # 已按 look spec 归一/锚点对齐的透明 RGBA
    raw: Image.Image | None    # Provider 原始输出，供人工评审
    provenance: dict[str, Any]
    diagnostics: dict[str, Any]

    @property
    def provider(self) -> str:
        return str(self.provenance.get("provider", ""))

    @property
    def degraded(self) -> bool:
        return bool(self.provenance.get("degraded"))
