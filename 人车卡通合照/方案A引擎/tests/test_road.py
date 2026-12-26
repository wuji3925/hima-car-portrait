"""旅行人格的源索引、私有任务、模板海报与真实合成路径。禁止依赖真人和远端。"""
import base64
import copy
from collections import Counter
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
import compose
from app import road
from app.road import album
from generation import person
import test_random_app as original

app = original.app


class CatalogTests(unittest.TestCase):
    def test_all_templates_and_sources(self):
        manifest = mf.load_or_build()
        entries = road.BOOK["profiles"]
        titles, colors, backgrounds, looks, choices = set(), set(), set(), set(), set()
        self.assertEqual({p["id"] for p in entries.values()}, set(manifest["vehicles"]))
        self.assertEqual(Counter(p["brand"] for p in entries.values()),
                         {"问界": 6, "智界": 5, "尚界": 3, "享界": 4, "尊界": 4})
        self.assertEqual(set(road.released_profiles(manifest)), {"g09", "v68", "s8d"})
        counts = Counter()
        for code, entry in entries.items():
            titles.add(entry["title"])
            self.assertEqual(len(set(entry["pair"])), 4)
            for i in (0, 1):
                for idx, look in enumerate(entry["pair"]):
                    key = f"{code}-{i}-{look}"
                    choice = road.choice_for(key, manifest, sample=True, proof=True)
                    counts[choice["edition"]] += 1
                    if choice["edition"] == "released":
                        self.assertEqual(choice, road.choice_for(key, manifest))
                    else:
                        self.assertEqual(road.choice_for(key, manifest, sample=True)["edition"], "scene")
                        with self.assertRaises(ValueError):
                            road.choice_for(key, manifest, proof=True)
                    colors.add((choice["model"], choice["color"]))
                    backgrounds.add(choice["background"])
                    looks.add(look)
                    choices.add(choice["road"])
                    self.assertEqual(choice["gender"], "男女"[idx % 2])
                    fit = manifest["looks"][look]["适配"][choice["model"]]
                    self.assertTrue((mf.LOOKS / fit["预览"]).is_file())
        self.assertEqual((len(titles), len(colors), len(choices)), (22, 42, 176))
        self.assertEqual(counts, {"released": 24, "proof": 152})
        self.assertEqual(backgrounds, set(manifest["backgrounds"]))
        self.assertEqual(looks, set(person.specs()["looks"]))
        self.assertEqual(set(road.BOOK["outfits"]), looks)
        for q in road.BOOK["questions"]:
            self.assertIn(q["scene"], backgrounds)

    def test_issue_only_uses_registered_locations_and_actions(self):
        manifest = mf.load_or_build()
        book = album.ALBUM
        source = album.catalog.read_index()
        self.assertEqual(source["scope"], "preview-only")
        self.assertEqual(set(book["locations"]), set(source["scenes"]))
        self.assertEqual(set(book["outfits"]), set(source["looks"]))
        self.assertEqual(set(book["profiles"]), set(road.BOOK["profiles"]))
        self.assertEqual(len(album.CHOICES), 194)
        self.assertIn(book["cover"], album.CHOICES)
        self.assertIsNone(book["consent"])
        self.assertEqual(book["released"], [])
        self.assertTrue(book["proof"])
        self.assertEqual(len(album.cues()), 25)
        spots, poses, quotes = set(), set(), set()
        for key, (code, frame, look) in album.CHOICES.items():
            profile = book["profiles"][code]
            self.assertEqual(profile["id"], road.BOOK["profiles"][code]["id"])
            colors = manifest["vehicles"][profile["id"]]["variants"]
            self.assertIn(profile["colors"][frame], colors)
            scene = profile["scenes"][frame]
            origin = source["scenes"][scene]
            self.assertIn(look, [origin["hero"]["look"], *origin["also"]])
            self.assertEqual(book["actions"][look], source["looks"][look]["action"])
            spots.add(scene)
            poses.add(look)
            quotes.add(profile["quotes"][frame])
            with self.assertRaises(ValueError):
                road.choice_for(key, manifest, sample=True, proof=True)
        self.assertEqual((len(spots), len(poses), len(quotes)), (12, 12, 44))
        for key in ["r27-0-F7", "m06-0-M11", "g09-2-F6", "g09-0-../", "m06-1-F4"]:
            with self.assertRaises(ValueError):
                album.photograph(key, manifest)

    def test_issue_finger_panel_ground_and_locked_pixels(self):
        manifest = mf.load_or_build()
        # 检查所有开门车型和两类倚车，并覆盖低位蹲拍、迈步、捧雪与回眸。
        opening = {k for k, (_, _, look) in album.CHOICES.items() if look == "F11"}
        self.assertEqual(len(opening), 4)
        for key in sorted(opening | {"m06-0-M10", "s8d-1-M11", "z7t-1-M9",
                                    "m09-0-M8", "m07-0-F8", "s8d-0-F7"}):
            with self.subTest(key=key):
                photo, report = album.photograph(key, manifest)
                info = photo.combo
                block = info["blocking"]
                geometry = manifest["door_contact"]["anchors"][info["model_id"]]
                floor = sum(geometry["frame"][1::2])
                self.assertTrue(12 <= block["foot"] - floor <= 80)
                if key in opening:
                    left, top, right, bottom = geometry["front_handle"]
                    x, y = block["finger"]
                    self.assertTrue(left <= x < right and top <= y < bottom)
                    self.assertTrue(.45 <= block["handle_visible"] < .99)
                if info["look"] in ("M9", "M11"):
                    left, right = geometry["rear_panel"]
                    self.assertTrue(left <= block["hip_x"] <= right)
                self.assertEqual(report["measurements"]["mismatched_pixels"], 0)
                card, meta, _ = album.render(key, manifest)
                self.assertEqual(meta["AIGC_Preview"], "1")
                self.assertEqual(card.size, (1320, 1650))
                self.assertEqual(card.crop((34, 138, 1286, 1077)).tobytes(),
                                 photo.image.convert("RGB").tobytes())

    def test_source_preview_matches_v4_and_preserves_the_previous_pool(self):
        source = json.loads((mf.LOOKS / "动作与定位.json").read_text())
        html = (mf.LOOKS / "试装对照.html").read_text()
        embedded, _ = json.JSONDecoder().raw_decode(html.split("const styles=", 1)[1])
        self.assertEqual(embedded, source["样式"])
        by_id = {p["id"]: p for p in road.BOOK["profiles"].values()}
        previews = set()
        for look in embedded:
            for model, fit in look["适配"].items():
                if not fit["预览"].startswith("合照/旅行人格/"):
                    continue
                self.assertEqual(fit["限定入口"], "road")
                self.assertIn(look["id"], by_id[model]["pair"])
                self.assertEqual(fit["车色"], by_id[model]["colors"][0])
                with Image.open(mf.LOOKS / fit["预览"]) as image:
                    image.load()
                    self.assertEqual(image.width, 720)
                previews.add(fit["预览"])
        self.assertEqual(len(previews), 72)

    def test_invalid_or_unavailable_never_random(self):
        manifest = mf.load_or_build()
        for key in [None, [], "", "v68-1-M5", "wsi-1-M3", "v68-0-..", "v68-2-M5", "m06-0-M5"]:
            with self.assertRaises(ValueError):
                road.choice_for(key, manifest)
        bad = copy.deepcopy(manifest)
        bad["vehicles"]["maextro-v680"]["variants"]["凌云墨白"]["accepted"] = False
        with self.assertRaises(ValueError):
            road.choice_for("v68-0-M1", bad)
        del manifest["looks"]["M1"]["适配"]["maextro-v680"]
        with self.assertRaises(ValueError):
            road.choice_for("v68-0-M1", manifest)

    def test_legacy_random_excludes_road_fits(self):
        manifest = copy.deepcopy(app.MANIFEST)
        # 即便将来某条车色放行，支线为它增加的站位也不改变原随机池。
        for model in manifest["vehicles"].values():
            for variant in model["variants"].values():
                variant["accepted"] = True
        with patch.object(app, "MANIFEST", manifest):
            for look, spec in person.specs()["looks"].items():
                def choose(items):
                    if look in items:
                        return look
                    if items[0] in manifest["vehicles"]:
                        self.assertEqual(set(items), {"stelato-g9", "maextro-s800-grand-design", "maextro-v800"})
                    return items[0]
                with patch.object(app.secrets, "choice", side_effect=choose):
                    app.choose(spec["gender"])

    def test_proof_does_not_accept_a_real_layer_or_a_wrong_version(self):
        manifest = mf.load_or_build()
        choice = road.choice_for("m06-1-F4", manifest, sample=True, proof=True)
        with self.assertRaises(ValueError):
            road.render(choice, manifest)
        with self.assertRaises(ValueError):
            road.render(choice, manifest, layer="unused.png", proof=True)
        with self.assertRaises(ValueError):
            road.render({**choice, "road_version": "road-1"}, manifest, proof=True)
        with patch.object(compose, "compose", wraps=compose.compose) as compose_fn:
            card, meta, report = road.render(choice, manifest, proof=True)
        self.assertTrue(compose_fn.call_args.kwargs["allow_unreviewed"])
        self.assertIn("车色待审", meta["AIGC_Disclaimer"])
        self.assertEqual(report["measurements"]["mismatched_pixels"], 0)
        original_photo = compose.compose(manifest, model_id=choice["model"], color=choice["color"],
            look_id=choice["look"], background=choice["background"], allow_unreviewed=True,
            show_title=False, ground_contacts=True).image
        self.assertEqual(card.crop((34, 138, 1286, 1077)).tobytes(), original_photo.convert("RGB").tobytes())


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
        with self.http.open(self.base + "/road/sample/s8d-1-F2.png") as resp:
            card = Image.open(resp)
            self.assertEqual(card.size, (1320, 1650))
            combo = json.loads(card.info["AIGC_Combination"])
            self.assertEqual(combo["trip"], "s8d-1-F2")
            self.assertEqual(combo["portrait"], "template")
        with app.connection() as db:
            for table in ("photos", "jobs"):
                self.assertEqual(db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0], 0)

    @patch.object(app, "road_online", return_value=True)
    def test_local_review_and_public_fallback_never_share_a_sample(self, _):
        def get(path, headers=None):
            req = urllib.request.Request(self.base + "/road/" + path, headers=headers or {})
            with self.http.open(req) as response:
                return response.read()

        def kind(headers=None):
            raw = get("sample/m06-1-F4.png", headers)
            return json.loads(labeling.read_metadata(io.BytesIO(raw))["AIGC_Combination"])["portrait"]

        book = json.loads(get("book"))
        self.assertFalse(book["proof"])
        self.assertEqual(set(book["released"]), {"g09", "s8d", "v68"})
        self.assertEqual(book["consent"], road.CONSENT)
        self.assertEqual(kind(), "scene")
        for path in ("guide", "guide-book", "gallery.css", "gallery.js"):
            with self.assertRaises(urllib.error.HTTPError) as error:
                get(path)
            self.assertEqual(error.exception.code, 404)
        self.server.road_review = True
        self.assertTrue(json.loads(get("book"))["proof"])
        self.assertIn("旅行人格图鉴", get("guide").decode())
        self.assertEqual(kind(), "template")
        for headers in ({"Host":"external.invalid"}, {"X-Real-IP":"127.0.0.1"},
                        {"X-Forwarded-For":"127.0.0.1"}, {"Forwarded":"for=127.0.0.1"}):
            self.assertFalse(json.loads(get("book", headers))["proof"])
            self.assertEqual(kind(headers), "scene")
        self.server.road_review = False
        self.assertEqual(kind(), "scene")

    @patch.object(app, "road_online", return_value=True)
    def test_issue_is_local_only_and_has_no_generation_consent(self, online):
        def get(path, headers=None):
            req = urllib.request.Request(self.base + "/road/" + path, headers=headers or {})
            with self.http.open(req) as response:
                return response.read()

        paths = ["issue/r27-0-F11.png", "issue/g09-1-F6.png", "issue/cover.webp",
                 "issue/B22.webp", "issue/M10.webp"]
        for only_local, headers in [(False, {}), (True, {"X-Forwarded-Host": "example.invalid"}),
                                    (True, {"Host": "external.invalid"})]:
            self.server.road_review = only_local
            self.assertEqual(json.loads(get("book", headers))["version"], road.VERSION)
            for path in paths:
                with self.assertRaises(urllib.error.HTTPError) as err:
                    get(path, headers)
                self.assertEqual(err.exception.code, 404)
        self.server.road_review = True
        online.reset_mock()
        self.assertEqual(json.loads(get("book")), album.ALBUM)
        self.assertNotIn("examples", album.ALBUM)
        self.assertEqual(json.loads(get("guide-book"))["examples"], album.EXAMPLES)
        self.assertEqual(set(album.EXAMPLES), set(album.CHOICES))
        for key, route in album.EXAMPLES.items():
            self.assertRegex(route, "^[abc]{12}$", key)
        with self.assertRaises(urllib.error.HTTPError) as err:
            get("guide-book", {"X-Forwarded-Host": "example.invalid"})
        self.assertEqual(err.exception.code, 404)
        online.assert_not_called()
        self.assertEqual(json.loads(get("classic-book"))["consent"], road.CONSENT)
        for path in paths[2:]:
            with Image.open(io.BytesIO(get(path))) as asset:
                asset.load()
                self.assertEqual(asset.format, "WEBP")
        for path in paths[:2]:
            meta = labeling.read_metadata(io.BytesIO(get(path)))
            self.assertEqual(meta["AIGC_Preview"], "1")
            info = json.loads(meta["AIGC_Combination"])
            self.assertEqual(info["trip"], path[6:-4])
            self.assertEqual(info["portrait"], "template")
            self.assertNotIn("answers", info)
            self.assertEqual(info["action"], album.ALBUM["actions"][info["look"]])
            self.assertEqual("车色待审" in meta["AIGC_Disclaimer"], info["look"] == "F11")
        for path in ["issue/B10.webp", "issue/M5.webp", "issue/m06-0-M11.png", "issue/../book"]:
            with self.assertRaises(urllib.error.HTTPError) as err:
                get(path)
            self.assertEqual(err.exception.code, 404)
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
            request = dict(request_id="3"*32, trip="v68-0-F1", photo_id=pid, consent=road.CONSENT)
            self.rejects("/api/tasks", {**request, "gender": "男"})
            self.rejects("/road/tasks", {**request, "answers": []})
            self.rejects("/road/tasks", {**request, "consent": "old"})
            self.rejects("/road/tasks", {**request, "trip": "v68-0-F2"})
            self.server.road_review = True
            self.rejects("/road/tasks", {**request, "trip": "m06-1-F4"})
            for key in ("g09-1-F6", "m06-0-M10", "r27-0-F11"):
                self.rejects("/road/tasks", {**request, "trip": key})
            self.rejects("/road/tasks", {**request, "trip": "v68-1-F1", "proof": True})
            with app.connection() as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 0)
            self.jar.clear()
            self.rejects("/road/tasks", request)

    @patch.dict("os.environ", COMFYUI_BASE_URL="http://127.0.0.1:1")
    def test_idempotent_portrait_to_private_png(self):
        pid = "road-"+"3"*32
        owner = next(iter(self.jar)).value
        (app.ROOT / (pid+".jpg")).write_bytes(b"offline-fixture")
        with app.connection() as db:
            db.execute("INSERT INTO photos VALUES (?,?,?)", (pid, owner, time.time()))
        request = dict(request_id="d"*32, trip="v68-0-M3", photo_id=pid, consent=road.CONSENT)
        with patch.object(app, "road_online", return_value=True):
            tid = self.post("/road/tasks", request)["task_id"]
            self.assertEqual(self.post("/road/tasks", request)["task_id"], tid)
            self.rejects("/road/tasks", {**request, "trip":"v68-1-M3"})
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
