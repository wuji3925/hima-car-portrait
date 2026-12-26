"""旅行自拍入口。默认只用内存替身。指定 HIMA_TEST_PORTRAIT_MODELS 后也运行本机模型。"""

import base64
import hashlib
import io
import json
import os
import socket
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import test_random_app as original
from PIL import Image, ImageDraw

import labeling
from app.road import album, portraits
from generation import prepare_selfie, travel_paint
from generation.contracts import GenerationRequest, RawGeneration
from generation.travel_portrait import TravelPortrait
from generation.travel_seedream import MODEL, CloudPortrait, budget
from lookbook import personal, retouch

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

    def generate(self, req, *, progress=None):
        self.calls += 1
        if progress:
            progress(2, 10)
        self.started.set()
        if not self.resume.wait(7) or self.fail:
            raise RuntimeError("do not expose diagnostics")
        head = Image.new("RGBA", (512, 512))
        ImageDraw.Draw(head).ellipse((115, 95, 397, 380), fill="#ffbe90")
        return RawGeneration(
            head,
            self.name,
            self.version,
            25,
            parameters={"eyes": [256, 251], "chin": 380},
        )


class SelfieHTTP(unittest.TestCase):
    def setUp(self):
        original.RandomAppTests.setUp(self)
        self.server.road_review = True
        self.provider = DummyPortrait()
        self.studio = self.server.portraits = portraits.Studio(
            app.MANIFEST, self.provider
        )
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
        self.send(
            ENDPOINT, self.data, code=403, headers={"Origin": "https://outside.invalid"}
        )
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

    def test_preload_never_takes_a_photo_reserves_or_issues_a_ticket(self):
        self.send("/road/preload", {}, code=404)
        began = threading.Event()
        finish = threading.Event()
        loads = []

        def warm():
            loads.append(True)
            began.set()
            finish.wait(5)

        self.provider.local_painter = SimpleNamespace(warm=warm)
        try:
            self.send("/road/preload", self.data, code=422)
            self.send(
                "/road/preload",
                {},
                headers={"Origin": "https://elsewhere.invalid"},
                code=403,
            )
            self.send(
                "/road/preload", {}, headers={"Host": "elsewhere.invalid"}, code=404
            )
            self.assertFalse(loads)
            self.assertEqual(
                self.send("/road/preload", {}, code=202), {"accepted": True}
            )
            self.assertTrue(began.wait(2))
            self.send("/road/preload", {}, code=202)
            self.assertEqual(self.provider.calls, 0)
            self.assertEqual(self.provider.reservations, 0)
            self.assertEqual(self.studio.tickets, {})
        finally:
            finish.set()
        self.studio.warming.result(timeout=3)
        self.assertEqual(len(loads), 1)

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
        self.send(
            ENDPOINT, {**self.data, "image": "data:image/png;base64,AA=="}, code=409
        )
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
            for hidden in (
                "answers",
                self.owner,
                ticket["id"],
                "base64",
                str(app.ROOT),
            ):
                self.assertNotIn(hidden, str(meta))
            self.assertEqual(Image.open(io.BytesIO(png)).size, (1320, 1650))
        self.assertEqual(
            Image.open(io.BytesIO(self.send(self.route + "/F11.webp"))).format, "WEBP"
        )
        self.assertEqual((self.provider.calls, self.provider.reservations), (1, 1))
        with app.connection() as db:
            for table in ("photos", "jobs"):
                self.assertEqual(
                    db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0], 0
                )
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
            receipts = list(
                threads.map(
                    lambda _: self.studio.accept(self.owner, self.data), range(2)
                )
            )
        self.assertEqual(receipts[0]["id"], receipts[1]["id"])
        self.assertTrue(self.provider.started.wait(1))
        second = self.send(ENDPOINT, {**self.data, "request_id": "2" * 32}, code=202)
        queued = self.studio.tickets[(self.owner, second["id"])]
        self.assertIsNotNone(queued.crop)
        self.send(ENDPOINT + "/" + second["id"], method="DELETE")
        self.assertIsNone(queued.crop)
        self.send(
            self.route,
            method="DELETE",
            headers={"Origin": "https://external.invalid"},
            code=403,
        )
        self.send(self.route, method="DELETE")
        self.provider.resume.set()
        self.studio.pool.submit(lambda: None).result(timeout=3)
        self.assertEqual(self.provider.calls, 1)
        self.send(self.route, code=404)
        self.send(ENDPOINT, self.data, code=404)
        self.assertTrue(
            all(t.cast is None and t.crop is None for t in self.studio.tickets.values())
        )

    def test_first_reveal_precedes_unrelated_outfits_and_delete_stops_work(self):
        # 在第一遍还没画完时交卷，F11 应排在母版的第一个 F6 之前。
        self.provider.local_painter = SimpleNamespace(finish=lambda frame: frame)
        self.provider.resume.clear()
        recorded, blocked, release = [], threading.Event(), threading.Event()

        def finish(book, key, layer, render):
            recorded.append(key)
            if len(recorded) == 2:
                blocked.set()
                release.wait(6)
            return layer

        with patch.object(retouch, "finish", side_effect=finish):
            try:
                self.send(ENDPOINT, self.data, code=202)
                self.assertTrue(self.provider.started.wait(1))
                entry = self.studio.tickets[self.slot]
                self.assertEqual(self.send(self.route)["steps"], [2, 10])
                self.send(self.route + "/r27-0-F11.png", code=202)
                self.assertEqual(entry.focus, "F11")
                self.provider.resume.set()
                self.assertTrue(blocked.wait(3))
                self.assertEqual(recorded[0], "F11")
                self.assertNotIn("F11", entry.pending)
                self.assertEqual(len(entry.pending), 11)
                self.assertEqual(self.send(self.route)["stage"], "finishing")
                self.assertNotIn("steps", self.send(self.route))
                with Image.open(
                    io.BytesIO(self.send(self.route + "/r27-0-F11.png"))
                ) as poster:
                    self.assertEqual(poster.size, (1320, 1650))
                self.assertFalse(entry.finished.is_set())
                self.send(self.route, method="DELETE")
                self.assertTrue(entry.finished.is_set())
            finally:
                self.provider.resume.set()
                release.set()
                self.studio.pool.submit(lambda: None).result(timeout=3)
        self.assertEqual(len(recorded), 2)
        self.assertIsNone(entry.cast)
        self.assertFalse(entry.pending or entry.waiting)
        self.send(self.route + "/r27-0-F11.png", code=404)

    def test_optional_finishing_error_keeps_only_the_painted_layer(self):
        self.provider.local_painter = SimpleNamespace(finish=lambda frame: frame)
        painted = {}

        def finish(book, key, layer, render):
            if key == "F11":
                painted[key] = layer
                raise ValueError("test")
            return layer

        with (
            self.assertLogs(portraits.LOG, level="WARNING"),
            patch.object(retouch, "finish", side_effect=finish),
        ):
            self.send(ENDPOINT, self.data, code=202)
            entry = self.studio.tickets[self.slot]
            self.assertTrue(entry.finished.wait(3))
        self.assertEqual(entry.stage, "ready")
        self.assertIs(entry.cast.layers["F11"], painted["F11"])
        self.assertEqual(self.provider.calls, 1)
        self.assertEqual(self.provider.reservations, 1)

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


