"""最小 ComfyUI 兼容假服务：那台电脑没开机也能验证协议与契约测试。

实现 /system_stats、/upload/image、/prompt、/history/{id}、/view 五个端点，
把上传图原样作为「生成结果」返回（模拟低 denoise 的 img2img），
用于验证 Provider 的报文、轮询、取图、套 alpha、拼接与车型 QA 全链路。

运行：
  cd 人车卡通合照/方案A引擎
  ../../.venv/bin/python -m generation.mock_comfy_server --port 8189
  COMFYUI_BASE_URL=http://127.0.0.1:8189 ../../.venv/bin/python -m generation.conformance --offline
"""
from __future__ import annotations

import argparse
import json
import sys
import uuid
from email.parser import BytesParser
from email import policy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit, parse_qs

ENGINE = Path(__file__).resolve().parent.parent
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

UPLOADS: dict[str, bytes] = {}
OUTPUTS: dict[str, bytes] = {}
JOBS: dict[str, dict] = {}
LAST_UPLOAD = {"name": None}
CORE_NODES = {
    "LoadImage", "CheckpointLoaderSimple", "KSampler", "VAEEncode",
    "VAEDecode", "CLIPTextEncode", "SaveImage",
}


class Handler(BaseHTTPRequestHandler):
    server_version = "MockComfy/1.0"

    def log_message(self, fmt, *args):
        if __import__("os").getenv("MOCK_COMFY_VERBOSE"):
            super().log_message(fmt, *args)

    def send_json(self, obj, status=200):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_bytes(self, data, mime="image/png"):
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urlsplit(self.path)
        path = unquote(u.path)
        if path == "/system_stats":
            return self.send_json({
                "system": {"comfyui_version": "mock-1.0", "os": "local"},
                "devices": [{"name": "mock-device", "vram_total": 0, "vram_free": 0}],
            })
        if path.startswith("/history/"):
            pid = path.rsplit("/", 1)[-1]
            job = JOBS.get(pid)
            return self.send_json({pid: job} if job else {})
        if path == "/view":
            q = parse_qs(u.query)
            name = q.get("filename", [""])[0]
            data = OUTPUTS.get(name)
            if data is None:
                data = UPLOADS.get(name)
            return self.send_bytes(data) if data is not None else self.send_json({"error": "not found"}, 404)
        if path == "/object_info":
            return self.send_json({k: {} for k in CORE_NODES})
        if path.startswith("/object_info/"):
            cls = unquote(path.rsplit("/", 1)[-1])
            if cls not in CORE_NODES:
                return self.send_json({}, 404)
            if cls == "CheckpointLoaderSimple":
                return self.send_json({cls: {"input": {"required": {
                    "ckpt_name": [["v1-5-pruned-emaonly.safetensors"]]}}}})
            return self.send_json({cls: {"input": {"required": {}}}})
        return self.send_json({"error": "not found"}, 404)

    def do_POST(self):
        n = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(n) if n else b""
        path = unquote(urlsplit(self.path).path)
        if path == "/upload/image":
            ctype = self.headers.get("Content-Type", "")
            msg = BytesParser(policy=policy.default).parsebytes(
                b"Content-Type: " + ctype.encode() + b"\r\nMIME-Version: 1.0\r\n\r\n" + body
            )
            payload = b""
            for part in msg.iter_parts():
                if part.get_param("name", header="content-disposition") == "image":
                    payload = part.get_payload(decode=True) or b""
            name = f"mock_{uuid.uuid4().hex[:10]}.png"
            UPLOADS[name] = payload
            LAST_UPLOAD["name"] = name
            return self.send_json({"name": name, "subfolder": "", "type": "input"})
        if path == "/prompt":
            data = json.loads(body.decode("utf-8"))
            graph = data.get("prompt", {})
            pid = uuid.uuid4().hex
            filename = f"out_{pid[:10]}.png"
            OUTPUTS[filename] = UPLOADS.get(LAST_UPLOAD["name"], b"")
            output_node = "8"
            JOBS[pid] = {
                "outputs": {output_node: {"images": [
                    {"filename": filename, "subfolder": "", "type": "output"}
                ]}},
                "status": {"completed": True, "status_str": "success", "messages": []},
                "prompt_graph_nodes": len(graph),
            }
            return self.send_json({"prompt_id": pid, "number": 1, "node_errors": {}})
        return self.send_json({"error": "not found"}, 404)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8189)
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args()
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"Mock ComfyUI: http://{args.host}:{args.port}/", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
