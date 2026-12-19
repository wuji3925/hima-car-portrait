import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw

from generation import neck_fit
from generation.head_ratio import band


def measurement(primary, secondary=None):
    secondary = secondary if secondary is not None else primary
    return dict(percent_640=primary, percent_960=secondary, band=band(primary),
                agreement=band(primary) == band(secondary))


def figure(height):
    layer = Image.new("RGBA", (150, height))
    pen = ImageDraw.Draw(layer)
    pen.rectangle((60, 78, 84, 130), fill="#bf7853")
    pen.polygon([(61, 115), (83, 115), (136, 145), (135, height), (12, height), (12, 143)],
                fill="#5a637e")
    pen.ellipse((20, 0, 119, 99), fill="#efbd97")
    pen.ellipse((54, 59, 58, 63), fill="#301d1b")
    return layer


def visible(image):
    return image.crop(image.getchannel("A").getbbox())


class NeckFitTests(unittest.TestCase):
    def test_large_and_small_keep_face_and_connect_collar(self):
        for height in (250, 400, 550):
            src = figure(height)
            with self.subTest(height=height), patch.object(
                neck_fit, "measure", side_effect=[measurement(10000 / height), measurement(32)]
            ):
                result, report = neck_fit.fit_person(src, None)
                self.assertTrue(report["adjusted"])
                self.assertEqual(report["review"], "待复核")
                self.assertAlmostEqual(result.height, 100 / .32, delta=2)
                self.assertEqual(visible(src.crop((0, 0, src.width, 75))).tobytes(),
                                 visible(result.crop((0, 0, result.width, 75))).tobytes())
                alpha = np.asarray(result.getchannel("A"))
                middle = np.flatnonzero(alpha[50] > 128).mean()
                self.assertGreater(alpha[85:155, int(middle)].min(), 245)
                self.assertLessEqual(abs(1 - report["neck_scale"]), abs(1 - report["scale"]))

    def test_shrinking_keeps_both_edges_of_the_neck_below_the_jaw(self):
        src = figure(470)
        # 下颌下方的源颈部宽 25 像素。直接收缩会在两端留下透明缺口。
        edge = np.full(src.width, 100)
        with patch.object(neck_fit, "_neck_edge", return_value=(edge, 72)):
            result, _ = neck_fit._join(src, 100, .32)
        alpha = np.asarray(result.getchannel("A"))
        center = int(np.flatnonzero(alpha[50] > 128).mean()) + 3
        self.assertTrue((alpha[100:103, center - 11:center + 12] > 240).all())

    def test_agreed_in_range_preserves_all_pixels_and_padding(self):
        src = figure(312)
        with patch.object(neck_fit, "measure", return_value=measurement(30, 31)) as detector:
            result, report = neck_fit.fit_person(src, None)
        self.assertFalse(report["adjusted"])
        self.assertEqual(result.tobytes(), src.tobytes())
        self.assertEqual(result.size, src.size)
        detector.assert_called_once()

    def test_uncertain_and_disconnected_layers_stop(self):
        with patch.object(neck_fit, "measure") as detector:
            for state in (measurement(None), measurement(20, 23), measurement(14), measurement(47)):
                detector.return_value = state
                with self.assertRaises(ValueError):
                    neck_fit.fit_person(figure(400), None)
            detector.return_value = measurement(25)
            src = figure(400)
            src.paste((0, 0, 0, 0), (0, 101, 150, 114))
            with self.assertRaises(ValueError):
                neck_fit.fit_person(src, None)

    def test_thin_transparent_crack_with_connected_sides(self):
        alpha = np.full((50, 60), 255, dtype="uint8")
        alpha[24, 26:33] = 0
        with self.assertRaisesRegex(ValueError, "不透明度"):
            neck_fit._check_seam(alpha, np.full(60, 25), 30, np.arange(15, 46), .75, 0)

    def test_disagreement_within_band_still_stops(self):
        with patch.object(neck_fit, "measure", side_effect=[measurement(25), measurement(30.1, 33.9)]):
            with self.assertRaisesRegex(ValueError, "复核未通过"):
                neck_fit.fit_person(figure(400), None)

    def test_recheck_both_sizes_with_bounded_local_attempts(self):
        with patch.object(neck_fit, "measure", side_effect=[
            measurement(25), measurement(30, 29.9), measurement(33, 34.1), measurement(29)
        ]) as detector:
            with self.assertRaisesRegex(ValueError, "复核未通过"):
                neck_fit.fit_person(figure(400), None)
            self.assertEqual(detector.call_count, 4)
