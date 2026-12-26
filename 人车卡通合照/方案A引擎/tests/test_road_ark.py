"""第四期回归。默认禁用联网，使用仓库中的虚构人物和内存服务。"""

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
from types import SimpleNamespace
from unittest.mock import patch

import test_random_app as original
from PIL import Image

from app import road
from app.road import album, edition, films
from generation import travel_person as ark
from generation.contracts import RawGeneration, ValidationFailed
from generation.trial_budget import TrialBudget
from lookbook.traveller import Traveller, _tip

app = original.app
ROUTE = "/road/films"
GUIDE = road.ROOT / "itinerary_examples.json"
SAMPLE = road.ROOT / "examples" / "portrait-source.webp"
DETECTOR = os.getenv("HIMA_ROAD_DETECTOR")


def wait_for(test):
    until = time.monotonic() + 5
    while not test():
        if time.monotonic() > until:
            raise AssertionError("工作线程没有按预期完成")
        time.sleep(0.02)


def cutout(look):
    book = album.studio(app.MANIFEST["generated_at"])
    return book.subject(look)[0].copy()


def dummy_cast(layer, look, detector):
    return Traveller(look, layer, detector, {"before": "private-proportions"})


class Replay:
    unit = 25
    consent = "test-replay"
    detector = None

    def __init__(self):
        self.reservations = 0
        self.paintings = 0
        self.started = threading.Event()
        self.resume = threading.Event()
        self.resume.set()
        self.reject = False

    def reserve(self, op, photo, look):
        assert photo == b"one-person"
        self.reservations += 1
        if self.reservations > 3:
            raise ValueError("停用试画")
        return SimpleNamespace(look_id=look)

    def available(self):
        return 3 - self.reservations

    def draw(self, req):
        self.paintings += 1
        self.started.set()
        if not self.resume.wait(5) or self.reject:
            raise ValidationFailed("private-message")
        return cutout(req.look_id)


