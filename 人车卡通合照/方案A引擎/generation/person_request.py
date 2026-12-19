"""网页与评测共用的人物输入、提示词与图层校验。"""
from __future__ import annotations

import base64
import hashlib
import io
import json

import numpy as np
from PIL import Image

import build_manifest
import head_pipeline as hp
from . import person
from .contracts import GenerationRequest, ReferenceImage, ValidationFailed
from .paths import GENERATION
from .providers.http_json import HttpJsonProvider


def provider_configs(scope="evaluation"):
    config = json.loads((GENERATION / "person_api_config.json").read_text(encoding="utf-8"))
    return {name: config["providers"][name] for name in config["access"][scope]}


PROVIDERS = tuple(provider_configs())
PROMPT_VERSION = "cartoon-person-cloud-1"
HEADLESS_VERSION = "cartoon-person-cloud-2-headless"
LEGACY_PHOTO_VERSION = "cartoon-person-6"
PHOTO_PROMPT_VERSION = "cartoon-person-9"
PROMPT_VERSIONS = {"photo_only": PHOTO_PROMPT_VERSION, "body_below_head": LEGACY_PHOTO_VERSION,
                   "headless": HEADLESS_VERSION, "full": PROMPT_VERSION}
PORTRAIT_VERSION = "identity-portrait-1"
FROM_PORTRAIT_VERSION = "cartoon-person-from-portrait-1"
HEADLESS_V9 = "cartoon-person-9-headless"
PORTRAIT_PROMPT = (
    "只以这张自拍中的本人为原型，转绘一张柔和明亮的立体卡通头肩肖像。保持原来的朝向、表情、"
    "脸颊至下颌的轮廓，以及眉眼、鼻唇的形状、相对大小和间距。"
    "沿原图保留发顶高度、发长、分缝、刘海边缘、发际线和额头露出范围，贴头的头发保持贴头。"
    "眼镜、耳饰和发饰依照原图逐项保留有无、形状与位置，未佩戴的保持空白。"
    "用圆润材质和柔和侧光表现可爱，保持眼睛大小、下巴形状和发量。"
    "居中单人，发顶到下颌完整留边，带少量肩部，透明底，无文字。"
)
BUST_PROMPTS = {
    "bust_p1": "将这张照片中的本人画成可爱、柔和明亮的立体卡通半身肖像。保留原照中人物的脸型、眉眼、发际线和发型，沿用原照的头部朝向、表情和服装。单人，透明背景。",
    "bust_p2": "将这张照片中的本人画成可爱、柔和明亮的立体卡通半身肖像。以略大的头和简化的肩身比例表现可爱感。面部采用柔和的立体色块，按照片概括脸的宽窄、眉形和眼裂的大小与间距，保留嘴角原有的走向。头发按原照的外轮廓、蓬松程度和额头露出面积塑形。保留原照中人物的脸型、眉眼、发际线和发型，沿用原照的头部朝向、表情和服装。单人，透明背景。"
}
REVIEWED_BODY_LOOKS = {"M3"}


def get_provider(name):
    return HttpJsonProvider(name, provider_configs()[name])


def digest(data):
    return hashlib.sha256(data).hexdigest()


def image_ref(image, role):
    buffer = io.BytesIO()
    # 保留像素，避免上传固定裁切中残留的相机及位置元数据。
    pixels = image.copy()
    pixels.info.clear()
    pixels.save(buffer, "PNG")
    return ReferenceImage("data:image/png;base64," + base64.b64encode(
        buffer.getvalue()).decode(), role)


