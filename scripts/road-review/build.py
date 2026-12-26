"""由四份留存虚构交卷、历史对照、十二张试画及离线测试回执构建审片页。

没有绘图客户端。只把既有 PNG 装入两种版式，使用本机合成器回放站位。
"""

from __future__ import annotations

import argparse
import io
import json
import subprocess
import sys
from collections import Counter
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from statistics import mean
from types import SimpleNamespace

from PIL import Image, ImageChops

HERE = Path(__file__).resolve().parent
ENGINE = HERE.parents[1] / "人车卡通合照/方案A引擎"
sys.path.insert(0, str(ENGINE))

import labeling
from app.road import album, edition
from app.road.proof import INDEX, Dossier, Proof
from app.server import MANIFEST

ART = json.loads((HERE / "artwork.json").read_text())
FRAMES = {"journal": (34, 138, 1286, 1077), "social": (0, 0, 1252, 939)}
BROWSERS = ("chromium", "webkit")


def read(file):
    return json.loads(file.read_text(encoding="utf-8"))


def line_up():
    """与成片入口共用唯一一套选项、得分及取景逻辑。"""
    obj = {"book": {**edition.BOOK, "plan": edition.PLAN}, "cases": INDEX["cases"]}
    script = """
        const {book,cases}=JSON.parse(require('fs').readFileSync(0,'utf8'));
        const {describe}=require('./app/road/itinerary.js');
        const rows=cases.map(c=>describe(book,[...c.answers],c.cut));
        process.stdout.write(JSON.stringify(rows));
    """
    return json.loads(
        subprocess.check_output(["node", "-e", script], input=json.dumps(obj).encode(), cwd=ENGINE)
    )


def stamp(image):
    return json.loads(image.info["AIGC_Combination"])


def plate(image, layout):
    assert image.size == edition.SIZES[layout]
    return image.crop(FRAMES[layout]).convert("RGB")


def same(a, b):
    return ImageChops.difference(a, b).getbbox() is None


def summary(folder):
    old, now, templ = (read(folder / (k + ".json")) for k in ("prev", "latest", "templates"))
    for check, placement in zip((old, now, templ), ("4.0", "4.1", "template"), strict=True):
        assert check["placement"] == placement and check["version"] == edition.PLAN["version"]
        assert check["total"] == len(edition.CHOICES) and check["results"].keys() == edition.CHOICES.keys()
        assert all(x["verdict"] == "PASS" and x["mismatched_pixels"] == 0 for x in check["results"].values())
    base, revised = old["results"], now["results"]
    changed = Counter(k.split("-")[2] for k, v in revised.items() if v != base[k])
    assert set(changed) == {"M10", "F6"}
    handles = [v["handle"] for k, v in revised.items() if k.endswith("-F11")]
    assert min(handles) >= 0.45
    distribution = read(folder / "qa-match.log")
    assert distribution["played"] == 3**12 and sum(distribution["distribution"].values()) == 3**10
    tests = [read(folder / "atomic" / (b + ".json")) for b in BROWSERS]
    labels = [[x["label"] for x in record["checks"]] for record in tests]
    assert labels[0] == labels[1] and len(labels[0]) >= 11
    for record in tests:
        assert record["modelCalls"] == record["nonLocalRequests"] == 0
    phone = [read(folder / "phone" / (b + ".json")) for b in BROWSERS]
    assert all(len(p["results"]) == 8 and not p["fails"] for p in phone)
    data = {
        "size": len(revised),
        "touched": changed,
        "handles": len(handles),
        "minHandle": min(handles),
        "average": [
            mean(v["overlay_ratio"] for k, v in src.items() if k.endswith("-M10")) for src in (base, revised)
        ],
        "checks": labels[0],
        "matching": distribution,
        "receipts": [x["stubbedReceipts"] for x in tests],
        "phone": [
            {"engine": x["kind"], "w": x["width"], "h": x["height"], "saves": len(x["results"])}
            for x in phone
        ],
    }
    return base, revised, data


