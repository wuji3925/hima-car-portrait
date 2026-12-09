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
from generation.person_runner import run_person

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
    def test_pending_photo_job_uses_its_locked_prompt(self):
        photo = Image.new("RGB", (64, 64), "gray")
        with patch("generation.identity_person.identity_crop", return_value=photo):
            old = make_request(b"sample", "M3", {}, prompt_version="cartoon-person-6")
            previous = make_request(b"sample", "M3", {}, prompt_version="cartoon-person-7")
            v8 = make_request(b"sample", "M3", {}, prompt_version="cartoon-person-8")
            current = make_request(b"sample", "M3", {})
            female = make_request(b"sample", "F1", {})
            with self.assertRaises(ValueError):
                make_request(b"sample", "M3", {}, prompt_version="unknown")
        self.assertEqual(old.prompt_hash, "79a420284b7071abbcb3a287b29de21acd699409d4ea29a92abdb6d5f4b8d124")
        self.assertEqual(previous.prompt_hash, "bf7c9bce37048f6c949f97353674be8b5257e034eeb4d06c571520520416c3d7")
        self.assertEqual(v8.metadata["prompt_version"], "cartoon-person-8")
        self.assertEqual(current.metadata["prompt_version"], "cartoon-person-9")
        identity, style, outfit = current.prompt.split("\n\n")
        self.assertIn("参考图只用于", identity)
        self.assertIn("立体卡通", style)
        self.assertIn("另一脚轻交叠", outfit)
        self.assertEqual(female.prompt.split("\n\n")[:2], [identity, style])
        self.assertIn("雾蓝色平驳领", female.prompt)
        self.assertEqual([ref.role for ref in female.references], ["identity"])
        self.assertNotEqual(old.prompt_hash, current.prompt_hash)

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

    def test_bailian_inline_response_and_person_layer(self):
        source = io.BytesIO()
        Image.new("RGB", (384, 512), "teal").save(source, "PNG")
        figure = full_person().resize((1024, 1536))
        white = Image.new("RGB", figure.size, "white")
        white.paste(figure, mask=figure.getchannel("A"))
        encoded = io.BytesIO()
        white.save(encoded, "PNG")
        response = json.dumps({"request_id": "test-image-1", "output": {"choices": [{
            "message": {"content": [{"image": "data:image/png;base64," +
                                     base64.b64encode(encoded.getvalue()).decode()}]}
        }]}}).encode()
        for purpose in ("bust_p1", "full_person"):
            req = make_request(source.getvalue(), "M3", {}, cropped=True, purpose=purpose)
            with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {
                "DASHSCOPE_API_KEY": "test-only", "DASHSCOPE_WORKSPACE_ID": "llm-test",
            }), patch("urllib.request.urlopen", return_value=io.BytesIO(response)) as send:
                result, info = run_person(req, "qwen30_person", folder)
                send.assert_called_once()
                request = send.call_args.args[0]
                self.assertEqual(request.full_url.split("/api")[0],
                                 "https://llm-test.cn-beijing.maas.aliyuncs.com")
                payload = json.loads(request.data)
                self.assertEqual(payload["parameters"]["response_format"], "b64_json")
                self.assertFalse(payload["parameters"]["prompt_extend"])
                self.assertEqual(info["request_id"], "test-image-1")
                content = payload["input"]["messages"][0]["content"]
                self.assertEqual(content[0]["image"], req.references[0].data_url)
                with Image.open(result) as image:
                    if purpose == "full_person":
                        self.assertIn("纯白底", content[1]["text"])
                        self.assertEqual(info["alpha_source"], "white_matte")
                        self.assertEqual(image.getchannel("A").getextrema(), (0, 255))
                    else:
                        self.assertEqual(content[1]["text"], req.prompt)
                        self.assertEqual(info["alpha_source"], "opaque")
                        self.assertEqual(image.getchannel("A").getextrema(), (255, 255))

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