def baseline_prompt(instruction, reference_mode):
    if reference_mode == "headless":
        reference_clause = "图2为去头服装动作参考，不含身份信息，头部留空处需要按图1创作。"
        render_clause = "采用约三头身比例、柔和明亮的立体动画材质，头颈身体"
    else:
        reference_clause = "图2只提供卡通画风、头身比例、服装动作，其中的脸、头发、眼镜不作为身份参考。"
        render_clause = "采用图2的约三头身比例、柔和明亮材质，头颈身体"
    return (
        "生成一个完整、可爱的立体卡通人物。图1是唯一的本人身份来源：保留脸型、眉眼特点、"
        "发型发色、眼镜及年龄感，以简洁圆润五官表达。"
        + reference_clause
        + render_clause
        + "自然连贯，表情生动，保持成年人的身份感。"
        + instruction
        + ("仅在图1本人佩戴眼镜时绘制同款眼镜。" if reference_mode == "headless" else "")
        + "输出竖幅单人立绘，透明背景，头顶至鞋底完整入画，四周留安全间距。仅人物，无车辆、"
        "道具、地面或投影。"
    )


def body_below_head_reference(manifest, look_id):
    """使用独立身体层，保留领口、肩膀、手势和站姿。"""
    path = build_manifest.resolve(manifest["looks"][look_id]["身体"])
    with Image.open(path) as asset:
        body = asset.convert("RGBA")
    body.thumbnail((976, 1488))
    plate = Image.new("RGB", (body.width + 48, body.height + 48), "white")
    # 实际合成到不透明底色，清除透明像素中留存的车景 RGB。
    plate.paste(body, (24, 24), body.getchannel("A"))
    return plate


def resolve_version(purpose, reference_mode, look_id, prompt_version=None):
    if reference_mode not in PROMPT_VERSIONS:
        raise ValueError("未知人物参考模式")
    if reference_mode == "body_below_head" and look_id not in REVIEWED_BODY_LOOKS:
        raise ValueError("该穿搭的独立身体参考尚未审阅")

    if purpose not in ("full_person", "identity_portrait", *BUST_PROMPTS):
        raise ValueError("未知人物用途")
    if purpose == "identity_portrait" and look_id not in ("M3", "F1", "F2"):
        raise ValueError("肖像对照仅支持 M3、F1 和 F2")
    if prompt_version == HEADLESS_V9 and look_id not in ("M3", "F1"):
        raise ValueError("新对照仅支持已核对的 M3 与 F1")
    if purpose != "full_person" and reference_mode != "photo_only":
        raise ValueError("肖像对照只接受自拍")
    version = PROMPT_VERSIONS[reference_mode] if purpose == "full_person" else purpose
    if purpose == "identity_portrait":
        version = PORTRAIT_VERSION
    if reference_mode == "headless" and prompt_version == HEADLESS_V9:
        version = HEADLESS_V9
    if prompt_version is not None and prompt_version != version:
        if ((purpose, reference_mode) != ("full_person", "photo_only")
                or prompt_version not in (LEGACY_PHOTO_VERSION, "cartoon-person-7", "cartoon-person-8")):
            raise ValueError("无法复现该人物提示词版本")
        version = prompt_version
    return version


def render_full_person(identity, look):
    outfit = look.get("full_outfit", look["instruction"]).replace("照参考图", "").replace("参考图里的", "")
    return "\n\n".join((
        identity,
        "柔和明亮的立体卡通，约三头身。可爱感来自头身比例，头内各部分沿用自拍比例。"
        "自然侧光，衣料和皮肤有体积。画一位完整人物，头顶至鞋底留边，透明底，无车辆与背景。",
        "颈部以下按本套造型重绘。" + outfit,
    ))


def identity_reference(photo_bytes, *, cropped):
    """Normalize the actual identity image once for all portrait and full-body recipes."""
    from .identity_person import identity_crop

    photo = hp.decode_photo(photo_bytes) if cropped else identity_crop(photo_bytes, require_single=True)
    photo.thumbnail((1536, 1536))
    return image_ref(photo, "identity")


