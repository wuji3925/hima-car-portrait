"""仅用临时目录、临时数据库和合成像素验证扫码版的文件生命周期。"""
import importlib.util
import io
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

spec = importlib.util.spec_from_file_location("storage_server", Path(__file__).parents[1] / "app/server.py")
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)


class StorageCleanupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "results"
        self.enterContext(patch.multiple(app, ROOT=self.root, DB=self.root / "jobs.sqlite3"))
        app.initialize()
        self.photo = Image.new("RGB", (8, 8), "blue")

    def photo_rows(self):
        with app.connection() as db:
            return dict(db.execute("SELECT id, created FROM photos"))

    def add_job(self, job, stage):
        with app.connection() as db:
            db.execute("INSERT INTO jobs(id, stage, expires, photo) VALUES (?,?,?,?)",
                       (job, stage, time.time() - 1, "old"))
        folder = self.root / job
        folder.mkdir()
        (folder / "person.png").write_bytes(b"fixture")
        return folder

    def test_activated_crop_contains_only_pixels(self):
        self.photo.info["icc_profile"] = b"metadata"
        pid = app.store_photo(self.photo, "owner")
        self.assertIsNotNone(self.photo_rows()[pid])
        with Image.open(self.root / (pid + ".png")) as saved:
            self.assertEqual(saved.tobytes(), self.photo.tobytes())
            self.assertNotIn("icc_profile", saved.info)

    def test_registration_and_activation_failures_leave_no_files(self):
        for event in ("INSERT", "UPDATE"):
            with self.subTest(event=event):
                with app.connection() as db:
                    db.execute(f"""CREATE TRIGGER stop_upload BEFORE {event} ON photos
                                   BEGIN SELECT RAISE(ABORT, 'fixture'); END""")
                with self.assertRaises(sqlite3.IntegrityError):
                    app.store_photo(self.photo, "owner")
                self.assertEqual(self.photo_rows(), {})
                self.assertEqual(list(self.root.glob("*.png")), [])
                with app.connection() as db:
                    db.execute("DROP TRIGGER stop_upload")

    def test_partial_write_with_failed_unlink_is_not_usable_and_retries(self):
        def interrupted(stream, fmt):
            stream.write(b"partial")
            raise OSError("fixture")

        with patch.object(self.photo, "save", side_effect=interrupted), \
                patch.object(Path, "unlink", side_effect=PermissionError), self.assertRaises(OSError):
            app.store_photo(self.photo, "owner")
        [(pid, created)] = self.photo_rows().items()
        self.assertIsNone(created)
        self.assertTrue((self.root / (pid + ".png")).exists())
        with app.connection() as db:
            self.assertIsNone(db.execute("SELECT id FROM photos WHERE created>?",
                                         (time.time() - app.PHOTO_TTL,)).fetchone())
        app.initialize()
        app.clean()
        self.assertEqual(self.photo_rows(), {})
        self.assertFalse((self.root / (pid + ".png")).exists())

    def test_storage_failure_response_omits_private_details(self):
        request = object.__new__(app.Handler)
        request.path = "/api/photos"
        data = b'{"image":"data:image/png;base64,AA=="}'
        request.rfile = io.BytesIO(data)
        request.headers = {"Content-Type": "application/json", "Content-Length": str(len(data))}
        with patch.object(app, "identity_crop", return_value=self.photo), \
                patch.object(app, "store_photo", side_effect=OSError("private path")), \
                patch.object(request, "json") as response:
            request.do_POST()
            response.assert_called_once_with(503, {"error": "存储暂时不可用，请稍后重试"})

    def test_cleanup_keeps_running_job_and_input_until_terminal(self):
        with app.connection() as db:
            db.execute("INSERT INTO photos VALUES ('old', 'owner', 0)")
        source = self.root / "old.png"
        self.photo.save(source)
        job = self.add_job("active", "generating")
        for stage in ("generating", "composing"):
            app.update("active", stage)
            app.clean()
            self.assertTrue(source.exists())
            self.assertTrue(job.exists())
        app.update("active", "done")
        app.clean()
        self.assertFalse(source.exists())
        self.assertFalse(job.exists())

    def test_corrupt_call_record_does_not_block_the_queue(self):
        self.add_job("broken", "queued").joinpath("generation.json").write_text("{")
        self.add_job("next", "queued")
        with app.connection() as db:
            db.execute("UPDATE jobs SET expires=?, created=(id='next')", (time.time() + 600,))
        def finish(job):
            app.read_call_state(self.root / job["id"] / "generation.json")
            app.update(job["id"], "done")
        with patch.object(app, "finish_job", side_effect=finish) as invoked:
            self.assertTrue(app.process_next())
            self.assertTrue(app.process_next())
            self.assertEqual(invoked.call_count, 2)
        with app.connection() as db:
            broken = db.execute("SELECT stage, error FROM jobs WHERE id='broken'").fetchone()
            self.assertEqual(broken["stage"], "failed")
            self.assertIn("待核对", broken["error"])
            self.assertEqual(db.execute("SELECT stage FROM jobs WHERE id='next'").fetchone()[0], "done")

    def test_cleanup_failure_keeps_index_without_replaying_expired_job(self):
        for stage in ("done", "failed", "queued"):
            self.add_job(stage, stage)
        with patch.object(app.shutil, "rmtree", side_effect=PermissionError), \
                patch.object(app, "finish_job") as finish:
            self.assertFalse(app.process_next())
            finish.assert_not_called()
        with app.connection() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 3)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM jobs WHERE stage='queued'").fetchone()[0], 0)
        app.clean()
        with app.connection() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 0)
        self.assertFalse(any(f.is_dir() for f in self.root.iterdir()))
