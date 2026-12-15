"""General H4 portrait and T03 continuation, isolated from the H5 defaults."""

from . import person
from . import route_a_lab as lab
from .geometry_trial import CONFIG, specialize
from .person_request import digest, make_request
from .person_runner import reviewed_portrait
from .t03_identity import EDIT

PORTRAIT = "geometry-v1-H4"
FULL = "h4-t03-full-v1"
LOOKS = ("M3", "F1")


def portrait(photo, look, *, cropped=False):
    """Use only the historical H4 text. Neither look nor sample can supply head attributes."""
    if look not in LOOKS:
        raise ValueError("H4 当前只评测 M3 和 F1")
    req = make_request(photo, look, {}, cropped=cropped, purpose="identity_portrait")
    req.prompt = specialize(EDIT, lab.read(CONFIG)["H4"])
    req.prompt_hash = digest(req.prompt.encode())
    req.metadata["prompt_version"] = PORTRAIT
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
