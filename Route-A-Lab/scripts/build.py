"""Rebuild the fixed V4 control plates using identical transforms in each row."""

import hashlib
import itertools
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT / "references"
sys.path.insert(0, str(ROOT.parent / "人车卡通合照/方案A引擎"))
import build_manifest as mf
from generation import person

SIZE = (768, 1152)
POINTS = json.loads((REF / "pose.json").read_text())
INK = ("#ea674c", "#e69b22", "#178c79", "#207bbd", "#8161c7")


def pose_plate(points, factor, offset):
    def xy(name):
        return tuple(round((v * factor + o) * 2) for v, o in zip(points[name], offset))

    im = Image.new("RGBA", tuple(t * 2 for t in SIZE))
    draw = ImageDraw.Draw(im)

    def chain(names, color):
        for a, b in itertools.pairwise(names):
            draw.line([xy(a), xy(b)], color, 18)
        for node in names:
            x, y = xy(node)
            draw.ellipse((x - 14, y - 14, x + 14, y + 14), fill=color)

    chain(["direction", "head", "neck"], INK[4])
    chain(["rShoulder", "neck", "lShoulder"], INK[4])
    chain(["rHip", "lHip"], INK[4])
    for i, side in enumerate(("r", "l")):
        chain([side + "Shoulder", side + "Hip"], INK[4])
        chain([side + n for n in ("Shoulder", "Elbow", "Wrist", "Hand")], INK[i * 2])
        chain([side + n for n in ("Hip", "Knee", "Ankle", "Toe")], INK[i * 2 + 1])
    return im.resize(SIZE, Image.Resampling.LANCZOS)


def source(node):
    path = mf.resolve(node)
    if hashlib.sha256(path.read_bytes()).hexdigest() != node["sha256"]:
        raise ValueError("V4 资产已变化，请复核姿态和蒙版")
    with Image.open(path) as im:
        return im.convert("RGBA")


def make(manifest, look):
    spec = manifest["looks"][look]
    pts = POINTS[look]
    folder = REF / look
    folder.mkdir(exist_ok=True)
    body = source(spec["身体"])
    if look == "M3":
        source(spec["示例头部"])
        master = person.template(manifest, look)
        fit = spec["适配"]["stelato-g9"]
        x, y, w, h = fit["身体矩形"]
        left, top = fit["示例头部矩形"][:2]
        body = body.resize((w, h), Image.Resampling.LANCZOS)
        at = (x - left, y - top)
    else:
        master = source(spec["人物母图"])
        at = tuple(spec["身体原图框"][:2])
    assert master.size == tuple(pts["size"])
    master.save(folder / "master.png")
    body_only = Image.new("RGBA", master.size)
    body_only.alpha_composite(body, at)
    ratio = (SIZE[1] - 112) / master.height
    dims = tuple(round(n * ratio) for n in master.size)
    offset = tuple((n - d) // 2 for n, d in zip(SIZE, dims))

    def center(obj):
        canvas = Image.new("RGBA", SIZE)
        canvas.alpha_composite(obj.resize(dims, Image.Resampling.LANCZOS), offset)
        return canvas

    def white(img):
        result = Image.new("RGB", SIZE, "white")
        result.paste(img, mask=img.getchannel("A"))
        return result

    master_layer = center(master)
    body_layer = center(body_only)
    master_plate = white(master_layer)
    master_plate.save(folder / "T02.png")
    white(body_layer).save(folder / "T03.png")
    body_layer.getchannel("A").save(folder / "body-mask.png")
    clay = folder / "clay.png"
    if clay.exists():
        with Image.open(clay) as raw:
            assert raw.size == (master.width * 2, master.height * 2)
            white(center(raw.convert("RGBA"))).convert("L").save(folder / "T04.png")
    bones = pose_plate(pts, ratio, offset)
    white(bones).save(folder / "T05.png")
    overlay = Image.blend(Image.new("RGB", SIZE, "white"), master_plate, 0.63)
    overlay.paste(bones, mask=bones.getchannel("A"))
    overlay.save(folder / "check.png")
    return {
        "source": {key: spec[key]["sha256"] for key in ("身体", "示例头部", "人物母图") if spec[key]},
        "size": master.size,
        "offset": offset,
        "placed": dims,
        "body_at": at,
        "files": {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(folder.glob("*.png"))
            if path.name not in ("clay.png", "master.png")
        },
    }


if __name__ == "__main__":
    manifest = mf.load_or_build()
    # A targeted build must leave historical renderings untouched.
    index = json.loads((REF / "index.json").read_text()) if sys.argv[1:] else {}
    for look in sys.argv[1:] or POINTS:
        index[look] = make(manifest, look)
    (REF / "index.json").write_text(
        json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
