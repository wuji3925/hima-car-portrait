"""旅行人格的源索引、私有任务、模板海报与真实合成路径。禁止依赖真人和远端。"""
import base64
import copy
import io
import json
import time
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

from PIL import Image

import build_manifest as mf
import labeling
from app import road
from generation import person
import test_random_app as original

app = original.app


class CatalogTests(unittest.TestCase):
    def test_all_templates_and_sources(self):
        manifest = mf.load_or_build()
        entries = road.BOOK["profiles"]
        titles, colors, backgrounds, looks, choices = set(), set(), set(), set(), set()
        for code, entry in entries.items():
            titles.add(entry["title"])
            self.assertEqual(len(set(entry["pair"])), 4)
            for i in (0, 1):
                for idx, look in enumerate(entry["pair"]):
                    choice = road.choice_for(f"{code}-{i}-{look}", manifest)
                    colors.add((choice["model"], choice["color"]))
                    backgrounds.add(choice["background"])
                    looks.add(look)
                    choices.add(choice["road"])
                    self.assertEqual(choice["gender"], "男女"[idx % 2])
                    fit = manifest["looks"][look]["适配"][choice["model"]]
                    self.assertTrue((mf.LOOKS / fit["预览"]).is_file())
        self.assertEqual((len(titles), len(colors), len(choices)), (12, 7, 96))
        self.assertEqual(backgrounds, set(manifest["backgrounds"]))
        self.assertEqual(looks, set(person.specs()["looks"]))
        self.assertEqual(set(road.BOOK["outfits"]), looks)
        for q in road.BOOK["questions"]:
            self.assertIn(q["scene"], backgrounds)

    def test_invalid_or_unavailable_never_random(self):
        manifest = mf.load_or_build()
        for key in [None, [], "", "csi-1-M5", "wsi-1-M3", "wsi-0-..", "wsi-2-M5"]:
            with self.assertRaises(ValueError):
                road.choice_for(key, manifest)
        bad = copy.deepcopy(manifest)
        bad["vehicles"]["maextro-v680"]["variants"]["凌云墨白"]["accepted"] = False
        with self.assertRaises(ValueError):
            road.choice_for("cpi-0-M1", bad)
        del manifest["looks"]["M1"]["适配"]["maextro-v680"]
        with self.assertRaises(ValueError):
            road.choice_for("cpi-0-M1", manifest)

    def test_legacy_random_excludes_road_fits(self):
        with patch.object(app.secrets, "choice", side_effect=lambda pool: pool[0]):
            for gender in ("男", "女"):
                self.assertNotEqual(app.choose(gender)["model"], "maextro-v680")


class RoadFlowTests(unittest.TestCase):
    setUp = original.RandomAppTests.setUp
    tearDown = original.RandomAppTests.tearDown

    def post(self, route, data):
        request = urllib.request.Request(self.base + route, data=json.dumps(data).encode(),
                                         headers={"Content-Type": "application/json"})
        with self.http.open(request) as response:
            return json.load(response)

    def rejects(self, route, data, code=422):
        with self.assertRaises(urllib.error.HTTPError) as err:
            self.post(route, data)
        self.assertEqual(err.exception.code, code)

    @patch.object(app, "road_online", return_value=False)
    def test_templates_without_photo_or_job(self, _):
        with self.http.open(self.base + "/road/book") as resp:
            self.assertIsNone(json.load(resp)["consent"])
        with self.http.open(self.base + "/road/sample/aso-1-F2.png") as resp:
            card = Image.open(resp)
            self.assertEqual(card.size, (1320, 1650))
            combo = json.loads(card.info["AIGC_Combination"])
            self.assertEqual(combo["trip"], "aso-1-F2")
            self.assertEqual(combo["portrait"], "template")
        with app.connection() as db:
            for table in ("photos", "jobs"):
                self.assertEqual(db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0], 0)

    @patch.object(app, "road_online", return_value=False)
    def test_consent_photo_and_ownership(self, _):
        img = io.BytesIO()
        Image.new("RGB", (500, 500), "white").save(img, "JPEG")
        blob = "data:image/jpeg;base64," + base64.b64encode(img.getvalue()).decode()
        body = {"image": blob, "consent": road.CONSENT}
        self.rejects("/road/photos", {"image": blob})
        self.rejects("/road/photos", body, 503)
        with patch.object(app, "road_online", return_value=True):
            self.rejects("/road/photos", body)
            with patch.object(app.hp, "detect_face", return_value=(170, 160, 150, 150)):
                pid = self.post("/road/photos", body)["photo_id"]
            with Image.open(app.ROOT / (pid+".jpg")) as photo:
                self.assertLess(photo.width, 500)
            request = dict(request_id="3"*32, trip="csi-0-F1", photo_id=pid, consent=road.CONSENT)
            self.rejects("/api/tasks", {**request, "gender": "男"})
            self.rejects("/road/tasks", {**request, "answers": []})
            self.rejects("/road/tasks", {**request, "consent": "old"})
            self.rejects("/road/tasks", {**request, "trip": "csi-0-F2"})
            self.jar.clear()
            self.rejects("/road/tasks", request)

    @patch.dict("os.environ", COMFYUI_BASE_URL="http://127.0.0.1:1")
    def test_idempotent_portrait_to_private_png(self):
        pid = "road-"+"3"*32
        owner = next(iter(self.jar)).value
        (app.ROOT / (pid+".jpg")).write_bytes(b"offline-fixture")
        with app.connection() as db:
            db.execute("INSERT INTO photos VALUES (?,?,?)", (pid, owner, time.time()))
        request = dict(request_id="d"*32, trip="cpi-0-M3", photo_id=pid, consent=road.CONSENT)
        with patch.object(app, "road_online", return_value=True):
            tid = self.post("/road/tasks", request)["task_id"]
            self.assertEqual(self.post("/road/tasks", request)["task_id"], tid)
            self.rejects("/road/tasks", {**request, "trip":"cpi-1-M3"})
        with app.connection() as db:
            job = dict(db.execute("SELECT * FROM jobs WHERE id=?", (tid,)).fetchone())
        self.assertNotIn("answers", job["choice"])
        def offline(photo, look, manifest, folder, checkpoint):
            self.assertEqual(look, "M3")
            person.template(manifest, look).save(folder / "person.png")
            (folder / "remote.json").write_text(json.dumps({"model":"fixture","prompt_hash":"test"}))
            return folder / "person.png", {}
        with patch.object(person, "generate", side_effect=offline) as mocked:
            app.run_job(job)
            mocked.assert_called_once()
        with self.http.open(self.base + "/api/tasks/" + tid) as response:
            task = json.load(response)
        self.assertEqual((task["stage"], task["trip"]), ("done", request["trip"]))
        with self.http.open(self.base + task["result_url"]) as resp:
            meta = labeling.read_metadata(io.BytesIO(resp.read()))
        self.assertEqual(meta["AIGC_Model"], "fixture")
        self.assertNotIn(str(app.ROOT), json.dumps(meta))
        self.assertEqual(json.loads(meta["AIGC_Combination"])["portrait"], "full_person")
        report = json.loads((app.ROOT / tid / "qa.json").read_text())
        self.assertEqual(report["measurements"]["mismatched_pixels"], 0)
        self.jar.clear()
        with self.assertRaises(urllib.error.HTTPError) as err:
            self.http.open(self.base + task["result_url"])
        self.assertEqual(err.exception.code, 404)
