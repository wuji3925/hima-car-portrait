"""离线新刊的发布隔离、车锁、姿势与参考约束。"""
import base64
import copy
import hashlib
import json
import tempfile
import unittest
import zlib
from pathlib import Path

import numpy as np

import compose
import labeling
from generation import door_contact, poster_prompts
from lookbook import catalog, export, review
from lookbook.book import Book
from lookbook.spreads import PAIRS, spread


class TravelLookbookTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.book = Book(allow_unreviewed=True)

    def test_explicit_preview_only_and_old_gate(self):
        with self.assertRaises(ValueError):
            Book()
        self.assertFalse(set(self.book.looks).intersection(self.book.manifest["looks"]))
        self.assertTrue(all(key not in poster_prompts.LOOKS for key in self.book.looks))
        first = next(iter(self.book.models["maextro-v800"]["variants"]))
        with self.assertRaisesRegex(ValueError, "尚未验收"):
            compose.compose(self.book.manifest, model_id="maextro-v800", color=first,
                            look_id="M3", background="茶卡盐湖")

    def test_all_art_and_pose_only_identity(self):
        book = self.book
        self.assertEqual({p["hero"]["look"] for p in book.index["scenes"].values()}, set(book.looks))
        self.assertEqual(len(book.looks), 12)
        for key in book.scenes:
            self.assertEqual(book.scene(key)[0].size, book.size)
        for look, spec in book.looks.items():
            with self.subTest(look=look):
                source, _ = catalog.asset(catalog.ROOT, spec, "character")
                ref = catalog.body_plate(source, spec)
                self.assertEqual(ref.size, (768, 1152))
                self.assertTrue(np.all(np.asarray(ref)[:120] == 255))
                parent = poster_prompts.sections("h47-paint-v1", "M3" if look[0] == "M" else "F1")
                trial = catalog.prompt(look, spec)
                self.assertEqual({k for k in parent if parent[k] != trial[k]}, {"body"})
                self.assertNotIn("车型", trial["body"])

    def test_modified_catalog_refused(self):
        changed = copy.deepcopy(self.book.looks["F11"])
        changed["asset"]["sha256"] = "1" * 64
        with self.assertRaises(compose.AssetTamperedError):
            catalog.asset(catalog.ROOT, changed, "character")
        mid = "stelato-g9"
        v = copy.deepcopy(next(iter(self.book.models[mid]["variants"].values())))
        v["draw_xywh"][0] += 1
        with self.assertRaises(ValueError):
            door_contact.checked_profile(self.book.manifest, mid, v)

    def test_handles_and_hips_on_every_model(self):
        b = self.book
        for mid in b.models:
            with self.subTest(mid=mid):
                _, _, contact, _ = b.pose(mid, "F11")
                x0, y0, x1, y1 = contact["handle"]
                x, y = contact["finger"]
                self.assertTrue(x0 <= x < x1 and y0 <= y < y1)
                self.assertTrue(.45 <= contact["handle_visible"] < .99)
                for code in ("M9", "M11"):
                    _, _, lean, _ = b.pose(mid, code)
                    self.assertTrue(lean["panel"][0] <= lean["hip_x"] <= lean["panel"][1])

    def test_car_lock_and_foot_shadow_pair(self):
        for args in [("B11", "F11", "stelato-g9", "寰宇红", True),
                     ("B01", "M10", "maextro-v800", "云水天青", False),
                     ("B12", "M8", "saic-h5", "云水蓝", True)]:
            with self.subTest(args=args):
                report = review.check(self.book, *args)
                self.assertEqual(report["mismatched_pixels"], 0)
                self.assertEqual(report["solo_changed"], 0)
                self.assertLess(report["overlay_ratio"], .30)

    def test_same_car_print(self):
        b = self.book
        pair = PAIRS[0]
        page, meta = spread(b, pair, 1)
        self.assertEqual(page.size, (1536, 2048))
        self.assertEqual(meta["AIGC_Preview"], "1")
        self.assertEqual({key for pair in PAIRS for key in pair[1:3]}, set(b.index["scenes"]))
        for scene, y in zip(pair[1:3], (64, 1045)):
            look = b.scenes[scene]["hero"]["look"]
            ref = b.render(scene, look, *pair[3:5], signed=False)
            frame = page.crop((64, y, 1316, y + 939))
            self.assertEqual(frame.tobytes(), ref.image.convert("RGB").tobytes())

    def test_solo_print_keeps_selected_variant(self):
        choice = ("maextro-v800", "云水天青")
        _, meta = spread(self.book, PAIRS[4], 5, vehicle=choice, solo=True)
        pair = json.loads(meta["AIGC_Combination"])["pair"]
        self.assertEqual(len(pair), 2)
        self.assertEqual(pair[0]["vehicle_sha256"], pair[1]["vehicle_sha256"])
        for frame in pair:
            self.assertIsNone(frame["look"])
            self.assertEqual((frame["model_id"], frame["color"]), choice)

    def test_web_vehicle_pack_is_lossless(self):
        car, xy, _, _ = self.book.car("stelato-g9", "寰宇红")
        with tempfile.TemporaryDirectory() as folder:
            pack = export.Pack(Path(folder))
            key, x, y = pack.add(car, xy)
            js = (Path(folder) / (key + ".js")).read_text(encoding="ascii")
            packed = base64.b64decode(js.split('"')[3], validate=True)
            self.assertEqual(hashlib.sha256(packed).hexdigest(), key)
            left, top, right, bottom = car.getbbox()
            self.assertEqual((x - xy[0], y - xy[1]), (left, top))
            self.assertEqual(pack.data[key], [right - left, bottom - top])
            self.assertEqual(zlib.decompress(packed), car.crop(car.getbbox()).tobytes())

    def test_one_bad_pixel_and_metadata(self):
        b = self.book
        r = b.render("B13", **b.scenes["B13"]["hero"])
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "test.png"
            b.save(r, target)
            meta = labeling.read_metadata(target)
            self.assertEqual(meta["AIGC"], "1")
            self.assertEqual(meta["AIGC_Preview"], "1")
            self.assertIn("虚构人物", meta["AIGC_Combination"])
        yy, xx = np.where((r.car_alpha == 255) & (r.overlay_alpha == 0))
        xy = int(xx[0]), int(yy[0])
        red, green, blue, a = r.image.getpixel(xy)
        r.image.putpixel(xy, (red ^ 1, green, blue, a))
        with self.assertRaises(ValueError):
            b.verify(r)
