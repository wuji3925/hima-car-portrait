"""供应商无关的头部生成子系统。

上层只依赖 contracts 里的类型与 orchestrator.generate_head，
更换生图 API 只需改 config.json 或新增一个 Provider 实现。
"""
import sys

from .paths import ENGINE

if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from .contracts import (  # noqa: E402
    GenerationRequest, HeadAsset, RawGeneration, ReferenceImage,
    GenerationError, ProviderUnavailable, ValidationFailed, TransportError,
)
from .orchestrator import generate_head, list_providers  # noqa: E402

__all__ = [
    "GenerationRequest", "HeadAsset", "RawGeneration", "ReferenceImage",
    "GenerationError", "ProviderUnavailable", "ValidationFailed", "TransportError",
    "generate_head", "list_providers", "ENGINE",
]
