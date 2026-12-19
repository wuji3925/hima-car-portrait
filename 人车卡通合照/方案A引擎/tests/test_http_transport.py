"""只用内存中的虚构响应，验证同步生图传输与回执。"""
import base64
from http.client import IncompleteRead
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import urllib.error

from PIL import Image

from generation.contracts import TransportError
from generation.person_request import get_provider, make_request
from generation.person_runner import UnconfirmedSubmission, run_person
from generation.providers import http_json


class ShortResponse(io.BytesIO):
    def __init__(self, payload, headers=None):
        super().__init__(payload)
        self.headers = headers or {}

    def read1(self, size):
        return super().read(min(size, 11))


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, ARK_API_KEY="offline-only"))
        self.send = self.enterContext(patch("urllib.request.urlopen"))
        self.provider = get_provider("seedream55_person")
        buffer = io.BytesIO()
        Image.new("RGBA", (32, 64), "#123456").save(buffer, "PNG")
        self.png = buffer.getvalue()
        self.req = make_request(self.png, "M3", {}, cropped=True)
        self.data = {"data": [{"b64_json": base64.b64encode(self.png).decode()}]}

    def test_short_reads_and_receipt_allowlist(self):
        body = json.dumps(dict(self.data, usage={
            "input_images": 2, "generated_images": 1, "private": "hidden",
        })).encode()
        self.send.return_value = ShortResponse(body, {
            "X-Request-Id": "id-1", "Content-Length": str(len(body)), "Other": "hidden",
        })
        with patch.object(http_json, "_MAX_RESPONSE_BYTES", len(body)):
            result = self.provider.generate(self.req)
        self.assertEqual(result.image.size, (32, 64))
        self.assertEqual(result.parameters["usage"], {"input_images": 2, "generated_images": 1})
        self.assertEqual(result.parameters["request_id"], "id-1")
        self.assertNotIn("hidden", repr(result.parameters))
        self.send.assert_called_once()
        request = self.send.call_args.args[0]
        self.assertEqual(request.get_header("Authorization"), "Bearer offline-only")
        self.assertNotIn("Authorization", request.headers)  # 不转发到重定向目标

    def test_receipt_validation_and_bytesio_compatibility(self):
        for usage, expected in [
            (None, None), ([], None), ({"generated_images": True, "input_images": -1}, None),
            ({"generated_images": 1.0, "input_images": 0}, {"input_images": 0}),
        ]:
            with self.subTest(usage=usage):
                body = json.dumps(dict(self.data, request_id="body-id", usage=usage)).encode()
                self.send.return_value = ShortResponse(body, {"X-Request-Id": "header-id"})
                meta = self.provider.generate(self.req).parameters
                self.assertEqual(meta["request_id"], "body-id")
                self.assertEqual(meta.get("usage"), expected)
                if expected is None:
                    self.assertNotIn("usage", meta)
        for response in (io.BytesIO(json.dumps(self.data).encode()),
                         ShortResponse(json.dumps(self.data).encode(), {"X-Request-Id": "private url"})):
            self.send.return_value = response
            self.assertIsNone(self.provider.generate(self.req).parameters["request_id"])

    def test_reject_truncation_and_oversized_responses(self):
        body = json.dumps(self.data).encode()
        for header, limit in [
            (str(len(body) + 1), len(body) + 1), ("invalid", len(body)),
            (str(len(body)), len(body) - 1), (None, len(body) - 1),
        ]:
            with self.subTest(header=header), patch.object(http_json, "_MAX_RESPONSE_BYTES", limit):
                self.send.reset_mock()
                self.send.return_value = ShortResponse(body, {"Content-Length": header})
                with self.assertRaises(TransportError):
                    self.provider.generate(self.req)
                self.send.assert_called_once()

    def test_incomplete_read_does_not_resubmit(self):
        self.send.return_value = ShortResponse(b"")
        self.send.return_value.read1 = unittest.mock.Mock(side_effect=IncompleteRead(b"private"))
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(TransportError, "IncompleteRead"):
                run_person(self.req, self.provider.name, directory)
            record = json.loads((Path(directory) / "generation.json").read_text())
            self.assertEqual(record["stage"], "submitting")
            self.assertNotIn("private", repr(record))
            with self.assertRaises(UnconfirmedSubmission):
                run_person(self.req, self.provider.name, directory)
        self.send.assert_called_once()

    def test_read_deadline_and_private_errors(self):
        self.send.return_value = ShortResponse(json.dumps(self.data).encode())
        self.provider.cfg["timeout_seconds"] = 1
        with patch.object(http_json.time, "monotonic", side_effect=[0, 0, 0, 2]):
            with self.assertRaisesRegex(TransportError, "TimeoutError"):
                self.provider.generate(self.req)
        self.send.assert_called_once()
        self.assertEqual(self.send.call_args.kwargs["timeout"], 1)
        for response in [
            urllib.error.HTTPError("https://invalid/", 429, "private", {}, io.BytesIO()),
            urllib.error.URLError("private"), ConnectionResetError("private"), TimeoutError("private"),
            io.BytesIO(b"private"), io.BytesIO(b"\xffprivate"), io.BytesIO(b"[]"),
        ]:
            with self.subTest(response=type(response)):
                self.send.reset_mock()
                self.send.side_effect = [response]
                with self.assertRaises(TransportError) as failure:
                    self.provider.generate(self.req)
                self.assertNotIn("private", str(failure.exception))
                self.assertIsNone(failure.exception.__cause__)
                self.send.assert_called_once()

    def test_image_url_uses_identical_limits_and_never_resubmits(self):
        self.provider.cfg["response"] = {"kind": "url", "path": "url"}
        url = "https://example.invalid/image?private"
        body = json.dumps({"url": url}).encode()
        self.send.side_effect = [ShortResponse(body), ShortResponse(self.png)]
        with patch.object(http_json, "_MAX_RESPONSE_BYTES", len(self.png) - 1):
            with self.assertRaisesRegex(TransportError, "响应过大"):
                self.provider.generate(self.req)
        self.assertEqual(self.send.call_count, 2)
        self.assertEqual(self.send.call_args.args[0], url)