def person_envelope(photo_bytes, look_id, spec_version, references, prompt, *,
                    purpose, version, reference_mode):
    """Common wire contract independent of how the text and references were authored."""
    return GenerationRequest(
        prompt=prompt, prompt_hash=digest(prompt.encode()),
        references=references,
        photo_bytes=photo_bytes, look_id=look_id,
        spec_version=spec_version,
        output={"size": "1024x1536", "transparent": True, "format": "png"},
        parameters={}, metadata={"purpose": purpose, "prompt_version": version,
                                  "reference_mode": reference_mode,
                                  "photo_sha256": digest(photo_bytes)},
    )


def make_request(photo_bytes, look_id, manifest, reference_mode="photo_only", *, cropped=False, purpose="full_person", prompt_version=None):
    from .identity_person import body_reference

    specs = person.specs()
    instruction = specs["looks"][look_id]["instruction"]
    version = resolve_version(purpose, reference_mode, look_id, prompt_version)
    references = [identity_reference(photo_bytes, cropped=cropped or reference_mode == "full")]
    if reference_mode != "photo_only":
        if reference_mode == "body_below_head":
            style = body_below_head_reference(manifest, look_id)
        elif reference_mode == "headless":
            style = body_reference(manifest, look_id)
        else:
            style = person.template(manifest, look_id)
        style.thumbnail((1024, 1536))
        references.append(image_ref(style, "style_pose"))

    if purpose == "identity_portrait":
        prompt = PORTRAIT_PROMPT
    elif purpose in BUST_PROMPTS:
        prompt = BUST_PROMPTS[purpose]
    elif reference_mode in ("full", "headless") and version != HEADLESS_V9:
        prompt = baseline_prompt(instruction, reference_mode)
    elif version in (PHOTO_PROMPT_VERSION, HEADLESS_V9):
        look = specs["looks"][look_id]
        accessories = ("眼部配饰按本套穿搭处理。" if look_id == "M5" else
                       "眼镜、耳饰和发饰只绘制自拍可见的款式，保留形状、颜色和佩戴位置。")
        source = ("图1只用于头部。图2只参考领口以下的穿搭和站姿。" if version == HEADLESS_V9
                  else "参考图只用于头部。")
        identity = (
            source + "用自拍中这个人自己的脸型、下颌线、眉形、眼裂、鼻尖和嘴唇作画，"
            "保留各自的大小与间距。沿照片描出头发与背景、头发与额头的两条边界，保留发色、"
            "长短、疏密、分缝与鬓角，露出的额头和耳朵按原样保留。" + accessories
        )
        prompt = render_full_person(identity, look)
    elif version == "cartoon-person-8":
        action = instruction.replace("照参考图", "").replace("参考图里的", "")
        prompt = "\n\n".join((
            "参考图只用于确定这个人的头部和面部。保留从发顶到下巴的整体轮廓：照着原发型画出发长、"
            "贴头或蓬松的程度、发际线和露出的额头。照着原脸保留脸型、眉眼的形状与间距、鼻形和唇形。"
            + ("" if look_id == "M5" else "眼部配饰按原照的有无与形状绘制。"),
            "将同一个人画成柔和明亮的立体卡通角色，约三头身。用整颗头相对身体的大小表现可爱，"
            "五官保持本人比例。用柔和侧光表现脸颊和衣料的体积。透明底，竖幅单人全身，发顶到鞋底留边。",
            "颈部以下按以下设计绘制，替换自拍中的衣服和姿势。" + action,
        ))
    elif version == "cartoon-person-7":
        action = instruction.replace("照参考图", "").replace("参考图里的", "")
        prompt = (
            "把照片中这个人做成一尊本人能认出的立体卡通小像。把照片当作头部造型稿，从发顶到下巴逐形转绘。"
            "先定头发的外边线和贴近头皮的厚度，沿发际线、鬓角和额前发梢分出头发与皮肤；"
            "原照哪里露出额头，成图就露出哪里。发丝可以归组，发长、分缝方向和额前疏密照原样。"
            "按原脸的长宽、颧颊到下巴的收束画脸；以两眼内角为定位，保留眉峰、眼裂的宽高与走向，"
            "以及鼻翼、嘴角相对瞳孔的位置。转头和轻笑时沿用这张脸的骨相和五官大小。"
            + ("眼部按本套穿搭处理。" if look_id == "M5" else "眼周照自拍转绘，保留可见的眉眼、遮挡及配饰细节。")
            + "整颗头等比放大到全身约三分之一，用头身反差表现可爱；脸部用细腻哑光、柔和侧光和自然阴影塑形。"
            "从颈部往下重新设计，自拍中的衣领、衣服和姿势全部换成以下穿搭和动作。"
            + action
            + "头、颈、手共享肤色和光向，领口自然包住颈根。透明底竖幅，单人全身，发顶与鞋底完整留边，无车辆、道具或投影。"
        )
    else:
        instruction = instruction.replace("照参考图", "").replace("参考图里的", "")
        prompt = (
            "把自拍中的人画成完整的可爱立体卡通人物，约三头身、柔和明亮，头颈自然连贯。"
            "头部完全根据自拍绘制，保留本人脸型、眉眼比例、发际线、发型和发色。"
            + ("按穿搭覆盖眼部配饰。" if look_id == "M5" else "保留自拍中眼镜的有无和外形。")
            + ("图2仅提供领口以下的服装、手势和站姿。" if reference_mode == "body_below_head" else "")
            + instruction
            + "透明底竖幅单人全身，发顶至鞋底留边，无车辆、道具或投影。"
        )
    return person_envelope(photo_bytes, look_id, specs["version"], references, prompt,
                           purpose=purpose, version=version, reference_mode=reference_mode)