class Page:
    def __init__(self, output):
        self.dest = output
        self.files = {}
        (output / "art").mkdir(parents=True, exist_ok=True)

    def put(self, name, data):
        self.files[name] = sha256(data).hexdigest()
        (self.dest / name).write_bytes(data)

    def picture(self, name, data):
        self.put(f"art/{name}.png", data)

    def preview(self, name, image, size=(720, 900)):
        small = image.copy()
        small.thumbnail(size, Image.Resampling.LANCZOS)
        thumb = io.BytesIO()
        small.save(thumb, "WEBP", quality=93, method=4)
        self.put(f"art/{name}.webp", thumb.getvalue())

    def finish(self, facts):
        data = "window.travelReview = " + json.dumps(facts, ensure_ascii=False, separators=(",", ":")) + ";\n"
        self.put("data.js", data.encode())
        for name in ("index.html", "review.js", "review.css"):
            self.put(name, (HERE / name).read_bytes())
        (self.dest / "files.json").write_text(json.dumps(self.files, indent=2) + "\n", encoding="utf-8")
        d = Dossier(self.dest)
        for name in self.files:
            assert d.read(name) is not None


def remount(page, order, original, case):
    key = case["trip"]
    profile, scene, look, frame, quote = edition.resolve(key)
    combo = stamp(original)
    assert (
        combo["trip"],
        combo["model_id"],
        combo["model"],
        combo["color"],
        combo["look"],
        combo["background"],
    ) == (key, profile["id"], profile["name"], profile["colors"][frame], look, scene)
    check = album.studio(MANIFEST["generated_at"]).car(profile["id"], combo["color"])[3]
    assert check["actual"] == combo["vehicle_sha256"]
    # 保留原合照。装裱步骤不接触照片内的车辆、风景、人物、阴影或右下 AI 可视标识。
    combo["blocking"].pop("fit", None)
    photo = SimpleNamespace(image=plate(original, "journal"), combo=combo)
    for layout in FRAMES:
        card, meta, _ = album.mount(
            photo,
            None,
            key,
            MANIFEST,
            None,
            frame,
            quote=quote,
            version=edition.PLAN["version"],
            publication=edition.BOOK,
            layout=layout,
            proof=True,
        )
        meta.update(
            AIGC_Pipeline="留存虚构人物原海报重排，画面未重绘",
            AIGC_Provider=original.info["AIGC_Provider"],
            AIGC_Model=original.info["AIGC_Model"],
        )
        stream = io.BytesIO()
        labeling.save_png(card, stream, meta)
        stream.seek(0)
        with Image.open(stream) as saved:
            assert same(plate(saved, layout), photo.image)
            assert "AIGC" in saved.info and saved.info["AIGC_Preview"] == "1"
            assert stamp(saved)["portrait"] == "fictional" and stamp(saved)["layout"] == layout
            page.picture(order + "-" + layout, stream.getvalue())
            page.preview(order + "-" + layout, saved)
    variant = MANIFEST["vehicles"][profile["id"]]["variants"][combo["color"]]
    return {
        "accepted": variant["accepted"],
        "sha": check["actual"],
        "height": combo["blocking"]["size"][1],
        "color": combo["color"],
        "quote": quote,
        "original": album.ALBUM["profiles"][key[:3]]["title"],
    }


def archived(page, root, order, record, case):
    assert record["trip"] == case["trip"] and record["prior"]["codes"] == case["answers"]
    for label, item in zip(("source", "one", "two"), record["files"], strict=True):
        data = (root / item["path"]).read_bytes()
        if sha256(data).hexdigest() != item["digest"]:
            raise ValueError("样张与第四期归档不一致，停止导出")
        page.picture(order + "-" + label, data)
        with Image.open(io.BytesIO(data)) as image:
            if label == "source":
                page.preview(order + "-source", image)
                continue
            page.preview(order + "-" + label, plate(image, "journal"), (1252, 939))
            if label == "two":
                return remount(page, order, image, case)


