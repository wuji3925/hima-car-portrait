"""Versioned one-pass character trials. No photo data is used to compose text."""
from __future__ import annotations

import base64
import json

from . import person
from .paths import GENERATION
from .person_request import digest, identity_reference, person_envelope
from .pose_reference import reference

# Standalone controls never inherit a changing default. Deltas target one frozen parent.
CONTROLS = {
    "h43-source-v1": ("h43-v1", "source"),
    "h43-turn-v1": ("h43-v1", "turn"),
}
VARIANTS = {
    "h44-material-v1": ("h43-source-v1", "h44-v1", {"style"}),
    "h44-soft-v1": ("h43-source-v1", "h44-v1", {"style"}),
    "h45-relight-v1": ("h43-source-v1", "h45-v1", {"style"}),
    "h45-edit-v1": ("h45-relight-v1", "h45-v1", {"sources"}),
    "h46-scale-v1": ("h45-relight-v1", "h46-v1", {"proportions"}),
    "h46-sculpt-v1": ("h46-scale-v1", "h46-v1", {"style"}),
    "h47-detail-v1": ("h46-sculpt-v1", "h47-v1", {"accessories"}),
    "h47-paint-v1": ("h47-detail-v1", "h47-v1", {"style"}),
    "h47-paint-32-v1": ("h47-paint-v1", "h47-ratio-v1", {"proportions"}),
}
RECIPES = (*CONTROLS, *VARIANTS)
LOOKS = ("M3", "F1")

# Only these pinned recipes can run in the isolated browser trial.
LOCAL_PROMPTS = {
    "h47-paint-v1": {
        "M3": "ce11f1f120e39b4e9498c48918b6bd59519eca76d78e139a5d9fc9f0b552e457",
        "F1": "fb43285784672820298c313f23f253e6babea547fc45e6b2f78ff9e8eb0f1d5d",
    },
    "h47-paint-32-v1": {
        "M3": "9a011ac88b436874af9523f759a9abf2ef04f8f555f849231dd556d5ba3ad175",
        "F1": "b833550202645cdfaad2c169b6b21f0e34c2b9f5f2fc281ab5ab083d3fa9ec80",
    },
}
ORDER = ("sources", "face", "hair", "accessories", "expression", "head_view",
         "style", "body", "proportions", "output")


def sections(recipe, look):
    """Only the body and, in the turn control, direction may depend on look."""
    if recipe not in RECIPES or look not in LOOKS:
        raise ValueError("不支持的整人实验版本或造型")
    if recipe in VARIANTS:
        parent, catalog_id, allowed = VARIANTS[recipe]
        path = GENERATION / "prompts" / f"{catalog_id}.json"
        variants = json.loads(path.read_text(encoding="utf-8"))
        delta = variants.get(recipe) if isinstance(variants, dict) else None
        if not isinstance(delta, dict) or set(delta) != allowed or not allowed <= set(ORDER):
            raise ValueError("实验改动超出指定模块")
        base = sections(parent, look)
        for field, text in delta.items():
            if not isinstance(text, str) or not text.strip() or "\n" in text or text == base[field]:
                raise ValueError("无效的实验段落")
        return {**base, **delta}
    version, direction = CONTROLS[recipe]
    path = GENERATION / "prompts" / f"{version}.json"
    catalog = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(catalog, dict) or catalog.pop("version", None) != version or set(catalog) != set(ORDER):
        raise ValueError("整人提示词版本或模块不完整")
    view = catalog["head_view"]
    if (not isinstance(view, dict) or set(view) != {"source", "turn"}
            or not isinstance(view["turn"], dict) or set(view["turn"]) != set(LOOKS)
            or not isinstance(catalog["body"], dict)
            or set(catalog["body"]) != set(LOOKS)):
        raise ValueError("造型或头部方向配置不完整")
    catalog["head_view"] = view["source"] if direction == "source" else view["turn"][look]
    catalog["body"] = catalog["body"][look]
    for key, text in catalog.items():
        if not isinstance(text, str) or not text.strip() or "\n" in text:
            raise ValueError(f"提示词模块应为非空单段文本 {key}")
    return {key: catalog[key] for key in ORDER}


def request(photo, look, recipe, *, cropped=False):
    blocks = sections(recipe, look)
    refs = [identity_reference(photo, cropped=cropped), reference(look, "T03")]
    req = person_envelope(photo, look, person.specs()["version"], refs, "\n".join(blocks.values()),
                          purpose="full_person", version=recipe, reference_mode="T03")
    req.metadata["sections"] = blocks
    return req


def describe(req, provider):
    """Store planned text by section plus the actual adapter output, without inputs."""
    blocks = req.metadata["sections"]
    sent = provider.prompt(req)
    if [r.role for r in req.references] != ["identity", "style_pose"]:
        raise ValueError("图1必须是自拍，图2必须是去头身体")
    if "\n".join(blocks.values()) != req.prompt or digest(req.prompt.encode()) != req.prompt_hash:
        raise ValueError("提示词与版本记录不一致")
    plate = base64.b64decode(req.references[1].data_url.split(",", 1)[1], validate=True)
    info = {"sections": blocks, "body_reference_hash": digest(plate), "prompt_hash": req.prompt_hash,
            "sent_prompt_hash": digest(sent.encode())}
    recipe = req.metadata["prompt_version"]
    if recipe in VARIANTS:
        parent, _, changed = VARIANTS[recipe]
        info.update(parent_recipe=parent, changed_sections=sorted(changed))
    return info


if __name__ == "__main__":
    # Compare variants without needing any photographs, credentials or network.
    for name in RECIPES:
        for look_id in LOOKS:
            print(name, look_id)
            for field, paragraph in sections(name, look_id).items():
                print(f"  [{field}] {paragraph}")
