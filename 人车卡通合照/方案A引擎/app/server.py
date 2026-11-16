"""方案 A · 上线形态的移动端单页服务（原型）。

设计对齐小红书小组件的约束：单页面状态切换、素材按需从服务端取、
生成走异步任务 ID + 轮询、密钥只留服务端、结果可保存/复用。

启动：
  ./.venv/bin/python 人车卡通合照/方案A引擎/app/server.py --port 8790
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
import sys
import threading
import time
import traceback
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

APP = Path(__file__).resolve().parent
ENGINE = APP.parent
sys.path.insert(0, str(ENGINE))

import build_manifest as mf
import compose as cp
import head_pipeline as hp
import labeling
import qa

RESULTS = APP / "results"
HEADS = RESULTS / "heads"
POSTERS = RESULTS / "posters"
for d in (RESULTS, HEADS, POSTERS):
    d.mkdir(parents=True, exist_ok=True)

MANIFEST = mf.load_or_build()
TASKS: dict[str, dict] = {}
PHOTOS: dict[str, tuple[bytes, float]] = {}
TASK_INDEX: dict[str, str] = {}
LOCK = threading.Lock()
TTL = 30 * 60

STAGES = {
    "queued": "已接收，等待处理",
    "checking": "正在检查照片",
    "cutting": "正在定位与裁剪头部",
    "cartoonizing": "正在生成卡通头部",
    "fitting": "正在对齐领口与色调",
    "composing": "正在合成人车海报",
    "qa": "正在校验车型一致性",
    "done": "已完成",
    "failed": "生成失败",
}


def clean_expired() -> None:
    now = time.time()
    with LOCK:
        for k in [k for k, (_, t) in PHOTOS.items() if now - t > TTL]:
            PHOTOS.pop(k, None)
        for k in [k for k, v in TASKS.items() if now - v["created"] > TTL]:
            TASKS.pop(k, None)


def set_stage(task_id: str, stage: str, **extra) -> None:
    with LOCK:
        t = TASKS.get(task_id)
        if not t:
            return
        t["stage"] = stage
        t["message"] = STAGES.get(stage, stage)
        t["updated"] = time.time()
        t.update(extra)


def config_payload() -> dict:
    ready = []
    for mid, v in MANIFEST["vehicles"].items():
        fitted = [lid for lid, look in MANIFEST["looks"].items() if mid in look["适配"]]
        colors = [{"name": c, "status": x["status"], "accepted": x["accepted"]}
                  for c, x in v["variants"].items()]
        ready.append({
            "id": mid, "name": v["model"], "category": v.get("category"),
            "colors": sorted(colors, key=lambda c: not c["accepted"]),
            "fitted_looks": fitted,
            "ready": bool(fitted and any(c["accepted"] for c in colors)),
        })
    ready.sort(key=lambda m: not m["ready"])
    from generation import registry, specs
    generation = {
        "chain": registry.chain(),
        "fallback": registry.fallback_name(),
        "spec_version": specs.spec_version(),
        "providers": registry.list_providers(),
        "spec_problems": specs.validate_specs(),
        "looks_with_spec": len(specs.load_specs()["looks"]),
    }
    return {
        "canvas": MANIFEST["canvas"],
        "generation": generation,
        "models": ready,
        "looks": [{"id": k, "name": f"{v['性别']} · {v['名称']}", "mode": v["分层模式"]}
                  for k, v in MANIFEST["looks"].items()],
        "backgrounds": [{"name": k, "kind": v["kind"]}
                        for k, v in MANIFEST["backgrounds"].items()],
        "ai_available": bool(os.getenv("DASHSCOPE_API_KEY") and os.getenv("DASHSCOPE_WORKSPACE_ID")),
        "release_gate": MANIFEST["rules"]["release_gate"],
        "note": "只展示有站位参数的车型可直接生成；其余车型需先补 V4 站位与车色审图。",
    }


def decode_data_url(value: str) -> bytes:
    if not isinstance(value, str) or "," not in value:
        raise ValueError("照片数据格式不正确。")
    return base64.b64decode(value.split(",", 1)[1])


def reference_head(look_id: str):
    look = MANIFEST["looks"].get(look_id)
    if not look or not look.get("示例头部"):
        return None
    p = mf.resolve(look["示例头部"])
    from PIL import Image
    return Image.open(p).convert("RGBA")


def target_head_size(look_id: str) -> tuple[int, int]:
    look = MANIFEST["looks"][look_id]
    if look["分层模式"] == "separate":
        from PIL import Image
        p = mf.resolve(look["示例头部"])
        return Image.open(p).size
    f = look["示例头部原图框"]
    return (f[2] - f[0], f[3] - f[1])


def run_task(task_id: str) -> None:
    with LOCK:
        job = dict(TASKS[task_id])
    try:
        params = job["params"]
        model, color = params["model"], params["color"]
        look_id, background = params["look"], params["background"]
        reuse = params.get("reuse_head_from")
        head_path = None
        diagnostics = {"mode": "sample", "note": "使用项目示例人物，未处理上传照片"}

        if params.get("sample"):
            set_stage(task_id, "fitting")
        elif reuse and reuse in TASKS and TASKS[reuse].get("head_path"):
            # 换车/换色/换场景复用同一张头部，不重复卡通化、不重复计费。
            head_path = Path(TASKS[reuse]["head_path"])
            diagnostics = {"mode": "reuse", "note": "复用上一张已生成的头部"}
            set_stage(task_id, "fitting")
        else:
            set_stage(task_id, "checking")
            with LOCK:
                photo = PHOTOS.get(job["photo_id"])
            if not photo:
                raise ValueError("照片已过期，请重新上传。")
            photo_bytes = photo[0]
            set_stage(task_id, "cutting")
            set_stage(task_id, "cartoonizing")
            result = hp.prepare_head(
                photo_bytes,
                target_size=target_head_size(look_id),
                mode=params.get("cartoon_mode", "npr"),
                manual_box=params.get("box"),
                reference_head=reference_head(look_id),
                look_id=look_id,
            )
            head_path = HEADS / f"{task_id}.png"
            result.image.save(head_path, "PNG")
            (RESULTS / f"{task_id}_head_preview.png").write_bytes(
                png_bytes(result.preview)
            )
            diagnostics = result.diagnostics
            set_stage(task_id, "fitting")

        set_stage(task_id, "composing")
        composed = cp.compose(
            MANIFEST,
            model_id=model, color=color, look_id=look_id, background=background,
            head_override=head_path,
        )
        set_stage(task_id, "qa")
        report = qa.verify(composed, MANIFEST["rules"])
        if report["verdict"] != "PASS":
            raise RuntimeError("；".join(report["reject_reasons"]) or "车型一致性校验未通过")

        meta = labeling.build_metadata(composed.combo)
        meta["AIGC_QA_Verdict"] = report["verdict"]
        meta["AIGC_HeadMode"] = diagnostics.get("used_mode", diagnostics.get("mode", "sample"))
        meta["AIGC_Provider"] = diagnostics.get("provider", "local-npr")
        meta["AIGC_PromptHash"] = diagnostics.get("prompt_hash", "")
        meta["AIGC_SpecVersion"] = diagnostics.get("spec_version", "")
        meta["AIGC_SpecReviewed"] = str(diagnostics.get("spec_reviewed", False))
        meta["AIGC_VehicleSHA256"] = composed.combo["vehicle_sha256"]
        poster = POSTERS / f"{task_id}.png"
        labeling.save_png(composed.image, poster, meta)

        set_stage(task_id, "done", verdict="PASS", qa=report["measurements"],
                  diagnostics=diagnostics, result_url=f"/api/result/{task_id}.png",
                  head_preview_url=(f"/api/head/{task_id}.png" if not params.get("sample") else None),
                  head_path=str(head_path) if head_path else None,
                  metadata={k: v for k, v in meta.items() if k.startswith("AIGC")})
    except Exception as exc:
        traceback.print_exc()
        set_stage(task_id, "failed", reason=str(exc)[:400])


def png_bytes(im) -> bytes:
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


class Handler(BaseHTTPRequestHandler):
    server_version = "PlanAApp/1.0"

    def log_message(self, fmt, *args):
        if os.getenv("APP_VERBOSE"):
            super().log_message(fmt, *args)

    def send(self, status: int, mime: str, body: bytes, cache: str = "no-store"):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def json(self, status: int, obj):
        self.send(status, "application/json; charset=utf-8",
                  json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def body(self) -> dict:
        n = int(self.headers.get("Content-Length", "0"))
        if not 0 < n <= 24_000_000:
            raise ValueError("请求体过大。")
        return json.loads(self.rfile.read(n).decode("utf-8"))

    def do_GET(self):
        clean_expired()
        path = unquote(urlsplit(self.path).path)
        if path in ("/", "/index.html"):
            return self.send(200, "text/html; charset=utf-8", (APP / "index.html").read_bytes())
        if path == "/app.js":
            return self.send(200, "application/javascript; charset=utf-8", (APP / "app.js").read_bytes())
        if path == "/style.css":
            return self.send(200, "text/css; charset=utf-8", (APP / "style.css").read_bytes())
        if path == "/api/config":
            return self.json(200, config_payload())
        if path.startswith("/api/tasks/"):
            tid = path.rsplit("/", 1)[-1]
            with LOCK:
                t = TASKS.get(tid)
                payload = None if not t else {k: v for k, v in t.items()
                                              if k not in ("params", "photo_id", "created",
                                                           "updated", "head_path")}
            return self.json(200, payload) if payload else self.json(404, {"error": "任务不存在"})
        if path.startswith("/api/result/") and path.endswith(".png"):
            tid = path.rsplit("/", 1)[-1][:-4]
            p = POSTERS / f"{tid}.png"
            return self.send(200, "image/png", p.read_bytes()) if p.exists() else self.json(404, {"error": "结果不存在"})
        if path.startswith("/api/head/") and path.endswith(".png"):
            tid = path.rsplit("/", 1)[-1][:-4]
            p = RESULTS / f"{tid}_head_preview.png"
            return self.send(200, "image/png", p.read_bytes()) if p.exists() else self.json(404, {"error": "头部预览不存在"})
        return self.json(404, {"error": "not found"})

    def do_POST(self):
        clean_expired()
        path = unquote(urlsplit(self.path).path)
        try:
            data = self.body()
        except (ValueError, json.JSONDecodeError) as exc:
            return self.json(400, {"error": str(exc)})

        if path == "/api/inspect":
            try:
                raw = decode_data_url(data.get("photo", ""))
                photo = hp.decode_photo(raw)
                import numpy as np
                face = hp.detect_face(np.asarray(photo))
                box = hp.expand_head_box(face, photo.width, photo.height)
                pid = uuid.uuid4().hex
                with LOCK:
                    PHOTOS[pid] = (raw, time.time())
                preview = photo.copy()
                preview.thumbnail((720, 720))
                from PIL import ImageDraw
                d = ImageDraw.Draw(preview)
                sx, sy = preview.width / photo.width, preview.height / photo.height
                d.rectangle([box[0] * sx, box[1] * sy, (box[0] + box[2]) * sx,
                             (box[1] + box[3]) * sy], outline=(255, 90, 70), width=4)
                buf = io.BytesIO()
                preview.save(buf, "JPEG", quality=86)
                return self.json(200, {
                    "photo_id": pid,
                    "face_box": [face[0] / photo.width, face[1] / photo.height,
                                 face[2] / photo.width, face[3] / photo.height],
                    "head_box": box,
                    "preview": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode(),
                    "detected": True,
                })
            except Exception as exc:
                return self.json(422, {"error": str(exc)})

        if path == "/api/tasks":
            params = {
                "model": data.get("model", "stelato-g9"),
                "color": data.get("color", "墨岭绿"),
                "look": data.get("look", "M1"),
                "background": data.get("background", "茶卡盐湖"),
                "cartoon_mode": data.get("cartoon_mode", "npr"),
                "sample": bool(data.get("sample")),
                "box": data.get("box"),
                "reuse_head_from": data.get("reuse_head_from"),
            }
            photo_id = data.get("photo_id", "")
            if not params["sample"] and not params["reuse_head_from"] and photo_id not in PHOTOS:
                return self.json(400, {"error": "照片已过期，请重新上传。"})
            key = hashlib.sha256(json.dumps(
                {**params, "photo_id": "" if params["sample"] else photo_id},
                ensure_ascii=False, sort_keys=True).encode()).hexdigest()
            with LOCK:
                existing = TASK_INDEX.get(key)
                if existing and existing in TASKS and TASKS[existing]["stage"] == "done":
                    return self.json(200, {"task_id": existing, "cached": True})
            tid = uuid.uuid4().hex
            with LOCK:
                TASKS[tid] = {"task_id": tid, "stage": "queued",
                              "message": STAGES["queued"], "created": time.time(),
                              "updated": time.time(), "params": params, "photo_id": photo_id}
                TASK_INDEX[key] = tid
            threading.Thread(target=run_task, args=(tid,), daemon=True).start()
            return self.json(202, {"task_id": tid, "cached": False})

        return self.json(404, {"error": "not found"})


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=int(os.getenv("APP_PORT", "8790")))
    p.add_argument("--host", default=os.getenv("APP_HOST", "127.0.0.1"))
    args = p.parse_args()
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"方案 A App: http://{args.host}:{args.port}/", flush=True)
    print("AI 生图通道:", "已配置" if config_payload()["ai_available"] else "未配置（默认本地卡通化）", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
