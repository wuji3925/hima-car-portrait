"""本地配对验证。只读已完成的 H4.7 原版任务，不触发模型或改写任务。"""

from __future__ import annotations

import argparse
import json
import shutil
from hashlib import sha256
from pathlib import Path

import numpy as np
from PIL import Image

import build_manifest
import compose
import labeling
import qa

from . import local_portrait, neck_fit
from .person_request import pending_review


def export_job(job: Path, output: Path, detector: Path, *, studio=False):
    info = json.loads((job / "generation.json").read_text(encoding="utf-8"))
    source, adjusted = job / "person.png", job / "adjusted.png"
    look = info["look"]
    expected = local_portrait.PROMPTS[local_portrait.RECIPE].get(look)
    if (
        not expected
        or info["stage"] != "ready"
        or info["provider"] != local_portrait.PROVIDER
        or info["model"] != local_portrait.MODEL
        or info["prompt_version"] != local_portrait.RECIPE
        or info["sent_prompt_hash"] != expected
        or info["reference_mode"] != "T03"
        or info["result_sha256"] != sha256(source.read_bytes()).hexdigest()
    ):
        raise ValueError("输入必须是已完成的 H4.7 薄涂原版双图任务")
    with Image.open(source) as raw, Image.open(adjusted) as frozen:
        replay, proportions = neck_fit.fit_person(raw, detector)
        if replay.mode != frozen.mode or replay.size != frozen.size or replay.tobytes() != frozen.tobytes():
            raise ValueError("归档人物与冻结的 V3 校正结果不符")
    manifest = build_manifest.load_or_build()
    with Image.open(job / "poster.png") as poster:
        combo = json.loads(poster.info["AIGC_Combination"])
        if (
            combo.get("local_proportions") != neck_fit.VERSION
            or combo["look"].split()[0] != look
            or poster.info["AIGC_PromptHash"] != expected
            or poster.info["AIGC_Model"] != info["model"]
            or poster.info["AIGC_Provider"] != info["provider"]
        ):
            raise ValueError("原海报与人物版本不匹配")
        opts = {
            "model_id": combo["model_id"],
            "color": combo["color"],
            "background": combo["background"],
            "look_id": look,
            "person_override": adjusted,
        }
        before = compose.compose(manifest, **opts)
        if (
            before.image.size != poster.size
            or before.image.tobytes() != poster.tobytes()
            or qa.verify(before, manifest["rules"])["verdict"] != "PASS"
        ):
            raise ValueError("校正前基线无法按原车景复现")
    result = compose.compose(manifest, **opts, door_contact=True,
                             studio_detector=detector if studio else None)
    result.combo["local_proportions"] = neck_fit.VERSION
    report = qa.verify(result, manifest["rules"])
    if report["verdict"] != "PASS":
        raise ValueError("交互版未通过车辆检查")
    # 两次常规验车都通过，仍可能有新增阴影透过轮胎的半透明边缘。
    shared = (before.car_alpha > 0) & (before.overlay_alpha == 0) & (result.overlay_alpha == 0)
    if not shared.any() or not np.array_equal(
        np.asarray(before.image)[shared], np.asarray(result.image)[shared]
    ):
        raise ValueError("前后共同可见的车身像素发生变化")
    report.update(
        person_review=pending_review(), proportions=proportions, shared_vehicle_pixels=int(shared.sum())
    )
    output.mkdir(parents=True, exist_ok=False, mode=0o700)
    shutil.copyfile(job / "poster.png", output / "before.png")
    labeling.save_person_poster(result, output / "poster.png", info, info["spec_version"])
    (output / "qa.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--detector", required=True, type=Path)
    parser.add_argument("--studio", action="store_true", help="导出含视线和自适应题签的互动成片")
    args = parser.parse_args()
    checks = export_job(args.job, args.output, args.detector, studio=args.studio)
    print(json.dumps(checks["combination"]["door_contact"], ensure_ascii=False))
