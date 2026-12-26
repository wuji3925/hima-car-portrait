"""整人版行程。三题之后可以锁定动作，车型、车色和取景仍等整份答卷。"""

import copy
import io
import json
from functools import lru_cache
from itertools import product

import labeling

from . import RENDERS, ROOT, album


def build_plan():
    p = json.loads((ROOT / "itinerary.json").read_text(encoding="utf-8"))
    b = album.ALBUM
    if (
        p["trios"].keys() != {"".join(k) for k in product("abc", repeat=3)}
        or p["signals"].keys() != b["locations"].keys()
        or p["also"].keys() != b["locations"].keys()
        or p["quotes"].keys() != b["profiles"].keys()
    ):
        raise ValueError("旅行线索表缺失")
    if {pair[0] for pair in p["trios"].values()} != b["outfits"].keys():
        raise ValueError("不限版型的穿搭应全部可达")
    for pair in p["trios"].values():
        if (
            len(pair) != 2
            or any(k not in b["outfits"] for k in pair)
            or {k[0] for k in pair} != {"M", "F"}
        ):
            raise ValueError("每组回答须同时覆盖两种版型")
    p["spots"] = {k: [] for k in b["outfits"]}
    for key, spot in b["locations"].items():
        if len(p["signals"][key]) != 2 or not set(p["signals"][key]) <= set("abc"):
            raise ValueError("告别与回忆线索需各一项")
        choices = spot["looks"] + p["also"][key]
        if len(choices) != len(set(choices)):
            raise ValueError("重复的试装")
        for look in choices:
            p["spots"][look].append(key)
    if any(len(s) < 2 for s in p["spots"].values()):
        raise ValueError("每套造型至少能免费换一次取景")
    return p


PLAN = build_plan()


def make_edition():
    """只覆盖第四期的文案，避免改变前三期、十题得分、图鉴样例和素材索引。"""
    doc = json.loads((ROOT / "editorial.json").read_text(encoding="utf-8"))
    result = copy.deepcopy(album.ALBUM)
    result["version"] = PLAN["version"]
    if doc["profiles"].keys() != result["profiles"].keys() or doc["looks"].keys() != result["outfits"].keys():
        raise ValueError("旅行特刊的文案与素材不一致")
    for code, entry in doc["profiles"].items():
        if set(entry) - {"title", "story", "line", "fact", "short", "quotes", "scope"}:
            raise ValueError("文案不能修改匹配或素材")
        if not all(entry.get(k) for k in ("fact", "short", "line")) or len(entry["short"]) > 20:
            raise ValueError("缺少车型来源摘要、文案或短句过长")
        result["profiles"][code].update(entry)
    if len({p["title"] for p in result["profiles"].values()}) != len(result["profiles"]):
        raise ValueError("称号重复")
    result["lookNotes"] = doc["looks"]
    return result


BOOK = make_edition()
SIZES = {"journal": (1320, 1650), "social": (1252, 1252)}
CHOICES = {
    f"{code}-{scene}-{look}": (code, scene, look)
    for code in album.ALBUM["profiles"]
    for look, scenes in PLAN["spots"].items()
    for scene in scenes
}


def resolve(key):
    if key not in CHOICES:
        raise ValueError("请重新选择取景或造型")
    code, scene, look = CHOICES[key]
    profile = BOOK["profiles"][code]
    if scene in profile["scenes"]:
        frame = profile["scenes"].index(scene)
        quote = profile["quotes"][frame]
    else:
        frame = int(PLAN["signals"][scene][0] == profile["tones"][1])
        quote = PLAN["quotes"][code]
    return profile, scene, look, frame, quote


def parse_print(name):
    """默认刊物沿用旧 URL，方形版与它使用不同缓存键。"""
    layout = "social" if name.endswith("-social") else "journal"
    key = name.removesuffix("-social")
    if key not in CHOICES:
        raise ValueError("没有这张旅行海报")
    return key, layout


def print_photo(key, manifest, cast=None, *, layout="journal", proof=False):
    if layout not in SIZES:
        raise ValueError("未知的海报版式")
    profile, scene, look, frame, quote = resolve(key)
    book = album.studio(manifest["generated_at"])
    with RENDERS:
        photo = book.render(scene, look, profile["id"], profile["colors"][frame], signed=False, cast=cast)
        report = book.verify(photo)
        card, meta, report = album.mount(
            photo, report, key, manifest, cast, frame, quote=quote, version=PLAN["version"],
            publication=BOOK, layout=layout, proof=proof
        )
        out = io.BytesIO()
        labeling.save_png(card, out, meta)
    return out.getvalue(), report


@lru_cache(maxsize=8)
def sample(key, version, layout="journal"):
    manifest = album.studio(version).manifest
    return print_photo(key, manifest, layout=layout)[0]
