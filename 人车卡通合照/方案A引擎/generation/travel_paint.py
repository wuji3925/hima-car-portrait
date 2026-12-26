"""旅行人格的本机绘图。安装阶段核验的模型只通过本地路径加载。"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import threading
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

MODEL = "3d-cartoon-vision-softedge-v1"
MANIFEST = json.loads(
    Path(__file__).with_name("paint_models.json").read_text(encoding="utf-8")
)
PROMPT = (
    "solo portrait of one person looking straight at viewer, both eyes looking into the camera, gentle subtle smile, "
    "charming expressive brown eyes, natural face, slightly stylized animated film character, fine painterly hair, "
    "golden backlight, soft shading, healthy matte skin, plain light background, high quality"
)
FINISH = (
    "head and shoulders portrait of one person, animated feature film character design, gentle smile, "
    "lively brown eyes, soft cheeks, natural skin tone, expressive face, detailed hair strands, "
    "golden rim lighting, dimensional matte texture, cream background, beautiful digital painting"
)
AVOID = (
    "photo, photorealistic, toddler, baby, child, doll, anime, wrinkled skin, exaggerated features, "
    "plastic skin, facepaint, lipstick, tattoo, stickers, glitter, blush, pale eyes, red eyes, crossed eyes, "
    "asymmetry, spots, text, neckwear, mask, nsfw, nude, low quality, bad face, blurred eyes , side gaze, looking away, blue eyes, asymmetric eyes, wide smile"
)


def resources():
    for folder, spec in MANIFEST.items():
        for name, info in spec["files"].items():
            url = f"https://huggingface.co/{spec['repo']}/resolve/{spec['revision']}/{name}"
            yield Path(folder, name), url, info["bytes"], info["sha256"]


def valid(path, size, digest):
    if not path.is_file() or path.stat().st_size != size:
        return False
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() == digest


def check(root):
    for name, _, size, digest in resources():
        if not valid(root / name, size, digest):
            raise ValueError(
                f"绘图资源缺失或版本不符，请运行 python -m generation.prepare_selfie 重新安装 {name}"
            )


def outline(image):
    """给绘图模型约束原有发型、镜框、嘴角和五官轮廓。"""
    gray = cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2GRAY)
    lines = cv2.Canny(cv2.GaussianBlur(gray, (5, 5), 1.8), 18, 42)
    soft = cv2.dilate(lines, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    return Image.fromarray(cv2.GaussianBlur(soft, (7, 7), 1.45)).convert("RGB")


def layout(rgb, labels, distance):
    """去掉杂乱背景，固定脸部占幅。只用作绘图底稿，不直接进入海报。"""
    sky = cv2.GaussianBlur((labels == 0).astype(np.float32), (0, 0), 2.5)[:, :, None]
    portrait = rgb * (1 - sky) + np.float32([224, 220, 210]) * sky
    y, x = np.indices((512, 512), dtype=np.float32)
    u, v = (x - 256) / distance, (y - 253) / distance
    sx, sy = x.copy(), y.copy()
    for side in (-0.5, 0.5):
        dx = u - side
        k = 0.165 * np.exp(-((dx / 0.392) ** 2 + (v / 0.32) ** 2))
        sx -= dx * distance * k
        sy -= v * distance * k * 1.17
    light = (
        (portrait - 120) * 1.04
        + 120
        - 20 * ((x - 256) / 512)[:, :, None]
        + np.float32([7, 2, -2])
    )
    posed = cv2.remap(np.clip(light, 0, 255).astype("uint8"), sx, sy, cv2.INTER_CUBIC)
    source = Image.fromarray(posed).resize((628, 596), Image.Resampling.LANCZOS)
    return source.crop((58, 57, 570, 569)).resize((448, 448), Image.Resampling.LANCZOS)


def load_pipeline(root):
    import torch
    from diffusers import (
        ControlNetModel,
        DPMSolverMultistepScheduler,
        StableDiffusionControlNetImg2ImgPipeline,
    )
    from diffusers.pipelines.stable_diffusion.safety_checker import (
        StableDiffusionSafetyChecker,
    )
    from transformers import CLIPImageProcessor

    device = (
        "mps"
        if torch.backends.mps.is_available()
        else "cuda"
        if torch.cuda.is_available()
        else "cpu"
    )
    dtype = torch.float32 if device == "cpu" else torch.float16
    opts = {"torch_dtype": dtype, "local_files_only": True, "use_safetensors": True}
    base = root / "base"
    edge = ControlNetModel.from_pretrained(root / "edge", variant="fp16", **opts)
    safety = StableDiffusionSafetyChecker.from_pretrained(
        base / "safety_checker", variant="fp16", **opts
    )
    processor = CLIPImageProcessor.from_pretrained(
        base / "feature_extractor", local_files_only=True
    )
    pipe = StableDiffusionControlNetImg2ImgPipeline.from_single_file(
        str(root / "cartoon/3dCartoonVision_v10.safetensors"),
        config=str(base),
        controlnet=edge,
        safety_checker=safety,
        feature_extractor=processor,
        local_files_only=True,
        torch_dtype=dtype,
    )
    pipe.scheduler = DPMSolverMultistepScheduler.from_config(
        pipe.scheduler.config,
        algorithm_type="dpmsolver++",
        use_karras_sigmas=False,
        timestep_spacing="trailing",
        solver_type="midpoint",
    )
    pipe.set_progress_bar_config(disable=True)
    return pipe.to(device)


class Painter:
    """单个绘图队列共用权重。空闲时释放显存，不缓存请求、特征或成片。"""

    def __init__(self, root):
        self.root = root
        check(root)
        for dep in ("torch", "diffusers", "transformers", "accelerate", "safetensors"):
            if not importlib.util.find_spec(dep):
                raise ImportError(f"缺少 {dep}，请安装 requirements-selfie.txt")
        self.pipe = self.timer = None
        self.lock = threading.Lock()

    def release(self):
        import torch

        with self.lock:
            if self.timer is not threading.current_thread():
                return
            self.pipe = self.timer = None
            if torch.backends.mps.is_available():
                torch.mps.empty_cache()
            elif torch.cuda.is_available():
                torch.cuda.empty_cache()

    def _release_when_idle(self):
        self.timer = threading.Timer(90, self.release)
        self.timer.daemon = True
        self.timer.start()

    def warm(self):
        """选照时只读模型，不接收照片或生成任何图像。"""
        import torch

        with self.lock, torch.inference_mode():
            if self.timer:
                self.timer.cancel()
            try:
                if self.pipe is None:
                    self.pipe = load_pipeline(self.root)
            finally:
                self._release_when_idle()

    def paint(self, image, *, progress=None):
        return self._run(
            image,
            PROMPT,
            steps=16,
            strength=0.64,
            outline_weight=0.48,
            guidance=5.1,
            seed=51721,
            progress=progress,
        )

    def finish(self, image):
        return self._run(
            image,
            FINISH,
            steps=8,
            strength=0.275,
            outline_weight=0.45,
            guidance=4.8,
            seed=721,
        )

    def _run(
        self,
        image,
        prompt,
        *,
        steps,
        strength,
        outline_weight,
        guidance,
        seed,
        progress=None,
    ):
        import torch

        def report(pipe, step, timestep, state):
            # 只报告已经完成的采样次数，回调不保存图像或中间张量。
            progress(step + 1, pipe.num_timesteps)
            return state

        with self.lock, torch.inference_mode():
            if self.timer:
                self.timer.cancel()
            try:
                if self.pipe is None:
                    self.pipe = load_pipeline(self.root)
                output = self.pipe(
                    prompt=prompt,
                    negative_prompt=AVOID,
                    image=image,
                    control_image=outline(image),
                    controlnet_conditioning_scale=outline_weight,
                    control_guidance_end=0.84,
                    num_inference_steps=steps,
                    strength=strength,
                    guidance_scale=guidance,
                    generator=torch.Generator("cpu").manual_seed(seed),
                    callback_on_step_end=report if progress else None,
                    callback_on_step_end_tensor_inputs=[],
                )
                if output.nsfw_content_detected != [False]:
                    raise ValueError("这张照片未能完成绘制")
                return output.images[0]
            finally:
                if self.pipe is not None:
                    # 多步采样器默认会保留末次预测。每位访客只共用初始配置和权重。
                    self.pipe.scheduler = type(self.pipe.scheduler).from_config(
                        self.pipe.scheduler.config
                    )
                # 肖像与精绘的画幅不同，及时归还未使用的统一内存给浏览器。
                if prompt == PROMPT and torch.backends.mps.is_available():
                    torch.mps.empty_cache()
                self._release_when_idle()
