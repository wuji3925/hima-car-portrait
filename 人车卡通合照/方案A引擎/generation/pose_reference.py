"""Read a pinned pose plate without loading any experiment or CLI."""
import io
import json

from PIL import Image

from .paths import REPO
from .person_request import digest, image_ref

REFERENCES = REPO / "Route-A-Lab" / "references"


def reference(look, group):
    if group == "T01":
        return None
    if look not in ("M3", "F1", "F2") or group not in ("T02", "T03", "T04", "T05"):
        raise ValueError("未知造型或参考类型")
    path = REFERENCES / look / f"{group}.png"
    index = json.loads((REFERENCES / "index.json").read_text(encoding="utf-8"))
    expected = index.get(look, {}).get("files", {}).get(path.name)
    if not expected:
        raise ValueError("该造型没有已登记的参考图")
    raw = path.read_bytes()
    if digest(raw) != expected:
        raise ValueError("参考图与登记版本不符")
    with Image.open(io.BytesIO(raw)) as im:
        if im.size != (768, 1152):
            raise ValueError("参考图画布错误")
        return image_ref(im.convert("RGB"), "style_pose")
