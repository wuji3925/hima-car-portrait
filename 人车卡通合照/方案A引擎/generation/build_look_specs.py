"""从 V4 动作与定位 + 真值包生成每套穿搭的「生成规格」初稿。

生成的是可评审、可人工修订的 JSON，不是黑盒产物：
  - 每套穿搭固定自己的风格参考图、头部朝向/表情描述、领口接合与输出验收阈值；
  - reviewed=false 的条目表示需要美术/品牌确认后才能进正式发布链。

运行： ./.venv/bin/python 人车卡通合照/方案A引擎/generation/build_look_specs.py
"""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image

ENGINE = Path(__file__).resolve().parent.parent
HIMA = ENGINE.parent
LOOKS_DIR = HIMA / "车模穿搭与站位_V4"
SOURCE_INDEX = LOOKS_DIR / "动作与定位.json"
MANIFEST = ENGINE / "真值包.json"
OUTPUT = Path(__file__).resolve().parent / "look_specs.json"

# 特殊身份配件：从素材描述里显式列出，写进「不可变」段，避免模型漏画。
EXTRAS = {
    "M5": ["茶色镜片墨镜"],
    "F3": ["复古网球装的发带/帽饰（若原图可见）"],
}

SHARED = {
    "style": "精致 3D 卡通公仔风格，赛璐珞平涂、圆润脸颊、成束头发与玩偶质感，左上暖阳",
    "template_pose": "头与视线向画面左侧约 35 度，与图二示例头部的朝向、脸型比例和颈部出口完全一致",
    "identity_rules": (
        "严格保持图一本人的脸型、眉眼间距与形状、鼻形、嘴形、发际线与发型轮廓、"
        "原有眼镜；不改变年龄感、性别特征，不增删五官，不美化成通用卡通脸"
    ),
    "forbidden_rules": (
        "不要肩膀、衣服、底座、第二张脸、文字、水印、边框或任何背景；"
        "输出完整头部与一小段窄脖子，四周留白，必须是真实透明通道的 PNG"
    ),
    "prompt_template": (
        "图一提供本人特征，图二只提供该套穿搭的卡通画风、头部朝向与颈部接口。"
        "【不可变】{identity}；{extras}。"
        "【允许变化】把皮肤与头发转为{style}；{template_pose}；"
        "本套穿搭的头部关系：{pose}；表情：{expression}。"
        "【禁止】{forbidden}。"
    ),
}

DEFAULT_VALIDATOR = {
    "alpha_coverage_min": 0.03,
    "alpha_coverage_max": 0.92,
    "aspect_min": 0.40,
    "aspect_max": 2.40,
    "semitrans_max": 0.45,
}


def build() -> dict:
    index = json.loads(SOURCE_INDEX.read_text(encoding="utf-8"))
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    specs = {}

    for s in index["样式"]:
        lid = s["id"]
        m = manifest["looks"][lid]
        mode = m["分层模式"]
        head_ref = m["示例头部"]
        head_path = LOOKS_DIR / head_ref["path"] if head_ref else None
        if mode == "combined":
            f = m["示例头部原图框"]
            target = [f[2] - f[0], f[3] - f[1]]
            body_frame = m["身体原图框"]
            head_frame = f
        else:
            with Image.open(head_path) as im:
                target = list(im.size)
            body_frame = None
            head_frame = None

        first_fit = next(iter(m["适配"].values()))
        specs[lid] = {
            "name": s["名称"],
            "gender": s["性别"],
            "garment": s["服装"],
            "head_direction": s["头部方向"],
            "expression": s["面部表情"],
            "stance": s["站位"],
            "identity_extras": EXTRAS.get(lid, []),
            "style_reference": str(head_path.relative_to(HIMA)) if head_path else None,
            "fit": {
                "schema": mode,
                "target_head_size": target,
                "head_frame": head_frame,
                "body_frame": body_frame,
                "collar_line": m.get("领口接合线"),
                "template_head_rect": first_fit.get("示例头部矩形"),
                "template_body_rect": first_fit.get("身体矩形"),
                "note": "separate schema 的示例头部矩形按车型变化，合成时取该车型适配项" if mode == "separate"
                        else "combined schema 使用人物母图坐标系与领口接合线",
            },
            "validator": dict(DEFAULT_VALIDATOR),
            "reviewed": False,
            "review_note": "朝向与表情由 V4 索引自动带入；identity_extras 与验收阈值需美术确认",
        }

    return {
        "schema_version": "1.0",
        "generated_from": [
            "车模穿搭与站位_V4/动作与定位.json",
            "方案A引擎/真值包.json",
        ],
        "shared": SHARED,
        "defaults": {"validator": DEFAULT_VALIDATOR,
                     "output": {"size": "1024x1024", "transparent": True, "format": "png"}},
        "looks": specs,
    }


if __name__ == "__main__":
    OUTPUT.write_text(json.dumps(build(), ensure_ascii=False, indent=2), encoding="utf-8")
    print("已生成", OUTPUT, "共", len(build()["looks"]), "套穿搭规格")
