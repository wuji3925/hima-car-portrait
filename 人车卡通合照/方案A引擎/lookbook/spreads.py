"""竖屏双联。同一车色，两个时刻。两帧均原尺寸嵌入，各保留自己的创意标识。"""
from PIL import Image, ImageDraw

import labeling
from .book import metadata
from .lettering import font, line

PAIRS = (
    ("山海来信", "B11", "B15", "stelato-g9", "寰宇红", "#e6f0ed", "#114244", "#ca452e"),
    ("去看初雪", "B12", "B19", "aito-m9", "沧海银蓝", "#f4ece3", "#302f4b", "#a03027"),
    ("花朝灯夜", "B13", "B21", "maextro-s800-grand-design", "旭日曜金", "#fcf0dc", "#532437", "#bb3923"),
    ("日暮之前", "B18", "B14", "saic-z7", "杜维埃蓝", "#f7e3d9", "#192f59", "#c64937"),
    ("半日闲游", "B22", "B16", "stelato-s9", "浩宇蓝", "#faf4e3", "#283b39", "#ac5920"),
    ("随风入梦", "B17", "B20", "saic-z7t", "晚山新绿", "#ebeee0", "#064848", "#bd5138"),
)


def vertical(pen, x, y, text, size, gap, color):
    for i, char in enumerate(text):
        pen.text((x, y + i * (size + gap)), char, font=font("display", size), fill=color, anchor="mm")


FRAME_POSITIONS = ((64, 64), (64, 1045))
CAPTION_XY = (530, 0)


def caption(model, color):
    label = Image.new("RGBA", (790, 64))
    face = font("sans", 24)
    text = model + "    ·    " + color
    if face.getlength(text) > 780:
        raise ValueError("双景车名过长")
    ImageDraw.Draw(label).text((784, 34), text, font=face, anchor="rm", fill="#163c39")
    return label


def stationery(book, entry, number):
    title, a, b, _, _, paper, ink, vermilion = entry
    page = Image.new("RGB", (1536, 2048), paper)
    pen = ImageDraw.Draw(page)
    # 标题落在照片之外，车辆保持原尺寸。
    line(pen, (66, 32), "HIMA   /   TRAVEL JOURNAL", font("latin", 21), ink, 3)
    pen.text((1424, 102), f"{number:02}", fill=vermilion, anchor="mm", font=font("number", 78))
    pen.line((1371, 168, 1477, 168), fill=vermilion, width=3)
    vertical(pen, 1424, 286, title, 90, 20, ink)
    pen.rounded_rectangle((1390, 753, 1458, 822), radius=8, fill=vermilion)
    vertical(pen, 1424, 786, "行", 47, 0, paper)
    for key, y in [(a, 1190), (b, 1634)]:
        vertical(pen, 1424, y, book.scenes[key]["place"], 52, 14, ink)
    pen.line((1424, 1370, 1424, 1520), fill=vermilion, width=3)
    for y in (1370, 1520):
        pen.ellipse((1417, y - 7, 1431, y + 7), fill=vermilion)
    pen.text((1424, 1968), "旅   记", font=font("sans", 25), anchor="mm", fill=ink)
    line(pen, (66, 2015), "开去好天气", font("sans", 23), ink, 6)
    pen.text((1316, 2013), "旅行照相馆    /    VOL. 01", font=font("sans", 22), fill=ink, anchor="rm")
    return page.convert("RGBA")


def spread(book, entry, number, *, vehicle=None, solo=False):
    model, color = vehicle or entry[3:5]
    name = book.models[model]["model"]
    page = stationery(book, entry, number)
    page.alpha_composite(caption(name, color), CAPTION_XY)
    combos = []
    for scene, xy in zip(entry[1:3], FRAME_POSITIONS):
        look = None if solo else book.scenes[scene]["hero"]["look"]
        plate = book.render(scene, look, model, color, signed=False)
        book.verify(plate)
        page.paste(plate.image, xy)
        combos.append(plate.combo)
    meta = metadata({"pair": combos, "look": None if solo else "diptych", "model_id": model, "model": name,
                     "color": color, "canvas": list(page.size), "preview_only": True})
    return page.convert("RGB"), meta


def save_spreads(book, folder):
    folder.mkdir(parents=True, exist_ok=True)
    for n, pair in enumerate(PAIRS, 1):
        page, meta = spread(book, pair, n)
        labeling.save_png(page, folder / f"{n:02}_{pair[0]}.png", meta)
