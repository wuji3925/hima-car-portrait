"""固定夹具 Provider：离线契约测试用。

输出仓库里已验收的示例头部，明确标记 synthetic，
用来验证「换 Provider 后链路仍稳定」，不得用于任何对外交付。
"""
from __future__ import annotations

import time

from PIL import Image

from ..contracts import GenerationRequest, RawGeneration
from ..paths import HIMA
from .base import HeadGenerator


class FixtureProvider(HeadGenerator):

    def available(self) -> bool:
        return (HIMA / self.cfg.get("fixture", "")).exists()

    def generate(self, req: GenerationRequest) -> RawGeneration:
        import head_pipeline as hp

        started = time.time()
        src = Image.open(HIMA / self.cfg["fixture"]).convert("RGBA")
        head = hp.normalize_head(src, req.metadata["target_size"])
        return RawGeneration(
            image=head, provider=self.name, model="fixture-v1",
            latency_ms=int((time.time() - started) * 1000),
            response_ref="fixture://" + self.cfg["fixture"],
            parameters={"already_normalized": True, "synthetic": True,
                        "alignment": "geometric"},
        )
