"""随机人车合照测试版。SQLite 单队列，私有任务目录，整人生成。"""
from __future__ import annotations

import argparse
import base64
import io
import json
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
import traceback
import uuid
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from PIL import Image

APP = Path(__file__).resolve().parent
ENGINE = APP.parent
sys.path.insert(0, str(ENGINE))
import build_manifest as mf
import compose
import head_pipeline as hp
import labeling
import qa
from generation import person, registry
from app import road

ROOT = APP / "results"
ROOT.mkdir(exist_ok=True)
DB = ROOT / "jobs.sqlite3"
MANIFEST = mf.load_or_build()
PHOTO_TTL = 1800
RESULT_TTL = 86400
WAKE = threading.Event()
SUBMIT_LOCK = threading.Lock()
STAGES = {"queued": "等待创作", "generating": "正在绘制你的角色",
          "composing": "正在搭配爱车和风景", "done": "你的合照好了", "failed": "这次没能完成"}


def connection():
    db = sqlite3.connect(DB, timeout=20)
    db.row_factory = sqlite3.Row
    return db


def initialize():
    with connection() as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE IF NOT EXISTS photos (id TEXT PRIMARY KEY, owner TEXT, created REAL)")
        db.execute("""CREATE TABLE IF NOT EXISTS jobs (
            id TEXT PRIMARY KEY, owner TEXT, request_key TEXT, photo TEXT, created REAL,
            expires REAL, stage TEXT, choice TEXT, error TEXT, diagnostics TEXT)""")
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS dedupe ON jobs(owner,request_key)")
        db.execute("UPDATE jobs SET stage='queued' WHERE stage IN ('generating','composing')")


def update(job, stage, **extra):
    values = {"stage": stage, **extra}
    with connection() as db:
        db.execute("UPDATE jobs SET " + ",".join(k + "=?" for k in values) + " WHERE id=?",
                   [*values.values(), job])


def clean():
    now = time.time()
    with connection() as db:
        for row in db.execute("SELECT id FROM photos WHERE created<?", (now - PHOTO_TTL,)).fetchall():
            active = db.execute("SELECT 1 FROM jobs WHERE photo=? AND stage IN ('queued','generating','composing')",
                                (row["id"],)).fetchone()
            if not active:
                (ROOT / (row["id"] + ".jpg")).unlink(missing_ok=True)
                db.execute("DELETE FROM photos WHERE id=?", (row["id"],))
        for row in db.execute("SELECT id FROM jobs WHERE expires<?", (now,)).fetchall():
            import shutil
            shutil.rmtree(ROOT / row["id"], ignore_errors=True)
            db.execute("DELETE FROM jobs WHERE id=?", (row["id"],))


def choose(gender):
    candidates = [lid for lid, spec in person.specs()["looks"].items() if spec["gender"] == gender]
    if not candidates:
        raise ValueError("请选择男生或女生")
    look = secrets.choice(candidates)
    vehicles = [(mid, color) for mid, model in MANIFEST["vehicles"].items()
                if mid in MANIFEST["looks"][look]["适配"]
                and not MANIFEST["looks"][look]["适配"][mid].get("限定入口")
                for color, variant in model["variants"].items() if variant["accepted"]]
    if not vehicles:
        raise ValueError("暂时没有可用车型，请稍后再来")
    # 按车型抽取，再按该车型已放行的车色抽取，避免车色多的车型占据概率。
    model = secrets.choice(sorted({mid for mid, _ in vehicles}))
    color = secrets.choice([c for mid, c in vehicles if mid == model])
    return {"model": model, "color": color, "look": look,
            "background": secrets.choice(list(MANIFEST["backgrounds"])),
            "gender": gender, "manifest_version": MANIFEST["generated_at"],
            "person_spec_version": person.specs()["version"]}


def road_online():
    return bool(os.getenv("COMFYUI_BASE_URL") and registry.get_provider("comfyui").available())


