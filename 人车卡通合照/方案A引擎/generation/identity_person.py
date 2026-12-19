"""单独建立自拍的卡通身份，再以去头身体参考生成完整人物。

这是 Qwen 研发通道，不代表已集成 PhotoMaker 或通过人脸相似度验收。
每阶段保存远端编号与结果，恢复时不重复提交已经完成的阶段。
"""
from __future__ import annotations

import hashlib
import io
import json
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

import compose
import head_pipeline as hp
from . import registry
from .paths import GENERATION

PIPELINE = "qwen_identity_person_v1"
PORTRAIT_PROMPT = (
    "Stylize this exact photograph into a softly rendered 3D animated portrait. "
    "Keep the same recognizable person, the same facial proportions, hairstyle, "
    "age, expression and all visible details. Keep the original clothing and framing. "
    "Change only the rendering style. Simple light background."
)
NEGATIVE = "cropped feet, extra limbs, duplicate person, text, watermark"


def identity_crop(photo_bytes, *, require_single=False):
    """保留发顶、耳朵、下颌和颈部，避免全身自拍的人脸在参考图中太小。"""
    photo = hp.decode_photo(photo_bytes)
    face = hp.detect_face(np.asarray(photo), require_single=require_single)
    return crop_identity_box(photo, face)


def crop_identity_box(photo, face):
    """网页和离线流程共用同一套头部外扩比例。"""
    x, y, w, h = hp.expand_head_box(face, *photo.size, widen=.45, above=.75, below=.65)
    cropped = photo.crop((x, y, x + w, y + h))
    cropped.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
    return cropped