class LabTests(unittest.TestCase):
    def setUp(self):
        original.RandomAppTests.setUp(self)
        self.server.road_review = True
        self.painter = Replay()
        self.lab = self.server.films = films.Lab(app.MANIFEST, self.painter)
        self.headers = {"X-Road-Action": "studio", "Origin": self.base}
        self.form = {
            "request_id": "a" * 32,
            "consent": self.lab.version,
            "image": "data:image/jpeg;base64," + base64.b64encode(b"fake image").decode(),
        }
        self.request = {"request_id": "b" * 32, "consent": self.lab.version, "look": "F6"}
        self.key = (next(iter(self.jar)).value, self.form["request_id"])
        self.path = ROUTE + "/" + self.key[1]
        self.draw = self.path + "/draw"
        self.patches = [
            patch.object(ark, "crop", return_value=b"one-person"),
            patch.object(Traveller, "prepare", side_effect=dummy_cast),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        self.painter.resume.set()
        self.lab.close()
        for p in self.patches:
            p.stop()
        original.RandomAppTests.tearDown(self)

    def send(self, path, body=None, status=200, *, extra=None, method=None):
        headers = {"Content-Type": "application/json", **self.headers, **(extra or {})}
        req = urllib.request.Request(
            self.base + path,
            headers=headers,
            data=json.dumps(body).encode() if body is not None else None,
            method=method,
        )
        client = (
            urllib.request.build_opener(urllib.request.ProxyHandler({}))
            if "Cookie" in headers
            else self.http
        )
        try:
            r = client.open(req, timeout=6)
        except urllib.error.HTTPError as err:
            r = err
        with r:
            self.assertEqual(r.status, status, path)
            self.assertEqual(r.headers["Cache-Control"], "no-store")
            return json.load(r) if "application/json" in r.headers["Content-Type"] else r.read()

    def upload(self):
        value = self.send(ROUTE, self.form, 201)
        self.assertEqual(value["shots"], {})
        self.assertEqual(value["remaining"], 3)
        self.assertNotIn("fake image", str(value))
        self.assertEqual(self.painter.reservations, 0)

    def test_editorial_changes_do_not_change_matching_or_catalog(self):
        source = edition.album.ALBUM
        self.assertEqual(edition.BOOK["version"], edition.PLAN["version"])
        for field in ("questions", "locations", "actions", "outfits"):
            self.assertEqual(source[field], edition.BOOK[field])
        for code, item in edition.BOOK["profiles"].items():
            for field in ("name", "brand", "source", "keys", "focus", "signals", "scenes",
                          "tones", "preferred", "colors", "id"):
                self.assertEqual(item.get(field), source["profiles"][code].get(field))
            self.assertTrue(item["short"] and item["fact"] and item["source"].startswith("https://"))
        self.assertEqual(source["profiles"]["g09"]["title"], "旷野勘景师")

    def test_local_studio_isolated_and_rejects_unconfirmed_calls(self):
        for path in ("/api/config", "/api/tasks/a", "/road/films/a"):
            self.send(path, status=404)
        self.send("/api/tasks", {}, 404)
        self.send("/road/portraits", {}, 404)
        self.send("/road/preload", {}, 404)
        for header in ({"X-Road-Action": ""}, {"Origin": ""}, {"Origin": "https://outside.invalid"}):
            self.send(ROUTE, self.form, 403, extra=header)
        for header in ({"X-Forwarded-For": "127.0.0.1"}, {"X-Real-IP": "127.0.0.1"}):
            self.send("/road/studio-book", status=404, extra=header)
            self.send(ROUTE, self.form, 404, extra=header)
        for change in (
            {"consent": "old"},
            {"request_id": "ab"},
            {"answers": []},
            {"look": "F6"},
            {"image": 0},
            {"image": "data:image/jpeg;base64,?"},
        ):
            self.send(ROUTE, {**self.form, **change}, 422)
        self.assertIn(b"/road/studio.js", self.send("/road"))
        self.assertNotIn(b"/road/studio.js", self.send("/road?classic=1"))
        self.assertNotIn("examples", self.send("/road/studio-book"))
        self.assertEqual(set(self.send("/road/guide-book")["examples"]), set(edition.CHOICES))
        self.assertIn(b"/road/itinerary.js", self.send("/road/guide"))
        self.server.road_review = False
        self.send(ROUTE, self.form, 404)
        self.send("/road/studio-book", status=404)
        self.assertEqual(self.painter.paintings, 0)

    def test_submit_status_reload_change_scene_and_clear(self):
        self.upload()
        self.upload()
        self.send(ROUTE, {**self.form, "image": "data:image/jpeg;base64,YQ=="}, 409)
        self.send(self.path, status=404, extra={"Cookie": "hima_session=" + "4" * 64})
        for change in (
            {"consent": "outdated"},
            {"look": "F0"},
            {"request_id": "x"},
            {"answers": [1, 2, 3]},
            {"look": []},
            {"image": self.form["image"]},
        ):
            self.send(self.draw, {**self.request, **change}, 422)
        self.send(self.path + "/F6.webp", status=404)
        self.painter.resume.clear()
        self.send(self.draw, self.request, 202)
        self.assertTrue(self.painter.started.wait(3))
        self.send(self.draw, {**self.request, "look": "M8"}, 409)
        self.send(self.draw, {**self.request, "request_id": "c" * 32, "look": "F7"}, 409)
        with ThreadPoolExecutor(max_workers=6) as pool:
            rows = list(
                pool.map(
                    lambda i: self.lab.draw(self.key, {**self.request, "request_id": format(i, "032x")}),
                    range(16),
                )
            )
        self.assertEqual({item["remaining"] for item in rows}, {2})
        self.send(self.path + "/g09-B11-F6.png", status=202)
        self.painter.resume.set()
        wait_for(lambda: self.lab.busy == 0)
        self.assertEqual(self.send(self.path)["shots"]["F6"]["stage"], "ready")
        self.send(self.draw, {**self.request, "request_id": "d" * 32}, 202)
        self.assertEqual(Image.open(io.BytesIO(self.send(self.path + "/F6.webp"))).format, "WEBP")
        first = self.send(self.path + "/g09-B11-F6.png")
        self.assertNotEqual(first, self.send(self.path + "/g09-B22-F6.png"))
        self.assertEqual(first, self.send(self.path + "/g09-B11-F6.png"))
        self.send(self.path + "/g09-B19-F6.png", status=404)
        self.send(self.path + "/g09-B11-F6.png", status=404, extra={"Cookie": "hima_session=" + "a" * 64})
        poster = Image.open(io.BytesIO(first))
        self.assertEqual(poster.size, (1320, 1650))
        self.assertEqual(poster.info["AIGC_Model"], ark.MODEL)
        social = self.send(self.path + "/g09-B11-F6-social.png")
        self.assertEqual(social, self.send(self.path + "/g09-B11-F6-social.png"))
        square = Image.open(io.BytesIO(social))
        self.assertEqual(square.size, (1252, 1252))
        self.assertEqual(poster.crop((34, 138, 1286, 1077)).tobytes(), square.crop((0, 0, 1252, 939)).tobytes())
        for layout, image in [("journal", poster), ("social", square)]:
            stamp = json.loads(image.info["AIGC_Combination"])
            self.assertEqual(stamp["layout"], layout)
            self.assertEqual(stamp["portrait"], "selfie")
            self.assertEqual(stamp["trip"], "g09-B11-F6")
            self.assertEqual(stamp["title"], "旷野探路人")
            self.assertEqual(image.info["AIGC_Preview"], "1")
            self.assertIn("AIGC", image.info)
            self.assertNotIn("fit", stamp["blocking"])
        for suffix in ("-social-social", "-square", "-../"):
            self.send(self.path + "/g09-B11-F6" + suffix + ".png", status=404)
        self.assertNotIn("private-proportions", str(poster.info))
        self.assertNotIn("one-person", str(poster.info))
        self.assertEqual(self.painter.paintings, 1)
        self.assertEqual(self.painter.reservations, 1)
        self.send(self.path, method="DELETE", status=403, extra={"X-Road-Action": ""})
        refs = self.lab.films[self.key]
        self.send(self.path, method="DELETE")
        self.assertFalse(refs.shots or refs.photo or refs.digest or refs.prints)
        self.send(self.path, status=404)

    def test_cancel_while_checking_photo_prevents_late_receipt(self):
        started, resume = threading.Event(), threading.Event()

        def cropped(*_):
            started.set()
            resume.wait(4)
            return b"cancelled-crop"

        with patch.object(ark, "crop", side_effect=cropped), ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(self.lab.stage, self.key[0], self.form)
            self.assertTrue(started.wait(3))
            try:
                self.send(self.path, method="DELETE")
                self.send(self.path, status=404)
            finally:
                resume.set()
            with self.assertRaises(films.Failure) as cancelled:
                pending.result(timeout=3)
            self.assertEqual(cancelled.exception.status, 404)
        self.assertFalse(self.lab.films or self.lab.checking)
        self.assertEqual(self.painter.reservations, 0)
        self.upload()

    def test_failed_operation_is_never_automatically_retried(self):
        self.painter.reject = True
        self.upload()
        with self.assertLogs("app.road.films", level="WARNING"):
            self.send(self.draw, self.request, 202)
            wait_for(lambda: self.lab.busy == 0)
        failed = self.send(self.draw, self.request, 202)
        self.assertEqual(failed["shots"]["F6"]["stage"], "failed")
        self.assertNotIn("private-message", str(failed))
        self.assertEqual(self.painter.paintings, 1)
        self.painter.reject = False
        self.send(self.draw, {**self.request, "request_id": "c" * 32}, 202)
        wait_for(lambda: self.lab.busy == 0)
        self.send(self.draw, {**self.request, "request_id": "d" * 32, "look": "M10"}, 202)
        wait_for(lambda: self.lab.busy == 0)
        self.assertEqual(self.send(self.path)["remaining"], 0)
        self.send(self.draw, {**self.request, "request_id": "e" * 32, "look": "F10"}, 429)
        self.send(self.draw, {**self.request, "request_id": "f" * 32}, 202)
        self.assertEqual(self.painter.paintings, 3)

    def test_removal_during_request_does_not_restore_or_overwrite_a_new_film(self):
        self.upload()
        self.painter.resume.clear()
        self.send(self.draw, self.request, 202)
        self.assertTrue(self.painter.started.wait(3))
        self.send(self.path, method="DELETE")
        self.send(ROUTE, self.form, 201)
        self.painter.resume.set()
        wait_for(lambda: self.lab.busy == 0)
        self.assertEqual(self.send(self.path)["shots"], {})
        self.lab.films[self.key].expires = time.monotonic() + 100
        self.send(self.draw, self.request, 429)
        self.lab.films[self.key].expires = 0
        self.lab.sweep()
        self.send(self.path, status=404)
        self.assertEqual(self.painter.reservations, 1)


class ArkContract(unittest.TestCase):
    def test_no_new_ledger_by_accident_and_single_shared_limit(self):
        with tempfile.TemporaryDirectory() as root:
            d = Path(root) / "trial"

            def open_cap():
                return TrialBudget(d, max_fen=100, max_calls=4, initialize=False)

            with self.assertRaises(ValueError):
                open_cap()
            self.assertFalse(d.exists())
            d.mkdir()
            (d / "trial_budget.sqlite3").touch()
            with self.assertRaises(ValueError):
                open_cap()
            t = TrialBudget(d, max_fen=100, max_calls=4)
            t.reserve("case", 25)
            with self.assertRaises(ValueError):
                open_cap().reserve("case", 25)
            with self.assertRaises(ValueError):
                TrialBudget(d, max_fen=200, max_calls=8, initialize=False)

            def run(i):
                try:
                    open_cap().reserve(str(i), 25)
                    return 1
                except ValueError:
                    return 0

            with ThreadPoolExecutor(max_workers=8) as pool:
                self.assertEqual(sum(pool.map(run, range(14))), 3)
            self.assertEqual(open_cap().summary()["fen"], 100)
            (d / "trial_budget.sqlite3").unlink()
            with self.assertRaises(ValueError):
                t.reserve("more", 25)
            with self.assertRaises(ValueError):
                open_cap()

    @unittest.skipUnless(DETECTOR, "可指定 HIMA_ROAD_DETECTOR 复核小型模型依赖")
    def test_setup_requires_only_detector_not_local_head_model(self):
        from generation import prepare_selfie

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            detector = root / "yunet.onnx"
            detector.write_bytes(Path(DETECTOR).read_bytes())
            with patch.object(prepare_selfie, "urlopen", side_effect=AssertionError("禁止联网")):
                prepare_selfie.install(root, face_only=True)
            self.assertEqual(list(root.iterdir()), [detector])

    def test_studio_assets_and_catalog_are_in_sync(self):
        self.assertEqual(len(edition.CHOICES), 1540)
        self.assertEqual(set(edition.CHOICES), json.loads(GUIDE.read_text()).keys())
        self.assertEqual(set(ark.travel_tone.AREAS["areas"]), set(edition.PLAN["spots"]))
        for look in edition.PLAN["spots"]:
            prompt, ref, _ = ark.wardrobe(look)
            self.assertEqual(ref.role, "style_pose")
            self.assertIn("单人全身像", prompt)
            plate = Image.open(io.BytesIO(base64.b64decode(ref.data_url.split(",")[1])))
            self.assertEqual(plate.size, (768, 1152))
            self.assertNotIn("base64", prompt)

    def test_do_not_deliver_opaque_clipped_or_too_small(self):
        for bad in [
            Image.new("RGB", (1024, 1536)),
            Image.new("RGBA", (256, 256)),
            Image.new("RGBA", (1024, 1536), "white"),
            Image.new("RGBA", (1024, 1536)),
        ]:
            with self.assertRaises(ValidationFailed):
                ark.normalized(bad, "F6")
        cut = Image.new("RGBA", (1024, 1536))
        cut.paste((0, 0, 0, 255), (0, 10, 440, 1330))
        with self.assertRaises(ValidationFailed):
            ark.normalized(cut, "M7")
        with self.assertRaises(ValueError):
            _tip(cut)
        small = Image.new("RGBA", (1024, 1536))
        small.paste((0, 0, 0, 255), (100, 405, 784, 1090))
        with self.assertRaises(ValidationFailed):
            ark.normalized(small, "F6")
        self.assertEqual(ark.normalized(small, "M10").size, (684, 685))

    @unittest.skipUnless(DETECTOR, "可指定 HIMA_ROAD_DETECTOR 离线校验真人脸检测和双图协议")
    @patch.dict(os.environ, {"ARK_API_KEY": "offline-placeholder"})
    def test_offline_real_detector_and_payload_no_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = TrialBudget(Path(tmp), max_fen=50, max_calls=2)
            with self.assertRaises(ValueError):
                ark.Atelier(DETECTOR, tmp, max_fen=2001, unit=25)
            atelier = ark.Atelier(DETECTOR, tmp, max_fen=50, unit=25)
            sample = SAMPLE.read_bytes()
            photo = ark.crop(sample, DETECTOR)
            self.assertNotEqual(photo, sample)
            self.assertFalse(Image.open(io.BytesIO(photo)).getexif())
            orig = Image.open(SAMPLE).convert("RGB")
            pair = Image.new("RGB", (orig.width * 2 + 20, orig.height))
            pair.paste(orig)
            pair.paste(orig, (orig.width + 20, 0))
            for bad in (pair, Image.new("RGB", (500, 500), "white")):
                with self.assertRaises(ValueError):
                    ark.crop(ark.png(bad), DETECTOR)
            req = atelier.reserve("offline1", photo, "F6")
            body = atelier.provider._payload(req)
            self.assertEqual(ledger.summary()["calls"], 1)
            self.assertEqual(body["size"], "1024x1536")
            self.assertEqual(body["model"], ark.MODEL)
            self.assertEqual(body["background"], "transparent")
            self.assertEqual(body["response_format"], "b64_json")
            self.assertEqual(body["output_format"], "png")
            self.assertEqual([r.role for r in req.references], ["identity", "style_pose"])
            self.assertEqual(len(body["image"]), 2)
            self.assertEqual(base64.b64decode(body["image"][0].split(",")[1]), photo)
            self.assertNotIn("answers", body)
            layer = Image.new("RGBA", (1024, 1536))
            person = cutout("F6")
            person.thumbnail((800, 1280))
            layer.paste(person.resize((560, 1120)), (200, 200))
            params = {"alpha_source": "provider", "usage": {"input_images": 2, "generated_images": 1}}
            with patch.object(
                atelier.provider,
                "generate",
                return_value=RawGeneration(layer, ark.PROVIDER, ark.MODEL, 10, parameters=params),
            ) as mock:
                self.assertIsInstance(atelier.draw(req), Image.Image)
                with self.assertRaises(ValueError):
                    atelier.draw(req)
                mock.assert_called_once()
                req2 = atelier.reserve("offline2", photo, "F6")
                params["usage"]["generated_images"] = 2
                with self.assertRaises(ValidationFailed):
                    atelier.draw(req2)
                with self.assertRaises(ValueError):
                    atelier.reserve("offline3", photo, "M7")
                self.assertEqual(mock.call_count, 2)
            self.assertEqual(atelier.available(), 0)


if __name__ == "__main__":
    unittest.main()
