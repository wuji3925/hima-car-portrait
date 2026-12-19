"""只使用合成的颜色块测试 HEIC 回退路径。"""
from io import BytesIO
import sys
import unittest
from unittest.mock import Mock, patch

from PIL import Image

from generation.heic_upload import decode_heic


class HeicUploadTests(unittest.TestCase):
    def test_missing_decoder_and_size_limit(self):
        with patch.dict(sys.modules, pillow_heif=None):
            with self.assertRaisesRegex(ValueError, "暂不支持"):
                decode_heic(b"fixture")
            with self.assertRaisesRegex(ValueError, "3 MB"):
                decode_heic(b"x" * (3 * 1024 * 1024 + 1))

    def test_invalid_format_and_large_frame_never_decode(self):
        plugin = Mock()
        with patch.dict(sys.modules, pillow_heif=plugin):
            plugin.get_file_mimetype.return_value = "image/avif"
            with self.assertRaises(ValueError):
                decode_heic(b"wrong")
            plugin.open_heif.assert_not_called()
            plugin.get_file_mimetype.return_value = "image/heic"
            plugin.open_heif.return_value.size = (8000, 6000)
            with self.assertRaises(ValueError):
                decode_heic(b"huge")
            plugin.open_heif.return_value.to_pillow.assert_not_called()

    def test_conversion_removes_metadata_and_limits_dimensions(self):
        source = Image.new("RGBA", (1720, 860), (0, 0, 0, 0))
        source.info["icc_profile"] = b"camera"
        plugin = Mock()
        plugin.get_file_mimetype.return_value = "image/heic"
        plugin.open_heif.return_value.size = source.size
        plugin.open_heif.return_value.to_pillow.return_value = source
        with patch.dict(sys.modules, pillow_heif=plugin):
            result = decode_heic(b"fixture")
        with Image.open(BytesIO(result)) as image:
            self.assertEqual((image.format, image.size), ("JPEG", (1600, 800)))
            self.assertEqual(image.getpixel((0, 0)), (255, 255, 255))
            self.assertNotIn("icc_profile", image.info)