class LocalArtChecks(unittest.TestCase):
    def test_model_install_is_atomic_and_reuses_verified_files(self):
        name, payload = Path("edge/test.safetensors"), b"fixed version"
        item = name, "unused", len(payload), hashlib.sha256(payload).hexdigest()
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(prepare_selfie, "resources", return_value=[item]),
        ):
            root = Path(tmp)
            target = root / name
            target.parent.mkdir()
            target.write_bytes(b"previous")
            for bad in (payload[:-1], payload + b"x", b"x" * len(payload)):
                with (
                    patch.object(
                        prepare_selfie, "urlopen", return_value=io.BytesIO(bad)
                    ),
                    self.assertRaises(ValueError),
                ):
                    prepare_selfie.install_paint(root)
                self.assertEqual(target.read_bytes(), b"previous")
                self.assertEqual(list(target.parent.iterdir()), [target])
            with patch.object(
                prepare_selfie, "urlopen", return_value=io.BytesIO(payload)
            ) as download:
                prepare_selfie.install_paint(root)
                prepare_selfie.install_paint(root)
                download.assert_called_once()
            self.assertEqual(target.read_bytes(), payload)
            with self.assertRaisesRegex(ValueError, "绘图资源缺失"):
                travel_paint.Painter(root)

    def test_finish_preserves_alpha_hands_and_lower_body(self):
        provider = DummyPortrait()
        book = album.studio(app.MANIFEST["generated_at"])
        masks = personal.skin_masks(book, provider.segment)
        cast = personal.dress(book, provider.generate(None), masks)
        for key in ("F6", "F10", "F11", "M7", "M10"):
            with self.subTest(key=key):
                layer = cast.layers[key]
                before = np.array(layer)
                result = retouch.finish(
                    book,
                    key,
                    layer,
                    lambda frame: frame.point(lambda p: min(255, p + 30)),
                )
                after = np.asarray(result)
                np.testing.assert_array_equal(np.asarray(layer), before)
                np.testing.assert_array_equal(after[:, :, 3], before[:, :, 3])
                self.assertTrue((after != before).any())
                spec = personal.fittings()[key]
                _, hand, scale = personal.uniform(book, key)
                below = round((spec["chin"][1] + spec["height"] * 0.24) * scale)
                np.testing.assert_array_equal(after[below:], before[below:])
                if hand is not None:
                    lock = np.pad(
                        np.asarray(hand)[:, :, 3] == 255,
                        ((0, 0), (personal.PADDING,) * 2),
                    )
                    self.assertTrue(lock.any())
                    np.testing.assert_array_equal(after[lock], before[lock])