def run_job(job):
    folder = ROOT / job["id"]
    folder.mkdir(exist_ok=True)
    choice = json.loads(job["choice"])
    look = choice["look"]
    if (choice["manifest_version"] != MANIFEST["generated_at"]
            or choice["person_spec_version"] != person.specs()["version"]):
        raise ValueError("创作素材已更新，请重新提交")
    if "road" in choice and (not os.getenv("COMFYUI_BASE_URL")
                              or choice != road.choice_for(choice["road"], MANIFEST)):
        raise ValueError("创作配置已更新，请重新确认")
    update(job["id"], "generating")
    photo = (ROOT / (job["photo"] + ".jpg")).read_bytes()
    result = folder / "person.png"
    if not result.exists():
        result, info = person.generate(photo, look, MANIFEST, folder,
            lambda info: update(job["id"], "generating", diagnostics=json.dumps(info)))
    update(job["id"], "composing")
    if "road" in choice:
        image, metadata, report = road.render(choice, MANIFEST, result)
    else:
        composed = compose.compose(MANIFEST, model_id=choice["model"], color=choice["color"],
            look_id=look, background=choice["background"], person_override=result)
        report = qa.verify(composed, MANIFEST["rules"])
        if report["verdict"] != "PASS":
            raise ValueError("作品校验未通过，请换一套再试")
        image = composed.image
        metadata = labeling.build_metadata(composed.combo)
    (folder / "qa.json").write_text(json.dumps(report, ensure_ascii=False))
    metadata["AIGC_PersonSpecVersion"] = person.specs()["version"]
    provenance = json.loads((folder / "remote.json").read_text())
    metadata["AIGC_Provider"] = "comfyui"
    metadata["AIGC_Model"] = provenance["model"]
    metadata["AIGC_PromptHash"] = provenance["prompt_hash"]
    labeling.save_png(image, folder / "poster.png", metadata)
    update(job["id"], "done")


def work():
    while True:
        job = None
        try:
            clean()
            with connection() as db:
                row = db.execute("SELECT * FROM jobs WHERE stage='queued' ORDER BY created LIMIT 1").fetchone()
            if not row:
                WAKE.wait(3)
                WAKE.clear()
                continue
            job = dict(row)
            run_job(job)
        except Exception as exc:
            traceback.print_exc()
            if job:
                update(job["id"], "failed", error="这次创作中断，请重新试一次")
            time.sleep(1)