def body_reference(manifest, look_id):
    """只提供服装/身体，移除母图头部所在整块区域，保留原构图留空。"""
    from .person import template
    look = manifest["looks"][look_id]
    model = template(manifest, look_id)
    if look["分层模式"] == "combined":
        cutoff = look["示例头部原图框"][3]
    else:
        fit = look["适配"]["stelato-g9"]
        canvas = Image.new("RGBA", tuple(manifest["canvas"]))
        compose._paste_separate_person(canvas, manifest, look_id, fit, None)
        top = canvas.getchannel("A").getbbox()[1]
        rect = fit["示例头部矩形"]
        cutoff = rect[1] + rect[3] - top
    ImageDraw.Draw(model).rectangle((0, 0, model.width, cutoff), fill=(0, 0, 0, 0))
    model.thumbnail((608, 1040), Image.Resampling.LANCZOS)
    plate = Image.new("RGB", (672, 1104), "white")
    plate.paste(model, ((672 - model.width) // 2, (1104 - model.height) // 2), model)
    return plate


def portrait_graph(identity_name, prefix):
    graph = json.loads((GENERATION / "workflows/qwen_image_edit_api.json").read_text())
    graph["1"]["inputs"]["image"] = identity_name
    graph["11"]["inputs"]["prompt"] = PORTRAIT_PROMPT
    graph["12"]["inputs"]["prompt"] = "changed identity, different person, altered features, distorted face"
    graph["15"]["inputs"]["filename_prefix"] = prefix
    return graph


def person_graph(identity_name, body_name, instruction, prefix):
    graph = portrait_graph(identity_name, prefix)
    graph["20"] = {"class_type": "LoadImage", "inputs": {"image": body_name}}
    graph["21"] = {"class_type": "FluxKontextImageScale", "inputs": {"image": ["20", 0]}}
    graph["10"] = {"class_type": "EmptySD3LatentImage",
                   "inputs": {"width": 768, "height": 1280, "batch_size": 1}}
    for node in ("11", "12"):
        graph[node]["inputs"]["image2"] = ["21", 0]
    graph["11"]["inputs"]["prompt"] = (
        "Picture 1 is the only source of the person's identity and head appearance. "
        "Extend this exact cartoon person into a complete full-body character. "
        "Keep the same recognizable face, head silhouette, hairline, haircut, "
        "facial proportions, age and visible details from Picture 1. "
        "Picture 2 is a headless clothing and pose reference. " + instruction +
        " Follow Picture 2's body posture, soft 3D rendering and proportions. "
        "A gently enlarged head, about 4.5 heads tall. "
        "Naturally connected head, neck and shoulders. Complete head to shoes, "
        "one person, plain white background."
    )
    graph["12"]["inputs"]["prompt"] = NEGATIVE
    return graph


def _write(path, info):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(info, ensure_ascii=False, indent=2))
    tmp.replace(path)


def generate(photo_bytes, look_id, manifest, folder, checkpoint):
    from .person import specs, segment
    provider = registry.get_provider("comfyui")
    source_specs = specs()
    source = source_specs["looks"][look_id]
    track = folder / "remote.json"
    started = time.monotonic()
    expected = {"pipeline": PIPELINE, "look": look_id,
                "input_sha256": hashlib.sha256(photo_bytes).hexdigest(),
                "spec_version": source_specs["version"]}
    if track.exists():
        info = json.loads(track.read_text())
        if any(info.get(k) != v for k, v in expected.items()):
            raise ValueError("身份任务的照片或版本不匹配，请重新提交")
    else:
        info = {**expected, "stages": {}, "identity_review": "pending"}

    def save():
        _write(track, info)
        checkpoint(info)

    def upload(image, role):
        buffer = io.BytesIO()
        image.save(buffer, "PNG")
        return provider._upload(f"{folder.name}_{role}.png", buffer.getvalue())

    def run_stage(name, graph_factory):
        path = folder / (name + ".png")
        stage = info["stages"].get(name)
        if stage is None:
            graph = graph_factory()
            stage = {"prompt_id": provider._submit(graph),
                     "prompt_hash": hashlib.sha256(graph["11"]["inputs"]["prompt"].encode()).hexdigest(),
                     "graph_hash": hashlib.sha256(json.dumps(graph, sort_keys=True).encode()).hexdigest(),
                     "model": graph["7"]["inputs"]["unet_name"],
                     "seed": graph["13"]["inputs"]["seed"]}
            info["stages"][name] = stage
            info.update({k: stage[k] for k in ("prompt_id", "prompt_hash", "model", "seed")})
            info["active_stage"] = name
            save()
        if not path.exists():
            deadline = time.monotonic() + 900
            while True:
                try:
                    image = provider._fetch_image(provider._wait(stage["prompt_id"]))
                    image.save(path)
                    break
                except (TimeoutError, OSError):
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(3)
        stage["status"] = "downloaded"
        info["active_stage"] = name
        save()
        return Image.open(path).convert("RGB")

    portrait = run_stage("identity_portrait", lambda: portrait_graph(
        upload(identity_crop(photo_bytes), "identity"), "hima_identity_" + folder.name))
    raw = run_stage("raw", lambda: person_graph(
        upload(portrait, "cartoon_identity"), upload(body_reference(manifest, look_id), "body"),
        source.get("identity_instruction", source["instruction"]), "hima_person_" + folder.name))
    result = segment(raw)
    result.save(folder / "person.png")
    info["elapsed_seconds"] = round(time.monotonic() - started, 2)
    info["active_stage"] = "complete"
    save()
    return folder / "person.png", info


def main():
    import argparse
    import build_manifest
    from .person import specs
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--photo", type=Path, required=True)
    parser.add_argument("--look", choices=tuple(specs()["looks"]), required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    result, info = generate(args.photo.read_bytes(), args.look, build_manifest.load_or_build(),
                            args.out, lambda state: print(json.dumps(
                                {"stage": state.get("active_stage"), "prompt_id": state.get("prompt_id")}), flush=True))
    print(json.dumps({"result": str(result), "identity_review": info["identity_review"]}))


if __name__ == "__main__":
    main()
