"""覆盖随机任务去重、私有结果隔离和照片清理的具体回归。"""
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
        payload = {"photo_id": "photo1", "gender": "男", "request_id": "a" * 32}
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

    def test_six_looks_have_compatible_choices(self):
        manifest = mf.load_or_build()
        self.assertEqual(len(person.specs()["looks"]), 6)
        for gender in ("男", "女"):
            choices = [app.choose(gender) for _ in range(30)]
            for choice in choices:
                look, model, color = choice["look"], choice["model"], choice["color"]
                self.assertEqual(person.specs()["looks"][look]["gender"], gender)
                self.assertIn(model, manifest["looks"][look]["适配"])
                self.assertTrue(manifest["vehicles"][model]["variants"][color]["accepted"])


if __name__ == "__main__":
    unittest.main()
