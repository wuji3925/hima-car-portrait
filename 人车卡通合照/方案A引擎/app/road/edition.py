"""整人版行程。三题之后可以锁定动作，车型、车色和取景仍等整份答卷。"""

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
    profile = album.ALBUM["profiles"][code]
    if scene in profile["scenes"]:
        frame = profile["scenes"].index(scene)
        quote = profile["quotes"][frame]
    else:
        frame = int(PLAN["signals"][scene][0] == profile["tones"][1])
        quote = PLAN["quotes"][code]
    return profile, scene, look, frame, quote


def print_photo(key, manifest, cast=None):
    profile, scene, look, frame, quote = resolve(key)
    book = album.studio(manifest["generated_at"])
    with RENDERS:
        photo = book.render(scene, look, profile["id"], profile["colors"][frame], signed=False, cast=cast)
        report = book.verify(photo)
        card, meta, report = album.mount(
            photo, report, key, manifest, cast, frame, quote=quote, version=PLAN["version"]
        )
        out = io.BytesIO()
        labeling.save_png(card, out, meta)
    return out.getvalue(), report


@lru_cache(maxsize=8)
def sample(key, version):
    manifest = album.studio(version).manifest
    return print_photo(key, manifest)[0]
