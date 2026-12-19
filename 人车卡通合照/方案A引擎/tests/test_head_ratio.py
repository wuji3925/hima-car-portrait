from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from generation import head_ratio


class HeadRatioTests(unittest.TestCase):
    def test_bounds_are_inclusive(self):
        for number, status in ((29.99, "small"), (30, "in_range"), (34, "in_range"),
                               (34.01, "large"), (None, "unmeasured")):
            self.assertEqual(head_ratio.band(number), status)

    def test_secondary_is_not_a_fallback(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "fixture"
            path.write_bytes(b"dummy")
            layer = Image.new("RGBA", (140, 140))
            layer.paste((30, 30, 30, 255), (20, 15, 100, 115))
            layer.putpixel((20, 15), (0, 0, 0, 0))
            with patch.object(head_ratio, "DETECTOR_SHA", sha256(b"dummy").hexdigest()), \
                    patch.object(head_ratio.cv2.FaceDetectorYN, "create") as create:
                create.return_value.detect.side_effect = [
                    (0, None), (1, [[40, 100, 80, 210]]),
                    (1, [[40, 40, 80, 160]]), (1, [[40, 100, 80, 230]])]
                result = head_ratio.measure(layer, path)
                self.assertEqual(result, dict(percent_640=None, percent_960=32.29,
                                              band="unmeasured", agreement=False))
                self.assertEqual(create.call_args_list[0].args[2], (512, 640))
                other = head_ratio.measure(layer, path)
                self.assertEqual(other, dict(percent_640=31.25, percent_960=34.38,
                                             band="in_range", agreement=False))
                with self.assertRaises(ValueError):
                    head_ratio.measure(layer.convert("RGB"), path)


class FitTests(unittest.TestCase):
    def test_fail_closed_and_pass_through(self):
        from generation import portrait_fit as fit
        layer = Image.new("RGBA", (140, 320), "indigo")
        ok = dict(percent_640=32, percent_960=31, band="in_range", agreement=True)
        with patch.object(fit, "measure") as measure:
            measure.return_value = ok
            self.assertEqual(fit.fit_small_head(layer, None)[0].tobytes(), layer.tobytes())
            for state in (dict(ok, band="large"), dict(ok, agreement=False),
                          dict(ok, band="small", percent_960=None), dict(ok, band="unmeasured")):
                measure.return_value = state
                with self.assertRaises(ValueError):
                    fit.fit_small_head(layer, None)

    def test_synthetic_layer_preserves_upper_head_and_needs_recheck(self):
        from generation import portrait_fit as fit
        layer = Image.new("RGBA", (100, 400))
        layer.paste((102, 82, 70, 255), (0, 0, 100, 100))
        layer.paste((28, 32, 36, 255), (38, 100, 62, 122))
        layer.paste((80, 75, 65, 255), (10, 122, 90, 400))
        small = dict(percent_640=25, percent_960=25, band="small", agreement=True)
        ok = dict(percent_640=32, percent_960=32, band="in_range", agreement=True)
        with patch.object(fit, "measure", side_effect=[small, ok, small, small]):
            result, _, _ = fit.fit_small_head(layer, None)
            self.assertEqual(result.width, layer.width)
            self.assertAlmostEqual(result.height, 100 / .32, delta=1)
            rect = (0, 0, 100, 75)
            self.assertEqual(layer.crop(rect).tobytes(), result.crop(rect).tobytes())
            with self.assertRaisesRegex(ValueError, "未通过复核"):
                fit.fit_small_head(layer, None)

    def test_refuse_wrong_provenance(self):
        import json
        from generation import portrait_fit as fit
        with tempfile.TemporaryDirectory() as temp:
            job = Path(temp)
            info = dict(stage="ready", prompt_version="h47-paint-32-v1", look="F1", sent_prompt_hash="wrong")
            (job / "generation.json").write_text(json.dumps(info))
            with self.assertRaisesRegex(ValueError, "人物来源"):
                fit.export_job(job, job / "output", None)
            self.assertFalse((job / "output").exists())
