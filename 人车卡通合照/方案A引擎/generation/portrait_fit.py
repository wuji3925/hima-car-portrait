"""线下比例实验。保持头部原尺寸，只等比缩小下巴以下的整层，原图另存。"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

import build_manifest
import compose
import labeling
import qa
from .head_ratio import measure
from .person_request import pending_review
from .poster_prompts import LOCAL_PROMPTS


def _neck_edge(rgba, height):
    """在下巴附近寻找横贯人物的低代价路径。优先透明区和由亮到暗的下颌边。"""
    top, bottom = round(height * .77), round(height * 1.14)
    strip = rgba[top:bottom]
    alpha = strip[:, :, 3].astype(np.float32) / 255
    light = cv2.cvtColor(strip, cv2.COLOR_RGBA2GRAY).astype(np.float32)
    shade = cv2.GaussianBlur(light, (0, 0), max(.7, height / 280))
    gradient = -cv2.Sobel(shade, cv2.CV_32F, 0, 1, ksize=3) / 4
    y = np.arange(top, bottom)[:, None]
    cost = .018 + alpha * (1 - .94 * np.clip(gradient / 30, 0, 1))
    cost += ((y / height - 1.) ** 2) * (4 + 24 * alpha)
    # 从左到右的每一步最多移动两个像素，优先连续边界。
    width = rgba.shape[1]
    back = np.zeros(cost.shape, dtype=np.int8)
    total = cost[:, 0]
    for x in range(1, width):
        padded = np.pad(total, 2, constant_values=np.inf)
        choices = np.stack([padded[i:i + len(total)] + .045 * abs(i - 2) for i in range(5)])
        back[:, x] = np.argmin(choices, axis=0) - 2
        total = cost[:, x] + np.min(choices, axis=0)
    line = np.empty(width, dtype=int)
    line[-1] = int(total.argmin())
    for x in range(width - 1, 0, -1):
        line[x - 1] = line[x] + back[line[x], x]
    line += top
    join = np.where(rgba[line, np.arange(width), 3] > 128)[0]
    if len(join) < 2 or join[-1] - join[0] > height * .68:
        raise ValueError("无法确认颈部连接处")
    return line, int(np.median(join))


def _reduce_body(image, height, target):
    rgba = np.asarray(image)
    width, full = image.size
    if height < 48:
        raise ValueError("人物头部过小，无法定位颈部")
    line, center = _neck_edge(rgba, height)
    y = np.arange(full)[:, None]
    # 主体略微向上重叠，防止颈部产生透明缝隙。头部不重采样。
    head = rgba.copy()
    head[:, :, 3] = rgba[:, :, 3] * np.clip((line - y + 1) / 2, 0, 1)
    body = rgba.copy()
    body[:, :, 3] = rgba[:, :, 3] * (y >= line - .065 * height)
    overlap = round(.012 * height)
    factor = (height / target - height + overlap) / (full - height)
    if not .35 <= factor < 1:
        raise ValueError("比例修正超出本实验范围")
    resized = Image.fromarray(body).resize((round(width * factor), round(full * factor)), Image.Resampling.LANCZOS)
    offset = round(center * (1 - factor)), round(height * (1 - factor)) - overlap
    result = Image.new("RGBA", image.size)
    result.alpha_composite(resized, offset)
    result.alpha_composite(Image.fromarray(head))
    return result.crop(result.getchannel("A").getbbox())


def fit_small_head(layer, model_path):
    """仅修正小头样本。需要复核接缝，拒绝不可靠检测与过大改动。"""
    before = measure(layer, model_path)
    source = layer.crop(layer.getchannel("A").getbbox())
    if before["band"] == "in_range":
        if not before["agreement"]:
            raise ValueError("两档测量对是否达标存在分歧")
        return source, before, before
    if before["band"] != "small" or not before["percent_960"] or abs(before["percent_640"] - before["percent_960"]) > 2:
        raise ValueError("比例未确认或不适用，请人工复核")
    height = round(source.height * before["percent_640"] / 100)
    result = _reduce_body(source, height, .32)
    after = measure(result, model_path)
    if after["band"] != "in_range" or not after["agreement"]:
        raise ValueError("校正后比例未通过复核")
    return result, before, after


def export_job(job: Path, output: Path, model_path: Path):
    """从归档图层离线复合。核对原图、造型和车景，不接触自拍或模型服务。"""
    info = json.loads((job / "generation.json").read_text(encoding="utf-8"))
    recipe, look = info["prompt_version"], info["look"]
    original = job / "person.png"
    if (info["stage"] != "ready" or recipe not in LOCAL_PROMPTS or
            look not in LOCAL_PROMPTS[recipe] or LOCAL_PROMPTS[recipe][look] != info["sent_prompt_hash"] or
            info["result_sha256"] != sha256(original.read_bytes()).hexdigest()):
        raise ValueError("人物来源、模型状态或版本不匹配")
    with Image.open(job / "poster.png") as poster:
        combo = json.loads(poster.info["AIGC_Combination"])
        if (poster.info["AIGC_PromptHash"] != info["sent_prompt_hash"] or
                poster.info["AIGC_Model"] != info["model"] or poster.info["AIGC_Provider"] != info["provider"] or
                combo["look"].split()[0] != look):
            raise ValueError("原海报与人物版本不匹配")
        manifest = build_manifest.load_or_build()
        options = dict(model_id=combo["model_id"], color=combo["color"],
                       look_id=look, background=combo["background"])
        baseline = compose.compose(manifest, **options, person_override=original)
        if not np.array_equal(np.asarray(baseline.image.convert("RGBA")), np.asarray(poster)):
            raise ValueError("无法按原始车景和人物重建网页海报")
    with Image.open(original) as layer:
        adjusted, before, after = fit_small_head(layer, model_path)
    output.mkdir(parents=True, exist_ok=False, mode=0o700)
    path = output / "adjusted.png"
    adjusted.save(path)
    composed = compose.compose(manifest, **options, person_override=path)
    report = qa.verify(composed, manifest["rules"])
    if report["verdict"] != "PASS":
        raise ValueError("调整后车身检查未通过")
    report["person_review"] = pending_review()
    report["proportions"] = dict(before=before, after=after,
                                 adjusted=before["band"] == "small", review="待复核")
    composed.combo["local_proportions"] = ("neck-seam-v1" if before["band"] == "small" else "unchanged")
    labeling.save_person_poster(composed, output / "poster.png", info, info["spec_version"])
    (output / "qa.json").write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--detector", type=Path, required=True)
    parser.add_argument("--job", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(export_job(args.job, args.output, args.detector)["proportions"], ensure_ascii=False))
