"""离线复核新刊整人。输入是已获准复核的虚构样片，每个动作一张透明原图。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

import build_manifest
from generation.travel_person import normalized
from lookbook import lettering
from lookbook.traveller import Traveller

from . import album, edition


def check(inputs, detector, *, templates=False, original=False):
    book = album.studio(build_manifest.load_or_build()["generated_at"])
    layers = {}
    rows = {}
    if not templates:
        for look in edition.PLAN["spots"]:
            with Image.open(inputs / f"{look}.png") as im:
                layers[look] = Traveller.prepare(normalized(im, look), look, detector)
                layers[look].refine = not original
    for n, key in enumerate(edition.CHOICES, 1):
        profile, scene, look, frame, _ = edition.resolve(key)
        result = book.render(
            scene, look, profile["id"], profile["colors"][frame], signed=False, cast=layers.get(look)
        )
        report = book.verify(result)
        placement = result.combo["blocking"]
        if look == "F11":
            x, y = placement["finger"]
            l, t, r, b = placement["handle"]
            if not l <= x < r or not t <= y < b or placement["handle_visible"] < 0.45:
                raise ValueError("指尖未触到把手")
        x, y = placement["xy"]
        w, h = placement["size"]
        floor = sum(book.manifest["door_contact"]["anchors"][profile["id"]]["frame"][1::2])
        if x < result.image.width // 2 or x+w > result.image.width or y < 0 or y+h > result.image.height:
            raise ValueError("人物站位越界")
        # 不把右下角的 AI 角标算成人物。人物包围框的下边缘必须在角标之前。
        if y + h >= lettering.mark()[1][1]:
            raise ValueError("人物进入标识区域")
        body = result.overlay_alpha[y:y+h, x:x+w] >= 128
        car = result.car_alpha[y:y+h, x:x+w] >= 200
        rows[key] = dict(
            verdict=report["verdict"],
            **report["measurements"],
            xy=[x, y], size=[w, h], foot=placement["foot"], step=placement["foot"]-floor,
            back_sole=placement.get("back_sole"),
            height_fraction=round(h/result.image.height, 5),
            silhouette_fraction=round(float(body.sum()) / result.car_alpha.size, 5),
            in_front_of_car=round(float(np.count_nonzero(body & car)) / body.sum(), 5),
            handle=placement.get("handle_visible"),
        )
        if n % 100 == 0:
            print(n, "/", len(edition.CHOICES), flush=True)
    return {
        "role": "template" if templates else "full-person",
        "version": edition.PLAN["version"],
        "placement": "template" if templates else ("4.0" if original else "4.1"),
        "total": len(rows),
        "results": rows,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--inputs", type=Path)
    parser.add_argument("--detector", type=Path)
    parser.add_argument("--templates", action="store_true")
    parser.add_argument("--original", action="store_true", help="回放第四期初版整人站位")
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args()
    if not args.templates and not (args.detector and args.inputs):
        parser.error("请指定 12 张虚构整人原图所在目录和检测模型，或用 --templates 核对示例")
    results = check(args.inputs, args.detector, templates=args.templates, original=args.original)
    args.report.write_text(json.dumps(results, ensure_ascii=False), encoding="utf-8")
    print(results["role"], results["total"], "PASS")


if __name__ == "__main__":
    main()
