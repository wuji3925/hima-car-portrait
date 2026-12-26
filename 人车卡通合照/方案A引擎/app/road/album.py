"""五界 × 旅行新刊。虚构人物可供离线校样，本机自拍仅在显式传入人物时使用。"""
import copy
import json
from functools import lru_cache

import build_manifest as mf
import labeling
from lookbook import catalog
from lookbook.book import Book
from . import BOOK, ROOT, frame_photo, webp


def validate_postcard(entry, looks, clues):
    """每道收尾题固定三个答案。用一条较早的偏好区分同一氛围里的两种造型。"""
    if len(entry["clues"]) != 4 or len({s[:-1] for s in entry["clues"]}) != 4 or not set(entry["clues"]) <= clues:
        raise ValueError("取景线索必须来自前十题")
    if set(entry["moments"]) != set("abc"):
        raise ValueError("每处取景都需要覆盖三种回忆方式")
    assigned = []
    for options in entry["moments"].values():
        if set(options) != {"*"} and not (
            len(options) == 2 and set(options) <= clues and len({key[:-1] for key in options}) == 1
        ):
            raise ValueError("同组造型必须按同一道偏好题区分")
        assigned.extend(options.values())
    if sorted(assigned) != sorted(looks):
        raise ValueError("每个推荐造型需要且只需要一条匹配规则")


def build_book():
    issue = json.loads((ROOT / "new_issue.json").read_text(encoding="utf-8"))
    index = catalog.read_index()
    scenes, models = index["scenes"], index["looks"]
    hero, phrases = issue["places"], issue["actions"]
    if scenes.keys() != hero.keys() or models.keys() != phrases.keys():
        raise ValueError("新刊选项与源索引不一致")
    if issue["routes"].keys() != BOOK["profiles"].keys():
        raise ValueError("车型与目的地清单不一致")
    # 前十道题沿用经典版的计分语义。所有玩家看到的十二张明信片固定，不随答案改变。
    numbers = [i for i, q in enumerate(BOOK["questions"], 1) if not q.get("axis")]
    renumber = {n: i for i, n in enumerate(numbers, 1)}
    questions = issue["questions"]
    if len(questions) != 12 or {q["scene"] for q in questions} != scenes.keys():
        raise ValueError("每一站需要一个独立的场景")
    for q in questions:
        if [opt[0] for opt in q["options"]] != list("abc") or not all(len(v) == 5 for v in q["options"]):
            raise ValueError("新刊每题需要三个完整的文字选项")
    for q, n in zip(questions[:-2], numbers, strict=True):
        original = BOOK["questions"][n - 1]["options"]
        if q["scene"] not in scenes or [(v[0], v[2]) for v in q["options"]] != [(v[0], v[2]) for v in original]:
            raise ValueError("新刊场景或选项所代表的偏好与原题不符")
    clues = {f"{i}{v}" for i in range(1, len(numbers) + 1) for v in "abc"}
    if issue["postcards"].keys() != scenes.keys():
        raise ValueError("缺少新刊取景规则")
    locations = {}
    for key, scene in scenes.items():
        looks = [scene["hero"]["look"], *scene["also"]]
        if len(looks) != len(set(looks)) or not set(looks) <= models.keys():
            raise ValueError("新刊推荐造型不完整")
        locations[key] = {k: scene[k] for k in ("place", "subject", "title", "kind")}
        rules = issue["postcards"][key]
        validate_postcard(rules, looks, clues)
        locations[key].update(looks=looks, prompt=hero[key], **rules)
    profiles = copy.deepcopy(BOOK["profiles"])
    for code, p in profiles.items():
        p["signals"] = "".join(p["signals"][i - 1] for i in numbers) + "--"
        for field in ("keys", "focus"):
            if field in p:
                p[field] = [renumber[n] for n in p[field]]
        del p["pair"], p["first"]
        routes = issue["routes"][code]
        p["scenes"], p["preferred"], p["quotes"], p["tones"] = map(list, zip(*routes, strict=True))
        if len(set(p["tones"])) != 2 or not set(p["tones"]) <= set("abc"):
            raise ValueError("两条路线需要不同的告别偏好")
        if len(routes) != 2 or len(set(p["scenes"])) != 2 or any(
                look not in locations[scene]["looks"] or not quote or len(quote) > 26
                for scene, look, quote, _ in routes):
            raise ValueError("请为两条路线选择各自的推荐动作")
        del p["quote"]
    return dict(version=issue["version"], album=True, proof=True, consent=None, released=[],
                cover=issue["cover"], questions=questions, profiles=profiles, locations=locations,
                scenery=list(locations), outfits={k: v["name"] for k, v in models.items()},
                actions={k: v["action"] for k, v in models.items()}, phrases=phrases)


ALBUM = build_book()


def combinations():
    for key, p in ALBUM["profiles"].items():
        for frame, scene in enumerate(p["scenes"]):
            for look in ALBUM["locations"][scene]["looks"]:
                yield f"{key}-{frame}-{look}", (key, frame, look)


