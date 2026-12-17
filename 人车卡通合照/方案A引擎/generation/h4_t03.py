"""General H4 portrait and T03 continuation, isolated from the H5 defaults."""

from . import person
from . import route_a_lab as lab
from .geometry_trial import CONFIG, specialize
from .person_request import digest, make_request
from .person_runner import reviewed_portrait
from .t03_identity import EDIT

PORTRAIT = "geometry-v1-H4"
H41 = "h4.1-portrait-v1"
H41_TEXT = (
    "在这张原照上就地转绘同一个人。保持原来的角度、表情和年龄感，做轻度立体风格化数字肖像。"
    "只改变光影和表面材质，轮廓和五官位置以原照为准。"
    "沿两侧脸颊描到下颌和下巴，照原样保留各处宽度、饱满度、转折和左右差异。"
    "眉毛按原有疏密、粗细和深浅画，眼睛保持原来的开合与间距，鼻翼、唇形和嘴角照原样。"
    "不做美颜修型，不瘦脸、不削尖下巴、不放大眼睛、不加深眉色。"
    "头发沿原图的外轮廓、发际线和发梢边界转绘，保留原有发量、长短、颜色、卷直、分缝与散发。"
    "头发原来遮住哪里就仍遮住哪里，原来露出的皮肤保持露出。只简化发丝纹理，不重新梳理或增加蓬松度。"
    "仅复现原照中能明确看见的配饰，形状、粗细、颜色、位置及遮挡照原样。"
    "空白处保持空白，模糊和被遮挡的部分不猜测、不补画任何饰物。"
    "使用柔和光照、细腻哑光材质和自然的三维体积感。"
    "居中单人，朝向不变，发顶到下颌完整留边，带少量肩部，透明底，无文字。"
)
H42 = "h4.2-portrait-v1"
H42_TEXT = (
    "对原照中的人物做一次材质转换。沿用原照的形状和构图，像在原图上覆盖一层与人物完全对齐的三维着色。"
    "用柔和的明暗转折、细腻的哑光表面和简洁的反光，呈现轻度立体卡通质感。只简化表面纹理。"
    "脸颊到下巴的轮廓、五官的大小和位置、眉色与表情均与原照重合。"
    "头发沿用原有外缘、发际、分缝和散落的发梢，保留每处露出和遮挡。"
    "人物和衣领上只保留清晰可见的原有物件，模糊处保留原色块。"
    "透明底，单人头肩，发顶和下巴完整留边，无文字。"
)
PORTRAIT_TEXTS = {H41: H41_TEXT, H42: H42_TEXT}
FULL = "h4-t03-full-v1"
LOOKS = ("M3", "F1")


def portrait(photo, look, *, cropped=False, version=PORTRAIT):
    """H4 stays the default. All recipes use one fixed text across photos and looks."""
    if look not in LOOKS:
        raise ValueError("H4 当前只评测 M3 和 F1")
    if version != PORTRAIT and version not in PORTRAIT_TEXTS:
        raise ValueError("未知的 H4 肖像版本")
    req = make_request(photo, look, {}, cropped=cropped, purpose="identity_portrait")
    req.prompt = specialize(EDIT, lab.read(CONFIG)["H4"]) if version == PORTRAIT else PORTRAIT_TEXTS[version]
    req.prompt_hash = digest(req.prompt.encode())
    req.metadata["prompt_version"] = version
    return req


def full_prompt(look):
    if look not in LOOKS:
        raise ValueError("H4 当前只评测 M3 和 F1")
    # M3 web outfit has a different torso direction and shoes from its T03 plate.
    outfit = (
        lab.PROTOCOL["looks"]["M3"]["action"].replace("约三头身。", "")
        if look == "M3"
        else person.specs()["looks"]["F1"]["full_outfit"]
    )
    return "\n\n".join(
        (
            (
                "将图1中的同一个人延展为完整全身。图1是头部的唯一依据。转头时沿用脸宽、下颌、眉形与浓淡、"
                "眼裂大小和眼距、鼻唇比例及可见细节。照图1保留头发外缘、发际线、额头露出范围、发长、"
                "发色、疏密和走向，保留可见的面部毛发。头部配饰按图1的有无、形状与位置呈现，遮挡处不另添配饰。"
            ),
            (
                "延续图1的轻度立体风格化数字肖像质感。柔和光照、细腻哑光材质和自然体积，"
                "头颈与衣料受光一致。全身约三头身，亲和感来自整体比例与姿态，头内各部分保持图1的自然比例。"
            ),
            "图2只参考颈部以下的衣装、站姿与重心。按下列造型调整视线和动作，替换图1服装。" + outfit,
            "整人一次绘制，头颈自然衔接。单人透明底，发顶、指尖和鞋底完整留边，无车辆、背景、地面、投影或文字。",
        )
    )


def continuation(original, route, parent):
    if original.metadata["prompt_version"] != PORTRAIT:
        raise ValueError("需要同版 H4 肖像")
    req = reviewed_portrait(original, route, parent)
    req.prompt = full_prompt(req.look_id)
    req.prompt_hash = digest(req.prompt.encode())
    req.references.append(lab.reference(req.look_id, "T03"))
    req.metadata.update(prompt_version=FULL, reference_mode="T03")
    return req


def poster_request(crop, group):
    """One-pass M3 trials. A/B vary only the plate, B/C only the head text."""
    if group not in ("A", "B", "C"):
        raise ValueError("未知的整人对照组")
    mode = "T01" if group == "A" else "T03"
    req = lab.request(crop, "M3", mode)
    # Replace portrait framing and orientation with the common full-length pose.
    if group == "C":
        head = H42_TEXT.replace("原照中的人物", "原照中的头部").replace("形状和构图", "头部形状")
        head = head.replace("人物和衣领上", "头部").removesuffix("透明底，单人头肩，发顶和下巴完整留边，无文字。")
    else:
        head = H41_TEXT.replace("原来的角度、表情和年龄感", "原来的年龄感和神态")
        head = head.removesuffix("居中单人，朝向不变，发顶到下颌完整留边，带少量肩部，透明底，无文字。")
    req.prompt = "\n\n".join((
        "画一位从发顶到鞋底完整可见的立体卡通人物。图1只参考头部，原衣服、背景和取景均忽略。",
        head,
        "身体按以下说明绘制。如有无头造型图，仅参考其颈部以下衣着和动作。"
        + lab.PROTOCOL["looks"]["M3"]["action"],
        "头身统一渲染，头颈自然衔接。单人居中，发顶、双肘和两只鞋四周均留出透明边距。"
        "透明底，无车、场景、地面、投影或文字。",
    ))
    req.prompt_hash = digest(req.prompt.encode())
    req.metadata["prompt_version"] = "m3-poster-h42-v1" if group == "C" else "m3-poster-h41-v1"
    return req
