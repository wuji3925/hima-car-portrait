"""在独立 GPU 环境运行官方 PhotoMaker；不作为公网 API，所有权重由本地显式指定。

示例（在引擎目录）：
python generation/research/photomaker_probe.py --version v2 --base MODEL_SNAPSHOT \
  --adapter photomaker-v2.bin --photo selfie.jpg --gender man --out output/pm-test \
  --face-root FACE_MODEL_ROOT --face-model buffalo_l
依赖与 GPU 可用性由 Windows 单独验证，不能把本脚本存在等同于模型可用。
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import subprocess
import time
from pathlib import Path


def arguments(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--version", choices=("v1", "v2"), required=True)
    p.add_argument("--base", type=Path, required=True, help="本地 Diffusers SDXL 快照目录")
    p.add_argument("--adapter", type=Path, required=True)
    p.add_argument("--photo", type=Path, required=True)
    p.add_argument("--gender", choices=("man", "woman"), required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--face-root", type=Path)
    p.add_argument("--face-model")
    p.add_argument("--steps", type=int, default=30)
    p.add_argument("--merge-step", type=int, default=5)
    p.add_argument("--seed", type=int, default=123456789)
    p.add_argument("--size", type=int, default=768)
    p.add_argument("--style", choices=("neutral", "cartoon"), default="cartoon")
    args = p.parse_args(argv)
    if not 0 <= args.merge_step < args.steps:
        p.error("merge-step 必须小于采样步数")
    if args.size < 512 or args.size % 64:
        p.error("size 必须至少 512 且为 64 的倍数")
    for name in ("base", "adapter", "photo"):
        if not getattr(args, name).exists():
            p.error(name + " 本地文件不存在")
    if args.version == "v2":
        if not args.face_root or not args.face_model:
            p.error("V2 需要显式指定已有本地人脸模型根目录和模型包名")
        directory = args.face_root / "models" / args.face_model
        if len(list(directory.glob("*.onnx"))) < 2:
            p.error("人脸模型包未就绪，不自动下载或切换人脸模型")
    return args


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main(argv=None):
    args = arguments(argv)
    # 故意延迟导入，避免给现有网页环境引入 Torch/InsightFace 依赖。
    import numpy as np
    import torch
    from PIL import Image, ImageOps
    from diffusers import EulerDiscreteScheduler
    from photomaker import PhotoMakerStableDiffusionXLPipeline
    if not torch.cuda.is_available():
        raise RuntimeError("这轮实验要求独立 CUDA 调试环境")
    image = ImageOps.exif_transpose(Image.open(args.photo)).convert("RGB")
    image.thumbnail((1024, 1024))
    extra = {}
    if args.version == "v2":
        from photomaker import FaceAnalysis2, analyze_faces
        # 人脸检测先用 CPU，避免与 8GB 绘图显存争用。
        detector = FaceAnalysis2(name=args.face_model, root=str(args.face_root),
                                 providers=["CPUExecutionProvider"],
                                 allowed_modules=["detection", "recognition"])
        detector.prepare(ctx_id=-1, det_size=(640, 640))
        faces = analyze_faces(detector, np.asarray(image)[:, :, ::-1].copy())
        if len(faces) != 1:
            raise ValueError("参考照必须检测到且仅有一张人脸，不能静默换成模板脸")
        extra["id_embeds"] = torch.from_numpy(faces[0]["embedding"]).unsqueeze(0)
    pipe = PhotoMakerStableDiffusionXLPipeline.from_pretrained(
        str(args.base), torch_dtype=torch.float16, local_files_only=True)
    pipe.load_photomaker_adapter(str(args.adapter.parent), weight_name=args.adapter.name,
                                trigger_word="img", pm_version=args.version,
                                local_files_only=True)
    if args.version == "v1":
        # V1 每张参考图产生一个 token，当前上游 pipeline 默认按 V2 的两个展开。
        pipe.num_tokens = 1
    pipe.fuse_lora()
    pipe.scheduler = EulerDiscreteScheduler.from_config(pipe.scheduler.config)
    pipe.enable_vae_slicing()
    pipe.enable_vae_tiling()
    pipe.enable_model_cpu_offload()
    # PhotoMaker 的附加 ID 编码器不在 SDXL 默认 offload 链中，单独挂卸载钩子。
    from accelerate import cpu_offload
    cpu_offload(pipe.id_encoder, execution_device=torch.device("cuda"), offload_buffers=True)
    style = ("softly rendered 3D animated character portrait, subtle stylization, "
             "recognizable facial proportions, restrained eye size, "
             if args.style == "cartoon" else "portrait photograph, ")
    prompt = style + f"a {args.gender} img, head and shoulders, looking toward camera, soft daylight, plain light background"
    negative = "deformed face, duplicate person, text, watermark, cropped head, oversized eyes"
    torch.cuda.reset_peak_memory_stats()
    start = time.monotonic()
    result = pipe(prompt=prompt, negative_prompt=negative, input_id_images=[image],
                  num_images_per_prompt=1, num_inference_steps=args.steps,
                  start_merge_step=args.merge_step, guidance_scale=5.0,
                  height=args.size, width=args.size,
                  generator=torch.Generator(device="cpu").manual_seed(args.seed), **extra).images[0]
    elapsed = time.monotonic() - start
    args.out.mkdir(parents=True, exist_ok=True)
    result.save(args.out / "portrait.png")
    packages = {}
    for name in ("torch", "diffusers", "transformers", "accelerate", "peft", "insightface", "onnxruntime"):
        try:
            packages[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            pass
    try:
        import photomaker
        package_root = Path(photomaker.__file__).resolve().parent
        revision = subprocess.run(["git", "-C", str(package_root), "rev-parse", "HEAD"],
                                  capture_output=True, text=True).stdout.strip()
    except Exception:
        revision = "unknown"
    report = {"provider": "photomaker-research", "version": args.version,
              "base": str(args.base), "adapter_sha256": digest(args.adapter),
              "input_sha256": digest(args.photo), "photomaker_revision": revision,
              "face_model": args.face_model if args.version == "v2" else None,
              "prompt": prompt, "negative_prompt": negative, "seed": args.seed,
              "steps": args.steps, "merge_step": args.merge_step, "size": args.size,
              "seconds": round(elapsed, 2),
              "peak_allocated_bytes": torch.cuda.max_memory_allocated(),
              "peak_reserved_bytes": torch.cuda.max_memory_reserved(),
              "packages": packages, "identity_review": "pending", "public_route_enabled": False}
    (args.out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps({"result": str(args.out / "portrait.png"), "seconds": report["seconds"],
                      "identity_review": "pending"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
