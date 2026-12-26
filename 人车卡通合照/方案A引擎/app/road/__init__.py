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
VERSION = BOOK["version"]
CONSENT = VERSION + "-comfyui-1"
RENDERS = BoundedSemaphore(2)


def choice_for(key, manifest):
    match = re.fullmatch(r"([wac][sp][io])-([01])-([MF][1-5])", key) if isinstance(key, str) else None
    if not match:
        raise ValueError("请先完成旅行测试")
    code, frame, look = match.groups()
    profile = BOOK["profiles"][code]
    model = BOOK["vehicles"][code[0]]["id"]
    scene, color = profile["scenes"][int(frame)], profile["colors"][int(frame)]
    specs = person.specs()
    fit = manifest["looks"].get(look, {}).get("适配", {}).get(model)
    variant = manifest["vehicles"].get(model, {}).get("variants", {}).get(color, {})
    if (look not in profile["pair"] or look not in specs["looks"]
            or scene not in manifest["backgrounds"] or not fit
            or fit.get("限定入口", "road") != "road" or not variant.get("accepted")
            or variant["draw_xywh"] != fit["车辆矩形"]):
        raise ValueError("这套搭配暂时不可用，请刷新后再试")
    return dict(model=model, color=color, look=look, background=scene,
                gender=specs["looks"][look]["gender"], road=key, road_version=VERSION,
                consent=CONSENT,
                manifest_version=manifest["generated_at"], person_spec_version=specs["version"])


def render(choice, manifest, layer=None):
    if choice != choice_for(choice["road"], manifest):
        raise ValueError("旅行卡片已更新，请重新确认")
    result = compose.compose(manifest, model_id=choice["model"], color=choice["color"],
                             look_id=choice["look"], background=choice["background"],
                             person_override=layer, show_title=False, ground_contacts=True)
    report = qa.verify(result, manifest["rules"])
    if report["verdict"] != "PASS":
        raise ValueError("成片校验未通过，请稍后再试")
    card = frame_photo(result.image, BOOK, choice, sample=layer is None)
    combo = {k: v for k, v in result.combo.items() if k not in ("head_source", "person_source")}
    combo.update(trip=choice["road"], portrait="template" if layer is None else "full_person",
                 poster_canvas=card.size)
    metadata = labeling.build_metadata(combo, VERSION)
    metadata["AIGC_Pipeline"] = ("模板人物示例，分层合成" if layer is None else "AI 绘制整人，分层合成")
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
def sample_bytes(key, version):
    manifest = mf.load_or_build()
    if manifest["generated_at"] != version:
        raise ValueError("请重新加载素材")
    with RENDERS:
        card, metadata, _ = render(choice_for(key, manifest), manifest)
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


def serve(handler, path, manifest, enabled):
    files = {"": ("index.html", "text/html"), "road.css": ("road.css", "text/css"),
             "match.js": ("match.js", "text/javascript"), "road.js": ("road.js", "text/javascript")}
    name = path.removeprefix("/road").removeprefix("/")
    if name in files:
        filename, mime = files[name]
        return handler.send(200, mime + "; charset=utf-8", (ROOT / filename).read_bytes())
    if name == "book":
        return handler.json(200, {**BOOK, "scenery": list(manifest["backgrounds"]),
                                  "consent": CONSENT if enabled else None})
    try:
        sample = re.fullmatch(r"sample/([a-z0-9A-Z-]{8})\.png", name)
        if sample:
            return handler.send(200, "image/png", sample_bytes(sample[1], manifest["generated_at"]))
        scene = re.fullmatch(r"(cover|[0-9])\.webp", name)
        if scene:
            return handler.send(200, "image/webp", illustration(scene[1], manifest["generated_at"]))
    except (ValueError, OSError, compose.AssetTamperedError):
        return handler.json(422, {"error": "暂时无法冲印，请稍后再试"})
    return handler.json(404, {"error": "找不到这张卡片"})
