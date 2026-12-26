"""同框选片与分层索引。评审小样与可保存的原尺寸成片分开。"""
from PIL import Image, ImageDraw

from .lettering import font, line
from .spreads import PAIRS

INK = "#133d39"
ACCENT = "#c74126"
CREAM = "#f9f6ee"


def sheet(target, title, sub, images, cols, cell, *, caption=False, outfit=False):
    gap, margin, top = 20, 48, 166
    w, h = cell
    count = len(images)
    rows = (count + cols - 1) // cols
    pitch = h + gap + (70 if caption else 0)
    width = cols * (w + gap) - gap + margin * 2
    height = rows * pitch - gap + top + 62
    page = Image.new("RGB", (width, height), CREAM)
    pen = ImageDraw.Draw(page)
    line(pen, (margin, 50), "HIMA   /   TRAVEL JOURNAL", font("latin", 21), ACCENT, 3)
    line(pen, (margin, 103), title, font("display", 58), INK, 5)
    pen.text((width - margin, 104), sub, font=font("sans", 27), fill=INK, anchor="rm")
    for n, (code, title, image) in enumerate(images):
        x = margin + (n % cols) * (w + gap)
        y = top + (n // cols) * pitch
        art = image.copy()
        if outfit:
            pen.rounded_rectangle((x, y, x + w, y + h), radius=12, fill="#edece4")
            art.thumbnail((w - 20, h - 32), Image.Resampling.LANCZOS)
            page.paste(art, (x + (w - art.width) // 2, y + h - 18 - art.height), art.getchannel("A"))
        else:
            if art.width * h != w * art.height:
                raise ValueError("选片尺寸不允许裁掉画幅")
            page.paste(art.resize(cell, Image.Resampling.LANCZOS), (x, y))
        if caption:
            pen.text((x + 1, y + h + 31), code, font=font("latin", 22), fill=ACCENT, anchor="lm")
            pen.text((x + 68, y + h + 30), title, font=font("sans", 24), fill=INK, anchor="lm")
    pen.text((margin, height - 35), "旅行照相馆     /     VOL. 01", font=font("sans", 21), fill=INK, anchor="lm")
    pen.text((width - margin, height - 35), "AI 生成   ·   创意试装", font=font("sans", 21), fill=INK, anchor="rm")
    page.save(target, quality=93, subsampling=0)


def read(path):
    with Image.open(path) as image:
        return image.convert("RGB")


def save_sheets(book, folder, heroes):
    covers = {sid: (sid, "", read(path)) for sid, path in heroes.items()}
    sheet(folder / "十二站明信片.jpg", "开去好天气", "十二站旅行明信片", list(covers.values()), 3, (672, 504))
    sheet(folder / "本期精选.jpg", "开去好天气", "旅行照相馆   /   本期精选",
          [covers[s] for s in ("B11", "B18", "B21", "B13")], 2, (800, 600))
    scenes = [(k, data["place"] + "   /   " + data["subject"], book.scene(k)[0])
              for k, data in book.index["scenes"].items()]
    sheet(folder / "十二张空景.jpg", "沿途风景", "十二张独立空景", scenes, 3, (672, 504), caption=True)
    people = [(k, data["name"] + " · " + data["action"], book.subject(k)[0])
              for k, data in book.looks.items()]
    sheet(folder / "十二套穿搭.jpg", "出发前穿什么", "十二组穿搭与动作", people, 6, (356, 490),
          caption=True, outfit=True)
    pairs = [(i, "", read(folder / "同车双景" / f"{i:02}_{row[0]}.png")) for i, row in enumerate(PAIRS, 1)]
    sheet(folder / "同车双景.jpg", "同车双景", "一辆车   /   两段旅程", pairs, 3, (648, 864))
    same_car = []
    for sid, info in book.index["scenes"].items():
        result = book.render(sid, info["hero"]["look"], "stelato-g9", "寰宇红")
        book.verify(result)
        same_car.append((sid, "", result.image))
    sheet(folder / "同车试装.jpg", "一辆车的十二站", "享界 G9   /   寰宇红", same_car, 3, (672, 504))
