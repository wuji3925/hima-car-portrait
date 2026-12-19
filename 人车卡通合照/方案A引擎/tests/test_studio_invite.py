"""手机内测门禁。只在回环地址建立测试会话，不启动绘图工作线程。"""
import http.client
import json
import os
import secrets
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from app import server
from generation.studio_invite import StudioInvite


class PhoneTrialTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.file = self.root / "private.json"
        self.budget = {"id": "test", "max_fen": 46, "unit_fen": 23}
        self.file.write_text(json.dumps({"key": secrets.token_hex(32), "expires": int(time.time())+120,
                                         "budget": self.budget}))
        self.file.chmod(0o600)
        self.invite = StudioInvite.load(self.file, self.root, self.budget)

    def start(self):
        self.enterContext(patch.dict(os.environ, HIMA_PERSON_PROVIDER="seedream55_person",
                                     HIMA_WEB_BUDGET_ID="test", HIMA_WEB_BUDGET_FEN="46", HIMA_WEB_UNIT_FEN="23"))
        self.enterContext(patch.multiple(server, ROOT=self.root, DB=self.root/"jobs.sqlite3",
                                         TRIAL_FIT=True, TRIAL_STUDIO=True, INVITE=self.invite,
                                         TRIAL_DETECTOR=Path("unused")))
        server.initialize()
        self.http = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        thread = threading.Thread(target=self.http.serve_forever, kwargs={"poll_interval": .05}, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)

    def request(self, status, path, body=None, cookie="", origin=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.http.server_port, timeout=4)
        headers = {"Cookie": cookie, "Content-Type": "application/json"}
        if origin:
            headers["Origin"] = origin
        try:
            conn.request("GET" if body is None else "POST", path,
                         None if body is None else json.dumps(body), headers)
            res = conn.getresponse()
            raw = res.read()
            self.assertEqual(res.status, status, raw[:100])
            self.assertNotIn(self.invite.ticket().encode(), raw)
            value = json.loads(raw) if res.getheader("Content-Type").startswith("application/json") else raw
            return value, res.getheader("Set-Cookie", "")
        finally:
            conn.close()

    def join(self):
        _, cookie = self.request(200, "/api/invite", {"ticket": self.invite.ticket()})
        for flag in ("HttpOnly", "Secure", "SameSite=Lax", "Path=/", "__Host-hima_studio="):
            self.assertIn(flag, cookie)
        return cookie.split(";")[0]

    def test_grant_and_scope(self):
        self.start()
        home, cookie = self.request(200, "/")
        self.assertFalse(cookie)
        self.assertIn(b"invite.js", home)
        self.request(401, "/api/config")
        self.request(401, "/api/photos", {})
        self.request(401, "/api/tasks", {})
        self.request(403, "/api/invite", {"ticket": "not an invitation"})
        self.request(403, "/api/invite", {"ticket": self.invite.ticket()}, origin="https://example.org")
        cookie = self.join()
        self.request(401, "/api/config", cookie=cookie[:-1]+("a" if cookie[-1] != "a" else "b"))
        self.request(404, "/entry-qr.png", cookie=cookie)
        info, _ = self.request(200, "/api/config", cookie=cookie)
        self.assertEqual(info["trial"]["remaining"], 2)
        self.assertTrue(info["consent"].endswith("/h47-paint-v1/neck-fit-v3/studio-v1/phone-v1"))
        self.assertEqual(set(info["looks"]), {"M3", "F1"})
        self.request(422, "/api/photos", {"image": "data:,"}, cookie)
        with patch("generation.studio_invite.time.time", return_value=self.invite.expires + 1):
            self.request(403, "/api/invite", {"ticket": self.invite.ticket()})
            self.request(422, "/api/photos", {"consent": info["consent"]}, cookie)

    def test_bound_session_budget_and_recovery(self):
        self.start()
        first, second = self.join(), self.join()
        self.assertNotEqual(first, second)
        consent = self.request(200, "/api/config", cookie=first)[0]["consent"]
        with patch.object(server.local_portrait, "crop", return_value=Image.new("RGB", (64, 64))):
            value, _ = self.request(200, "/api/photos", {"image": "data:,YWJj", "consent": consent}, first)
        data = {**value, "consent": consent, "gender": "女", "request_id": "a"*32}
        self.request(422, "/api/tasks", data, second)
        job = self.request(202, "/api/tasks", data, first)[0]
        self.request(404, "/api/tasks/"+job["task_id"], cookie=second)
        self.request(404, "/api/result/"+job["task_id"]+".png", cookie=second)
        self.invite.ledger.reserve("first", 23)
        self.invite.ledger.reserve("second", 23)
        self.assertEqual(self.request(200, "/api/tasks", data, first)[0], job)
        self.request(422, "/api/tasks", {**data, "request_id": "b"*32}, first)
        self.assertEqual(StudioInvite.load(self.file, self.root, self.budget).status()["remaining"], 0)

    def test_private_config(self):
        with self.assertRaises(ValueError):
            StudioInvite.load(self.file, self.root, {**self.budget, "max_fen": 92})
        with (patch("generation.studio_invite.time.time", return_value=self.invite.expires + 1),
              self.assertRaises(ValueError)):
            StudioInvite.load(self.file, self.root, self.budget)
        self.file.chmod(0o644)
        with self.assertRaises(ValueError):
            StudioInvite.load(self.file, self.root, self.budget)

    def test_qr_round_trip_and_no_overwrite(self):
        import cv2
        import numpy as np

        from generation import mobile_qr

        root = self.root / "qr"
        mobile_qr.create(root, self.budget, 1)
        with self.assertRaises(FileExistsError):
            mobile_qr.create(root, self.budget, 1)
        invite = StudioInvite.load(root / "invite.json", root, self.budget)
        for url in ("http://example.org", "https://example.org/path", "https://user@example.org"):
            with self.assertRaises(ValueError):
                mobile_qr.render(url, invite)
        png = mobile_qr.render("https://example.org/", invite)
        image = cv2.imdecode(np.frombuffer(png, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        url = cv2.QRCodeDetector().detectAndDecode(image)[0]
        origin, token = url.split("#")
        self.assertEqual(origin, "https://example.org/")
        self.assertTrue(invite.accepts(token))
        self.assertEqual(invite.status()["remaining"], 2)
