"""覆盖随机任务去重、私有结果隔离和照片清理的具体回归。"""
import base64
from contextlib import redirect_stderr
import io
import os
import sys
from unittest.mock import Mock, patch
from PIL import Image, ImageDraw
from generation.contracts import RawGeneration
import http.cookiejar
import importlib.util
import json
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from generation import person
import build_manifest as mf
import compose
import qa

spec = importlib.util.spec_from_file_location("random_server", Path(__file__).parents[1] / "app/server.py")
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)


class RandomAppTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old_root, self.old_db = app.ROOT, app.DB
        app.ROOT = Path(self.temp.name)
        app.DB = app.ROOT / "jobs.sqlite3"
        app.initialize()
        self.server = app.ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:" + str(self.server.server_port)
        self.jar = http.cookiejar.CookieJar()
        self.http = urllib.request.build_opener(urllib.request.ProxyHandler({}),
            urllib.request.HTTPCookieProcessor(self.jar))
        self.http.open(self.base).close()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        app.ROOT, app.DB = self.old_root, self.old_db
        self.temp.cleanup()

    def test_submission_retries_and_private_result(self):
        owner = next(iter(self.jar)).value
        with app.connection() as db:
            db.execute("INSERT INTO photos VALUES (?,?,?)", ("photo1", owner, time.time()))
        payload = {"photo_id": "photo1", "gender": "男", "consent": app.consent_id("comfyui"), "request_id": "a" * 32}
        def create():
            req = urllib.request.Request(self.base + "/api/tasks",
                data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
            with self.http.open(req) as response:
                return json.load(response)["task_id"]
        first, second = create(), create()
        self.assertEqual(first, second)
        with self.http.open(self.base + "/api/tasks/" + first) as response:
            self.assertEqual(json.load(response)["stage"], "queued")
        external = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with self.assertRaises(urllib.error.HTTPError) as error:
            external.open(self.base + "/api/tasks/" + first)
        self.assertEqual(error.exception.code, 404)
        with app.connection() as db:
            db.execute("UPDATE jobs SET expires=?", (time.time() - 1,))
        with self.assertRaises(urllib.error.HTTPError) as error:
            self.http.open(self.base + "/api/tasks/" + first)
        self.assertEqual(error.exception.code, 404)

    def post(self, path, payload):
        req = urllib.request.Request(self.base + path, data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json"})
        with self.http.open(req) as response:
            return json.load(response)

    def test_consumer_scope_fails_before_queue_recovery(self):
        for route in ("seedream55_person", "qwen30_person", "comfyui"):
            with patch.dict(os.environ, HIMA_PERSON_PROVIDER=route, HIMA_PERSON_CHANNEL="consumer"):
                with self.assertRaises(ValueError):
                    app.active_route()

    def test_budget_is_separate_from_jobs_and_not_charged_for_recovery(self):
        env = dict(HIMA_PERSON_PROVIDER="seedream55_person", HIMA_WEB_BUDGET_ID="private-test",
                   HIMA_WEB_BUDGET_FEN="18", HIMA_WEB_UNIT_FEN="18")
        owner = next(iter(self.jar)).value
        pid = app.store_photo(Image.new("RGB", (80, 80), "gray"), owner)
        data = dict(photo_id=pid, gender="男", consent=app.consent_id("seedream55_person"))
        with patch.dict(os.environ, env), patch("generation.person_runner.get_provider") as factory:
            adapter = factory.return_value
            adapter.cfg = {
                "model": app.provider_configs("web_trial")["seedream55_person"]["model"]}
            adapter.prompt.side_effect = lambda req: req.prompt
            figure = Image.new("RGBA", (1024, 1536))
            ImageDraw.Draw(figure).ellipse((200, 60, 820, 1460), fill="teal")
            adapter.generate.return_value = RawGeneration(figure, "seedream55_person", "demo", 1)
            def submit(key):
                return self.post("/api/tasks", dict(data, request_id=key * 32))["task_id"]
            # Budget must come from the server, never accept a client override.
            data["web_budget"] = {"max_fen": 99999}
            first = submit("a")
            self.assertEqual(submit("a"), first)
            with app.connection() as db:
                row = dict(db.execute("SELECT * FROM jobs WHERE id=?", (first,)).fetchone())
            with patch.object(app, "route_model", return_value=adapter.cfg["model"]):
                app.finish_job(row)
                app.finish_job(row)
                with app.connection() as db:
                    db.execute("UPDATE jobs SET expires=?", (time.time() - 1,))
                app.clean()
                second = submit("b")
                self.assertTrue(app.process_next())
                state = json.load(self.http.open(self.base + "/api/tasks/" + second))
                self.assertEqual(state["stage"], "failed")
                self.assertIn("额度", state["error"])
            adapter.generate.assert_called_once()
            self.assertEqual(len(adapter.generate.call_args.args[0].references), 1)

    def test_web_budget_partial_configuration_and_changes_are_rejected(self):
        from generation.web_budget import configured_budget, reserve_submission, WebBudgetBlocked
        route = "seedream55_person"
        env = {"HIMA_WEB_BUDGET_ID": "x", "HIMA_WEB_BUDGET_FEN": "36"}
        with self.assertRaises(WebBudgetBlocked):
            configured_budget(env, route)
        env["HIMA_WEB_UNIT_FEN"] = "17"
        with self.assertRaises(WebBudgetBlocked):
            configured_budget(env, route)
        env["HIMA_WEB_UNIT_FEN"] = "18"
        choice = dict(provider=route, web_budget=configured_budget(env, route))
        with self.assertRaises(WebBudgetBlocked):
            reserve_submission(app.ROOT, {}, "id", choice, None)

    def test_upload_slots_reject_before_decode(self):
        with patch.object(app, "UPLOAD_SLOTS", threading.BoundedSemaphore(0)), patch.object(app, "identity_crop") as crop:
            with self.assertRaises(urllib.error.HTTPError) as caught:
                self.post("/api/photos", {"image": "data:image/png;base64,AQ=="})
            self.assertEqual(caught.exception.code, 429)
            crop.assert_not_called()

    def test_heic_requires_current_consent_before_decoding(self):
        data = {"image": "data:image/heic;base64,AQ=="}
        with patch.dict(os.environ, HIMA_PERSON_PROVIDER="seedream55_person"), \
                patch.object(app, "decode_heic", return_value=b"cleaned") as decode, \
                patch.object(app, "identity_crop", return_value=Image.new("RGB", (64, 64))) as crop:
            for consent in (None, app.consent_id("comfyui")):
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    self.post("/api/photos", dict(data, consent=consent))
                self.assertEqual(caught.exception.code, 422)
            decode.assert_not_called()
            self.post("/api/photos", dict(data, consent=app.consent_id("seedream55_person")))
            decode.assert_called_once_with(b"\x01")
            crop.assert_called_once_with(b"cleaned", require_single=True)

    def test_h47_local_rejects_legacy_consent_and_freezes_both_looks(self):
        self._check_h47("h47-paint-v1")

    def test_h47_local_ratio_trial_has_independent_consent(self):
        with patch.object(app, "TRIAL_DETECTOR", Path("fixture")):
            previous = app.consent_id("seedream55_person")
            with patch.object(app, "TRIAL_RECIPE", "h47-paint-32-v1"):
                self.assertNotEqual(previous, app.consent_id("seedream55_person"))
        with patch.object(app, "TRIAL_RECIPE", "h47-paint-32-v1"):
            self._check_h47("h47-paint-32-v1")

    def test_fit_requires_original_local_trial(self):
        self.assertFalse(app.TRIAL_FIT)
        for extra in ([], ["--h47-local", "fixture", "--h47-recipe", "h47-paint-32-v1"]):
            with patch.object(sys, "argv", ["server.py", "--h47-fit", *extra]), \
                    redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit) as caught:
                app.main()
            self.assertEqual(caught.exception.code, 2)
            self.assertIn("--h47-fit 仅适用于", err.getvalue())

    def test_fit_freezes_choice_and_keeps_original_private(self):
        self._check_fit()

    def test_fit_version_mismatch_stops_before_publication(self):
        self._check_fit(failure="version")

    def test_fit_failure_does_not_repeat_generation(self):
        self._check_fit(failure="io")

    def test_fit_qa_rejection_does_not_repeat_generation(self):
        self._check_fit(failure="qa")

    def test_studio_requires_fit_and_original_local_trial(self):
        self.assertFalse(app.TRIAL_STUDIO)
        local = ["--h47-local", "fixture"]
        for extra in ([], local, ["--h47-fit"], [*local, "--h47-fit", "--h47-recipe", "h47-paint-32-v1"]):
            with self.subTest(args=extra), patch.object(sys, "argv", ["server.py", "--h47-studio", *extra]), \
                    redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
                app.main()
            self.assertEqual(caught.exception.code, 2)

    def test_studio_only_changes_final_f1_poster(self):
        self._check_fit(studio=True)

    def test_studio_only_changes_final_m3_poster(self):
        self._check_fit(studio=True, gender="男")

    def test_studio_rejects_unverified_output_without_resubmission(self):
        self._check_fit(studio=True, failure="studio-version")

    def test_studio_rejects_preview_only_output(self):
        self._check_fit(studio=True, failure="studio-preview")

    def test_studio_failure_does_not_repeat_generation(self):
        self._check_fit(studio=True, failure="studio-io")

    def _check_fit(self, failure=None, *, studio=False, gender="女"):
        route = "seedream55_person"
        env = dict(HIMA_PERSON_PROVIDER=route, HIMA_WEB_BUDGET_ID="test-fit",
                   HIMA_WEB_BUDGET_FEN="23", HIMA_WEB_UNIT_FEN="23")
        detector = Path("fixture")
        figure = Image.new("RGBA", (480, 1280))
        ImageDraw.Draw(figure).ellipse((0, 0, 479, 1279), fill="teal")
        fit = Mock()
        compose_base = app.compose.compose

        def compose_trial(manifest, **kwargs):
            final = studio and kwargs["person_override"].name == "adjusted.png"
            if final:
                self.assertIs(kwargs.pop("door_contact"), True)
                self.assertEqual(kwargs.pop("studio_detector"), detector)
                if failure == "studio-io":
                    raise OSError("private detail")
            else:
                self.assertNotIn("studio_detector", kwargs)
                self.assertNotIn("door_contact", kwargs)
            result = compose_base(manifest, **kwargs)
            if final:
                result.combo.update(studio="stale" if failure == "studio-version" else "studio-v1",
                                    gaze={"applied": False}, door_contact={"preview_only": failure == "studio-preview"})
            return result

        def generate(req, provider, folder, *, expected_model, before_submit):
            self.assertEqual(req.metadata["prompt_version"], "h47-paint-v1")
            self.assertEqual(req.look_id, {"女": "F1", "男": "M3"}[gender])
            before_submit()
            figure.save(folder / "person.png")
            (folder / "generation.json").write_text('{"stage":"ready"}')
            return folder / "person.png", dict(provider=provider, model=expected_model, prompt_hash=req.prompt_hash)

        def adjust(layer, path):
            self.assertEqual(path, detector)
            self.assertTrue((folder / "before.png").is_file())
            self.assertEqual(json.loads((folder / "before-qa.json").read_text())["verdict"], "PASS")
            self.assertEqual(layer.tobytes(), figure.tobytes())
            if failure == "io":
                raise OSError("private detail")
            return layer.resize((500, 1280)), {"version": "stale" if failure == "version" else app.FIT_VERSION}

        fit.fit_person.side_effect = adjust
        with patch.dict(os.environ, env), patch.object(app, "TRIAL_DETECTOR", detector), \
                patch.object(app.compose, "compose", side_effect=compose_trial), \
                patch.object(app, "neck_fit", fit), \
                patch.object(app, "run_person", side_effect=generate) as run:
            # 互动版应拒绝仅授权 V3 的任务。普通 V3 应拒绝未带校正版本的任务。
            with patch.object(app, "TRIAL_FIT", studio):
                old_consent = app.consent_id(route)
            pid = app.store_photo(Image.new("RGB", (64, 64)), next(iter(self.jar)).value)
            data = {"photo_id": pid, "gender": gender, "request_id": "a"*32, "consent": old_consent,
                    "local_proportions": "client", "studio": "client", "prompt_version": "h47-paint-32-v1"}
            with patch.object(app, "TRIAL_FIT", True), patch.object(app, "TRIAL_STUDIO", studio):
                with self.http.open(self.base + "/api/config") as response:
                    config = json.load(response)
                self.assertIn("H4.7 · 颈肩校正", config["mode"])
                self.assertEqual("人车互动" in config["mode"], studio)
                self.assertEqual(config["consent"].endswith("/studio-v1"), studio)
                self.assertNotEqual(config["consent"], old_consent)
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    self.post("/api/tasks", data)
                self.assertEqual(caught.exception.code, 422)
                data["consent"] = config["consent"]
                tid = self.post("/api/tasks", data)["task_id"]
                self.assertEqual(self.post("/api/tasks", data)["task_id"], tid)
                with patch.object(app, "TRIAL_FIT", False), self.assertRaises(urllib.error.HTTPError) as caught:
                    self.post("/api/tasks", dict(data, consent=old_consent))
                self.assertEqual(caught.exception.code, 422)
                folder = app.ROOT / tid
                with app.connection() as db:
                    job = dict(db.execute("SELECT * FROM jobs WHERE id=?", (tid,)).fetchone())
                choice = json.loads(job["choice"])
                self.assertEqual(choice["local_proportions"], "neck-fit-v3")
                self.assertEqual(choice.get("studio"), "studio-v1" if studio else None)
                with patch.object(app, "TRIAL_STUDIO", not studio):
                    with self.assertRaises(app.TrialFitError):
                        app.finish_job(job)
                    with self.assertRaises(urllib.error.HTTPError) as caught:
                        self.post("/api/tasks", dict(data, consent=app.consent_id(route)))
                    self.assertEqual(caught.exception.code, 422)
                with self.assertRaises(app.TrialFitError):
                    app.finish_job(dict(job, choice=json.dumps(dict(choice, studio="stale"))))
                with patch.object(app, "TRIAL_FIT", False), self.assertRaises(app.TrialFitError):
                    app.finish_job(job)
                with self.assertRaises(app.TrialFitError):
                    app.finish_job(dict(job, choice=json.dumps(dict(choice, local_proportions="stale"))))
                run.assert_not_called()
                if failure == "qa":
                    with patch.object(app.qa, "verify", side_effect=[{"verdict": "PASS"}, {"verdict": "REJECT"}]):
                        self.assertTrue(app.process_next())
                    self.assertTrue((folder / "adjusted.png").exists())
                else:
                    self.assertTrue(app.process_next())
                run.assert_called_once()
                fit.fit_person.assert_called_once()
                with self.http.open(self.base + "/api/tasks/" + tid) as response:
                    state = json.load(response)
                with Image.open(folder / "person.png") as original:
                    self.assertEqual(original.tobytes(), figure.tobytes())
                if failure:
                    self.assertEqual(state["stage"], "failed")
                    self.assertIn("已停止，请核对本地结果", state["error"])
                    self.assertNotIn("private detail", state["error"])
                    self.assertFalse((folder / "poster.png").exists())
                    self.assertFalse(app.process_next())
                    run.assert_called_once()
                    return
                self.assertEqual(state["stage"], "done")
                with Image.open(folder / "adjusted.png") as adjusted:
                    self.assertEqual(adjusted.tobytes(), figure.resize((500, 1280)).tobytes())
                qa_report = json.loads((folder / "qa.json").read_text())
                self.assertEqual(qa_report["proportions"], {"version": app.FIT_VERSION})
                with Image.open(folder / "before.png") as before, Image.open(folder / "poster.png") as after:
                    original = json.loads(before.info["AIGC_Combination"])
                    adjusted = json.loads(after.info["AIGC_Combination"])
                    self.assertEqual(qa_report["combination"], adjusted)
                    if studio:
                        self.assertEqual(adjusted.pop("studio"), "studio-v1")
                        self.assertEqual(adjusted.pop("gaze"), {"applied": False})
                        self.assertEqual(adjusted.pop("door_contact"), {"preview_only": False})
                    self.assertEqual(adjusted.pop("local_proportions"), "neck-fit-v3")
                    self.assertEqual(original, adjusted)
                    self.assertEqual(before.info["AIGC_PromptHash"], after.info["AIGC_PromptHash"])
                with self.http.open(self.base + "/api/result/" + tid + ".png") as response:
                    self.assertEqual(response.read(), (folder / "poster.png").read_bytes())

    def _check_h47(self, recipe):
        route = "seedream55_person"
        old_consent = app.consent_id(route)
        env = dict(HIMA_PERSON_PROVIDER=route, HIMA_WEB_BUDGET_ID="test47",
                   HIMA_WEB_BUDGET_FEN="46", HIMA_WEB_UNIT_FEN="23")
        with patch.dict(os.environ, env), patch.object(app, "TRIAL_DETECTOR", Path("fixture")), \
                patch.object(app.local_portrait, "crop", return_value=Image.new("RGB", (64, 64))), \
                patch.object(app, "run_person", side_effect=ValueError("offline")) as run:
            pid = self.post("/api/photos", {"image": "data:image/jpeg;base64,AQ=="})["photo_id"]
            data = dict(photo_id=pid, gender="男", request_id="a"*32, consent=old_consent)
            with self.assertRaises(urllib.error.HTTPError) as caught:
                self.post("/api/tasks", data)
            self.assertEqual(caught.exception.code, 422)
            with self.http.open(self.base + "/api/config") as r:
                config = json.load(r)
            self.assertIn("H4.7", config["mode"])
            for key, gender, look in (("a", "男", "M3"), ("b", "女", "F1")):
                task = self.post("/api/tasks", dict(data, gender=gender, request_id=key*32,
                    consent=config["consent"], prompt_version="old", reference_mode="photo_only"))
                with app.connection() as db:
                    job = dict(db.execute("SELECT * FROM jobs WHERE id=?", (task["task_id"],)).fetchone())
                with self.assertRaisesRegex(ValueError, "offline"):
                    app.finish_job(job)
                req = run.call_args.args[0]
                self.assertEqual([r.role for r in req.references], ["identity", "style_pose"])
                self.assertEqual(req.metadata["prompt_version"], recipe)
                self.assertEqual(req.look_id, look)
                run.call_args.kwargs["before_submit"]()
                with self.assertRaises(app.WebBudgetBlocked):
                    run.call_args.kwargs["before_submit"]()

    def test_web_provider_migration(self):
        source = Image.new("RGB", (250, 250), "gray")
        buf = io.BytesIO()
        source.save(buf, "PNG")
        upload = {"image": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()}
        with self.assertRaises(urllib.error.HTTPError) as error:
            self.post("/api/photos", upload)
        self.assertEqual(error.exception.code, 422)
        with patch("head_pipeline.detect_face", return_value=(80, 65, 90, 90)):
            pid = self.post("/api/photos", upload)["photo_id"]
        figure = Image.new("RGBA", (200, 400))
        ImageDraw.Draw(figure).ellipse((40, 20, 160, 380), fill="teal")
        figure = figure.resize((1024, 1536))
        for route in ("seedream55_person", "comfyui", "qwen30_person"):
            with self.subTest(route=route), patch.dict(os.environ, HIMA_PERSON_PROVIDER=route):
                config = json.load(self.http.open(self.base + "/api/config"))
                data = {"request_id": os.urandom(16).hex(), "photo_id": pid, "gender": "男"}
                with self.assertRaises(urllib.error.HTTPError):
                    self.post("/api/tasks", data)
                data["consent"] = config["consent"]
                tid = self.post("/api/tasks", data)["task_id"]
                self.assertEqual(self.post("/api/tasks", data)["task_id"], tid)
                with app.connection() as db:
                    row = dict(db.execute("SELECT * FROM jobs WHERE id=?", (tid,)).fetchone())
                if route == "comfyui":
                    adapter = Mock()
                    with patch.dict("generation.person_runner.ASYNC_BACKENDS", {"comfyui": lambda: adapter}):
                        adapter.model = json.loads(row["choice"])["person_model"]
                        adapter.prompt.side_effect = lambda req: req.prompt
                        adapter.submit.return_value = "remote-123"
                        adapter.collect.side_effect = [TimeoutError(), figure]
                        with self.assertRaises(TimeoutError):
                            app.finish_job(row)
                        app.initialize()
                        self.assertTrue(app.process_next())
                        adapter.submit.assert_called_once()
                        self.assertEqual([call.args for call in adapter.collect.call_args_list],
                                         [("remote-123",), ("remote-123",)])
                else:
                    with patch("generation.person_runner.get_provider") as factory:
                        adapter = factory.return_value
                        adapter.cfg = {"model": json.loads(row["choice"])["person_model"]}
                        adapter.prompt.side_effect = lambda req: req.prompt
                        if route == "qwen30_person":
                            adapter.generate.side_effect = TimeoutError()
                            with self.assertRaises(TimeoutError):
                                app.finish_job(row)
                            app.initialize()
                            self.assertTrue(app.process_next())
                            status = json.load(self.http.open(self.base + "/api/tasks/" + tid))
                            self.assertEqual(status["stage"], "failed")
                            self.assertIn("待核对", status["error"])
                            adapter.generate.assert_called_once()
                            continue
                        adapter.generate.return_value = RawGeneration(figure, route, "demo", 1)
                        with patch.object(app.compose, "compose", side_effect=OSError()):
                            with self.assertRaises(OSError):
                                app.finish_job(row)
                        app.initialize()
                        self.assertTrue(app.process_next())
                        adapter.generate.assert_called_once()
                task = json.load(self.http.open(self.base + "/api/tasks/" + tid))
                self.assertEqual(task["stage"], "done")
                with self.http.open(self.base + task["result_url"]) as response:
                    poster = Image.open(io.BytesIO(response.read()))
                    self.assertEqual(poster.info["AIGC_Provider"], route)
                    self.assertNotIn(str(app.ROOT), poster.info["AIGC_Combination"])

    def test_pending_photo_survives_until_job_finishes(self):
        with app.connection() as db:
            db.execute("INSERT INTO photos VALUES (?,?,?)", ("expired", "owner", time.time() - 2000))
            db.execute("INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?)",
                       ("job", "owner", "request", "expired", time.time(), time.time() + 100,
                        "generating", "{}", None, None))
        file = app.ROOT / "expired.jpg"
        file.write_bytes(b"fixture")
        app.clean()
        self.assertTrue(file.exists())
        app.update("job", "done")
        app.clean()
        self.assertFalse(file.exists())

    def test_full_person_preserves_vehicle_for_both_layouts(self):
        manifest = mf.load_or_build()
        for look in ("M1", "M3"):
            path = app.ROOT / (look + ".png")
            person.template(manifest, look).save(path)
            composed = compose.compose(manifest, model_id="stelato-g9", color="墨岭绿",
                look_id=look, background="茶卡盐湖", person_override=path)
            report = qa.verify(composed, manifest["rules"])
            self.assertEqual(report["verdict"], "PASS")
            self.assertEqual(report["measurements"]["mismatched_pixels"], 0)

    def test_web_gender_routes_have_compatible_choices(self):
        manifest = mf.load_or_build()
        self.assertEqual(len(person.specs()["looks"]), 6)
        for gender in ("男", "女"):
            choices = [app.choose(gender) for _ in range(30)]
            for choice in choices:
                look, model, color = choice["look"], choice["model"], choice["color"]
                self.assertEqual(look, {"男": "M3", "女": "F1"}[gender])
                self.assertEqual(person.specs()["looks"][look]["gender"], gender)
                self.assertIn(model, manifest["looks"][look]["适配"])
                self.assertTrue(manifest["vehicles"][model]["variants"][color]["accepted"])


if __name__ == "__main__":
    unittest.main()
