"""交付版题签只读真值包，不读取人像或运行模型。"""

import json
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageChops

import build_manifest
import labeling
from generation.poster_title import draw_title


class PosterTitleTests(unittest.TestCase):
    def test_missing_font_fails_explicitly(self):
        with (
            patch.object(labeling, "_font", return_value=(None, False)),
            self.assertRaisesRegex(ValueError, "中文字体"),
        ):
            draw_title(Image.new("RGBA", (1252, 939)), "缺字测试", "蓝")

    @unittest.skipUnless(labeling._font(22)[1], "交付版需要中文字体")
    def test_manifest_safe_area_mask_and_legibility(self):
        manifest = json.loads(build_manifest.MANIFEST.read_text(encoding="utf-8"))
        canvas = Image.new("RGBA", tuple(manifest["canvas"]))
        for vehicle in manifest["vehicles"].values():
            for color in vehicle["variants"]:
                with self.subTest(model=vehicle["model"], color=color):
                    image, mask, (x0, y0, x1, y1) = draw_title(canvas, vehicle["model"], color)
                    self.assertTrue(40 <= x0 < x1 <= 468 and 38 <= y0 < y1 <= 145)
                    self.assertEqual(mask.dtype, np.uint8)
                    self.assertEqual(image.getbbox(), (x0, y0, x1 + 1, y1 + 1))
                    self.assertTrue(np.array_equal(mask, image.getchannel("A")))

                    # 用实际渲染后的亮色字形核验内边距、主副行可读高度与行距。
                    tile = np.asarray(image.crop(image.getbbox()))
                    ink = (tile[:, :, 3] >= 247) & (tile[:, :, :3].min(axis=2) >= 180)
                    rows, cols = np.where(ink)
                    h, w = ink.shape
                    self.assertGreaterEqual(min(rows.min(), cols.min(), h - rows.max(), w - cols.max()), 10)
                    lines = np.unique(rows)
                    gap = np.diff(lines).argmax()
                    self.assertGreaterEqual(lines[gap] - lines[0] + 1, 18)
                    self.assertGreaterEqual(lines[gap + 1] - lines[gap] - 1, 6)
                    self.assertGreaterEqual(lines[-1] - lines[gap + 1] + 1, 14)
        self.assertIsNone(canvas.getbbox())

    @unittest.skipUnless(labeling._font(22)[1], "交付版需要中文字体")
    def test_full_text_and_compact_plate(self):
        canvas = Image.new("RGB", (1252, 939), "white")
        model = "尊界 S800 Grand Design 典藏大观"
        color = "测试蓝"
        full, _, long_box = draw_title(canvas, model, color)
        changed_name, _, _ = draw_title(canvas, model[:-1] + "版", color)
        changed_color, _, _ = draw_title(canvas, model, "测试红")
        for alternative in (changed_name, changed_color):
            # 最后一个字变化时，成片也必须相应改变，避免退回截断文案或占位标题。
            delta = ImageChops.difference(full.convert("RGB"), alternative.convert("RGB"))
            self.assertIsNotNone(delta.getbbox())
        _, _, short_box = draw_title(canvas, "享界 G9", color)
        self.assertGreater(long_box[2] - long_box[0], 330)
        self.assertLess(short_box[2] - short_box[0], 260)
        with self.assertRaisesRegex(ValueError, "安全区"):
            draw_title(canvas, model * 3, color)
        with self.assertRaisesRegex(ValueError, "单行"):
            draw_title(canvas, model, "测试蓝\n")
        with self.assertRaisesRegex(ValueError, "画布"):
            draw_title(Image.new("RGB", (100, 100)), model, color)
