"""旅行人格支线。只接收目录中的结果，不接收逐题答案或任意素材路径。"""
import io
import json
import re
from functools import lru_cache
from pathlib import Path
from threading import BoundedSemaphore

from PIL import Image

import build_manifest as mf
import compose
import labeling
import qa
from generation import person
from .print_card import frame_photo

ROOT = Path(__file__).resolve().parent
BOOK = json.loads((ROOT / "journal.json").read_text(encoding="utf-8"))
BOOK["questions"] = json.loads((ROOT / "questions.json").read_text(encoding="utf-8"))
VERSION = BOOK["version"]
CONSENT = VERSION + "-comfyui-1"
RENDERS = BoundedSemaphore(2)


def choice_for(key, manifest, *, sample=False, proof=False):
    match = re.fullmatch(r"([a-z0-9]{3})-([01])-([MF][1-5])", key) if isinstance(key, str) else None
    if not match or match[1] not in BOOK["profiles"]:
        raise ValueError("请先完成旅行测试")
    code, frame, look = match.groups()
    profile = BOOK["profiles"][code]
    model = profile["id"]
    scene, color = profile["scenes"][int(frame)], profile["colors"][int(frame)]
    specs = person.specs()
    fit = manifest["looks"].get(look, {}).get("适配", {}).get(model)
    variant = manifest["vehicles"].get(model, {}).get("variants", {}).get(color, {})
    if (look not in profile["pair"] or look not in specs["looks"]
            or scene not in manifest["backgrounds"] or not fit
            or fit.get("限定入口", "road") != "road" or not variant
            or (not sample and not variant.get("accepted"))
            or variant["draw_xywh"] != fit["车辆矩形"]):
        raise ValueError("这套搭配暂时不可用，请刷新后再试")
    edition = "released" if variant["accepted"] else ("proof" if proof else "scene")
    return dict(edition=edition, model=model, color=color, look=look, background=scene,
                gender=specs["looks"][look]["gender"], road=key, road_version=VERSION,
                consent=CONSENT,
                manifest_version=manifest["generated_at"], person_spec_version=specs["version"])


def render(choice, manifest, layer=None, *, proof=False):
    if choice != choice_for(choice["road"], manifest, sample=layer is None, proof=proof):
        raise ValueError("旅行卡片已更新，请重新确认")
    # 未审车色的公开入口只用背景和文字。只有本机校样可以画待审车身。
    if choice["edition"] == "scene":
        entry = manifest["backgrounds"][choice["background"]]["file"]
        if not compose._check(entry, "background")["ok"]:
            raise ValueError("背景素材已变更")
        photo = labeling.draw_badge(Image.open(mf.resolve(entry)).convert("RGBA"))[0]
        card = frame_photo(photo, BOOK, choice, sample=True)
        meta = labeling.build_metadata({"trip": choice["road"], "portrait": "scene"}, VERSION)
        meta.update(AIGC_Pipeline="风景卡，无人物与车辆", AIGC_Disclaimer="仅供娱乐，车型匹配为创意解读")
        return card, meta, None
    result = compose.compose(manifest, model_id=choice["model"], color=choice["color"],
                             look_id=choice["look"], background=choice["background"],
                             person_override=layer, show_title=False, ground_contacts=True,
                             allow_unreviewed=choice["edition"] == "proof" and proof and layer is None)
    report = qa.verify(result, manifest["rules"])
    if report["verdict"] != "PASS":
        raise ValueError("成片校验未通过，请稍后再试")
    card = frame_photo(result.image, BOOK, choice, sample=layer is None)
    combo = {k: v for k, v in result.combo.items() if k not in ("head_source", "person_source")}
    combo.update(trip=choice["road"], portrait="template" if layer is None else "full_person",
                 poster_canvas=card.size)
    metadata = labeling.build_metadata(combo, VERSION)
    metadata["AIGC_Pipeline"] = ("模板人物示例，分层合成" if layer is None else "AI 绘制整人，分层合成")
    if choice["edition"] == "proof":
        metadata["AIGC_Disclaimer"] = "内部试样，车色待审，不用于公开发布或购车判断"
    return card, metadata, report


def webp(image, width, quality=87, *, xmp=b""):
    stream = io.BytesIO()
    image = image.convert("RGB")
    image.thumbnail((width, width * 2), Image.Resampling.LANCZOS)
    image.save(stream, "WEBP", quality=quality, xmp=xmp)
    return stream.getvalue()


def scenery(manifest, number):
    entry = list(manifest["backgrounds"].values())[number]["file"]
    if not compose._check(entry, "background")["ok"]:
        raise ValueError("风景素材已变更")
    return webp(Image.open(mf.resolve(entry)), 900, 82)


def cover(manifest):
    result = compose.compose(manifest, model_id="stelato-g9", color="墨岭绿", look_id="M3",
                             background="云海鲸游", show_title=False, ground_contacts=True)
    if qa.verify(result, manifest["rules"])["verdict"] != "PASS":
        raise ValueError("封面校验失败")
    return webp(result.image, 1200)


@lru_cache(maxsize=12)
def sample_bytes(key, version, proof=False):
    manifest = mf.load_or_build()
    if manifest["generated_at"] != version:
        raise ValueError("请重新加载素材")
    with RENDERS:
        choice = choice_for(key, manifest, sample=True, proof=proof)
        card, metadata, _ = render(choice, manifest, proof=proof)
        stream = io.BytesIO()
        labeling.save_png(card, stream, metadata)
        return stream.getvalue()


