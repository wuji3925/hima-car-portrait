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
from generation.person_runner import UnconfirmedSubmission, run_person

from generation.contracts import GenerationRequest, ReferenceImage, ValidationFailed, ProviderUnavailable
from generation.person_request import get_provider, make_request, normalize_person, provider_configs
from generation import evaluate_person_api as evaluation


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


class RouteAExperiments(unittest.TestCase):
    """走实际两家报文、落盘、合成与车身检查，仅替代 HTTP 传输。"""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.output = self.root / "output/cloud_person_reviews"
        self.photo = self.root / "fixed.png"
        Image.new("RGB", (64, 64), "teal").save(self.photo)
        self.enterContext(patch.object(evaluation, "REPO", self.root))
        self.enterContext(patch.dict(os.environ, ARK_API_KEY="test-only",
                                     DASHSCOPE_API_KEY="test-only", DASHSCOPE_WORKSPACE_ID="test-space"))
        self.send = self.enterContext(patch("urllib.request.urlopen", side_effect=self.response))
        self.enterContext(patch("sys.stdout", new=io.StringIO()))
        self.enterContext(patch("sys.stderr", new=io.StringIO()))

    @staticmethod
    def response(request, **kwargs):
        figure = full_person().resize((1024, 1536))
        ark = "image" in json.loads(request.data)
        if not ark:
            white = Image.new("RGB", figure.size, "white")
            white.paste(figure, mask=figure.getchannel("A"))
            figure = white
        buffer = io.BytesIO()
        figure.save(buffer, "PNG")
        encoded = base64.b64encode(buffer.getvalue()).decode()
        message = {"content": [{"image": "data:image/png;base64," + encoded}]}
        payload = ({"data": [{"b64_json": encoded}]} if ark else
                   {"output": {"choices": [{"message": message}]}})
        return io.BytesIO(json.dumps(payload).encode())

    def invoke(self, *options, route="seedream55_person", look="M3", execute=True):
        args = ["--provider", route, "--photo", str(self.photo), "--cropped", "--look", look]
        if execute:
            args.extend(["--execute", "--max-calls", "1"])
        return evaluation.main(args + list(options))

    def test_planning_budget_and_bad_versions_never_send(self):
        self.assertEqual(provider_configs("consumer"), {})
        self.assertEqual(self.invoke("--purpose", "identity_portrait", execute=False), 0)
        for options in (("--repeat", "2"), ("--purpose", "identity_portrait", "--reference-mode", "full"),
                        ("--prompt-version", "unknown"), ("--run-id", "../unsafe")):
            with self.assertRaises(SystemExit):
                self.invoke("--run-id", "preview", *options)
        self.assertFalse(self.output.exists())
        self.send.assert_not_called()

    def test_two_stage_gates_source_and_single_submission(self):
        for route in ("seedream55_person", "qwen30_person"):
            for look in ("M3", "F1"):
                with self.subTest(route=route, look=look):
                    self.send.reset_mock()
                    run = route + look
                    first = ["--run-id", run, "--purpose", "identity_portrait"]
                    self.assertEqual(self.invoke(*first, route=route, look=look), 0)
                    case = "P01_" + look + "_01"
                    parent = self.output / run / case
                    self.assertFalse((parent / "person.png").exists())
                    review_file = parent / "review.json"
                    review = json.loads(review_file.read_text())
                    self.assertEqual(review["pose"], "不适用")
                    stage2 = ["--from-portrait", str(parent)]
                    for field in ("identity", "hair", "accessories", "style"):
                        with self.assertRaises(SystemExit):
                            self.invoke(*stage2, route=route, look=look)
                        review[field] = "通过"
                        review_file.write_text(json.dumps(review))
                    self.send.assert_called_once()
                    self.assertEqual(self.invoke(*stage2, route=route, look=look), 0)
                    for options in (first, stage2):
                        with self.assertRaises(SystemExit):
                            self.invoke(*options, route=route, look=look)
                    self.assertEqual(self.send.call_count, 2)
                    refs = []
                    for call in self.send.call_args_list:
                        payload = json.loads(call.args[0].data)
                        if "image" in payload:
                            self.assertIsInstance(payload["image"], str)
                            refs.append(payload["image"])
                        else:
                            content = payload["input"]["messages"][0]["content"]
                            self.assertEqual(len(content), 2)
                            self.assertIn("纯白底", content[1]["text"])
                            refs.append(content[0]["image"])
                    self.assertNotEqual(*refs)
                    folder = parent / "continuation"
                    result = json.loads((folder / "report.json").read_text())["results"][0]
                    self.assertTrue(result["technical_pass"], result.get("error_type"))
                    self.assertEqual(result["vehicle_qa"]["measurements"]["mismatched_pixels"], 0)
                    info = result["provenance"]
                    self.assertEqual(info["parent"]["result_sha256"], review["result_sha256"])
                    self.assertEqual(info["reference_mode"], "portrait_only")
                    self.assertEqual(info["inputs"][0][1], evaluation.digest(
                        base64.b64decode(refs[1].split(",")[1])))
                    with Image.open(folder / (case + "_poster.png")) as poster:
                        self.assertEqual(poster.info["AIGC_Provider"], route)
                        self.assertEqual(poster.info["AIGC_PromptHash"], info["sent_prompt_hash"])

    def test_reject_changed_crop_provider_look_or_portrait(self):
        self.invoke("--run-id", "base", "--purpose", "identity_portrait")
        folder = self.output / "base/P01_M3_01"
        review_file = folder / "review.json"
        review = json.loads(review_file.read_text())
        review.update(identity="通过", hair="通过", accessories="通过", style="通过")
        review_file.write_text(json.dumps(review))
        for choice in ({"look": "F1"}, {"route": "qwen30_person"}):
            with self.assertRaises(SystemExit):
                self.invoke("--from-portrait", str(folder), **choice)
        original = self.photo.read_bytes()
        Image.new("RGB", (64, 64), "blue").save(self.photo)
        with self.assertRaises(SystemExit):
            self.invoke("--from-portrait", str(folder))
        self.photo.write_bytes(original)
        (folder / "portrait.png").write_bytes(original)
        with self.assertRaises(SystemExit):
            self.invoke("--from-portrait", str(folder))
        self.send.assert_called_once()

    def test_h4_common_text_varied_inputs(self):
        from generation import h4_t03

        second = self.root / "other.png"
        Image.new("RGB", (103, 87), "purple").save(second)
        prompts = set()
        sources = set()
        for look in h4_t03.LOOKS:
            for file in (self.photo, second):
                req = h4_t03.portrait(file.read_bytes(), look, cropped=True)
                prompts.add(req.prompt)
                sources.add(req.references[0].data_url)
                self.assertEqual([r.role for r in req.references], ["identity"])
        self.assertEqual(len(sources), 2)
        self.assertEqual(len(prompts), 1)
        text = prompts.pop()
        self.assertIn("轻度立体风格化", text)
        self.assertIn("有刘海或分缝才", text)
        for word in ("男款", "女款", "极短碎发", "双耳环", "棒球", "通勤", "公仔"):
            self.assertNotIn(word, text)
        self.assertEqual(h4_t03.full_prompt("M3").split("\n\n")[:2],
                         h4_t03.full_prompt("F1").split("\n\n")[:2])
        self.send.assert_not_called()

    def test_h41_same_text_only_one_reference_and_no_continuation(self):
        from generation import h4_t03

        self.check_portrait_recipe("h4.1-portrait", h4_t03.H41, h4_t03.H41_TEXT)

    def test_h42_material_only_fixed_portrait(self):
        from generation import h4_t03

        self.assertNotEqual(h4_t03.H42_TEXT, h4_t03.H41_TEXT)
        self.assertIn("材质转换", h4_t03.H42_TEXT)
        self.check_portrait_recipe("h4.2-portrait", h4_t03.H42, h4_t03.H42_TEXT)

    def check_portrait_recipe(self, name, version, text):
        from generation import h4_t03

        recipe = ("--recipe", name)
        single = (*recipe, "--purpose", "identity_portrait")
        for options in (recipe, (*recipe, "--from-portrait", "parent"),
                        (*single, "--reference-mode", "full"), (*single, "--repeat", "2")):
            with self.assertRaises(SystemExit):
                self.invoke(*options, "--run-id", "blocked")
        self.send.assert_not_called()
        baseline = h4_t03.portrait(self.photo.read_bytes(), "M3", cropped=True)
        self.assertNotEqual(text, baseline.prompt)
        for look, color in (("M3", "orange"), ("F1", "purple")):
            Image.new("RGB", (85, 90), color).save(self.photo)
            self.assertEqual(self.invoke(*single, "--run-id", look, look=look), 0)
            payload = json.loads(self.send.call_args.args[0].data)
            self.assertIsInstance(payload["image"], str)
            self.assertEqual(payload["prompt"], text)
            info = json.loads((self.output / look / "report.json").read_text())
            self.assertEqual(info["plan"]["roles"], ["identity"])
            self.assertEqual(info["plan"]["prompt_version"], version)
            self.assertEqual(info["results"][0]["provenance"]["prompt_version"], version)
        self.assertEqual(self.send.call_count, 2)

    def test_h4_checks_entire_batch_before_send(self):
        first = ["--recipe", "h4-t03", "--purpose", "identity_portrait", "--run-id", "h4"]
        self.assertEqual(self.invoke(*first, execute=False), 0)
        second = self.root / "bad.png"
        second.write_bytes(b"invalid")
        for opts in (["--photo", str(second), "--max-calls", "2"], ["--reference-mode", "full"],
                     ["--prompt-version", "identity-portrait-1"]):
            with self.assertRaises(SystemExit):
                self.invoke(*first, *opts)
        with self.assertRaises(SystemExit):
            self.invoke("--recipe", "h4-t03", "--run-id", "h4")
        with self.assertRaises(SystemExit):
            self.invoke(*first, look="F2")
        self.assertFalse(self.output.exists())
        self.send.assert_not_called()

    def test_h4_reviewed_t03_keeps_style_and_reference_order(self):
        from generation import route_a_lab as lab

        recipe = ["--recipe", "h4-t03"]
        for route in ("seedream55_person", "qwen30_person"):
            for look in ("M3", "F1"):
                self.send.reset_mock()
                run = "h4-" + route + look
                args = dict(look=look, route=route)
                self.assertEqual(self.invoke(*recipe, "--purpose", "identity_portrait", "--run-id", run, **args), 0)
                folder = self.output / run / ("P01_" + look + "_01")
                second = ["--from-portrait", str(folder)]
                with self.assertRaises(SystemExit):
                    self.invoke(*recipe, *second, **args)
                review = lab.read(folder / "review.json")
                # Isolated transport fixture only, never write a human verdict for user samples.
                review.update(identity="通过", hair="通过", style="通过", accessories="通过")
                lab.write_state(folder / "review.json", review)
                with self.assertRaises(SystemExit):
                    self.invoke(*second, **args)
                self.assertEqual(self.invoke(*recipe, *second, execute=False, **args), 0)
                self.send.assert_called_once()
                self.assertEqual(self.invoke(*recipe, *second, **args), 0)
                first, full = [json.loads(call.args[0].data) for call in self.send.call_args_list]
                if "image" in full:
                    original, refs = first["image"], full["image"]
                else:
                    original = first["input"]["messages"][0]["content"][0]["image"]
                    refs = [c["image"] for c in full["input"]["messages"][0]["content"] if "image" in c]
                self.assertEqual(len(refs), 2)
                self.assertNotIn(original, refs)
                self.assertEqual(refs[1], lab.reference(look, "T03").data_url)
                report = lab.read(folder / "continuation/report.json")
                plan = report["plan"]
                self.assertEqual(plan["input_images_per_request"], 2)
                self.assertEqual(plan["reference_mode"], "T03")
                self.assertEqual(plan["roles"], ["identity", "style_pose"])
                self.assertIn("轻度立体风格化", plan["prompt"])
                self.assertNotIn("三维动画", plan["prompt"])
                self.assertIn("棕白拼色厚底运动鞋" if look == "M3" else "雾蓝色", plan["prompt"])
                self.assertEqual(report["results"][0]["vehicle_qa"]["measurements"]["mismatched_pixels"], 0)

    def test_a1_a3_same_crop_and_outfit(self):
        import build_manifest
        manifest = build_manifest.load_or_build()
        for look in ("M3", "F1"):
            single = make_request(self.photo.read_bytes(), look, manifest, cropped=True)
            double = make_request(self.photo.read_bytes(), look, manifest, "headless", cropped=True,
                                  prompt_version="cartoon-person-9-headless")
            self.assertEqual(single.references, double.references[:1])
            self.assertEqual(double.references[1].role, "style_pose")
            self.assertEqual(single.prompt.split("\n\n")[1:], double.prompt.split("\n\n")[1:])
        self.send.assert_not_called()

    def test_ambiguous_or_lost_result_never_causes_resubmission(self):
        req = make_request(self.photo.read_bytes(), "M3", {}, cropped=True, purpose="identity_portrait")
        route = "seedream55_person"
        done = self.root / "done"
        path, info = run_person(req, route, done)
        self.assertEqual(run_person(req, route, done)[1], info)
        path.unlink()
        (done / "raw_person.png").unlink()
        with self.assertRaises(ValidationFailed):
            run_person(req, route, done)
        self.send.assert_called_once()
        self.send.side_effect = TimeoutError()
        from generation.contracts import TransportError
        with self.assertRaises(TransportError):
            run_person(req, route, self.root / "timeout")
        with self.assertRaises(UnconfirmedSubmission):
            run_person(req, route, self.root / "timeout")
        self.assertEqual(self.send.call_count, 2)

    def test_fixed_crop_strips_metadata(self):
        exif = Image.Exif()
        exif[315] = "private-camera-owner"
        Image.new("RGB", (64, 64), "teal").save(self.photo, exif=exif)
        req = make_request(self.photo.read_bytes(), "M3", {}, cropped=True)
        with Image.open(io.BytesIO(base64.b64decode(req.references[0].data_url.split(",")[1]))) as image:
            self.assertFalse(image.getexif())

    def test_a1_and_a3_provider_matrix(self):
        for route in provider_configs():
            for look in ("M3", "F1"):
                with self.subTest(route=route, look=look):
                    inputs = []
                    for mode, version in (("photo_only", "cartoon-person-9"),
                                          ("headless", "cartoon-person-9-headless")):
                        run = route + look + mode
                        self.assertEqual(self.invoke("--run-id", run, "--reference-mode", mode,
                                                     "--prompt-version", version, route=route, look=look), 0)
                        record = json.loads((self.output / run / "report.json").read_text())["results"][0]
                        self.assertEqual(record["vehicle_qa"]["measurements"]["mismatched_pixels"], 0)
                        inputs.append(record["provenance"]["inputs"])
                    self.assertEqual(inputs[0], inputs[1][:1])
                    self.assertEqual(inputs[1][1][0], "style_pose")
        self.assertEqual(self.send.call_count, 8)

    def test_invalid_input_records_failure_without_call(self):
        self.photo.write_bytes(b"not an image")
        self.assertEqual(self.invoke("--run-id", "bad"), 1)
        report = json.loads((self.output / "bad/report.json").read_text())
        self.assertFalse(report["results"][0]["technical_pass"])
        self.send.assert_not_called()

    def test_failed_composition_stops_batch(self):
        with patch.object(evaluation.compose, "compose", side_effect=OSError()):
            self.assertEqual(self.invoke("--run-id", "fail", "--max-calls", "2", "--repeat", "2"), 1)
        report = json.loads((self.output / "fail/report.json").read_text())
        self.assertFalse(report["results"][0]["technical_pass"])
        self.send.assert_called_once()


if __name__ == "__main__":
    unittest.main()
