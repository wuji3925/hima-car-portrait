from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw

import build_manifest
import compose
import labeling
import qa
from generation import door_contact as contact
from generation import person


class DoorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = build_manifest.load_or_build()
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.files = {}
        for look in ("M3", "F1"):
            f = Path(cls.temp.name) / (look + ".png")
            person.template(cls.m, look).save(f)
            cls.files[look] = f

    def test_contact_all_models_and_color_registration(self):
        for mid, model in self.m["vehicles"].items():
            anchor = self.m["door_contact"]["anchors"][mid]
            for v in model["variants"].values():
                self.assertEqual((anchor["frame"], anchor["crop"]), (v["draw_xywh"], v["source_box"]))
            for look, layer in self.files.items():
                with self.subTest(mid=mid, look=look):
                    image, (x, y), note = contact.place(layer, self.m, look, mid, v)
                    self.assertGreaterEqual(y + image.height, sum(anchor["frame"][1::2]))
                    if look == "F1":
                        fx, fy = contact.fingertip(image)
                        left, top, right, bottom = note["handle"]
                        self.assertTrue(left <= x + fx < right and top <= y + fy < bottom)
                        self.assertTrue(0.45 <= note["visible"] < 1)
                    elif note["v4"]:
                        orig, pos = person.place_person(layer, self.m, look, mid)
                        self.assertEqual(pos, (x, y))
                        self.assertEqual(image.tobytes(), orig.tobytes())
                    else:
                        low = np.asarray(image.getchannel("A"))[round(image.height * 0.69) :]
                        self.assertLess(x + np.where(low > 128)[1].max(), anchor["rear_hub_x"])

    def test_contact_rejects_missing_stale_or_ambiguous_geometry(self):
        v = next(iter(self.m["vehicles"]["stelato-g9"]["variants"].values()))
        with self.assertRaises(ValueError):
            contact.place(self.files["F1"], self.m, "F1", "stelato-g9", {**v, "source_box": [0, 0, 10, 10]})
        with self.assertRaises(ValueError):
            contact.place(self.files["F1"], self.m, "F1", "no-such-car", v)
        for layer in (Image.new("RGBA", (400, 600)), Image.new("RGBA", (400, 600), "red")):
            with self.assertRaises(ValueError):
                contact.fingertip(layer)
        layer = Image.new("RGBA", (400, 600))
        draw = ImageDraw.Draw(layer)
        draw.rectangle((10, 100, 256, 599), fill="blue")
        draw.rectangle((285, 280, 398, 284), fill="red")
        with self.assertRaises(ValueError):
            contact.fingertip(layer)

    def test_only_explicit_preview_allows_missing_layout(self):
        mid = "maextro-v680"
        opts = {
            "model_id": mid,
            "color": next(c for c, v in self.m["vehicles"][mid]["variants"].items() if v["accepted"]),
            "look_id": "F1",
            "background": next(iter(self.m["backgrounds"])),
            "person_override": self.files["F1"],
        }
        for extras in ({}, {"allow_unreviewed": True}, {"door_contact": True}):
            with self.assertRaises(compose.MissingFitError):
                compose.compose(self.m, **opts, **extras)
        draft = compose.compose(self.m, **opts, allow_unreviewed=True, door_contact=True)
        self.assertTrue(draft.combo["door_contact"]["preview_only"])
        self.assertEqual(qa.verify(draft, self.m["rules"])["verdict"], "PASS")

    def test_ground_does_not_change_translucent_tyre_edge(self):
        car = Image.new("RGBA", (250, 200), (0, 0, 0, 1))
        for alpha in (1, 127, 201, 253):
            base = Image.new("RGBA", (350, 360), "white")
            shoes = Image.new("RGBA", (140, 250), "blue")
            car.putalpha(alpha)
            contact.draw_ground(base, car, (0, 50), shoes, (95, 0), include_car=False)
            self.assertTrue(np.all(np.asarray(base)[50:250, :250] == 255))
            self.assertTrue(np.any(np.asarray(base)[250:] < 255))

    def test_contact_preserves_vehicle_checks_and_is_opt_in(self):
        args = {
            "model_id": "stelato-g9",
            "color": "曜石黑",
            "look_id": "F1",
            "background": next(iter(self.m["backgrounds"])),
            "person_override": self.files["F1"],
        }
        base = compose.compose(self.m, **args)
        self.assertNotIn("door_contact", base.combo)
        result = compose.compose(self.m, **args, door_contact=True)
        locked = (base.car_alpha > 0) & (base.overlay_alpha == 0) & (result.overlay_alpha == 0)
        np.testing.assert_array_equal(np.asarray(base.image)[locked], np.asarray(result.image)[locked])
        self.assertEqual(qa.verify(result, self.m["rules"])["verdict"], "PASS")
        corrupt = compose.compose(self.m, **args, door_contact=True, inject_fault=True)
        self.assertEqual(qa.verify(corrupt, self.m["rules"])["verdict"], "REJECT")

    @unittest.skipUnless(labeling._font(22)[1], "交付版需要中文字体")
    def test_studio_preserves_contact_and_skips_uncertain_gaze(self):
        mid = "stelato-g9"
        colors = self.m["vehicles"][mid]["variants"]
        args = {
            "model_id": mid,
            "color": next(c for c, v in colors.items() if v["accepted"]),
            "background": next(iter(self.m["backgrounds"])),
        }
        for look, layer in self.files.items():
            args.update(look_id=look, person_override=layer)
            with self.assertRaisesRegex(ValueError, "车门交互"):
                compose.compose(self.m, **args, studio_detector=Path("unused"))
            base = compose.compose(self.m, **args, door_contact=True)
            with patch("generation.gaze._landmarks", return_value=None) as detect:
                result = compose.compose(self.m, **args, door_contact=True, studio_detector=Path("unused"))
            self.assertEqual(detect.call_count, int(look == "F1"))
            self.assertFalse(result.combo["gaze"]["applied"])
            self.assertEqual(result.combo["studio"], compose.STUDIO_VERSION)
            self.assertEqual(result.combo["door_contact"], base.combo["door_contact"])
            self.assertNotIn("studio", base.combo)
            np.testing.assert_array_equal(np.asarray(base.image)[146:], np.asarray(result.image)[146:])
            self.assertEqual(qa.verify(result, self.m["rules"])["verdict"], "PASS")
