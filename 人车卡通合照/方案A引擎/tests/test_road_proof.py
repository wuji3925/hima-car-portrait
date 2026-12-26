"""只读回放进程在没有凭证、账本、图层与任何绘制客户端的环境中也能测边界。"""

import json
import tempfile
import threading
import unittest
from hashlib import sha256
from http.client import HTTPConnection
from pathlib import Path
from types import SimpleNamespace

from app import server
from app.road.proof import HOST, INDEX, Dossier, Proof, ReadOnly


class ProofBoundary(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.resources = {}
        for name in ("index.html", "review.css", "review.js", "data.js", "art/demo.png"):
            data = ("test " + name).encode()
            p = self.root / name
            p.parent.mkdir(exist_ok=True)
            p.write_bytes(data)
            self.resources[name] = sha256(data).hexdigest()
        self.index = self.root / "files.json"
        self.index.write_text(json.dumps(self.resources))
        self.web = server.StudioServer((HOST, 0), ReadOnly)
        self.web.films = SimpleNamespace(review=Dossier(self.root), config=lambda: Proof.options(True))
        self.web.road_review = True
        self.web.portraits = None
        worker = threading.Thread(target=self.web.serve_forever, args=(0.03,), daemon=True)
        worker.start()
        self.addCleanup(worker.join, 3)
        self.addCleanup(self.web.server_close)
        self.addCleanup(self.web.shutdown)

    def fetch(self, path, expected=200, method="GET", headers=None):
        client = HTTPConnection(*self.web.server_address, timeout=3)
        try:
            client.request(method, path, headers=headers or {})
            response = client.getresponse()
            data = response.read()
            self.assertEqual(expected, response.status, path)
            return data
        finally:
            client.close()

    def test_offline_only_and_no_classic_or_upload_switch(self):
        self.assertIn(b"studio.js", self.fetch("/road?classic=1"))
        options = json.loads(self.fetch("/road/studio-book"))["studio"]
        self.assertEqual(options, Proof.options(True))
        self.assertEqual(options["remaining"], 0)
        self.assertIsNone(options["consent"])
        for path in ("/road/films", "/road/films/a/draw", "/api/tasks", "/road/portraits"):
            for method in ("POST", "DELETE"):
                self.fetch(path, 405, method)
            self.fetch(path, 404)
        for header in ({"X-Forwarded-For": HOST}, {"X-Real-IP": HOST}, {"Host": "outside.invalid"}):
            self.fetch("/road/review/", 404, headers=header)
        self.fetch("/road/print/forbidden.png", 404)
        self.fetch("/road/print/g09-B11-F6-social-social.png", 404)

    def test_review_is_allowlisted_and_digest_checked(self):
        self.fetch("/road/review", 302)
        self.assertEqual(self.fetch("/road/review/"), b"test index.html")
        self.assertEqual(self.fetch("/road/review/art/demo.png"), b"test art/demo.png")
        (self.root / "art" / "unknown.png").write_bytes(b"not listed")
        (self.root / "review.js").write_bytes(b"changed")
        for name in ("files.json", "review.js", "../index.html", "art/unknown.png", "art/%2e%2e/index.html"):
            self.fetch("/road/review/" + name, 404)
        self.index.write_text(json.dumps({**self.resources, "../note.txt": "x"}))
        with self.assertRaises(ValueError):
            Dossier(self.root)

    def test_unrecognized_layer_fails_before_reading_the_detector(self):
        name = next(iter(INDEX["layers"]))
        (self.root / (name + ".png")).write_bytes(b"not an approved fictional layer")
        with self.assertRaisesRegex(ValueError, "来源"):
            Proof(self.root, self.root / "nonexistent.onnx")
