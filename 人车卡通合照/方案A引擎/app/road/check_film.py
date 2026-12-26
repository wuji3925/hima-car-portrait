"""离线复核新刊整人。输入是已获准复核的虚构样片，每个动作一张透明原图。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image

import build_manifest
from generation.travel_person import normalized
from lookbook.traveller import Traveller

from . import album, edition


def check(inputs, detector, *, templates=False):
    book = album.studio(build_manifest.load_or_build()["generated_at"])
    layers = {}
    rows = {}
    if not templates:
        for look in edition.PLAN["spots"]:
            with Image.open(inputs / f"{look}.png") as im:
                layers[look] = Traveller.prepare(normalized(im, look), look, detector)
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
        rows[key] = dict(
            verdict=report["verdict"],
            **report["measurements"],
            foot=placement["foot"],
            handle=placement.get("handle_visible"),
        )
        if n % 100 == 0:
            print(n, "/", len(edition.CHOICES), flush=True)
    return {
        "role": "template" if templates else "full-person",
        "version": edition.PLAN["version"],
        "total": len(rows),
        "results": rows,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--inputs", type=Path)
    parser.add_argument("--detector", type=Path)
    parser.add_argument("--templates", action="store_true")
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args()
    if not args.templates and not (args.detector and args.inputs):
        parser.error("请指定 12 张虚构整人原图所在目录和检测模型，或用 --templates 核对示例")
    results = check(args.inputs, args.detector, templates=args.templates)
    args.report.write_text(json.dumps(results, ensure_ascii=False), encoding="utf-8")
    print(results["role"], results["total"], "PASS")


if __name__ == "__main__":
    main()
