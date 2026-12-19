"""Rebuild a local-only, offline comparison from a completed geometry trial."""

import argparse
import hashlib
import json
import statistics
from html import escape
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

LAB = Path(__file__).resolve().parents[1]
FONT = "/System/Library/Fonts/Hiragino Sans GB.ttc"
INK, TEAL = "#163331", "#047364"


def read(p):
    return json.loads(p.read_text())


def verify(p, expected):
    if hashlib.sha256(p.read_bytes()).hexdigest() != expected:
        raise ValueError(f"来源不符 {p.name}")


def picture(p):
    with Image.open(p) as im:
        a = ImageOps.exif_transpose(im).convert("RGBA")
        a.info.clear()
        return a


def place(canvas, src, box, area=None):
    x, y, w, h = box
    im = picture(src)
    if area:
        im = im.crop(tuple(round(a * b) for a, b in zip(area, im.size * 2)))
    im = ImageOps.contain(im, (w, h), Image.Resampling.LANCZOS)
    canvas.paste(im, (x + (w - im.width) // 2, y + (h - im.height) // 2), im)


def sheet(path, title, sub, rows, font, width=1920, height=500):
    board = Image.new("RGB", (width, 152 + height * len(rows)), "#ecf1ee")
    d = ImageDraw.Draw(board)

    def label(x, y, text, size, color=INK):
        f = ImageFont.truetype(font, size)
        d.text((x, y), text, font=f, anchor="lm", fill=color)

    label(38, 51, title, 38)
    label(38, 102, sub, 24, TEAL)
    for j, row in enumerate(rows):
        y = 140 + j * height
        x = 28
        for name, pic, part, weight in row:
            w = int((width - 56) * weight)
            d.rounded_rectangle((x + 6, y, x + w - 6, y + height - 18), 19, fill="white")
            label(x + 23, y + 37, name, 22)
            place(board, pic, (x + 14, y + 69, w - 28, height - 102), part)
            x += w
    board.save(path)


def build(args):
    out = args.out
    out.mkdir(mode=0o700, exist_ok=False)
    prev = args.batch
    run = prev / "geometry-v1"
    notes = read(args.notes)
    base = read(prev / "plan.json")
    plan = read(run / "plan.json")
    cases = {**base["portraits"], **plan["cases"]}
    for look, src in (("M3", args.male), ("F2", args.female)):
        crop = args.baseline / (look + "-T03-1") / "identity.png"
        verify(crop, base["baseline"][look]["inputs"][0][1])
        picture(src).save(out / f"{look}-original.png")
        picture(crop).save(out / f"{look}-input.png")
    if len(cases) != 12:
        raise ValueError("需完整的十二次记录")
    rows, prompts, times = [], {}, []
    for name, key in cases.items():
        case = (prev if name in base["portraits"] else run) / name
        info = read(case / "generation.json")
        if info["stage"] != "ready" or any(info.get(k) != v for k, v in key.items()):
            raise ValueError("生成记录与计划不符")
        verify(case / "prompt.txt", info["sent_prompt_hash"])
        prompts[info["prompt_version"]] = (case / "prompt.txt").read_text()
        target = case / ("person.png" if name == "F-T03" else "portrait.png")
        verify(target, info["result_sha256"])
        if case.parent == run:
            for role, fingerprint in info["inputs"]:
                verify(case / (role + ".png"), fingerprint)
        raw = picture(case / "raw_person.png")
        if raw.size != (1024, 1536):
            raise ValueError("回图尺寸异常")
        if name != "F-T03" and raw.tobytes() != picture(target).tobytes():
            raise ValueError("原始肖像与图层不符")
        raw.save(out / (name + ".png"))
        times.append(info["latency_ms"])
        cost = 13 + 5 * len(info["inputs"])
        rows.append(
            f'<tr><td><a href="{name}.png">{name}</a></td><td>{escape(info["prompt_version"])}</td>'
            f"<td>{len(info['inputs'])}</td><td>{times[-1] / 1000:.3f}</td><td>{cost}</td>"
            f"<td>{escape(notes['cases'][name])}</td></tr>"
        )
    for n in ("person", "poster", "identity", "style_pose"):
        picture(run / "F-T03" / (n + ".png")).save(out / (n + ".png"))
    picture(out / "poster.png").resize((390, 293), Image.Resampling.LANCZOS).save(out / "mobile.png")
    qa = read(run / "F-T03/vehicle_qa.json")
    for n in ("R1", "mask", "outline", "hairline"):
        picture(run / "hair" / (n + ".png")).save(out / (n + ".png"))
    male = []
    for n in (1, 2):
        items = [
            ("原照 · 实发裁切", "M3-input"),
            (f"H1 · 直接转绘  0{n}", f"M3-direct-{n}"),
            (f"H2 · 保留轮廓  0{n}", f"M3-edit-{n}"),
            (f"H3 · 发型限定  0{n}", f"H3-{n}"),
            ("H4 · 轻度风格化" if n == 1 else "H4 · 同张局部放大", "H4"),
        ]
        male.append(
            [
                (cap, out / (img + ".png"), notes["box"][img if n == 1 or img != "H4" else "H4-detail"], 0.2)
                for cap, img in items
            ]
        )
    sheet(
        out / "male.png",
        "01    男款   /   发型与五官",
        "同一份自拍裁切。H1 至 H3 各两次，H4 仅一次。按头部等比放大，未变形对齐。",
        male,
        args.font,
    )
    sheet(
        out / "female.png",
        "02    女款   /   从虚构肖像到 F1 通勤造型",
        "第二阶段输入为卡通肖像和去头身体。原照仅在第一阶段发送裁切。",
        [
            [
                ("原始虚构测试照", out / "F2-original.png", None, 0.19),
                ("F2-edit-1  ·  身份参考", out / "identity.png", None, 0.19),
                ("F1  ·  透明整人", out / "person.png", None, 0.17),
                ("合成  ·  享界 G9 / 茶卡盐湖", out / "poster.png", None, 0.45),
            ],
            [
                ("实发裁切  ·  局部", out / "F2-input.png", (0.17, 0.03, 0.83, 0.75), 0.25),
                ("优选肖像  ·  局部", out / "identity.png", (0.05, 0.04, 0.95, 0.72), 0.25),
                ("全身回图  ·  局部", out / "person.png", (0.105, 0, 0.52, 0.23), 0.25),
                ("身体参考  ·  实发图 2", out / "style_pose.png", None, 0.25),
            ],
        ],
        args.font,
    )
    sheet(
        out / "controls.png",
        "03    同源参考素材   /   仅供后续实验",
        "上排从真人 A 原图提取，未发送。下排同一套 F1 母图投影，仅 T03 用于这次全身调用。",
        [
            [
                (s, out / (n + ".png"), None, 0.25)
                for s, n in zip(
                    ["R1  局部", "R2  蒙版", "R2  外缘与内缘", "R2  前额交界"],
                    ["R1", "mask", "outline", "hairline"],
                )
            ],
            [
                (s, LAB / "references/F1" / (n + ".png"), None, 0.2)
                for s, n in zip(
                    ["母图", "去头身体", "灰模", "姿态骨架", "位置复核"],
                    ["T02", "T03", "T04", "T05", "check"],
                )
            ],
        ],
        args.font,
    )
    html = (LAB / "geometry.html").read_text()
    context = {
        "model": escape(plan["wire"]["model"]),
        "rows": "".join(rows),
        "times": f"{sum(times) / 1000:.2f} 秒 · 中位 {statistics.median(times) / 1000:.2f} 秒",
        "checks": f"{qa['verdict']} · 锁定 {qa['measurements']['locked_pixels']:,} px · 差异 {qa['measurements']['mismatched_pixels']} px",
        "prompts": "".join(
            f"<details><summary>{escape(k)}</summary><p>{escape(v)}</p></details>" for k, v in prompts.items()
        ),
        "wire": escape(json.dumps(plan["wire"], ensure_ascii=False, indent=2)),
        "faces": "".join(
            f'<a href="{n}.png"><img src="{n}.png">{n}</a>' for n in cases if n.startswith("F2")
        ),
        "male": escape(notes["male"]),
        "female": escape(notes["female"]),
        "next": escape(notes["next"]),
        "billing": escape(notes["billing"]),
    }
    for k, v in context.items():
        html = html.replace("{{" + k + "}}", v)
    (out / "index.html").write_text(html)
    (out / "prompts.json").write_text(json.dumps(prompts, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("batch", "baseline", "male", "female", "notes", "out"):
        parser.add_argument("--" + key, required=True, type=Path)
    parser.add_argument("--font", default=FONT)
    build(parser.parse_args())
