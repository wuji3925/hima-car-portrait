"""把已经过本地车锁检查的图层打包供 file:// 选片，浏览器不接触商业 API。"""
from __future__ import annotations

import base64
import hashlib
import json
import shutil
import zlib
from pathlib import Path

from PIL import Image

from . import catalog, layout, lettering, spreads
from .book import metadata

WEB = Path(__file__).parent / "web"


def write_web(folder):
    for file in WEB.iterdir():
        if file.suffix in (".css", ".js", ".html"):
            shutil.copyfile(file, folder / file.name)


def thumb(image, file, limit=(336, 252)):
    small = image.copy()
    small.thumbnail(limit, Image.Resampling.LANCZOS)
    if file.suffix == ".jpg":
        small = small.convert("RGB")
    small.save(file, quality=91, subsampling=0)


class Pack:
    def __init__(self, folder):
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        self.data = {}

    def add(self, image, xy=(0, 0)):
        # 只移除全透明边距。保留非预乘的 RGBA，避免浏览器二次缩放或舍入。
        box = image.getbbox()
        if not box:
            raise ValueError("无法打包空图层")
        tile = image.crop(box)
        pixels = zlib.compress(tile.tobytes(), level=4)
        key = hashlib.sha256(pixels).hexdigest()
        if key not in self.data:
            code = 'window.acceptPlate("' + key + '","' + base64.b64encode(pixels).decode("ascii") + '");'
            (self.folder / f"{key}.js").write_text(code, encoding="ascii")
            self.data[key] = list(tile.size)
        return [key, xy[0] + box[0], xy[1] + box[1]]


def build_gallery(book, folder: Path, heroes):
    folder.mkdir(parents=True, exist_ok=True)
    tiles = Pack(folder / "layers")
    pics = folder / "thumbs"
    pics.mkdir(exist_ok=True)
    for scene, path in heroes.items():
        with Image.open(path) as full:
            thumb(full, pics / f"{scene}-card.jpg", (472, 354))
    meta = metadata({})
    base = {k: v for k, v in meta.items() if k not in ("AIGC_GeneratedAt", "AIGC_ContentID", "AIGC_Combination")}
    data = {"version": catalog.EDITION, "size": book.size, "scenes": {}, "looks": {}, "cars": {},
            "layers": tiles.data, "label": base, "shade": tiles.add(lettering.shade(), (0, lettering.START)),
            "badge": tiles.add(*lettering.mark())}
    data["frames"] = spreads.FRAME_POSITIONS
    data["pairs"] = [{"title": entry[0], "scenes": entry[1:3],
                      "paper": tiles.add(spreads.stationery(book, entry, n))}
                     for n, entry in enumerate(spreads.PAIRS, 1)]
    for key, scene in book.scenes.items():
        bg, _ = book.scene(key)
        thumb(bg, pics / f"{key}.jpg")
        row = {k: v for k, v in scene.items() if k != "asset"}
        data["scenes"][key] = dict(row, bg=tiles.add(bg), titleArt=tiles.add(lettering.title(key, scene), lettering.TITLE_XY))
    for key, spec in book.looks.items():
        person, _ = book.subject(key)
        thumb(person, pics / f"{key}.png", (268, 300))
        data["looks"][key] = {k: spec[k] for k in ("name", "action", "blocking")}
    lock = book.manifest["rules"]["car_lock"]["alpha_threshold"]
    for idx, (mid, model) in enumerate(book.models.items()):
        row = {"name": model["model"], "category": model["category"], "variants": {}, "poses": {}}
        data["cars"][mid] = row
        for j, (color, variant) in enumerate(model["variants"].items()):
            car, xy, _, check = book.car(mid, color)
            # 只有同车型各色的几何和轮廓逐像素相同，才允许共用接地影与站位。
            outline = (xy, car.size, car.getchannel("A").tobytes())
            if not j:
                reference = outline
                row["shadow"] = tiles.add(layout.vehicle_shade(book.size, car, xy, lock))
                for key in book.looks:
                    person, pos, note, _ = book.pose(mid, key)
                    feet = layout.foot_shade(book.size, car, xy, person, pos)
                    row["poses"][key] = {"subject": tiles.add(person, pos), "feet": tiles.add(feet),
                                          "blocking": note}
            elif reference != outline:
                raise ValueError(f"车型的车色轮廓不统一 {mid}")
            preview = f"v{idx}-{j}.png"
            thumb(car, pics / preview, (244, 150))
            row["variants"][color] = {
                "plate": tiles.add(car, xy), "thumb": preview,
                "caption": tiles.add(lettering.caption(model["model"], color), lettering.CAPTION_XY),
                "printName": tiles.add(spreads.caption(model["model"], color), spreads.CAPTION_XY),
                "sha": check["actual"], "status": variant["status"], "accepted": variant["accepted"]}
        print("pack", mid, len(row["variants"]), flush=True)
    src = "window.EDITION=" + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n"
    (folder / "catalog.js").write_text(src, encoding="utf-8")
    write_web(folder)
    return len(tiles.data)
