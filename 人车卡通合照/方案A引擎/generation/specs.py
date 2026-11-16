"""穿搭生成规格与三段式提示词组装。

核心约束：**提示词不散落在业务代码里，也不随供应商变化**。
每个 Provider 拿到的是同一个 prompt 字符串与同一组参考图，
差异只允许出现在 HTTP 报文格式上（由 config.json 描述）。
"""
from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path

from .paths import HIMA, GENERATION

SPECS_FILE = GENERATION / "look_specs.json"


@lru_cache(maxsize=1)
def load_specs() -> dict:
    if not SPECS_FILE.exists():
        from .build_look_specs import build
        SPECS_FILE.write_text(json.dumps(build(), ensure_ascii=False, indent=2), encoding="utf-8")
    return json.loads(SPECS_FILE.read_text(encoding="utf-8"))


def get_spec(look_id: str) -> dict:
    specs = load_specs()
    if look_id not in specs["looks"]:
        raise KeyError(f"没有穿搭 {look_id} 的生成规格，请先运行 build_look_specs.py")
    return specs["looks"][look_id]


def spec_version() -> str:
    return str(load_specs()["schema_version"])


def shared() -> dict:
    return load_specs()["shared"]


def default_output() -> dict:
    return dict(load_specs()["defaults"]["output"])


def assemble_prompt(spec: dict, *, with_style_ref: bool = False) -> tuple[str, str]:
    """把共享骨架 + 该套穿搭专属片段组装成完整提示词，并返回内容哈希。

    with_style_ref=False（默认）时不带示例头部：实测把「图二」作为画风参照会让模型
    连同图二的眼镜、卷发、脸型一起搬过来，而且文字禁令压不住（2026-11-15 对照实验）。
    需要复现旧的带参考图路径时显式传 True。
    """
    sh = shared()
    extras = "；".join(spec.get("identity_extras", [])) or "保留原图中所有可见的个人配件"
    prompt = sh["prompt_template"].format(
        identity=sh["identity_rules"],
        extras=extras,
        style=sh["style"],
        template_pose=sh["template_pose"] if with_style_ref else sh.get(
            "template_pose_solo", sh["template_pose"]),
        pose=spec["head_direction"].strip().rstrip("。；;"),
        expression=spec["expression"].strip().rstrip("。；;"),
        forbidden=sh["forbidden_rules"],
        style_ref_clause=sh.get("style_ref_clause", "") if with_style_ref else "",
    )
    return prompt, hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:16]


def style_reference_path(spec: dict) -> Path:
    rel = spec.get("style_reference")
    if not rel:
        raise FileNotFoundError("该穿搭没有风格参考图")
    p = HIMA / rel
    if not p.exists():
        raise FileNotFoundError(f"风格参考图不存在：{p}")
    return p


def target_size(spec: dict) -> tuple[int, int]:
    w, h = spec["fit"]["target_head_size"]
    return int(w), int(h)


def validator_rules(spec: dict) -> dict:
    rules = dict(load_specs()["defaults"]["validator"])
    rules.update(spec.get("validator", {}))
    return rules


def validate_specs() -> list[str]:
    """规格自检：字段完整、参考图存在、目标尺寸合理、提示词可组装。"""
    problems = []
    for lid, spec in load_specs()["looks"].items():
        for field in ("name", "head_direction", "expression", "style_reference", "fit"):
            if not spec.get(field):
                problems.append(f"{lid}: 缺字段 {field}")
        try:
            style_reference_path(spec)
        except FileNotFoundError as exc:
            problems.append(f"{lid}: {exc}")
        try:
            w, h = target_size(spec)
            if not (64 <= w <= 2048 and 64 <= h <= 2048):
                problems.append(f"{lid}: 目标尺寸异常 {w}x{h}")
        except Exception as exc:
            problems.append(f"{lid}: 目标尺寸解析失败 {exc}")
        prompt, digest = assemble_prompt(spec)
        if len(prompt) < 80 or not digest:
            problems.append(f"{lid}: 提示词异常")
    return problems
