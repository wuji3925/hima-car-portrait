"""旅行自拍入口。默认只用内存替身。指定 HIMA_TEST_PORTRAIT_MODELS 后也运行本机模型。"""

import base64
import io
import json
import os
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import numpy as np
import test_random_app as original
from PIL import Image, ImageDraw

import labeling
from app.road import album, portraits
from generation.contracts import GenerationRequest, RawGeneration
from generation.travel_portrait import TravelPortrait
from generation.travel_seedream import MODEL, CloudPortrait, budget
from lookbook import personal

app = original.app
ENDPOINT = "/road/portraits"
MODELS = os.getenv("HIMA_TEST_PORTRAIT_MODELS")


def fixture(key="F9"):
    """用仓库的虚构人物试装素材制作输入，不读用户照片。"""
    book = album.studio(app.MANIFEST["generated_at"])
    subject = book.subject(key)[0]
    photo = Image.new("RGB", (860, 860), "#e5e1db")
    photo.paste(subject, ((860 - subject.width) // 2, 95), subject)
    stream = io.BytesIO()
    exif = Image.Exif()
    exif[0x010E] = "fictional test image"
    photo.save(stream, "JPEG", quality=93, exif=exif)
    return stream.getvalue()


class DummyPortrait:
    name = version = "offline"

    def __init__(self):
        self.calls = self.reservations = 0
        self.started = threading.Event()
        self.resume = threading.Event()
        self.resume.set()
        self.fail = False

    def request(self, raw):
        if raw != b"virtual":
            raise ValueError("测试照片不完整")
        return GenerationRequest("", "", [], raw, "", "", {}, {})

    def reserve(self, request_id, req):
        self.reservations += 1

    def segment(self, image):
        return np.zeros((256, 256, 1), dtype=np.float32)

    def generate(self, req):
        self.calls += 1
        self.started.set()
        if not self.resume.wait(7) or self.fail:
            raise RuntimeError("do not expose diagnostics")
        head = Image.new("RGBA", (512, 512))
        ImageDraw.Draw(head).ellipse((115, 95, 397, 380), fill="#ffbe90")
        return RawGeneration(head, self.name, self.version, 25, parameters={"eyes": [256, 251], "chin": 380})


class SelfieHTTP(unittest.TestCase):
    def setUp(self):
        original.RandomAppTests.setUp(self)
        self.server.road_review = True
        self.provider = DummyPortrait()
        self.studio = self.server.portraits = portraits.Studio(app.MANIFEST, self.provider)
        self.data = {
            "image": "data:image/jpeg;base64," + base64.b64encode(b"virtual").decode(),
            "request_id": "1" * 32,
            "consent": self.studio.config()["consent"],
        }
        self.route = ENDPOINT + "/" + self.data["request_id"]
        self.owner = next(iter(self.jar)).value
        self.slot = self.owner, self.data["request_id"]

    def tearDown(self):
        self.provider.resume.set()
        self.studio.close()
        original.RandomAppTests.tearDown(self)

    def send(self, route, data=None, *, code=200, method=None, headers=None):
        req = urllib.request.Request(
            self.base + route,
            data=json.dumps(data).encode() if data is not None else None,
            method=method,
            headers={"Content-Type": "application/json", **(headers or {})},
        )
        try:
            response = self.http.open(req, timeout=5)
        except urllib.error.HTTPError as err:
            response = err
        with response:
            self.assertEqual(response.status, code, route)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            if response.headers["Content-Type"].startswith("application/json"):
                return json.load(response)
            return response.read()

    def test_consent_host_and_private_queue(self):
        self.assertEqual(self.send("/road/book")["selfie"], self.studio.config())
        self.assertNotIn("selfie", self.send("/road/classic-book"))
        for headers in ({"Host": "outside.invalid"}, {"X-Forwarded-For": "127.0.0.1"}):
            self.assertNotIn("selfie", self.send("/road/book", headers=headers))
            self.send(ENDPOINT, self.data, code=404, headers=headers)
        self.send(ENDPOINT, self.data, code=403, headers={"Origin": "https://outside.invalid"})
        self.server.road_review = False
        self.send(ENDPOINT, self.data, code=404)
        self.server.road_review = True
        for changed in (
            {"answers": []},
            {"trip": "m06-0-M10"},
            {"consent": "old"},
            {"request_id": "../"},
            {"image": "data:image/png;base64,?"},
            {"image": 1},
            {"image": "data:image/png;base64,AA=="},
        ):
            self.send(ENDPOINT, {**self.data, **changed}, code=422)
        self.assertEqual(self.provider.calls, 0)
        self.assertEqual(self.provider.reservations, 0)

    def test_receipt_precedes_drawing_and_one_cast_survives_reprints(self):
        self.provider.resume.clear()
        ticket = self.send(ENDPOINT, self.data, code=202)
        self.assertEqual(set(ticket), {"id", "stage", "error", "seconds_left"})
        self.assertTrue(self.provider.started.wait(2))
        self.assertEqual(self.send(self.route)["stage"], "painting")
        self.send(self.route + "/r27-0-F11.png", code=202)
        self.send(self.route + "/zzz-0-F11.png", code=404)
        self.send(self.route + "/M11.webp", code=404)
        self.assertEqual(self.send(ENDPOINT, self.data, code=202)["id"], ticket["id"])
        self.send(ENDPOINT, {**self.data, "image": "data:image/png;base64,AA=="}, code=409)
        self.provider.resume.set()
        self.assertTrue(self.studio.tickets[self.slot].finished.wait(3))
        self.assertEqual(self.send(self.route)["stage"], "ready")
        self.assertIsNone(self.studio.tickets[self.slot].crop)
        for key in ("r27-0-F11", "r27-1-M7", "m06-0-M10"):
            png = self.send(self.route + "/" + key + ".png")
            meta = labeling.read_metadata(io.BytesIO(png))
            self.assertEqual(meta["AIGC_Provider"], "offline")
            combo = json.loads(meta["AIGC_Combination"])
            self.assertEqual((combo["portrait"], combo["trip"]), ("selfie", key))
            for hidden in ("answers", self.owner, ticket["id"], "base64", str(app.ROOT)):
                self.assertNotIn(hidden, str(meta))
            self.assertEqual(Image.open(io.BytesIO(png)).size, (1320, 1650))
        self.assertEqual(Image.open(io.BytesIO(self.send(self.route + "/F11.webp"))).format, "WEBP")
        self.assertEqual((self.provider.calls, self.provider.reservations), (1, 1))
        with app.connection() as db:
            for table in ("photos", "jobs"):
                self.assertEqual(db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0], 0)
        self.assertFalse(list(app.ROOT.glob("*.jpg")))
        self.assertFalse(list(app.ROOT.glob("*.png")))
        self.jar.clear()
        for suffix in ("", "/r27-0-F11.png", "/F11.webp"):
            self.send(self.route + suffix, code=404)
        self.send(self.route, method="DELETE", code=404)
        self.assertEqual(self.studio.status(self.slot)["stage"], "ready")

    def test_concurrent_receipts_and_queued_or_running_delete(self):
        self.provider.resume.clear()
        with ThreadPoolExecutor(2) as threads:
            receipts = list(threads.map(lambda _: self.studio.accept(self.owner, self.data), range(2)))
        self.assertEqual(receipts[0]["id"], receipts[1]["id"])
        self.assertTrue(self.provider.started.wait(1))
        second = self.send(ENDPOINT, {**self.data, "request_id": "2" * 32}, code=202)
        queued = self.studio.tickets[(self.owner, second["id"])]
        self.assertIsNotNone(queued.crop)
        self.send(ENDPOINT + "/" + second["id"], method="DELETE")
        self.assertIsNone(queued.crop)
        self.send(self.route, method="DELETE", headers={"Origin": "https://external.invalid"}, code=403)
        self.send(self.route, method="DELETE")
        self.provider.resume.set()
        self.studio.pool.submit(lambda: None).result(timeout=3)
        self.assertEqual(self.provider.calls, 1)
        self.send(self.route, code=404)
        self.send(ENDPOINT, self.data, code=404)
        self.assertTrue(all(t.cast is None and t.crop is None for t in self.studio.tickets.values()))

    def test_failure_never_uses_templates_and_expiry_frees_layers(self):
        self.provider.fail = True
        self.send(ENDPOINT, self.data, code=202)
        self.assertTrue(self.studio.tickets[self.slot].finished.wait(2))
        result = self.send(self.route + "/r27-0-F11.png", code=422)
        self.assertNotIn("diagnostics", str(result))
        self.assertEqual(self.send(self.route)["stage"], "failed")
        self.provider.fail = False
        second = self.send(ENDPOINT, {**self.data, "request_id": "2" * 32}, code=202)
        entry = self.studio.tickets[(self.owner, second["id"])]
        self.assertTrue(entry.finished.wait(3))
        self.assertIsNotNone(entry.cast)
        entry.expires = time.monotonic() - 1
        self.studio.sweep()
        self.assertIsNone(entry.cast)
        self.send(ENDPOINT + "/" + second["id"], code=404)
        self.send(ENDPOINT + "/" + second["id"] + "/F11.webp", code=404)


class CloudBudget(unittest.TestCase):
    def test_separate_quota_fails_closed_across_restarts(self):
        env = {"HIMA_ROAD_BUDGET_ID": "test", "HIMA_ROAD_BUDGET_FEN": "36", "HIMA_ROAD_UNIT_FEN": "18"}
        with tempfile.TemporaryDirectory() as tmp:
            for invalid in (
                {},
                {"HIMA_WEB_BUDGET_ID": "old"},
                {**env, "HIMA_ROAD_BUDGET_ID": "../"},
                {**env, "HIMA_ROAD_UNIT_FEN": "17"},
            ):
                with self.assertRaises(ValueError):
                    budget(Path(tmp), invalid)
            ledger, unit = budget(Path(tmp), env)
            ledger.reserve("task1", unit)
            again, _ = budget(Path(tmp), env)
            with self.assertRaises(ValueError):
                again.reserve("task1", unit)
            again.reserve("task2", unit)
            with self.assertRaises(ValueError):
                ledger.reserve("task3", unit)
            self.assertEqual(ledger.summary()["fen"], 36)
            with self.assertRaises(ValueError):
                budget(Path(tmp), {**env, "HIMA_ROAD_BUDGET_FEN": "54"})


@unittest.skipUnless(MODELS, "可选本机自拍模型未指定")
class LocalDrawing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.artist = TravelPortrait(MODELS)
        cls.book = album.studio(app.MANIFEST["generated_at"])
        cls.masks = personal.skin_masks(cls.book, cls.artist.segment)

    def test_isolated_face_detection_and_transparency(self):
        raw = fixture()
        req = self.artist.request(raw)
        with Image.open(io.BytesIO(req.photo_bytes)) as cropped:
            self.assertEqual(cropped.size, (512, 512))
            self.assertFalse(cropped.getexif())
        head = self.artist.generate(req)
        self.assertEqual(head.image.getchannel("A").getextrema(), (0, 255))
        self.assertEqual(head.image.getpixel((256, 256))[3], 255)
        a = Image.open(io.BytesIO(raw))
        for n in (0, 2):
            group = Image.new("RGB", (1720, 860), "white")
            for i in range(n):
                group.paste(a, (i * 860, 0))
            stream = io.BytesIO()
            group.save(stream, "JPEG")
            with self.assertRaisesRegex(ValueError, "没看清" if not n else "几张脸"):
                self.artist.request(stream.getvalue())

    def test_single_photo_provider_with_simulated_response(self):
        env = {
            "ARK_API_KEY": "offline-test-only",
            "HIMA_ROAD_BUDGET_ID": "simulated",
            "HIMA_ROAD_BUDGET_FEN": "18",
            "HIMA_ROAD_UNIT_FEN": "18",
        }
        sample = Image.new("RGBA", (1024, 1536))
        sample.paste(self.book.subject("F9")[0], (143, 230))
        stream = io.BytesIO()
        sample.save(stream, "PNG")
        response = {"data": [{"b64_json": base64.b64encode(stream.getvalue()).decode()}]}
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(os.environ, env, clear=True),
            patch("urllib.request.urlopen", return_value=io.BytesIO(json.dumps(response).encode())) as call,
        ):
            artist = CloudPortrait(MODELS, Path(tmp))
            req = artist.request(fixture())
            artist.reserve("1" * 32, req)
            head = artist.generate(req)
            self.assertEqual(head.model, MODEL)
            payload = json.loads(call.call_args.args[0].data)
            self.assertEqual(
                payload["image"], "data:image/png;base64," + base64.b64encode(req.photo_bytes).decode()
            )
            self.assertNotIn("answers", payload)
            self.assertNotIn("trip", payload)
            with self.assertRaises(ValueError):
                artist.generate(req)
            with self.assertRaises(ValueError):
                artist.reserve("1" * 32, req)
            call.assert_called_once()

    def test_all_selfie_combinations(self):
        layers = {}
        for cut, key in (("M", "M6"), ("F", "F9")):
            head = self.artist.generate(self.artist.request(fixture(key)))
            layers[cut] = personal.dress(self.book, head, self.masks)
            self.assertEqual(set(layers[cut].layers), set(self.book.looks))
        self.assertNotEqual(layers["M"].layers["M6"].tobytes(), layers["F"].layers["M6"].tobytes())
        self.assertEqual(len(album.CHOICES), 194)
        for key, (_, _, look) in album.CHOICES.items():
            with self.subTest(key=key):
                _, report = album.photograph(key, app.MANIFEST, cast=layers[look[0]])
                self.assertEqual(report["verdict"], "PASS")
                self.assertEqual(report["measurements"]["mismatched_pixels"], 0)
