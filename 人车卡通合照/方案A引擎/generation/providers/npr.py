"""本地传统卡通化 Provider：零凭证、零成本、确定性，作为降级链的终点。

它实现与 HTTP Provider 完全相同的端口，输出同样规格的透明头部，
因此上层无需知道这次是云端生成还是本地降级。
"""
from __future__ import annotations

import time

import numpy as np
from PIL import Image

from ..contracts import GenerationRequest, RawGeneration
from .base import HeadGenerator


class LocalNPRProvider(HeadGenerator):

    def available(self) -> bool:
        return True

    def generate(self, req: GenerationRequest) -> RawGeneration:
        import head_pipeline as hp

        started = time.time()
        photo = hp.decode_photo(req.photo_bytes)
        rgb = np.asarray(photo)
        face = hp.detect_face(rgb, req.metadata.get("manual_box"))
        box = hp.expand_head_box(face, photo.width, photo.height)
        x, y, w, h = box
        crop = rgb[y:y + h, x:x + w].copy()
        alpha, fallback = hp.grabcut_alpha(
            crop, (face[0] - x, face[1] - y, face[2], face[3])
        )
        stylized = hp.cartoonize_npr(crop, alpha)
        ref_path = req.metadata.get("style_reference_path")
        reference = Image.open(ref_path).convert("RGBA") if ref_path else None
        stylized = hp.match_tone(stylized, alpha, reference)
        rgba = Image.fromarray(np.dstack([stylized, alpha]), "RGBA")

        center = ((face[0] + face[2] / 2 - x) / max(1, w),
                  (face[1] + face[3] / 2 - y) / max(1, h))
        target = req.metadata["target_size"]
        head = hp.normalize_head(rgba, target,
                                 src_face_center=center, src_face_width=float(face[2]))
        return RawGeneration(
            image=head, provider=self.name, model="local-npr-v1",
            latency_ms=int((time.time() - started) * 1000),
            response_ref="local://npr",
            parameters={
                "already_normalized": True,
                "alignment": "face-anchor (0.58, 0.52)",
                "segmentation_fallback": fallback,
                "face_box": list(face), "head_box": list(box),
            },
        )
