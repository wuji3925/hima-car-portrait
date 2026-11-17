"""ComfyUI Provider：把另一台机器上的开源模型接成同一个 Port。

设计要点（呼应「传统 CV 管几何、AI 管风格」）：
  本地确定性管线负责人脸定位、扩框、GrabCut 抠图与人脸锚点对齐；
  ComfyUI 只负责把头部纹理风格化，低 denoise 保持几何；
  透明 alpha 由本地套回，不依赖扩散模型输出真实透明通道。

这样换任何 ComfyUI 工作流/模型，输出的规格、验收与拼接行为都不变。
"""
from __future__ import annotations

import base64
import io
import json
import os
import random
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

import numpy as np
from PIL import Image

from ..contracts import (GenerationRequest, ProviderUnavailable, RawGeneration,
                         TransportError)
from ..paths import GENERATION
from pathlib import Path
from .base import HeadGenerator


def _multipart(fields: dict, files: dict) -> tuple[bytes, str]:
    boundary = "----hima" + uuid.uuid4().hex
    buf = io.BytesIO()
    for key, value in fields.items():
        buf.write((f"--{boundary}\r\nContent-Disposition: form-data; "
                   f'name="{key}"\r\n\r\n{value}\r\n').encode())
    for key, (filename, payload, mime) in files.items():
        buf.write((f"--{boundary}\r\nContent-Disposition: form-data; "
                   f'name="{key}"; filename="{filename}"\r\n'
                   f"Content-Type: {mime}\r\n\r\n").encode())
        buf.write(payload)
        buf.write(b"\r\n")
    buf.write(f"--{boundary}--\r\n".encode())
    return buf.getvalue(), f"multipart/form-data; boundary={boundary}"


