"""python -m app.road.pack [--reuse | --fits]，构建无网络、无自拍的本地体验，并逐套质检。"""
import argparse
import base64
import hashlib
import json
from xml.sax.saxutils import escape
from pathlib import Path

from PIL import Image, ImageDraw

import build_manifest as mf
from app import road
from .print_card import font, PAPER, RED

OUT = mf.REPO / "output" / "五界旅行人格"


def source_key():
    inputs = [mf.MANIFEST, mf.ENGINE / "compose.py", mf.ENGINE / "labeling.py", mf.ENGINE / "qa.py",
              road.ROOT / "journal.json", road.ROOT / "print_card.py", road.ROOT / "__init__.py"]
    return hashlib.sha256("".join(map(mf.sha256, inputs)).encode()).hexdigest()


def save_fit_preview(manifest, choice, card):
    """从通过同一次车身校验的原尺寸合成画面导出 V4 站位预览。"""
    fit = manifest["looks"][choice["look"]]["适配"][choice["model"]]
    if not fit["预览"].startswith("合照/旅行人格/"):
        return
    if fit["车色"] != choice["color"] or fit.get("限定入口") != "road":
        raise ValueError("V4 站位预览与首套车色不一致")
    preview = Image.new("RGB", (1252, 1011), PAPER)
    preview.paste(card.crop((34, 138, 1286, 1077)), (0, 72))
    note = "内部试样" + ("  ·  车色待审" if choice["edition"] == "proof" else "")
    ImageDraw.Draw(preview).text((28, 36), note + "    /    " + fit["车型"] + "    /    " +
                                 choice["color"] + "    /    " + choice["look"],
                                 font=font(30, "bold"), fill=RED, anchor="lm")
    dest = mf.LOOKS / fit["预览"]
    dest.parent.mkdir(exist_ok=True, parents=True)
    dest.write_bytes(road.webp(preview, 720, 82))


def build_samples(manifest, fits=False):
    assets = OUT / "samples"
    assets.mkdir(parents=True, exist_ok=True)
    (assets / "cover.webp").write_bytes(road.cover(manifest))
    for i in range(len(manifest["backgrounds"])):
        (assets / f"{i}.webp").write_bytes(road.scenery(manifest, i))
    reports = {}
    for code, entry in road.BOOK["profiles"].items():
        for frame in (0, 1):
            for outfit in entry["pair"]:
                key = f"{code}-{frame}-{outfit}"
                choice = road.choice_for(key, manifest, sample=True, proof=True)
                card, meta, report = road.render(choice, manifest, proof=True)
                if fits and frame == 0:
                    save_fit_preview(manifest, choice, card)
                meta["AIGC_Export"] = "832×1040 WebP 模板缩略图"
                xmp = ('<x:xmpmeta xmlns:x="adobe:ns:meta/">'
                       '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
                       '<rdf:Description xmlns:hima="urn:hima:travel:1" rdf:about="">'
                       '<hima:AIGC>' + escape(json.dumps(meta, ensure_ascii=False)) +
                       '</hima:AIGC></rdf:Description></rdf:RDF></x:xmpmeta>').encode()
                (assets / f"{key}.webp").write_bytes(road.webp(card, 832, 85, xmp=xmp))
                reports[key] = report["measurements"]
        print(entry["title"], len(reports), flush=True)
    (OUT / "qa.json").write_text(json.dumps(dict(version=source_key(), results=reports), indent=2))


def package(manifest):
    info = json.loads((OUT / "qa.json").read_text())
    if info["version"] != source_key():
        raise ValueError("素材或代码已更新，请移除 --reuse 重新构建")
    book = {**road.BOOK, "scenery": list(manifest["backgrounds"]), "proof": True,
            "released": road.released_profiles(manifest), "pictures": {}}
    for key in ["cover", *map(str, range(len(book["scenery"]))), *info["results"]]:
        data = (OUT / "samples" / (key + ".webp")).read_bytes()
        book["pictures"][key] = "data:image/webp;base64," + base64.b64encode(data).decode()
    read = lambda file: (road.ROOT / file).read_text(encoding="utf-8")
    html = read("index.html").replace('<link rel="stylesheet" href="/road/road.css">',
                                     "<style>" + read("road.css") + "</style>")
    html = html.replace('<script src="/road/match.js"></script>',
                        "<script>window.tripBook=" + json.dumps(book, ensure_ascii=False) +
                        ";</script><script>" + read("match.js") + "</script>")
    html = html.replace('<script src="/road/road.js"></script>', "<script>" + read("road.js") + "</script>")
    (OUT / "旅行人格照相馆.html").write_text(html, encoding="utf-8")
    book["pictures"] = {k: v for k,v in book["pictures"].items() if k in info["results"]}
    gallery = read("gallery.html").replace('<link rel="stylesheet" href="/road/gallery.css">',
                                          "<style>" + read("gallery.css") + "</style>")
    gallery = gallery.replace('<script src="/road/gallery.js"></script>',
                              "<script>window.tripBook=" + json.dumps(book, ensure_ascii=False) +
                              ";</script><script>" + read("gallery.js") + "</script>")
    (OUT / "旅行人格图鉴.html").write_text(gallery, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--fits", action="store_true", help="同步 V4 旅行人格专用站位预览")
    group.add_argument("--reuse", action="store_true", help="已完成全量合成，仅重新打包网页")
    args = parser.parse_args()
    manifest = mf.load_or_build()
    if not args.reuse:
        build_samples(manifest, fits=args.fits)
    package(manifest)