@lru_cache(maxsize=12)
def illustration(name, version):
    manifest = mf.load_or_build()
    if manifest["generated_at"] != version:
        raise ValueError("请重新加载素材")
    if name == "cover":
        return cover(manifest)
    return scenery(manifest, int(name))


def local_review(handler):
    # 关停反向代理、非回环地址与非本机 Host 的校样入口。
    return bool(getattr(handler.server, "road_review", False)
                and handler.client_address[0] == "127.0.0.1"
                and handler.headers.get("Host", "").split(":")[0] in ("127.0.0.1", "localhost")
                and not any(k.lower().startswith(("forwarded", "x-forwarded", "x-real-ip"))
                            for k in handler.headers))


def released_profiles(manifest):
    return [k for k, p in BOOK["profiles"].items() if all(
        manifest["vehicles"][p["id"]]["variants"][color]["accepted"] for color in p["colors"])]


@lru_cache(maxsize=16)
def issue_card(key, version):
    from . import album
    with RENDERS:
        manifest = mf.load_or_build()
        if manifest["generated_at"] != version:
            raise ValueError("请刷新新刊")
        card, metadata, _ = album.render(key, manifest)
        stream = io.BytesIO()
        labeling.save_png(card, stream, metadata)
        return stream.getvalue()


def serve(handler, path, manifest, enabled):
    files = {"": ("index.html", "text/html"), "road.css": ("road.css", "text/css"),
             "selfie.js": ("selfie.js", "text/javascript"),
             "match.js": ("match.js", "text/javascript"), "road.js": ("road.js", "text/javascript")}
    proof = local_review(handler)
    if proof:
        files.update({"guide": ("gallery.html", "text/html"), "gallery.css": ("gallery.css", "text/css"),
                      "gallery.js": ("gallery.js", "text/javascript")})
    name = path.removeprefix("/road").removeprefix("/")
    films = getattr(handler.server, "films", None)
    if proof and films:
        from urllib.parse import parse_qs, urlsplit
        from . import album, edition
        classic = parse_qs(urlsplit(handler.path).query).get("classic") == ["1"]
        if name == "" and not classic:
            files[""] = ("studio.html", "text/html")
        files.update({"studio.css": ("studio.css", "text/css"), "studio.js": ("studio.js", "text/javascript"),
                      "itinerary.js": ("itinerary.js", "text/javascript")})
        if name == "guide":
            guide = (ROOT / "gallery.html").read_text(encoding="utf-8")
            page = guide.replace('<script src="/road/gallery.js">', '<script src="/road/itinerary.js"></script>\n  <script src="/road/gallery.js">')
            return handler.send(200, "text/html; charset=utf-8", page.encode())
        if name == "guide-book":
            cases = json.loads((ROOT / "itinerary_examples.json").read_text(encoding="utf-8"))
            return handler.json(200, {**edition.BOOK, "plan": edition.PLAN, "examples": cases})
        if name == "studio-book":
            return handler.json(200, {**edition.BOOK, "plan": edition.PLAN, "studio": films.config()})
        if name in ("portrait-card.webp", "portrait-source.webp", "portrait-preview.webp"):
            return handler.send(200, "image/webp", (ROOT / "examples" / name).read_bytes())
        if name.startswith("print/") and name.endswith(".png"):
            try:
                key, layout = edition.parse_print(name[6:-4])
            except ValueError:
                return handler.json(404, {"error": "没有这张试样"})
            try:
                return handler.send(200, "image/png", edition.sample(key, manifest["generated_at"], layout))
            except (OSError, ValueError):
                return handler.json(503, {"error": "示例未冲印成功，请再试一次"})
    if proof and name in ("original.webp", "portrait.webp", "journey.webp"):
        return handler.send(200, "image/webp", (ROOT / "examples" / name).read_bytes())
    if name in files:
        filename, mime = files[name]
        return handler.send(200, mime + "; charset=utf-8", (ROOT / filename).read_bytes())
    if proof and name in ("book", "guide-book"):
        from .album import ALBUM, EXAMPLES
        if name == "guide-book":
            return handler.json(200, {**ALBUM, "examples": EXAMPLES})
        portraits = getattr(handler.server, "portraits", None)
        return handler.json(200, {**ALBUM, "selfie": portraits.config()} if portraits else ALBUM)
    if name in ("book", "classic-book"):
        return handler.json(200, {**BOOK, "scenery": list(manifest["backgrounds"]),
                                  "consent": CONSENT if enabled else None, "proof": proof,
                                  "released": released_profiles(manifest)})
    try:
        if proof and name.startswith("issue/"):
            from . import album
            asset = re.fullmatch(r"issue/([a-z0-9]{3}-[01]-[MF][0-9]{1,2})\.png", name)
            cue = re.fullmatch(r"issue/(cover|[BFM][0-9]{1,2})\.webp", name)
            if asset and asset[1] in album.CHOICES:
                return handler.send(200, "image/png", issue_card(asset[1], manifest["generated_at"]))
            if cue and cue[1] in album.cues():
                return handler.send(200, "image/webp", album.illustration(cue[1], manifest["generated_at"]))
        sample = re.fullmatch(r"sample/([a-z0-9A-Z-]{8})\.png", name)
        if sample:
            return handler.send(200, "image/png", sample_bytes(sample[1], manifest["generated_at"], proof))
        scene = re.fullmatch(r"(cover|[0-9])\.webp", name)
        if scene:
            return handler.send(200, "image/webp", illustration(scene[1], manifest["generated_at"]))
    except (ValueError, OSError, compose.AssetTamperedError):
        return handler.json(422, {"error": "暂时无法冲印，请稍后再试"})
    return handler.json(404, {"error": "找不到这张卡片"})