def replay(page, reports, order, key, cast, revised):
    """同层前后对照。必须与浏览器真实下载的 4.1 版本内页相同。"""
    for flag, layer in (("before", replace(cast, refine=False)), ("after", cast)):
        data, check = edition.print_photo(key, MANIFEST, layer, layout="social", proof=True)
        assert check["verdict"] == "PASS"
        with Image.open(io.BytesIO(data)) as card:
            assert stamp(card)["trip"] == key
            photo = plate(card, "social")
            page.preview(order + "-" + flag, photo, (1252, 939))
            if flag == "before":
                page.picture(order + "-before", data)
            else:
                assert check["measurements"]["mismatched_pixels"] == 0
                assert stamp(card)["blocking"]["xy"] == revised["xy"]
                for layout in FRAMES:
                    name = f"{order}-{layout}"
                    path = reports / "phone" / f"print-{name}.png"
                    payload = path.read_bytes()
                    with Image.open(path) as dl:
                        assert stamp(dl)["trip"] == key and stamp(dl)["portrait"] == "fictional"
                        assert same(plate(dl, layout), photo)
                    page.picture(name + "-replay", payload)
                    for browser in BROWSERS:
                        with Image.open(reports / "phone" / f"{browser}-{name}.png") as mobile:
                            page.preview(browser + "-" + name, mobile)


def build(args):
    page = Page(args.output)
    before, after, stats = summary(args.reports)
    layers = args.archive / ".复核/虚构人物图层"
    proof = Proof(layers, args.detector)
    details = []
    b = edition.BOOK
    for i, (entry, case, review, notes) in enumerate(
        zip(ART, INDEX["cases"], line_up(), read(HERE / "notes.json"), strict=True), 1
    ):
        order, key = f"{i:02d}", case["trip"]
        code, scene, look = key.split("-")
        rank = review["rank"]
        assert [code, scene, look] == [rank["profile"], rank["scene"], rank["look"]]
        assert notes["trip"] == key and len(notes["observations"]) == 8
        result = archived(page, args.archive, order, entry, case)
        assert result["color"] == review["color"]
        replay(page, args.reports, order, key, proof.cast[look], after[key])
        profile = b["profiles"][code]
        answers = []
        for n, q in enumerate(b["questions"], 1):
            chosen = case["answers"][n - 1]
            opt = next(row for row in q["options"] if row[0] == chosen)
            answers.append(
                {
                    "n": n,
                    "question": q["question"],
                    "option": chosen.upper(),
                    "text": opt[1],
                    "trait": opt[2],
                    "key": n in profile["keys"],
                    "hit": n <= 10 and profile["signals"][n - 1] == chosen,
                    "clue": n in [x["n"] for x in review["ending"] + review["cues"]],
                }
            )
        details.append(
            dict(
                order=order,
                profile=profile,
                answers=answers,
                look=look,
                clothing=b["outfits"][look],
                action=b["actions"][look],
                timing=entry["prior"],
                before=before[key],
                after=after[key],
                result=result,
                detail=review,
                **notes,
            )
        )
        print(order, key, "原画两版内页一致，站位复印与浏览器导出一致")
    actors = []
    for look in sorted(proof.cast, key=lambda l: (l[0], int(l[1:]))):
        with Image.open(layers / f"{look}.png") as image:
            page.preview(look.lower(), image, (500, 750))
        actors.append({"look": look, "clothing": b["outfits"][look], "action": b["actions"][look]})
    if args.include_probe:
        audit = (args.reports / "android/session.log").read_text().splitlines()
        assert audit[0] == "14" and "113.0.5672.136" in audit[1]
        assert all("download scheme=blob type=image/png size=" in e for e in audit[2:4])
        assert len(audit) == 5 and int(audit[-1]) == 0
        stats["probe"] = [int(r.split("size=")[-1]) for r in audit[2:4]]
        for name in ("try-save2", "journal-full", "square-v2", "square-full"):
            with Image.open(args.reports / f"android/{name}.png") as img:
                page.preview("android-" + name, img, (650, 1440))
    if args.include_previous:
        for name in ("base-pending", "now-pending", "now-b"):
            path = args.reports / "screens" / (("now-B" if name == "now-b" else name) + ".jpg")
            page.put(f"art/{name}.jpg", path.read_bytes())
        stats["previous"] = True
    page.finish({"rows": details, "actors": actors, "stats": stats, "version": edition.PLAN["version"]})
    print(len(page.files), "份本地资源已校验")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for name in ("archive", "reports", "output", "detector"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--include-probe", action="store_true")
    parser.add_argument("--include-previous", action="store_true")
    build(parser.parse_args())
