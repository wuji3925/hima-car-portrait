"""为质检通过的 4:3 原图外加纸框，保留原分辨率、车身和标识。"""
import math
from functools import lru_cache
from PIL import Image, ImageDraw, ImageFont

INK, RED, PAPER = "#17363a", "#c74825", "#fff9e9"


@lru_cache(maxsize=32)
def font(size, kind="regular"):
    choices = {
        "title": [("/System/Library/Fonts/Supplemental/Songti.ttc", 0),
                  ("/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc", 2)],
        "bold": [("/System/Library/Fonts/Hiragino Sans GB.ttc", 2),
                 ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 2)],
        "latin": [("/System/Library/Fonts/Avenir Next.ttc", 0), ("DejaVuSans-Bold.ttf", 0)],
    }
    for name, idx in choices.get(kind, []) + [
            ("/System/Library/Fonts/Hiragino Sans GB.ttc", 0),
            ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 2),
            ("C:/Windows/Fonts/msyh.ttc", 0)]:
        try:
            return ImageFont.truetype(name, size, index=idx)
        except OSError:
            continue
    raise ValueError("请安装思源黑体中文字体后再冲印")


def stamp(draw, x, y, code):
    for r, w in ((123, 5), (110, 2)):
        draw.ellipse((x-r, y-r, x+r, y+r), outline=RED, width=w)
    for a in range(0, 360, 15):
        c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
        draw.line((x+100*c, y+100*s, x+107*c, y+107*s), fill=RED, width=3)
    # 四芒星与航向
    draw.polygon([(x+dx, y+dy) for dx, dy in ((0,-89),(10,-57),(47,-47),(10,-38),
                  (0,-8),(-10,-38),(-47,-47),(-10,-57))], fill=RED)
    draw.text((x, y+28), code, font=font(41, "latin"), fill=RED, anchor="mm")
    draw.text((x, y+67), "HIMA", font=font(24, "latin"), fill=RED, anchor="mm")


def frame_photo(photo, book, choice, sample):
    assert photo.size == (1252, 939)
    card = Image.new("RGB", (1320, 1650), PAPER)
    d = ImageDraw.Draw(card)
    code = choice["road"][:3]
    profile = book["profiles"][code]
    number = list(book["profiles"]).index(code) + 1
    model = profile["name"]
    # 把长版型名提升到标签行，让车名和车色在小屏上仍可读。
    label = "搭档"
    if profile.get("trim"):
        label += " · " + profile["trim"]
        model = model.removesuffix(" " + profile["trim"])
    outfit = book["outfits"][choice["look"]]
    d.text((52, 74), "HIMA", fill=INK, font=font(55, "latin"), anchor="lm")
    d.line((231, 48, 231, 97), fill=INK, width=2)
    d.text((264, 71), "旅行人格照相馆", fill=INK, font=font(38, "bold"), anchor="lm")
    caption = {"proof": "内部试样  ·  车色待审", "scene": "风景版  ·  五界之旅"}.get(
        choice.get("edition"), "ON THE ROAD    /    VOL. 02")
    if book.get("album"):
        caption = "新刊 03  ·  内部试装" + ("  ·  车色待审" if choice["pending"] else "")
    if choice.get("travel_issue"):
        caption = ("示例人物" if sample else "旅行特刊  04") + "  ·  内部试装" + ("  ·  车色待审" if choice["pending"] else "")
    d.text((1268, 75), caption, fill=RED, font=font(32, "bold"), anchor="rm")
    card.paste(photo, (34, 138))
    d.text((62, 1147), "我的旅行人格", font=font(37, "bold"), fill=RED, anchor="lm")
    d.text((53, 1265), profile["title"], font=font(126, "title"), fill=INK, anchor="lm")
    quote = profile["quotes"][choice["frame"]] if book.get("album") else profile["quote"]
    quote = choice.get("quote", quote)
    size = 45
    while d.textlength(quote, font=font(size)) > 1150:
        size -= 1
    d.text((62, 1396), quote, font=font(size), fill=INK, anchor="lm")
    stamp(d, 1110, 1235, f"NO. {number:02d}")
    for x in range(44, 1275, 24):
        d.line((x, 1465, x+12, 1465), fill="#a39f8e", width=3)
    for x, caption, value in [
            (60, label, model if choice.get("edition") == "scene" else model + " · " + choice["color"]),
            (676, choice.get("place", "目的地"), choice["background"]),
            (1000, book["actions"][choice["look"]] if book.get("album")
             else ("示例造型" if sample else "我的造型"), outfit)]:
        d.text((x, 1520), caption, font=font(33), fill="#5a6a68", anchor="lm")
        size = 39
        while d.textlength(value, font=font(size, "bold")) > (590 if x == 60 else 300):
            size -= 1
        d.text((x, 1582), value, font=font(size, "bold"), fill=INK, anchor="lm")
    return card
