"""python -m app.road.pack [--classic] [--reuse | --fits]，生成独立离线体验与模板报告。"""
import argparse
import base64
import csv
import hashlib
import json
from xml.sax.saxutils import escape

from PIL import Image, ImageDraw

import build_manifest as mf
from app import road
from . import album
from .print_card import font, PAPER, RED
from lookbook import catalog

CLASSIC_OUT = mf.REPO / "output" / "五界旅行人格"
OUT = mf.REPO / "output" / "五界旅行人格新刊"


def source_key(classic):
    engine = mf.ENGINE
    inputs = [mf.MANIFEST, engine / "compose.py", engine / "labeling.py", engine / "qa.py",
              road.ROOT / "journal.json", road.ROOT / "print_card.py", road.ROOT / "__init__.py"]
    if not classic:
        inputs += [road.ROOT / "new_issue.json", road.ROOT / "album.py",
                   catalog.ROOT / "索引.json", engine / "generation" / "door_contact.py",
                   *sorted((engine / "lookbook").glob("*.py"))]
        index = catalog.read_index()
        inputs.extend(catalog.ROOT / item["asset"]["path"] for group in ("scenes", "looks")
                      for item in index[group].values())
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


def all_keys(classic):
    if not classic:
        return list(album.CHOICES)
    return [f"{code}-{frame}-{look}" for code, entry in road.BOOK["profiles"].items()
            for frame in (0, 1) for look in entry["pair"]]


def picture_keys(manifest, classic):
    return ["cover", *map(str, range(len(manifest["backgrounds"])))] if classic else album.cues()


def build_samples(manifest, out, classic, fits):
    assets = out / "samples"
    assets.mkdir(parents=True, exist_ok=True)
    version = source_key(classic)
    digests = {}

    def write(key, data):
        (assets / (key + ".webp")).write_bytes(data)
        digests[key] = hashlib.sha256(data).hexdigest()

    illustrations = road.illustration if classic else album.illustration
    for name in picture_keys(manifest, classic):
        write(name, illustrations(name, manifest["generated_at"]))
    reports = {}
    keys = all_keys(classic)
    for i, key in enumerate(keys, 1):
        if classic:
            choice = road.choice_for(key, manifest, sample=True, proof=True)
            card, meta, report = road.render(choice, manifest, proof=True)
            if fits and key[4] == "0":
                save_fit_preview(manifest, choice, card)
        else:
            card, meta, report = album.render(key, manifest)
        meta["AIGC_Export"] = "832×1040 WebP 模板缩略图"
        xmp = ('<x:xmpmeta xmlns:x="adobe:ns:meta/">'
               '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
               '<rdf:Description xmlns:hima="urn:hima:travel:1" rdf:about="">'
               '<hima:AIGC>' + escape(json.dumps(meta, ensure_ascii=False)) +
               '</hima:AIGC></rdf:Description></rdf:RDF></x:xmpmeta>').encode()
        write(key, road.webp(card, 832, 85, xmp=xmp))
        reports[key] = report["measurements"]
        if i % 10 == 0 or i == len(keys):
            print(f"{i}/{len(keys)}  {key}", flush=True)
    (out / "qa.json").write_text(json.dumps(dict(version=version, results=reports, sha256=digests), indent=2))


def review_table(book, out):
    """供策划筛选的示例路线。只导出题库里的标准答法，没有真人答题记录。"""
    with (out / "答题与结果对照.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        table = csv.writer(stream)
        table.writerow(["品牌", "车型及版本", "称号", "地点", "取景", "车色", "动作", "穿搭",
                        "图鉴首图", "海报寄语", "车型关键题", "前十题答法示例", "第11题告别之前",
                        "第12题一年以后", "车型匹配理由", "内部试装编号"])
        for code, p in book["profiles"].items():
            clues = " ".join(f"{n:02}{p['signals'][n-1].upper()}" for n in p["keys"])
            for frame, scene in enumerate(p["scenes"]):
                loc = book["locations"][scene]
                first = p["preferred"][frame]
                for pos, look in enumerate(dict.fromkeys([first, *loc["looks"]])):
                    key = f"{code}-{frame}-{look}"
                    route = album.EXAMPLES[key]
                    last = [v.upper() + " " + next(o[1] for o in book["questions"][i]["options"] if o[0] == v)
                            for i, v in enumerate(route[-2:], 10)]
                    table.writerow([p["brand"], p["name"], p["title"], loc["place"], loc["subject"],
                                    p["colors"][frame], book["actions"][look], book["outfits"][look],
                                    "首图" if not pos else "", p["quotes"][frame], clues,
                                    route[:10].upper(), *last, p["line"], key])


def package(manifest, out, classic):
    info = json.loads((out / "qa.json").read_text())
    if info["version"] != source_key(classic) or list(info["results"]) != all_keys(classic):
        raise ValueError("素材或代码已更新，请移除 --reuse 重新构建")
    book = ({**road.BOOK, "scenery": list(manifest["backgrounds"]), "proof": True,
             "released": road.released_profiles(manifest)} if classic else album.ALBUM.copy())
    if not classic:
        review_table(book, out)
    book["pictures"] = {}
    for key in [*picture_keys(manifest, classic), *info["results"]]:
        data = (out / "samples" / (key + ".webp")).read_bytes()
        if hashlib.sha256(data).hexdigest() != info["sha256"][key]:
            raise ValueError(f"缓存图片已变更 {key}")
        book["pictures"][key] = "data:image/webp;base64," + base64.b64encode(data).decode()
    read = lambda file: (road.ROOT / file).read_text(encoding="utf-8")
    for page, script, output in (("index", "road", "旅行人格照相馆"), ("gallery", "gallery", "旅行人格图鉴")):
        html = read(page + ".html").replace(f'<link rel="stylesheet" href="/road/{script}.css">',
                                             "<style>" + read(script + ".css") + "</style>")
        edition = {**book, "examples": album.EXAMPLES} if page == "gallery" and not classic else book
        data = json.dumps(edition, ensure_ascii=False).replace("</", "<\\/")
        # 离线示例体验不请求本机自拍服务。
        html = html.replace('<script src="/road/selfie.js"></script>', '')
        html = html.replace('<script src="/road/match.js"></script>',
                            "<script>window.tripBook=" + data +
                            ";</script><script>" + read("match.js") + "</script>")
        html = html.replace(f'<script src="/road/{script}.js"></script>',
                            "<script>" + read(script + ".js") + "</script>")
        (out / (output + ".html")).write_text(html, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--classic", action="store_true", help="保留第二版的经典站位与玩法")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--fits", action="store_true", help="构建经典版并同步 V4 站位预览")
    group.add_argument("--reuse", action="store_true", help="已完成全量合成，仅重新打包网页")
    args = parser.parse_args()
    classic = args.classic or args.fits
    out = CLASSIC_OUT if classic else OUT
    manifest = mf.load_or_build()
    if not args.reuse:
        build_samples(manifest, out, classic, args.fits)
    package(manifest, out, classic)
