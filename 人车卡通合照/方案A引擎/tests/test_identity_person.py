"""回归两阶段任务恢复，防止已完成肖像被重复生成或错误复用另一张自拍。"""
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from generation import identity_person as pipeline
from generation import person

class FakeProvider:
    def __init__(self, fail_raw=False):
        self.submitted = []
        self.uploaded = []
        self.fail_raw = fail_raw
    def _upload(self, name, payload):
        self.uploaded.append(name)
        return name
    def _submit(self, graph):
        self.submitted.append(graph)
        return str(len(self.submitted))
    def _wait(self, pid):
        if self.fail_raw and pid == "2":
            raise RuntimeError("模拟第二阶段中断")
        return {"id": pid}
    def _fetch_image(self, entry):
        return Image.new("RGB", (128, 256), "white")

class IdentityPersonTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        b = io.BytesIO()
        Image.new("RGB", (256, 256), "gray").save(b, "PNG")
        self.photo = b.getvalue()
    def tearDown(self):
        self.folder.cleanup()
    def invoke(self, provider, photo=None):
        with patch.object(pipeline.registry, "get_provider", return_value=provider), \
             patch.object(pipeline, "identity_crop", return_value=Image.new("RGB", (128, 128))), \
             patch.object(pipeline, "body_reference", return_value=Image.new("RGB", (128, 256))), \
             patch.object(person, "segment", side_effect=lambda im: im.convert("RGBA")):
            return pipeline.generate(photo or self.photo, "M1", {}, self.root, lambda info: None)
    def test_resume_uses_original_two_prompt_ids(self):
        remote = FakeProvider(fail_raw=True)
        with self.assertRaisesRegex(RuntimeError, "第二阶段"):
            self.invoke(remote)
        self.assertTrue((self.root / "identity_portrait.png").exists())
        first = json.loads((self.root / "remote.json").read_text())
        self.assertEqual(len(remote.submitted), 2)
        remote.fail_raw = False
        result, info = self.invoke(remote)
        self.assertEqual(len(remote.submitted), 2)
        self.assertEqual(first["stages"]["raw"]["prompt_id"], info["stages"]["raw"]["prompt_id"])
        self.assertEqual(info["active_stage"], "complete")
        self.assertTrue(result.exists())
        self.assertEqual(info["identity_review"], "pending")
    def test_different_photo_cannot_reuse_identity(self):
        remote = FakeProvider()
        self.invoke(remote)
        with self.assertRaisesRegex(ValueError, "照片或版本不匹配"):
            self.invoke(remote, b"different-photo")
        self.assertEqual(len(remote.submitted), 2)

if __name__ == "__main__":
    unittest.main()