CHOICES = dict(combinations())


def sample_answers(code, frame, look):
    """图鉴使用的示例。以车型的标准答法为起点，必要时只调整一个早期选项。
    线上匹配只在浏览器运行。测试用同一份 match.js 回放这里的每条示例。
    """
    p = ALBUM["profiles"][code]
    scene = ALBUM["locations"][p["scenes"][frame]]
    answers = list(p["signals"][:10])
    for memory, group in scene["moments"].items():
        for clue, pose in group.items():
            if pose != look:
                continue
            if clue != "*":
                answers[int(clue[:-1]) - 1] = clue[-1]
            return "".join(answers) + p["tones"][frame] + memory
    raise ValueError("没有适合这个动作的答题示例")


EXAMPLES = {key: sample_answers(*choice) for key, choice in CHOICES.items()}


@lru_cache(maxsize=1)
def studio(version):
    book = Book(allow_unreviewed=True)
    if version != book.manifest["generated_at"]:
        raise ValueError("新刊素材版本已变化")
    return book


def photograph(key, manifest, *, cast=None):
    if key not in CHOICES:
        raise ValueError("请重新选择旅行场景与动作")
    code, frame, look = CHOICES[key]
    p = ALBUM["profiles"][code]
    scene, color = p["scenes"][frame], p["colors"][frame]
    book = studio(manifest["generated_at"])
    result = book.render(scene, look, p["id"], color, signed=False, cast=cast)
    report = book.verify(result)
    return result, report


def render(key, manifest, *, cast=None):
    photo, report = photograph(key, manifest, cast=cast)
    return mount(photo, report, key, manifest, cast, CHOICES[key][1])


def mount(photo, report, key, manifest, cast, frame, *, quote=None, version=None,
          publication=None, layout="journal", proof=False):
    """只装裱已通过同一份 Book.verify 的车景，保留 1252×939 原图。"""
    combo = photo.combo
    spot = ALBUM["locations"][combo["background"]]
    variant = manifest["vehicles"][combo["model_id"]]["variants"][combo["color"]]
    choice = dict(road=key, edition="album", frame=frame, color=combo["color"], look=combo["look"],
                  background=spot["subject"], place=spot["place"], pending=not variant["accepted"])
    if quote is not None:
        choice.update(quote=quote, travel_issue=4)
    sample = cast is None or proof
    choice.update(layout=layout)
    card = frame_photo(photo.image, publication or ALBUM, choice, sample=sample)
    data = {**combo, "trip": key, "portrait": "template" if sample else "selfie", "poster_canvas": card.size,
            "action": ALBUM["actions"][combo["look"]], "place": spot["place"]}
    if publication is not None:
        data.update(layout=layout, title=publication["profiles"][key[:3]]["title"])
    if proof:
        data.update(person_source="虚构试画", portrait="fictional")
    if cast is not None and hasattr(cast, "place_whole"):
        # 头身检测读数只供本次定位使用，不进入用户下载的 PNG。
        data["blocking"] = {k: v for k, v in combo["blocking"].items() if k != "fit"}
    meta = labeling.build_metadata(data, version or ALBUM["version"])
    meta.update(AIGC_Pipeline="旅行新刊虚构人物、插画空景和车型母版分层合成",
                AIGC_Disclaimer="内部试装，场景与造型待审" + ("，车色待审" if choice["pending"] else ""),
                AIGC_Preview="1")
    if cast is not None:
        meta.update(AIGC_Pipeline="自拍重绘肖像与新刊姿态、插画空景、车型母版分层合成",
                    AIGC_Provider=cast.provider, AIGC_Model=cast.model)
        if hasattr(cast, "place_whole"):
            meta.update(AIGC_Pipeline="自拍裁切与去头服装双图生成透明整人，按车门及鞋底定位，与受控车景合成")
    if proof:
        meta.update(AIGC_Pipeline="虚构人物留存整人图层，按车门与鞋底定位，与受控车景合成")
    return card, meta, report


def cues():
    return ["cover", *ALBUM["locations"], *ALBUM["outfits"]]


@lru_cache(maxsize=25)
def illustration(name, version):
    book = studio(version)
    if name == "cover":
        photo, _ = photograph(ALBUM["cover"], book.manifest)
        return webp(photo.image, 1200)
    if name in ALBUM["locations"]:
        return webp(book.scene(name)[0], 920, 86)
    if name in ALBUM["outfits"]:
        # 结果页用成片的人物图层试装，不把真人参考或身体素材发送给模型。
        import io
        from PIL import Image
        image = book.subject(name)[0].copy()
        image.thumbnail((220, 300), Image.Resampling.LANCZOS)
        stream = io.BytesIO()
        image.save(stream, "WEBP", quality=89)
        return stream.getvalue()
    raise ValueError("新刊没有这张图")
