"""Transport stub: no external requests, credentials or personal test photos."""

import base64
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from generation import route_a_lab as lab
from PIL import Image, ImageOps


class RouteALab(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(lab, "PRIVATE", self.root))
        self.enterContext(patch.dict(os.environ, ARK_API_KEY="offline-test-only"))
        self.http = self.enterContext(patch("urllib.request.urlopen", side_effect=self.reply))
        self.photo = self.root / "fixture.png"
        Image.new("RGB", (128, 128), "teal").save(self.photo)
        self.crop = self.enterContext(
            patch(
                "generation.identity_person.identity_crop", return_value=Image.new("RGB", (96, 96), "teal")
            )
        )
        self.flags = [
            "--execute",
            "--m3",
            str(self.photo),
            "--f2",
            str(self.photo),
            "--run-id",
            "offline",
            "--max-calls",
            "20",
            "--budget-fen",
            "2000",
            "--unit-fen",
            "100",
        ]
        self.enterContext(patch("sys.stderr", new=io.StringIO()))
        self.enterContext(patch("sys.stdout", new=io.StringIO()))

    @staticmethod
    def reply(req, **kwargs):
        data = json.loads(req.data)
        look = "M3" if "棒球夹克" in data["prompt"] else "F2"
        # Test silhouette only. A simple masked dummy cannot be mistaken for model evidence.
        with Image.open(lab.LAB / "references" / look / "T02.png") as plate:
            mask = plate.convert("L").point(lambda x: 0 if x > 249 else 255)
        fake = Image.new("RGBA", mask.size, "#42a690")
        fake.putalpha(mask)
        buf = io.BytesIO()
        ImageOps.pad(fake, (1024, 1536)).save(buf, "PNG")
        return io.BytesIO(
            json.dumps({"data": [{"b64_json": base64.b64encode(buf.getvalue()).decode()}]}).encode()
        )

    def test_m3_poster_abc_controlled_inputs(self):
        from generation.h4_t03 import poster_request

        crop = self.photo.read_bytes()
        provider = lab.get_provider("seedream55_person")
        a, b, c = [poster_request(crop, g) for g in "ABC"]
        self.assertEqual(a.prompt, b.prompt)
        self.assertNotEqual(b.prompt, c.prompt)
        self.assertEqual(b.prompt.split("\n\n")[2:], c.prompt.split("\n\n")[2:])
        for req in (a, b, c):
            self.assertEqual(req.metadata["purpose"], "full_person")
            self.assertIn(lab.PROTOCOL["looks"]["M3"]["action"], req.prompt)
            self.assertNotIn("单人头肩", req.prompt)
            self.assertNotIn("少量肩部", req.prompt)
            self.assertEqual(req.references[0].role, "identity")
            self.assertEqual(req.references[0].data_url, a.references[0].data_url)
            self.assertEqual(provider.prompt(req), req.prompt)
        self.assertEqual(len(a.references), 1)
        for req in (b, c):
            self.assertEqual(len(req.references), 2)
            self.assertEqual(req.references[1].data_url, lab.reference("M3", "T03").data_url)
        with self.assertRaises(ValueError):
            poster_request(crop, "D")
        self.http.assert_not_called()

    def test_default_matrix(self):
        self.assertEqual(lab.main(self.flags), 0)
        self.assertEqual(self.crop.call_count, 2)
        self.assertEqual(self.http.call_count, 20)
        folder = self.root / "offline"
        rows = lab.read(folder / "report.json")["results"]
        self.assertEqual(len(rows), 20)
        self.assertIn("待人工评审", (folder / "index.html").read_text())
        self.assertEqual(sum(len(r["source"]["inputs"]) for r in rows), 36)
        for look in ("M3", "F2"):
            group = [r for r in rows if r["look"] == look]
            self.assertEqual(len({r["prompt"] for r in group}), 1)
            self.assertEqual(len({r["source"]["inputs"][0][1] for r in group}), 1)
            self.assertEqual(len({r["source"]["inputs"][1][1] for r in group if r["group"] != "T01"}), 4)
            for row in group:
                self.assertEqual(row["vehicle_qa"]["measurements"]["mismatched_pixels"], 0)
                self.assertTrue((folder / row["id"] / "poster.png").is_file())
                self.assertEqual(row["source"]["sent_prompt_hash"], lab.digest(row["prompt"].encode()))
        with self.assertRaises(SystemExit):
            lab.main(self.flags)
        self.assertEqual(self.http.call_count, 20)

    def test_limit_and_unknown_order(self):
        for flag in ("--max-calls", "--budget-fen"):
            with self.assertRaises(SystemExit):
                lab.main(self.flags + [flag, "1"])
        self.http.assert_not_called()
        self.http.side_effect = TimeoutError()
        self.assertEqual(lab.main(self.flags), 1)
        self.http.assert_called_once()
        self.assertEqual(lab.read(self.root / "offline/report.json")["results"][0]["status"], "已停止")

    def test_assets_and_scope(self):
        for look in ("M3", "F2"):
            folder = lab.LAB / "references" / look
            with Image.open(folder / "body-mask.png") as mask, Image.open(folder / "T03.png") as body:
                self.assertGreater(mask.getbbox()[1], 300)
                self.assertEqual(body.crop((0, 0, 768, 300)).getextrema(), ((255, 255),) * 3)
            self.assertIsNone(lab.reference(look, "T01"))
        for key, value in [
            ("groups", ["T01", "T01"]),
            ("looks", ["F1"]),
            ("provider", "comfyui"),
            ("repeat", 4),
        ]:
            with self.assertRaises(ValueError):
                lab.matrix(dict(lab.read(lab.DEFAULT), **{key: value}))
        self.http.assert_not_called()

    def test_t03_stages(self):
        from generation import t03_identity as trial
        from generation.contracts import ValidationFailed

        config = self.root / "config.json"
        lab.write_state(config, dict(lab.read(lab.DEFAULT), groups=["T03"], repeat=1))
        self.assertEqual(lab.main(self.flags + ["--config", str(config)]), 0)
        self.http.reset_mock()
        base = self.root / "offline"
        folder = self.root / "compare"
        flags = ["--baseline", str(base), "--run-id", "compare"]
        execute = ["--execute", "--max-calls", "8", "--budget-fen", "144"]
        self.assertEqual(trial.main(flags), 0)
        self.assertFalse(folder.exists())
        with self.assertRaises(SystemExit):
            trial.main(flags + execute + ["--budget-fen", "143"])
        self.http.assert_not_called()
        self.assertEqual(trial.main(flags + execute), 0)
        with self.assertRaises(FileExistsError):
            trial.main(flags + execute)
        self.assertEqual(self.http.call_count, 8)
        portraits = lab.read(folder / "plan.json")["portraits"]
        self.assertEqual(len({r["sent_prompt_hash"] for r in portraits.values()}), 2)
        self.assertTrue(all(len(r["inputs"]) == 1 for r in portraits.values()))
        for look in trial.LOOKS:
            selected = f"{look}-edit-1"
            path = folder / selected / "review.json"
            review = lab.read(path)
            self.assertEqual(review["hair"], "未评审")
            args = flags + ["--select", selected, "--execute", "--max-calls", "2", "--budget-fen", "46"]
            with self.assertRaises(ValidationFailed):
                trial.main(args)
            # Only a synthetic coloured silhouette in the isolated HTTP stub.
            review.update(identity="通过", accessories="通过", style="通过")
            lab.write_state(path, review)
            with self.assertRaises(ValidationFailed):
                trial.main(args)
            lab.write_state(path, dict(review, hair="通过"))
            self.assertEqual(trial.main(args), 0)
            with self.assertRaises(FileExistsError):
                trial.main(args)
            previous = lab.read(base / f"{look}-T03-1" / "generation.json")
            for n in (1, 2):
                case = folder / f"{look}-full" / f"{look}-T03-{n}"
                info = lab.read(case / "generation.json")
                self.assertEqual(info["parent"]["result_sha256"], review["result_sha256"])
                self.assertEqual(info["sent_prompt_hash"], previous["sent_prompt_hash"])
                self.assertEqual(info["inputs"][1:], previous["inputs"][1:])
                self.assertNotEqual(info["inputs"][0], previous["inputs"][0])
                self.assertEqual(lab.read(case / "vehicle_qa.json")["measurements"]["mismatched_pixels"], 0)
        (base / "M3-T03-1/style_pose.png").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            trial.main(flags + execute + ["--run-id", "next"])
        self.assertEqual(self.http.call_count, 12)

    def test_geometry(self):
        from generation import geometry_trial as trial
        from generation import t03_identity as old
        config = self.root / "config.json"
        lab.write_state(config, dict(lab.read(lab.DEFAULT), groups=["T03"], repeat=1))
        self.assertEqual(lab.main(self.flags + ["--config", str(config)]), 0)
        base = self.root / "offline"
        folder = self.root / "previous"
        args = ["--baseline", str(base), "--run-id", "previous",
                "--execute", "--max-calls", "8", "--budget-fen", "144"]
        self.assertEqual(old.main(args), 0)
        scope = dict(version="geometry-v1", hair="测试纹理。", target="F1", max_calls=4,
                     remaining_fen=92, fictional_candidate="F2-edit-1", diagnostic_only=True)
        self.http.reset_mock()
        for override in [dict(remaining_fen=76), dict(max_calls=3), dict(target="F2"),
                         dict(diagnostic_only=False), dict(fictional_candidate="M3-edit-1")]:
            with self.assertRaises(ValueError):
                trial.run(folder, base, dict(scope, **override), True)
        self.assertEqual(trial.run(folder, base, scope), 0)
        self.http.assert_not_called()
        self.assertEqual(trial.run(folder, base, scope, True), 0)
        root = folder / "geometry-v1"
        keys = lab.read(root / "plan.json")["cases"]
        self.assertEqual(keys["H3-1"], keys["H3-2"])
        self.assertNotEqual(keys["H4"]["prompt_hash"], keys["H3-1"]["prompt_hash"])
        self.assertEqual(keys["F-T03"]["look"], "F1")
        self.assertEqual(keys["F-T03"]["parent"]["look"], "F2")
        self.assertEqual(keys["F-T03"]["inputs"][1][0], "style_pose")
        self.assertEqual(lab.read(root / "F-T03/vehicle_qa.json")["verdict"], "PASS")
        self.assertEqual(lab.read(folder / "F2-edit-1/review.json")["identity"], "未评审")
        with self.assertRaises(ValueError):
            trial.run(folder, base, scope, True)
        with self.assertRaises(ValueError):
            old.main(args + ["--select", "F2-edit-1"])
        self.assertEqual(self.http.call_count, 4)

    def test_control_plates(self):
        with Image.open(lab.LAB / "references/F1/T03.png") as suit:
            self.assertEqual(suit.crop((0, 0, 768, 298)).getextrema(), ((255, 255),) * 3)
        for look in ("M3", "F1"):
            for mode in ("T02", "T03", "T04", "T05"):
                self.assertEqual(lab.reference(look, mode).role, "style_pose")
        self.http.assert_not_called()

    def test_local_hair_controls(self):
        import runpy
        from PIL import ImageDraw
        extract = runpy.run_path(str(lab.LAB / "scripts/hair_control.py"))["extract"]
        im = Image.new("RGB", (100, 90), "white")
        with self.assertRaises(ValueError):
            extract(im, (0, 0, 100, 90), 90)
        ImageDraw.Draw(im).ellipse((10, 10, 80, 45), fill="#333333")
        group = extract(im, (0, 0, 100, 90), 90)
        self.assertEqual(group["mask"].getbbox(), (10, 10, 81, 46))
        self.assertEqual(group["R1"].tobytes(), im.tobytes())
        self.http.assert_not_called()
