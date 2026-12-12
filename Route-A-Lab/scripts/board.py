"""Draw the public, template-only comparison board. No experiment/private inputs."""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

root = Path(__file__).resolve().parents[1]
board = Image.new("RGB", (1640, 1200), "#f1f1ed")
draw = ImageDraw.Draw(board)
dark = "#172f2b"
green = "#18634f"
grey = "#56635f"


def text(x, y, s, size, color=dark, heavy=False):
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Hiragino Sans GB.ttc", size, index=int(heavy))
    except OSError:
        font = ImageFont.truetype("NotoSansCJK-Regular.ttc", size)
    draw.text((x, y), s, fill=color, font=font, anchor="lm")


text(54, 55, "人车旅行照相馆   /   ROUTE A", 20, green, True)
text(52, 114, "人物参考图拆解", 48, dark, True)
text(1008, 108, "固定自拍、造型与提示词，只更换第二张参考图", 24, grey)
for i, (look, subtitle, notes) in enumerate(
    [
        ("M3", "街头棒球装", ["双手插袋", "前腿交叠", "头转向画面左侧"]),
        ("F2", "酒红晚宴礼裙", ["一手抱包，一手提裙", "向左前方迈步", "视线回到镜头"]),
    ]
):
    y = 184 + i * 477
    draw.rounded_rectangle((48, y, 1592, y + 454), radius=24, fill="white")
    text(84, y + 65, look, 47, green, True)
    text(84, y + 124, subtitle, 25, dark, True)
    for j, note in enumerate(notes):
        text(84, y + 204 + j * 39, note, 19, grey)
    draw.line((326, y + 42, 326, y + 413), fill="#e3e7e4", width=2)
    for j, (key, title) in enumerate(
        [
            ("T02", "完整母图"),
            ("T03", "去头造型"),
            ("T04", "无五官灰模"),
            ("T05", "姿态骨架"),
            ("check", "关节叠图"),
        ]
    ):
        x = 346 + j * 246
        im = Image.open(root / "references" / look / (key + ".png")).convert("RGB")
        board.paste(im.resize((242, 363), Image.Resampling.LANCZOS), (x, y + 16))
        text(x + 39, y + 401, key if j < 4 else "校对", 19, green, True)
        text(x + 94, y + 401, title, 20, dark)
text(52, 1153, "T01  仅使用自拍，不附造型图。叠图只供检查关节位置。", 20, grey)
text(1210, 1153, "V4 造型素材    /    非模型试图", 20, grey)
board.save(root / "overview.png")
