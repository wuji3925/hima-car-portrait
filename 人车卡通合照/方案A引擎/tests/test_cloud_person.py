"""云端整人输出的边界测试，不访问公网、不使用真人照片。"""
import base64
import io
import json
import os
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

from generation.contracts import GenerationRequest, ReferenceImage, ValidationFailed
from generation.evaluate_person_api import get_provider, normalize_person


def full_person():
    image = Image.new("RGBA", (200, 400))
    draw = ImageDraw.Draw(image)
    draw.ellipse((55, 20, 145, 110), fill="#e8b48c")
    draw.rectangle((60, 100, 140, 260), fill="#bcc4dd")
    draw.rectangle((60, 260, 90, 380), fill="#39485c")
    draw.rectangle((110, 260, 140, 380), fill="#39485c")
    return image


class CloudPersonTests(unittest.TestCase):
    def test_cloud_transport_preserves_full_person_and_reference_roles(self):
        image = full_person()
        buffer = io.BytesIO()
        image.save(buffer, "PNG")
        response = io.BytesIO(json.dumps({"data": [{"b64_json": base64.b64encode(
            buffer.getvalue()).decode()}]}).encode())
        req = GenerationRequest("图1本人，图2造型", "hash", [
            ReferenceImage("data:image/png;base64,identity", "identity"),
            ReferenceImage("data:image/png;base64,style", "style_pose")],
            b"", "M3", "1.2", {}, {})
        with patch.dict(os.environ, {"ARK_API_KEY": "test-placeholder"}), patch(
                "urllib.request.urlopen", return_value=response) as send:
            result = get_provider("seedream55_person").generate(req)
        payload = json.loads(send.call_args.args[0].data)
        self.assertEqual(payload["image"], [r.data_url for r in req.references])
        self.assertEqual(payload["background"], "transparent")
        self.assertNotIn("sequential_image_generation", payload)
        self.assertEqual(result.image.size, image.size)
        cropped = normalize_person(result.image)
        self.assertGreater(cropped.height / cropped.width, 3)

    def test_opaque_empty_and_clipped_outputs_rejected(self):
        clipped = full_person()
        ImageDraw.Draw(clipped).rectangle((60, 380, 140, 399), fill="black")
        for image in (Image.new("RGBA", (200, 400), "white"),
                      Image.new("RGBA", (200, 400)), clipped):
            with self.subTest(size=image.size), self.assertRaises(ValidationFailed):
                normalize_person(image)


if __name__ == "__main__":
    unittest.main()
