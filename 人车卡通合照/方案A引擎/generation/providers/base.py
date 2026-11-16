"""所有生图供应商必须实现的端口（Port）。

业务层只认这个接口。任何新 API 只要实现 available() 与 generate()，
就能接入降级链、验收、契约测试与合成，无需改动上层一行代码。
"""
from __future__ import annotations

from abc import ABC, abstractmethod

from ..contracts import GenerationRequest, RawGeneration


class HeadGenerator(ABC):
    name: str = "base"
    version: str = "1.0"

    def __init__(self, name: str, cfg: dict):
        self.name = name
        self.cfg = cfg
        self.version = str(cfg.get("version", "1.0"))

    @abstractmethod
    def available(self) -> bool:
        """凭证/依赖是否齐备。缺凭证必须返回 False，不能抛异常阻塞降级链。"""

    @abstractmethod
    def generate(self, req: GenerationRequest) -> RawGeneration:
        """按统一请求产出一张 RGBA 图像。失败抛 GenerationError 子类。"""

    def describe(self) -> dict:
        return {
            "name": self.name,
            "kind": self.cfg.get("kind"),
            "version": self.version,
            "model": self.cfg.get("model"),
            "available": self.available(),
            "supports": self.cfg.get("supports", []),
            "synthetic": bool(self.cfg.get("synthetic", False)),
        }
