"""Versioned one-pass character trials. No photo data is used to compose text."""
from __future__ import annotations

import base64
import json

from .paths import GENERATION
from .person_request import digest, make_request

RECIPES = {
    "h43-source-v1": ("h43-v1", "source"),
    "h43-turn-v1": ("h43-v1", "turn"),
}
LOOKS = ("M3", "F1")
ORDER = ("sources", "face", "hair", "accessories", "expression", "head_view",
         "style", "body", "proportions", "output")


def sections(recipe, look):
    """Only the body and, in the turn control, direction may depend on look."""
    if recipe not in RECIPES or look not in LOOKS:
        raise ValueError("不支持的整人实验版本或造型")
    version, direction = RECIPES[recipe]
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
    from .route_a_lab import reference

    blocks = sections(recipe, look)
    req = make_request(photo, look, {}, cropped=cropped, purpose="full_person")
    req.references.append(reference(look, "T03"))
    req.prompt = "\n".join(blocks.values())
    req.prompt_hash = digest(req.prompt.encode())
    req.metadata.update(prompt_version=recipe, reference_mode="T03", sections=blocks)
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
    return {"sections": blocks, "body_reference_hash": digest(plate), "prompt_hash": req.prompt_hash,
            "sent_prompt_hash": digest(sent.encode())}


if __name__ == "__main__":
    # Compare variants without needing any photographs, credentials or network.
    for name in RECIPES:
        for look_id in LOOKS:
            print(name, look_id)
            for field, paragraph in sections(name, look_id).items():
                print(f"  [{field}] {paragraph}")
