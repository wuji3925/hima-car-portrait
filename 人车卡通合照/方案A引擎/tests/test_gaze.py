"""视线校正仅在两个清晰眼区内生效。不依赖私人人像或检测器文件。"""

import unittest
from unittest.mock import patch

import cv2
import numpy as np
from PIL import Image

from generation import gaze


class GazeTests(unittest.TestCase):
    def setUp(self):
        self.points = np.array([[65, 90], [125, 90]])
        self.a = np.full((520, 290, 4), [228, 193, 170, 255], dtype=np.uint8)
        for x, y in self.points:
            cv2.ellipse(self.a, (x, y+2), (14, 7), 0, 180, 360, (45, 40, 35, 255), 1)
            cv2.circle(self.a, (x, y), 5, (50, 30, 20, 255), -1)
            cv2.circle(self.a, (x-1, y-1), 1, (255, 255, 255, 255), -1)

    def apply(self, points, target=(260, 250)):
        original = Image.fromarray(self.a)
        with patch.object(gaze, "_landmarks", return_value=points):
            output, report = gaze.toward_contact(original, target, None)
        self.assertEqual(original.tobytes(), self.a.tobytes())
        return np.asarray(output), report

    def test_direction_and_footprint(self):
        result, report = self.apply(self.points)
        self.assertTrue(report["applied"])
        np.testing.assert_array_equal(result[:, :, 3], self.a[:, :, 3])
        changed = (result != self.a).any(axis=2)
        for x, y in self.points:
            roi = np.s_[y-20:y+21, x-25:x+26]
            self.assertTrue(changed[roi].any())
            changed[roi] = False
            for axis in (0, 1):
                self.assertGreater(np.where(result[roi][:, :, 0] < 90)[axis].mean(),
                                   np.where(self.a[roi][:, :, 0] < 90)[axis].mean())
        self.assertFalse(changed.any())

    def test_both_or_neither(self):
        for points in (None, self.points[::-1], self.points // 2, self.points - 62):
            out, report = self.apply(points)
            self.assertFalse(report["applied"])
            np.testing.assert_array_equal(out, self.a)
        for target in ((50, 250), (260, 70), (130, 120)):
            self.assertFalse(self.apply(self.points, target)[1]["applied"])
        self.a[90, 125, 3] = 0
        self.assertFalse(self.apply(self.points)[1]["applied"])
        self.a[:, 100:] = [195, 170, 150, 255]
        cv2.line(self.a, (110, 90), (140, 90), (12, 12, 12, 255), 2)
        out, report = self.apply(self.points)
        self.assertFalse(report["applied"])
        np.testing.assert_array_equal(out, self.a)
