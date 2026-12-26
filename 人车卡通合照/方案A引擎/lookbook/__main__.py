"""从新刊索引制作本地海报、T03 参考、离线试装页和复核记录。"""
import argparse
import json
from pathlib import Path

import build_manifest as mf
import labeling

from . import catalog, export
from .book import Book
from .spreads import save_spreads
from .sheets import save_sheets


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def references(book, folder):
    folder.mkdir(parents=True, exist_ok=True)
    specs = {}
    for look, spec in book.looks.items():
        master, _ = catalog.asset(catalog.ROOT, spec, "character")
        plate = catalog.body_plate(master, spec)
        file = folder / f"{look}_T03.png"
        plate.save(file)
        specs[look] = {"pose": spec["action"], "reference": file.name,
                       "sha256": mf.sha256(file), "sections": catalog.prompt(look, spec)}
    write_json(folder / "姿势与提示词.json", {
        "preview_only": True, "status": "未接入自拍接口，未用新姿势验证真人身份",
        "base": catalog.BASE_PROMPT, "roles": ["自拍头部", "去头服装动作参考"], "looks": specs})


def covers(book, folder):
    result, rows = {}, []
    for signed, group in ((True, "新刊海报"), (False, "无题签版")):
        target = folder / group
        target.mkdir(parents=True, exist_ok=True)
        for n, (key, scene) in enumerate(book.index["scenes"].items(), 1):
            preset = scene["hero"]
            image = book.render(key, **preset, signed=signed)
            file = target / f"{n:02}_{scene['title']}_{preset['look']}.png"
            report = book.save(image, file)
            if labeling.read_metadata(file).get("AIGC") != "1":
                raise ValueError("缺少标识")
            if signed:
                result[key] = file
            rows.append({"file": str(file.relative_to(folder)),
                         "combination": image.combo, "measurements": report["measurements"]})
    write_json(folder / "成片记录.json", rows)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--preview", action="store_true", required=True, help="仅离线查看，包含待审车色")
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--gallery", action="store_true")
    p.add_argument("--review", action="store_true")
    args = p.parse_args()
    book = Book(allow_unreviewed=args.preview)
    folder = args.output.expanduser().resolve()
    if folder == catalog.ROOT or catalog.ROOT in folder.parents:
        p.error("输出目录不能是原始图库")
    folder.mkdir(parents=True, exist_ok=True)
    references(book, folder / "去头参考")
    figures = folder / "透明人物"
    figures.mkdir(exist_ok=True)
    for look, spec in book.looks.items():
        subject, _ = book.subject(look)
        subject.save(figures / f"{look}_{spec['name']}.png")
    heroes = covers(book, folder)
    save_spreads(book, folder / "同车双景")
    save_sheets(book, folder, heroes)
    print("精选两版", len(heroes), flush=True)
    if args.gallery:
        count = export.build_gallery(book, folder / "旅行放映室", heroes)
        print("离线图层", count)
    if args.review:
        from .review import sweep
        sweep(book, folder)


if __name__ == "__main__":
    main()