class CloudBudget(unittest.TestCase):
    def test_separate_quota_fails_closed_across_restarts(self):
        env = {
            "HIMA_ROAD_BUDGET_ID": "test",
            "HIMA_ROAD_BUDGET_FEN": "36",
            "HIMA_ROAD_UNIT_FEN": "18",
        }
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
        steps = []
        head = self.artist.generate(
            req, progress=lambda done, total: steps.append((done, total))
        )
        self.assertGreater(len(steps), 1)
        self.assertEqual(steps, [(i + 1, len(steps)) for i in range(len(steps))])
        self.assertEqual(head.model, travel_paint.MODEL)
        self.assertNotEqual(
            head.image.convert("RGB").tobytes(),
            Image.open(io.BytesIO(req.photo_bytes)).tobytes(),
        )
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

    def test_local_studio_finishes_all_outfits_offline(self):
        """拿选照界面里的虚构照片走完真实队列，连同第二遍绘制一起验。"""
        self.artist.prepare_painter()
        studio = portraits.Studio(app.MANIFEST, self.artist)
        photo = (
            Path(__file__).resolve().parents[1] / "app/road/examples/original.webp"
        ).read_bytes()
        key = "a" * 32
        slot = ("synthetic", key)
        data = {
            "consent": studio.config()["consent"],
            "image": "data:image/webp;base64," + base64.b64encode(photo).decode(),
            "request_id": key,
        }
        try:
            with (
                patch.object(
                    socket.socket, "connect", side_effect=AssertionError("network")
                ) as network,
                patch.object(retouch, "finish", wraps=retouch.finish) as finish,
                self.assertNoLogs(portraits.LOG, level="WARNING"),
            ):
                studio.warm()
                studio.accept(slot[0], data)
                entry = studio.tickets[slot]
                self.assertTrue(entry.finished.wait(300))
                self.assertEqual(entry.stage, "ready")
                self.assertEqual(finish.call_count, len(self.book.looks))
                self.assertEqual(
                    {c.args[1] for c in finish.call_args_list}, set(self.book.looks)
                )
                self.assertEqual(entry.cast.model, travel_paint.MODEL)
                self.assertIsNone(entry.crop)
                png = studio.poster(slot, "g09-1-F6")
                meta = labeling.read_metadata(io.BytesIO(png))
                self.assertEqual(meta["AIGC_Model"], travel_paint.MODEL)
                self.assertNotIn(key, str(meta))
                network.assert_not_called()
                studio.remove(slot)
                self.assertIsNone(entry.cast)
        finally:
            studio.close()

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
        response = {
            "data": [{"b64_json": base64.b64encode(stream.getvalue()).decode()}]
        }
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(os.environ, env, clear=True),
            patch(
                "urllib.request.urlopen",
                return_value=io.BytesIO(json.dumps(response).encode()),
            ) as call,
        ):
            artist = CloudPortrait(MODELS, Path(tmp))
            req = artist.request(fixture())
            artist.reserve("1" * 32, req)
            head = artist.generate(req)
            self.assertEqual(head.model, MODEL)
            payload = json.loads(call.call_args.args[0].data)
            self.assertEqual(
                payload["image"],
                "data:image/png;base64," + base64.b64encode(req.photo_bytes).decode(),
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
        self.assertNotEqual(
            layers["M"].layers["M6"].tobytes(), layers["F"].layers["M6"].tobytes()
        )
        self.assertEqual(len(album.CHOICES), 194)
        for key, (_, _, look) in album.CHOICES.items():
            with self.subTest(key=key):
                _, report = album.photograph(key, app.MANIFEST, cast=layers[look[0]])
                self.assertEqual(report["verdict"], "PASS")
                self.assertEqual(report["measurements"]["mismatched_pixels"], 0)