class ComfyUIProvider(HeadGenerator):
    _probe_cache: tuple[float, bool] = (0.0, False)

    def __init__(self, name, cfg):
        super().__init__(name, cfg)
        # 私有 GPU 服务直接通过本机路由，避免 macOS HTTP 代理接管 Tailscale。
        self.http = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def base_url(self) -> str:
        return (os.getenv(self.cfg.get("base_url_env", "COMFYUI_BASE_URL"), "")
                or self.cfg.get("base_url_default", "http://127.0.0.1:8188")).rstrip("/")

    def available(self) -> bool:
        now = time.time()
        if now - self._probe_cache[0] < 20:
            return self._probe_cache[1]
        ok = False
        try:
            with self.http.open(self.base_url() + "/system_stats", timeout=2) as res:
                ok = res.status == 200
        except Exception:
            ok = False
        ComfyUIProvider._probe_cache = (now, ok)
        return ok

    # ---------- ComfyUI HTTP ----------

    def _upload(self, filename: str, payload: bytes, mime: str = "image/png") -> str:
        body, ctype = _multipart(
            {"type": "input", "overwrite": "true"},
            {"image": (filename, payload, mime)},
        )
        req = urllib.request.Request(self.base_url() + "/upload/image", data=body,
                                     headers={"Content-Type": ctype})
        with self.http.open(req, timeout=60) as res:
            data = json.load(res)
        name = data.get("name")
        if not name:
            raise TransportError(f"{self.name}: /upload/image 未返回文件名")
        return str(name)

    def _injections(self) -> list[dict]:
        """通用注入规则；没有显式 injections 时由旧 node_map 兼容生成。

        这样 img2img 骨架与 Qwen-Image-Edit 这类指令编辑工作流可以共用同一个
        Provider：差异只体现在 config.json 的 injections 列表里。
        """
        if self.cfg.get("injections"):
            return list(self.cfg["injections"])
        m = self.cfg.get("node_map", {})
        mapping = [
            ("load_image", "image", "uploaded_identity", False),
            ("style_image", "image", "uploaded_style", True),
            ("positive", "text", "prompt", False),
            ("negative", "text", "negative_prompt", True),
            ("sampler", "seed", "seed", False),
            ("sampler", "denoise", "denoise", True),
            ("save", "filename_prefix", "filename_prefix", True),
        ]
        return [{"node_id": str(m[key]), "field": field,
                 "source": source, "optional": optional}
                for key, field, source, optional in mapping if key in m]

    def _workflow(self, req: GenerationRequest, image_names: dict) -> tuple[dict, int]:
        path = GENERATION / self.cfg.get("workflow", "workflows/head_img2img_api.json")
        if not path.exists():
            raise ProviderUnavailable(f"{self.name}: 工作流模板不存在 {path}")
        graph = json.loads(path.read_text(encoding="utf-8"))
        seed = int(self.cfg.get("seed", -1))
        seed = seed if seed >= 0 else random.randint(1, 2 ** 31 - 1)
        sources = {
            "uploaded_identity": image_names.get("identity"),
            "uploaded_style": image_names.get("style"),
            "prompt": req.prompt,
            "negative_prompt": self.cfg.get("negative_prompt", ""),
            "seed": seed,
            "denoise": self.cfg.get("denoise"),
            "filename_prefix": f"hima_{req.look_id}_{req.attempt}_",
        }
        for inj in self._injections():
            nid = str(inj["node_id"])
            value = sources.get(inj["source"])
            optional = bool(inj.get("optional"))
            if value is None or nid not in graph:
                if optional:
                    continue
                raise ProviderUnavailable(
                    f"{self.name}: 无法把 {inj['source']} 注入节点 {nid}.{inj['field']}；"
                    "请按 Export(API) 的实际节点 ID 更新 injections")
            graph[nid]["inputs"][inj["field"]] = value
        return graph, seed

    def _submit(self, graph: dict) -> str:
        payload = json.dumps({"prompt": graph, "client_id": uuid.uuid4().hex},
                             ensure_ascii=False).encode()
        req = urllib.request.Request(self.base_url() + "/prompt", data=payload,
                                     headers={"Content-Type": "application/json"})
        try:
            with self.http.open(req, timeout=30) as res:
                data = json.load(res)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "ignore")[:400]
            raise TransportError(f"{self.name}: /prompt 返回 {exc.code} {detail}") from exc
        if data.get("node_errors"):
            raise TransportError(f"{self.name}: 工作流节点校验失败 {str(data['node_errors'])[:300]}")
        pid = data.get("prompt_id")
        if not pid:
            raise TransportError(f"{self.name}: /prompt 未返回 prompt_id")
        return str(pid)

    def _wait(self, pid: str) -> dict:
        deadline = time.time() + float(self.cfg.get("timeout_seconds", 300))
        interval = float(self.cfg.get("poll_interval_seconds", 0.6))
        url = self.base_url() + "/history/" + urllib.parse.quote(pid)
        while time.time() < deadline:
            with self.http.open(url, timeout=15) as res:
                history = json.load(res)
            if pid in history:
                entry = history[pid]
                status = entry.get("status", {})
                if status.get("status_str") == "error" or status.get("completed") is False:
                    raise TransportError(f"{self.name}: 工作流执行失败 {str(status)[:200]}")
                if status.get("completed") is True or entry.get("outputs"):
                    return entry
            time.sleep(interval)
        raise TransportError(f"{self.name}: 等待 ComfyUI 超时")

    def _fetch_image(self, entry: dict) -> Image.Image:
        outputs = entry.get("outputs", {})
        wanted = str(self.cfg.get("node_map", {}).get("output_node", "")) or None
        images = []
        for nid, out in outputs.items():
            if wanted and nid != wanted:
                continue
            images.extend(out.get("images", []))
        if not images:
            raise TransportError(f"{self.name}: 工作流没有输出图片")
        img = images[-1]
        query = urllib.parse.urlencode({
            "filename": img.get("filename", ""),
            "subfolder": img.get("subfolder", ""),
            "type": img.get("type", "output"),
        })
        with self.http.open(self.base_url() + "/view?" + query, timeout=60) as res:
            raw = res.read(25_000_000)
        try:
            return Image.open(io.BytesIO(raw)).convert("RGBA")
        except Exception as exc:
            raise TransportError(f"{self.name}: 输出图片无法解码") from exc

    # ---------- 本地几何准备 ----------

    def _local_geometry(self, req: GenerationRequest):
        import head_pipeline as hp
        photo = hp.decode_photo(req.photo_bytes)
        rgb = np.asarray(photo)
        face = hp.detect_face(rgb, req.metadata.get("manual_box"))
        # AI 路径用紧框：头部必须占满送进模型的裁图，否则模型会把整张半身照当输入，
        # 输出的头部比例对不上模板，肩膀也会混进 alpha。
        box = hp.expand_head_box(face, photo.width, photo.height,
                                 widen=0.35, above=0.65, below=0.45)
        x, y, w, h = box
        crop = rgb[y:y + h, x:x + w].copy()
        alpha, fallback = hp.grabcut_alpha(
            crop, (face[0] - x, face[1] - y, face[2], face[3]))
        # 输入图保留完整脖子：若在这里就切到下巴，模型会学着输出一个没有脖子的头
        # 纯白底：给模型一个明确的「无背景」信号，避免它续画领口与衣服
        flat = Image.new("RGB", (w, h), (255, 255, 255))
        flat.paste(Image.fromarray(crop), mask=Image.fromarray(alpha))
        buf = io.BytesIO()
        flat.save(buf, "PNG")
        center = ((face[0] + face[2] / 2 - x) / max(1, w),
                  (face[1] + face[3] / 2 - y) / max(1, h))
        return buf.getvalue(), alpha, center, float(face[2]), fallback, (w, h)

    def generate(self, req: GenerationRequest) -> RawGeneration:
        if not self.available():
            raise ProviderUnavailable(f"{self.name}: ComfyUI 不可达（{self.base_url()}）")
        started = time.time()
        local_png, alpha, center, face_w, seg_fallback, crop_size = self._local_geometry(req)
        names = {"identity": self._upload(f"hima_{req.look_id}_{req.attempt}.png", local_png)}
        needs_style = any(i.get("source") == "uploaded_style"
                          for i in self._injections())
        if needs_style:
            style_path = req.metadata.get("style_reference_path")
            if style_path:
                names["style"] = self._upload("hima_style.png", Path(style_path).read_bytes())
        graph, seed = self._workflow(req, names)
        pid = self._submit(graph)
        entry = self._wait(pid)
        styled = self._fetch_image(entry)

        mode = self.cfg.get("alpha_mode", "local")
        import head_pipeline as hp
        face_source = "crop"
        alpha_source = "photo_crop"
        if mode == "local":
            # 指令编辑会漂移取景并把头转向，原图掩膜不再贴合 → 优先从成品重新抠
            alpha_px = (int(alpha.shape[1]), int(alpha.shape[0]))
            if styled.size != alpha_px:
                styled = styled.resize(alpha_px, Image.Resampling.LANCZOS)
            a2, ok = hp.matte_from_white(np.asarray(styled.convert("RGB")))
            if ok:
                alpha = a2
                alpha_source = "styled_matte"
            # 在成品上重新找人脸，避免沿用原裁图坐标导致头部偏小/偏位
            f2 = None
            try:
                f2 = hp.detect_face(np.asarray(styled.convert("RGB")), None)
                if f2 and f2[2] >= 24:
                    center = ((f2[0] + f2[2] / 2) / max(1, styled.width),
                              (f2[1] + f2[3] / 2) / max(1, styled.height))
                    face_w = float(f2[2])
                    face_source = "styled"
            except Exception:
                f2 = None
            # 不要再横切脖子：compose 已按「领口接合线」把衣领盖到颈部，
            # 提前横切只会让下巴在领口处露出一条硬直线，视觉上就是「拼接不上」。
            # 颈部该留多长由提示词约束，交界处由模板领口线负责。
            styled.putalpha(Image.fromarray(alpha, "L"))
            alignment = "bbox-fit to (0.50, bottom)"
        else:
            alignment = "comfy RGBA + bbox-fit"
        head = hp.normalize_head(styled, req.metadata["target_size"],
                                 src_face_center=center, src_face_width=face_w,
                                 dst_bbox_center_x=req.metadata.get("head_anchor_x"))
        return RawGeneration(
            image=head, provider=self.name,
            model=str(self.cfg.get("workflow", "comfy-workflow")),
            latency_ms=int((time.time() - started) * 1000),
            response_ref=f"comfyui://{pid}",
            parameters={
                "already_normalized": True,
                "alignment": alignment,
                "alpha_mode": mode,
                "seed": seed,
                "prompt_id": pid,
                "denoise": self.cfg.get("denoise"),
                "segmentation_fallback": seg_fallback,
                "crop_size": list(crop_size),
                "output_size": list(styled.size),
                "face_source": face_source,
                "alpha_source": alpha_source,
            },
        )