class StudioServer(ThreadingHTTPServer):
    # 同一时间打开多份行程，每份会并行取脚本、样片和题库。
    request_queue_size = 48


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(30)

    def log_message(self, fmt, *args):
        if os.getenv("APP_VERBOSE") and not getattr(self, "path", "").startswith(("/road/portraits", "/road/films")):
            super().log_message(fmt, *args)

    def owner(self):
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie", ""))
        except Exception:
            pass
        token = cookie["hima_session"].value if "hima_session" in cookie else ""
        if not re.fullmatch("[a-f0-9]{64}", token):
            token = secrets.token_hex(32)
        return token

    def send(self, status, mime, payload):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
            "default-src 'self'; img-src 'self' data: blob:; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'")
        secure = "; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else ""
        self.send_header("Set-Cookie", "hima_session=" + self.session +
                         "; HttpOnly; SameSite=Lax; Path=/; Max-Age=86400" + secure)
        self.end_headers()
        try:
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def json(self, status, obj):
        self.send(status, "application/json; charset=utf-8", json.dumps(obj, ensure_ascii=False).encode())

    def do_GET(self):
        self.session = self.owner()
        path = urlsplit(self.path).path
        if path.startswith("/road/films/"):
            from app.road.films import dispatch
            return dispatch(self, path)
        if path.startswith("/road/portraits/"):
            from app.road.portraits import dispatch
            return dispatch(self, path)
        if path == "/road" or path.startswith("/road/"):
            return road.serve(self, path, MANIFEST, (path == "/road/classic-book" or
                (path == "/road/book" and not road.local_review(self))) and road_online())
        if getattr(self.server, "films", None):
            if path == "/":
                self.send_response(302)
                self.send_header("Location", "/road")
                self.end_headers()
                return
            return self.json(404, {"error": "此服务仅用于旅行照相馆"})
        static = {"/": ("index.html", "text/html; charset=utf-8"),
                  "/app.js": ("app.js", "text/javascript; charset=utf-8"),
                  "/style.css": ("style.css", "text/css; charset=utf-8")}
        if path in static:
            name, mime = static[path]
            return self.send(200, mime, (APP / name).read_bytes())
        if path == "/favicon.ico":
            return self.send(204, "image/x-icon", b"")
        if path == "/cover.jpg":
            return self.send(200, "image/jpeg", (APP / "assets/cover.jpg").read_bytes())
        if path == "/api/config":
            return self.json(200, {"mode": "ComfyUI 体验版",
                "looks": person.specs()["looks"], "photo_minutes": 30, "result_hours": 24})
        if path.startswith("/api/tasks/") or path.startswith("/api/result/"):
            tid = path.rsplit("/", 1)[-1].removesuffix(".png")
            if not re.fullmatch("[a-f0-9]{32}", tid):
                return self.json(404, {"error": "作品不存在"})
            with connection() as db:
                row = db.execute("SELECT * FROM jobs WHERE id=? AND owner=? AND expires>?",
                                 (tid, self.session, time.time())).fetchone()
            if not row:
                return self.json(404, {"error": "作品已过期或不属于当前浏览器"})
            if path.startswith("/api/result/"):
                file = ROOT / tid / "poster.png"
                if row["stage"] != "done" or not file.exists():
                    return self.json(404, {"error": "作品尚未完成"})
                return self.send(200, "image/png", file.read_bytes())
            choice = json.loads(row["choice"])
            with connection() as db:
                ahead = db.execute("SELECT COUNT(*) FROM jobs WHERE created<? AND stage IN ('queued','generating','composing')",
                                   (row["created"],)).fetchone()[0]
            return self.json(200, {"id": tid, "stage": row["stage"], "message": STAGES[row["stage"]],
                **({"trip": choice["road"]} if "road" in choice else {}),
                "ahead": ahead, "error": row["error"], "choice": {
                    "model": MANIFEST["vehicles"][choice["model"]]["model"], "color": choice["color"],
                    "look": person.specs()["looks"][choice["look"]]["name"], "background": choice["background"]},
                "result_url": "/api/result/" + tid + ".png"})
        return self.json(404, {"error": "页面不存在"})

    def do_DELETE(self):
        self.session = self.owner()
        origin = self.headers.get("Origin")
        if origin and origin != "http://" + self.headers.get("Host", ""):
            return self.json(403, {"error": "请从当前照相馆操作"})
        path = urlsplit(self.path).path
        if path.startswith("/road/films/"):
            from app.road.films import dispatch
        else:
            from app.road.portraits import dispatch
        return dispatch(self, path)

    def do_POST(self):
        self.session = self.owner()
        try:
            origin = self.headers.get("Origin")
            if origin and urlsplit(origin).netloc != self.headers.get("Host"):
                return self.json(403, {"error": "请从当前网页提交"})
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 5_000_000:
                return self.json(413, {"error": "请选择较小的照片"})
            if "application/json" not in self.headers.get("Content-Type", ""):
                return self.json(415, {"error": "提交格式不正确"})
            data = json.loads(self.rfile.read(length))
            path = urlsplit(self.path).path
            if not isinstance(data, dict):
                raise ValueError("提交格式不正确")
            if path == "/road/films" or path.startswith("/road/films/"):
                from app.road.films import dispatch
                return dispatch(self, path, data)
            if getattr(self.server, "films", None):
                return self.json(404, {"error": "此服务仅用于旅行照相馆"})
            if path in ("/road/portraits", "/road/preload"):
                from app.road.portraits import dispatch
                return dispatch(self, path, data)
            trip = path in ("/road/photos", "/road/tasks")
            if trip:
                expected = {"consent", "image"} if path == "/road/photos" else {
                    "consent", "photo_id", "request_id", "trip"}
                if data.keys() != expected or data.get("consent") != road.CONSENT:
                    raise ValueError("请确认当前照片用途后再提交")
            if path in ("/api/photos", "/road/photos"):
                if trip and not road_online():
                    return self.json(503, {"error": "绘图机暂时离线，仍可保存示例海报"})
                if not isinstance(data.get("image"), str) or "," not in data["image"]:
                    raise ValueError("请重新选一张照片")
                raw = base64.b64decode(data["image"].split(",", 1)[1], validate=True)
                photo = hp.decode_photo(raw)
                # 首版使用单人正面照片，先检出清晰面部再接收。
                import numpy as np
                face = hp.detect_face(np.asarray(photo), require_single=trip)
                if trip:
                    x, y, w, h = hp.expand_head_box(face, *photo.size, widen=.45, above=.75, below=.65)
                    photo = photo.crop((x, y, x+w, y+h))
                    photo.thumbnail((1024, 1024))
                pid = ("road-" if trip else "") + uuid.uuid4().hex
                with SUBMIT_LOCK:
                    with connection() as db:
                        count = db.execute("SELECT COUNT(*) FROM photos WHERE owner=?", (self.session,)).fetchone()[0]
                        total = db.execute("SELECT COUNT(*) FROM photos").fetchone()[0]
                        if count >= 10 or total >= 100:
                            return self.json(429, {"error": "照片上传较多，请稍后再来"})
                        photo.save(ROOT / (pid + ".jpg"), "JPEG", quality=93)
                        db.execute("INSERT INTO photos VALUES (?,?,?)", (pid, self.session, time.time()))
                return self.json(200, {"photo_id": pid})
            if path in ("/api/tasks", "/road/tasks"):
                if trip != str(data.get("photo_id")).startswith("road-"):
                    raise ValueError("请在当前入口重新上传照片")
                key = str(data.get("request_id", ""))
                if not re.fullmatch("[a-f0-9-]{20,64}", key):
                    raise ValueError("请刷新页面后重试")
                with SUBMIT_LOCK, connection() as db:
                    found = db.execute("SELECT id,choice,photo FROM jobs WHERE owner=? AND request_key=?",
                                       (self.session, key)).fetchone()
                    if found:
                        old = json.loads(found["choice"])
                        if (trip != ("road" in old) or (trip and
                                (old["road"] != data["trip"] or found["photo"] != data["photo_id"]))):
                            raise ValueError("请勿重复使用其他作品的提交编号")
                        return self.json(200, {"task_id": found["id"]})
                    photo = db.execute("SELECT * FROM photos WHERE id=? AND owner=? AND created>?",
                        (data.get("photo_id"), self.session, time.time() - PHOTO_TTL)).fetchone()
                    if not photo:
                        raise ValueError("照片已过期，请重新上传")
                    active = db.execute("SELECT COUNT(*) FROM jobs WHERE stage IN ('queued','generating','composing')").fetchone()[0]
                    own = db.execute("SELECT COUNT(*) FROM jobs WHERE owner=? AND created>?",
                                     (self.session, time.time() - 1800)).fetchone()[0]
                    if active >= 12 or own >= 6:
                        return self.json(429, {"error": "创作任务较多，请稍后再试"})
                    if trip:
                        choice = road.choice_for(data["trip"], MANIFEST)
                        if not road_online():
                            return self.json(503, {"error": "绘图机暂时离线，仍可保存示例海报"})
                    else:
                        choice = choose(data.get("gender"))
                    tid = uuid.uuid4().hex
                    db.execute("INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (tid, self.session, key, photo["id"], time.time(), time.time() + RESULT_TTL,
                         "queued", json.dumps(choice, ensure_ascii=False), None, None))
                WAKE.set()
                return self.json(202, {"task_id": tid})
            return self.json(404, {"error": "接口不存在"})
        except (ValueError, KeyError, TypeError, OSError) as exc:
            return self.json(422, {"error": str(exc)[:160]})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8790)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--road-review", action="store_true", help="仅在本机展示五界待审模板")
    parser.add_argument("--road-selfie", type=Path, metavar="MODELS", help="旅行新刊本机自拍模型目录")
    parser.add_argument("--road-seedream", action="store_true", help="在本机自拍入口显式启用火山绘图，需新额度")
    parser.add_argument("--road-ark", type=Path, metavar="YUNET", help="在隔离的本机入口启用火山方舟双图整人")
    parser.add_argument("--road-ledger", type=Path, help="整人试用的共用限额目录")
    args = parser.parse_args()
    if args.road_ark and (not args.road_review or args.road_selfie or args.road_seedream or not args.road_ledger):
        parser.error("--road-ark 需要独立的本机 --road-review 和 --road-ledger，不与头像模式混用")
    if args.road_seedream and not args.road_selfie:
        parser.error("--road-seedream 需要本机 --road-review --road-selfie MODELS")
    if args.road_selfie and not args.road_review:
        parser.error("--road-selfie 仅适用于 --road-review")
    if args.road_review and args.host != "127.0.0.1":
        parser.error("旅行人格内部试样仅支持本机回环地址")
    server_class = StudioServer if args.road_ark else ThreadingHTTPServer
    server = server_class((args.host, args.port), Handler)
    server.road_review = args.road_review
    server.portraits = None
    server.films = None
    if args.road_ark:
        from app.road.films import Lab
        from generation.travel_person import Atelier
        try:
            painter = Atelier(args.road_ark, args.road_ledger,
                              max_fen=int(os.environ.get("HIMA_ARK_TRIAL_FEN", "0")),
                              unit=int(os.environ.get("HIMA_ARK_UNIT_FEN", "0")))
            server.films = Lab(MANIFEST, painter)
            server.service_actions = server.films.sweep
        except (ValueError, OSError, ImportError):
            server.server_close()
            parser.error("请核对火山方舟凭证、单脸检测器和试用账本")
    if args.road_selfie:
        from app.road.portraits import Studio
        from generation.travel_portrait import TravelPortrait
        try:
            if args.road_seedream:
                from generation.travel_seedream import CloudPortrait
                provider = CloudPortrait(args.road_selfie, ROOT / "road-budgets")
            else:
                provider = TravelPortrait(args.road_selfie)
                provider.prepare_painter()
            server.portraits = Studio(MANIFEST, provider)
            # 由 HTTP 事件循环定期释放到期人物，不等待旧版整人任务结束。
            server.service_actions = server.portraits.sweep
        except (ImportError, ValueError, OSError) as exc:
            server.server_close()
            parser.error(f"自拍入口启动失败，请核对模型及绘图配置。{exc}")
    if not server.films:
        initialize()
        threading.Thread(target=work, daemon=True).start()
    print(f"合照测试版 http://{args.host}:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if server.films:
            server.films.close()
        if server.portraits:
            server.portraits.close()
        server.server_close()


if __name__ == "__main__":
    main()
