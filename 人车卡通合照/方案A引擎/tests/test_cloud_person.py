"""云端整人输出的边界测试，不访问公网、不使用真人照片。"""
import base64
import io
import json
import os
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

from generation.contracts import GenerationRequest, ReferenceImage, ValidationFailed
from generation.evaluate_person_api import get_provider, make_request, normalize_person


def full_person():
    image = Image.new("RGBA", (200, 400))
    draw = ImageDraw.Draw(image)
    draw.ellipse((55, 20, 145, 110), fill="#e8b48c")
    draw.rectangle((60, 100, 140, 260), fill="#bcc4dd")
    draw.rectangle((60, 260, 90, 380), fill="#39485c")
    draw.rectangle((110, 260, 140, 380), fill="#39485c")
    return image


class CloudPersonTests(unittest.TestCase):
    def test_headless_request_never_loads_full_template_face(self):
        body = Image.new("RGB", (672, 1104), "white")
        ImageDraw.Draw(body).rectangle((230, 500, 430, 1000), fill="orange")
        photo = Image.new("RGB", (500, 500), "gray")
        with patch("generation.identity_person.identity_crop", return_value=photo) as crop, patch(
                "generation.identity_person.body_reference", return_value=body), patch(
                "generation.person.template", side_effect=AssertionError("母图头部不能进入请求")):
            req = make_request(b"authorized-photo", "M3", {}, "headless")
        crop.assert_called_once_with(b"authorized-photo")
        style = Image.open(io.BytesIO(base64.b64decode(req.references[1].data_url.split(",", 1)[1])))
        self.assertEqual(style.getpixel((300, 300)), (255, 255, 255))
        self.assertEqual(style.getpixel((300, 600)), (255, 165, 0))
        self.assertEqual(req.metadata["reference_mode"], "headless")
        self.assertIn("仅在图1本人佩戴眼镜时", req.prompt)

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

    def test_identity_constraints_change_each_subject_without_changing_pose_reference(self):
        body = Image.new("RGB", (672, 1104), "white")
        photo = Image.new("RGB", (500, 500), "gray")
        features = {"hair": "黑色贴头短发", "face": "下颌向下渐收", "eyewear": "黑色方框"}
        with patch("generation.identity_person.identity_crop", return_value=photo), patch(
                "generation.identity_person.body_reference", return_value=body):
            baseline = make_request(b"A", "M3", {}, "headless")
            first = make_request(b"A", "M3", {}, "headless", constraints=features)
            second = make_request(b"B", "M3", {}, "headless", constraints={
                **features, "hair": "黑色自然垂落碎刘海", "eyewear": "不戴眼镜"})
        self.assertEqual(first.references, baseline.references)
        self.assertEqual(first.references[1], second.references[1])
        self.assertIn("眼镜：黑色方框", first.prompt)
        self.assertIn("眼镜：不戴眼镜", second.prompt)
        self.assertIn("另一脚轻交叠", first.prompt)
        self.assertIn("另一脚轻交叠", second.prompt)
        self.assertNotEqual(first.prompt_hash, second.prompt_hash)
        self.assertNotEqual(first.metadata["prompt_version"], baseline.metadata["prompt_version"])

    def test_opaque_empty_and_clipped_outputs_rejected(self):
        clipped = full_person()
        ImageDraw.Draw(clipped).rectangle((60, 380, 140, 399), fill="black")
        for image in (Image.new("RGBA", (200, 400), "white"),
                      Image.new("RGBA", (200, 400)), clipped):
            with self.subTest(size=image.size), self.assertRaises(ValidationFailed):
                normalize_person(image)


if __name__ == "__main__":
    unittest.main()
