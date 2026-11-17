"""用母图控制全身造型，照片控制身份，生成后等比定位。"""
from __future__ import annotations

import hashlib
import io
import json
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

import build_manifest as mf
import compose
import head_pipeline as hp
from . import registry
from .paths import GENERATION


def specs():
    return json.loads((GENERATION / "person_specs.json").read_text(encoding="utf-8"))


def template(manifest, look_id):
    look = manifest["looks"][look_id]
    if look["分层模式"] == "combined":
        return compose._build_person(manifest, look_id, None)
    canvas = Image.new("RGBA", tuple(manifest["canvas"]))
    fit = look["适配"]["stelato-g9"]
    compose._paste_separate_person(canvas, manifest, look_id, fit, None)
    return canvas.crop(canvas.getchannel("A").getbbox())


def foot_center(image):
    a = np.asarray(image.getchannel("A"))
    rows, cols = np.where(a > 128)
    if not len(rows):
        raise ValueError("人物透明图层为空")
    return float(np.median(cols[rows > rows.max() - max(2, image.height * .055)]))


def place_person(path, manifest, look_id, model_id):
    fit = manifest["looks"][look_id]["适配"][model_id]
    target = Image.new("RGBA", tuple(manifest["canvas"]))
    if fit["rect_schema"] == "separate":
        compose._paste_separate_person(target, manifest, look_id, fit, None)
    else:
        source = template(manifest, look_id)
        x, y, w, h = fit["人物矩形"]
        target.alpha_composite(source.resize((w, h), Image.Resampling.LANCZOS), (x, y))
    bbox = target.getchannel("A").getbbox()
    full = Image.open(path).convert("RGBA")
    full = full.crop(full.getchannel("A").getbbox())
    height = bbox[3] - bbox[1]
    width = round(height * full.width / full.height)
    full = full.resize((width, height), Image.Resampling.LANCZOS)
    left = round(foot_center(target) - foot_center(full))
    if left < 0 or left + width > target.width:
        raise ValueError("人物姿势超出画幅，请重新生成")
    return full, (left, bbox[1])


def segment(image):
    rgb = np.array(image.convert("RGB"))
    value = rgb.min(axis=2)
    mask = np.full(value.shape, cv2.GC_PR_FGD, np.uint8)
    mask[value > 235] = cv2.GC_PR_BGD
    mask[value > 251] = cv2.GC_BGD
    mask[value < 135] = cv2.GC_FGD
    mask[:3] = cv2.GC_BGD
    mask[-3:] = cv2.GC_BGD
    mask[:, :3] = cv2.GC_BGD
    mask[:, -3:] = cv2.GC_BGD
    cv2.grabCut(rgb, mask, None, np.zeros((1, 65)), np.zeros((1, 65)),
                5, cv2.GC_INIT_WITH_MASK)
    foreground = np.uint8((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(foreground)
    if count < 2:
        raise ValueError("人物未能从背景分离，请再试一次")
    alpha = np.uint8(labels == 1 + np.argmax(stats[1:, 4])) * 255
    image = image.convert("RGBA")
    image.putalpha(Image.fromarray(cv2.GaussianBlur(alpha, (3, 3), .65)))
    box = image.getchannel("A").getbbox()
    if not box or box[3] - box[1] < image.height * .5:
        raise ValueError("人物不完整，请重新生成")
    return image.crop(box)


def generate(photo_bytes, look_id, manifest, folder, checkpoint):
    """checkpoint 保存远端任务号，断线或重启后可查询原任务。"""
    provider = registry.get_provider("comfyui")
    source = specs()["looks"][look_id]
    track = folder / "remote.json"
    started = time.monotonic()
    if track.exists():
        info = json.loads(track.read_text())
    else:
        photo = hp.decode_photo(photo_bytes)
        photo.thumbnail((1024, 1024))
        model = template(manifest, look_id)
        model.thumbnail((608, 1040))
        plate = Image.new("RGB", (672, 1104), "white")
        plate.paste(model, ((672 - model.width) // 2, (1104 - model.height) // 2), model)
        def upload(image, role):
            buffer = io.BytesIO()
            image.save(buffer, "PNG")
            return provider._upload(f"{folder.name}_{role}.png", buffer.getvalue())
        style_name = upload(plate, "style")
        identity_name = upload(photo, "identity")
        graph = json.loads((GENERATION / "workflows/qwen_image_edit_api.json").read_text())
        graph["1"]["inputs"]["image"] = identity_name
        graph["20"] = {"class_type": "LoadImage", "inputs": {"image": style_name}}
        graph["21"] = {"class_type": "FluxKontextImageScale", "inputs": {"image": ["20", 0]}}
        graph["10"] = {"class_type": "EmptySD3LatentImage",
                       "inputs": {"width": 768, "height": 1280, "batch_size": 1}}
        prompt = (
            "把第一张照片里的本人画成完整的立体卡通角色。"
            + ("这是一位男性。" if source["gender"] == "男" else "这是一位女性。") +
            "第二张只参考服装、动作、头身比例、布纹、柔和暖光和立体画风。"
            "脸型、眉眼、鼻子、嘴和整个发型都按第一张本人保留。"
            "尤其照第一张画发长、发色与刘海，眼镜也按第一张实际情况保留。"
            + source["instruction"] +
            "白底单人立绘，从头顶到鞋底全身完整入画。"
        )
        for node in ("11", "12"):
            graph[node]["inputs"]["image2"] = ["21", 0]
        graph["11"]["inputs"]["prompt"] = prompt
        graph["12"]["inputs"]["prompt"] = "cropped feet, extra limbs, duplicate person, text, watermark"
        graph["13"]["inputs"]["seed"] = 123456789
        graph["15"]["inputs"]["filename_prefix"] = "hima_person_" + folder.name
        info = {"prompt_id": provider._submit(graph), "look": look_id,
                "prompt_hash": hashlib.sha256(prompt.encode()).hexdigest(),
                "spec_version": specs()["version"],
                "model": graph["7"]["inputs"]["unet_name"],
                "seed": graph["13"]["inputs"]["seed"]}
        track.write_text(json.dumps(info, ensure_ascii=False))
    checkpoint(info)
    # 取历史的瞬时网络错误可恢复，复用原 GPU 任务。
    deadline = time.monotonic() + 900
    while True:
        try:
            entry = provider._wait(info["prompt_id"])
            raw = provider._fetch_image(entry)
            break
        except (TimeoutError, OSError):
            if time.monotonic() >= deadline:
                raise
            time.sleep(3)
    raw.save(folder / "raw.png")
    result = segment(raw)
    result.save(folder / "person.png")
    info["elapsed_seconds"] = round(time.monotonic() - started, 2)
    return folder / "person.png", info
