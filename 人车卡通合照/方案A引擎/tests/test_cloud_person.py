"""云端整人输出的边界测试，不访问公网、不使用真人照片。"""
import base64
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

from generation.contracts import GenerationRequest, ReferenceImage, ValidationFailed, ProviderUnavailable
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
        crop.assert_called_once_with(b"authorized-photo", require_single=True)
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

    def test_body_reference_preserves_outfit_and_removes_hidden_background_pixels(self):
        body = Image.new("RGBA", (370, 659), (255, 0, 0, 0))
        draw = ImageDraw.Draw(body)
        draw.rectangle((20, 3, 300, 250), fill="orange")
        draw.rectangle((120, 251, 330, 655), fill="navy")
        photo = Image.new("RGB", (500, 500), "gray")
        with tempfile.TemporaryDirectory() as directory:
            body_path = Path(directory) / "body.png"
            body.save(body_path)
            manifest = {"looks": {"M3": {"身体": "body.png"}}}
            with patch("generation.identity_person.identity_crop", return_value=photo), patch(
                    "build_manifest.resolve", return_value=body_path) as resolve, patch(
                    "generation.person.template", side_effect=AssertionError("不可加载完整母图")):
                single = make_request(b"selfie", "M3", {}, "photo_only")
                resolve.assert_not_called()
                with_body = make_request(b"selfie", "M3", manifest, "body_below_head")
                resolve.assert_called_once_with("body.png")
        provider = get_provider("seedream55_person")
        single_payload, body_payload = provider._payload(single), provider._payload(with_body)
        refs = body_payload.pop("image")
        self.assertEqual(len(refs), 2)
        self.assertEqual(single_payload.pop("image"), refs[0])
        single_prompt = single_payload.pop("prompt")
        body_prompt = body_payload.pop("prompt")
        self.assertNotIn("图2", single_prompt)
        self.assertNotIn("墨镜", single_prompt)
        self.assertIn("图2", body_prompt)
        self.assertEqual(single_payload, body_payload)
        self.assertIn("另一脚轻交叠", single_prompt)
        crop = Image.open(io.BytesIO(base64.b64decode(refs[1].split(",", 1)[1])))
        self.assertEqual(crop.mode, "RGB")
        self.assertEqual(crop.getpixel((24, 24)), (255, 255, 255))
        self.assertEqual(crop.getpixel((50, 30)), (255, 165, 0))
        self.assertEqual(crop.getpixel((150, 675)), (0, 0, 128))

    def test_purpose_and_supported_output(self):
        with patch("generation.identity_person.identity_crop", return_value=Image.new("RGB", (96, 96))):
            m5 = make_request(b"source", "M5", {})
            bust = make_request(b"source", "M3", {}, purpose="bust_p1")
            self.assertIn("茶色墨镜", m5.prompt)
            self.assertNotIn("夹克", bust.prompt)
            with self.assertRaises(ValueError):
                make_request(b"source", "M3", {}, "body_below_head", purpose="bust_p2")
        m5.output["size"] = "720x1280"
        for name in ("seedream55_person", "qwen30_person"):
            with self.assertRaises(ProviderUnavailable):
                get_provider(name)._payload(m5)

    def test_opaque_empty_and_clipped_outputs_rejected(self):
        clipped = full_person()
        ImageDraw.Draw(clipped).rectangle((60, 380, 140, 399), fill="black")
        for image in (Image.new("RGBA", (200, 400), "white"),
                      Image.new("RGBA", (200, 400)), clipped):
            with self.subTest(size=image.size), self.assertRaises(ValidationFailed):
                normalize_person(image)


if __name__ == "__main__":
    unittest.main()