def from_portrait_request(portrait, look_id, source):
    """第二阶段只发送已审的卡通肖像，沿用 V9 画风和整套穿搭。"""
    with Image.open(io.BytesIO(portrait)) as image:
        rgba = image.convert("RGBA")
        plate = Image.new("RGB", rgba.size, "white")
        plate.paste(rgba, mask=rgba.getchannel("A"))
    data = io.BytesIO()
    plate.save(data, "PNG")
    req = make_request(data.getvalue(), look_id, {}, cropped=True, prompt_version=PHOTO_PROMPT_VERSION)
    identity = (
        "把这张卡通肖像中的同一个人画成全身。严格沿用肖像的脸型、眉眼鼻唇比例、发际线、"
        "发长、刘海和发量，保持眼镜及其他配饰的有无和形状。转头时保持五官关系，颈肩自然衔接。"
    )
    req.prompt = render_full_person(identity, person.specs()["looks"][look_id]).replace("沿用自拍比例", "沿用肖像比例")
    req.prompt_hash = digest(req.prompt.encode())
    req.metadata.update(prompt_version=FROM_PORTRAIT_VERSION, reference_mode="portrait_only",
                        parent=source)
    return req


def pending_review(purpose="full_person"):
    return {"identity": "未评审", "hair": "未评审", "accessories": "未评审",
            "style": "未评审", "pose": "未评审" if purpose == "full_person" else "不适用"}


def normalize_person(image):
    """仅检查透明度、主体占比和裁边；语义、本人特征和审美必须另行看图。"""
    image = image.convert("RGBA")
    alpha = np.asarray(image.getchannel("A"))
    visible = alpha > 32
    if visible.mean() > .85 or not (alpha < 8).any():
        raise ValidationFailed("人物缺少可用透明背景，拒绝自动切成头像或伪装通过")
    rows, cols = np.where(visible)
    if not len(rows) or rows.max() - rows.min() < image.height * .5:
        raise ValidationFailed("人物主体为空或过小")
    margin = max(2, round(min(image.size) * .005))
    if (rows.min() < margin or cols.min() < margin
            or rows.max() >= image.height - margin or cols.max() >= image.width - margin):
        raise ValidationFailed("人物触及画布边缘，需检查头发或鞋底裁切")
    return image.crop(image.getchannel("A").getbbox())
