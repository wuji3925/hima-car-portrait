"""随机人车合照测试版。SQLite 单队列，私有任务目录，整人生成。"""
from __future__ import annotations

import argparse
import base64
import io
import json
import os
import re
import secrets
import shutil
import sqlite3
import sys
import threading
import time
import traceback
import uuid
from functools import lru_cache
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import cv2
import numpy as np

from PIL import Image

APP = Path(__file__).resolve().parent
ENGINE = APP.parent
sys.path.insert(0, str(ENGINE))
import build_manifest as mf
import compose
import labeling
import qa
from generation import person
from generation.identity_person import identity_crop
from generation.person_request import make_request, pending_review, provider_configs, PHOTO_PROMPT_VERSION
from generation.person_runner import run_person, route_model, ComfyPerson, UnconfirmedSubmission, read_call_state
from generation.contracts import TransportError
from generation.web_budget import WebBudgetBlocked, configured_budget, reserve_submission
from generation import local_portrait, neck_fit
from generation.heic_upload import decode_heic
from generation.paths import REPO
from generation.studio_invite import StudioInvite

TRIAL_DETECTOR = None
TRIAL_RECIPE = local_portrait.RECIPE
TRIAL_FIT = False
FIT_VERSION = neck_fit.VERSION
TRIAL_STUDIO = False
STUDIO_VERSION = compose.STUDIO_VERSION
INVITE: StudioInvite | None = None

ROUTES = {"comfyui": "项目私有绘图机", **{k: v["display_name"] for k, v in provider_configs("web_trial").items()}}


def active_route():
    route = os.getenv("HIMA_PERSON_PROVIDER", "comfyui")
    channel = os.getenv("HIMA_PERSON_CHANNEL", "web_trial")
    if channel not in ("consumer", "web_trial"):
        raise ValueError("未知人物服务发布范围")
    if channel == "consumer" and route not in provider_configs("consumer"):
        raise ValueError("该模型尚未通过消费者验收")
    if route not in ROUTES:
        raise ValueError("人物服务配置有误")
    return route


def consent_id(route):
    if TRIAL_DETECTOR:
        return (f"photo-use-v3/{route}/{TRIAL_RECIPE}"
                + ("/" + FIT_VERSION if TRIAL_FIT else "")
                + ("/" + STUDIO_VERSION if TRIAL_STUDIO else "")
                + ("/phone-v1" if INVITE else ""))
    return "photo-use-v2/" + route


ROOT = APP / "results"
DB = ROOT / "jobs.sqlite3"
MANIFEST = mf.load_or_build()
PHOTO_TTL = 1800
RESULT_TTL = 86400
WAKE = threading.Event()
SUBMIT_LOCK = threading.Lock()
UPLOAD_SLOTS = threading.BoundedSemaphore(2)
STAGES = {"queued": "等待创作", "generating": "正在绘制你的角色",
          "composing": "正在搭配爱车和风景", "done": "你的合照好了", "failed": "这次没能完成"}


@lru_cache(maxsize=8)
def entry_qr(origin):
    modules = cv2.QRCodeEncoder_create().encode(origin + "/")
    padded = np.pad(modules, 4, constant_values=255)
    pixels = padded.repeat(8, axis=0).repeat(8, axis=1)
    out = io.BytesIO()
    Image.fromarray(pixels).convert("1").save(out, "PNG")
    return out.getvalue()


def connection():
    db = sqlite3.connect(DB, timeout=20)
    db.row_factory = sqlite3.Row
    return db


def initialize():
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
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


def _delete_photo(db, pid):
    try:
        for suffix in (".jpg", ".png"):
            (ROOT / (pid + suffix)).unlink(missing_ok=True)
    except OSError:
        return  # 保留索引，下轮清理继续删除。
    db.execute("DELETE FROM photos WHERE id=?", (pid,))


def store_photo(photo, owner):
    """先登记不可提交的裁切，写盘完成后再激活。崩溃时由 clean 回收。"""
    pid = uuid.uuid4().hex
    path = ROOT / (pid + ".png")
    with SUBMIT_LOCK:
        with connection() as db:
            count = db.execute("SELECT COUNT(*) FROM photos WHERE owner=?", (owner,)).fetchone()[0]
            total = db.execute("SELECT COUNT(*) FROM photos").fetchone()[0]
            if count >= 10 or total >= 100:
                return None
            if path.exists() or path.with_suffix(".jpg").exists():
                raise FileExistsError
            db.execute("INSERT INTO photos VALUES (?,?,NULL)", (pid, owner))
        try:
            photo.info.clear()
            with path.open("xb") as stream:
                photo.save(stream, "PNG")
            with connection() as db:
                db.execute("UPDATE photos SET created=? WHERE id=?", (time.time(), pid))
        except Exception:
            with connection() as db:
                _delete_photo(db, pid)
            raise
    return pid


def clean():
    # 仅单进程。与上传和入队互斥，避免删掉正在写入或刚被引用的裁切。
    with SUBMIT_LOCK, connection() as db:
        now = time.time()
        expired = db.execute("""
            SELECT id FROM jobs WHERE expires<=? AND stage NOT IN ('generating','composing')
        """, (now,)).fetchall()
        for row in expired:
            folder = ROOT / row["id"]
            try:
                if folder.exists():
                    shutil.rmtree(folder)
            except OSError:
                # 保留索引供下次重试。过期排队项不再占用队列容量。
                db.execute("UPDATE jobs SET stage='failed' WHERE id=? AND stage='queued'", (row["id"],))
                continue
            db.execute("DELETE FROM jobs WHERE id=?", (row["id"],))
        unused = db.execute("""
            SELECT id FROM photos WHERE (created IS NULL OR created<=?) AND NOT EXISTS (
                SELECT 1 FROM jobs WHERE photo=photos.id AND
                    (stage IN ('generating','composing') OR (stage='queued' AND expires>?))
            )
        """, (now - PHOTO_TTL, now)).fetchall()
        for row in unused:
            _delete_photo(db, row["id"])


WEB_LOOKS = {"男": "M3", "女": "F1"}


def choose(gender):
    look = WEB_LOOKS.get(gender)
    if not look:
        raise ValueError("请选择男生或女生")
    vehicles = [(mid, color) for mid, model in MANIFEST["vehicles"].items()
                if mid in MANIFEST["looks"][look]["适配"]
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


class TrialFitError(ValueError):
    """校正版本冲突或本地处理失败时禁止重发。"""


def _check_fit_version(choice):
    if (choice.get("local_proportions") != (FIT_VERSION if TRIAL_FIT else None)
            or choice.get("studio") != (STUDIO_VERSION if TRIAL_STUDIO else None)
            or TRIAL_STUDIO and not TRIAL_FIT
            or TRIAL_FIT and (not TRIAL_DETECTOR or TRIAL_RECIPE != local_portrait.RECIPE
                              or choice.get("provider") != local_portrait.PROVIDER
                              or choice.get("prompt_version") != TRIAL_RECIPE
                              or choice.get("consent") != consent_id(local_portrait.PROVIDER))):
        raise TrialFitError("任务与当前校正配置不一致")


def _compose_layer(layer, choice, *, adjusted=False):
    # 互动只在最终成片时应用。对照和 V3 人物层不带视线或站位调整。
    studio = TRIAL_STUDIO and adjusted
    options = {"door_contact": True, "studio_detector": TRIAL_DETECTOR} if studio else {}
    composed = compose.compose(MANIFEST, model_id=choice["model"], color=choice["color"],
                               look_id=choice["look"], background=choice["background"], person_override=layer,
                               **options)
    if studio:
        contact = composed.combo.get("door_contact")
        if (composed.combo.get("studio") != STUDIO_VERSION
                or not isinstance(composed.combo.get("gaze"), dict)
                or not isinstance(contact, dict) or contact.get("preview_only") is not False):
            raise TrialFitError("互动合成版本或适配状态不符")
    if adjusted:
        composed.combo["local_proportions"] = FIT_VERSION
    report = qa.verify(composed, MANIFEST["rules"])
    if report["verdict"] != "PASS":
        raise ValueError("作品校验未通过")
    report["person_review"] = pending_review()
    return composed, report


def _save_posters(folder, result, choice, info):
    composed, report = _compose_layer(result, choice)
    if TRIAL_FIT:
        # 同一份原始人物、同一组车景。对照留在私有任务目录，不增加下载接口。
        (folder / "before-qa.json").write_text(json.dumps(report, ensure_ascii=False))
        labeling.save_person_poster(composed, folder / "before.png", info, choice["person_spec_version"])
        with Image.open(result) as layer:
            adjusted, proportions = neck_fit.fit_person(layer, TRIAL_DETECTOR)
            if proportions.get("version") != FIT_VERSION:
                raise TrialFitError("校正报告与授权版本不一致")
            adjusted.save(folder / "adjusted.png")
        composed, report = _compose_layer(folder / "adjusted.png", choice, adjusted=True)
        report["proportions"] = proportions
    (folder / "qa.json").write_text(json.dumps(report, ensure_ascii=False))
    labeling.save_person_poster(composed, folder / "poster.png", info, choice["person_spec_version"])


def finish_job(job):
    folder = ROOT / job["id"]
    folder.mkdir(exist_ok=True)
    choice = json.loads(job["choice"])
    look = choice["look"]
    if (choice["manifest_version"] != MANIFEST["generated_at"]
            or choice["person_spec_version"] != person.specs()["version"]):
        raise ValueError("创作素材已更新，请重新提交")
    route = choice.get("provider", "comfyui")
    _check_fit_version(choice)
    if route != "comfyui" and choice.get("consent") != consent_id(route):
        raise ValueError("缺少该服务的照片使用授权")
    update(job["id"], "generating")
    old_track = folder / "remote.json"
    if old_track.exists() and "provider" not in choice:
        # 旧任务只能取回原私有绘图机的结果。
        info = json.loads(old_track.read_text())
        info["provider"] = "comfyui"
        result = folder / "person.png"
        if not result.exists():
            layer = ComfyPerson().collect(info["prompt_id"])
            layer.crop(layer.getchannel("A").getbbox()).save(result)
    else:
        cropped = ROOT / (job["photo"] + ".png")
        source = cropped if cropped.exists() else ROOT / (job["photo"] + ".jpg")
        if TRIAL_DETECTOR:
            req = local_portrait.request(cropped.read_bytes(), choice, recipe=TRIAL_RECIPE)
        else:
            req = make_request(source.read_bytes(), look, MANIFEST, choice.get("reference_mode", "photo_only"),
                               cropped=cropped.exists(), prompt_version=choice.get("prompt_version"))
        result, info = run_person(
            req, route, folder, expected_model=choice.get("person_model"),
            before_submit=lambda: reserve_submission(ROOT, os.environ, job["id"], choice, req),
        )
    update(job["id"], "composing")
    try:
        _save_posters(folder, result, choice, info)
    except Exception as exc:
        if TRIAL_FIT:
            raise TrialFitError("本地校正或合成中断") from exc
        raise
    update(job["id"], "done")


def process_next():
    clean()
    with connection() as db:
        row = db.execute("SELECT * FROM jobs WHERE stage='queued' AND expires>? ORDER BY created LIMIT 1",
                         (time.time(),)).fetchone()
    if not row:
        return False
    job = dict(row)
    state = ROOT / job["id"] / "generation.json"
    try:
        try:
            finish_job(job)
        except (TimeoutError, OSError, TransportError):
            # 仅重取已知任务或重做本地合成。同步提交状态不明时不能再发。
            if (read_call_state(state) or {}).get("stage") not in ("submitted", "ready"):
                raise
            finish_job(job)
    except Exception as exc:
        try:
            stage = (read_call_state(state) or {}).get("stage")
        except UnconfirmedSubmission:
            stage = "unreadable"
        unknown = isinstance(exc, UnconfirmedSubmission) or stage in ("submitting", "unreadable")
        message = ("绘图服务接单状态待核对，已停止重复提交。"
                   if unknown else "这次创作中断，请重新试一次")
        if isinstance(exc, WebBudgetBlocked):
            message = "本轮试用额度暂不可用，未发起生图。"
        if isinstance(exc, TrialFitError):
            message = "颈肩校正或校验未完成，已停止，请核对本地结果。"
        update(job["id"], "failed", error=message, diagnostics=json.dumps(
            {"error_type": type(exc).__name__, "call_stage": stage}))
    return True


def work():
    while True:
        try:
            if not process_next():
                WAKE.wait(3)
                WAKE.clear()
        except Exception:
            traceback.print_exc()
            time.sleep(1)


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(30)

    def log_message(self, fmt, *args):
        if os.getenv("APP_VERBOSE"):
            super().log_message(fmt, *args)

    def owner(self):
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie", ""))
        except Exception:
            pass
        if INVITE:
            name = "__Host-hima_studio"
            return INVITE.viewer(cookie[name].value) if name in cookie else None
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
        if INVITE:
            self.send_header("X-Robots-Tag", "noindex, nofollow, noarchive")
            if self.session:
                self.send_header("Set-Cookie", "__Host-hima_studio=" + INVITE.sign(self.session) +
                                 "; HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age=86400")
        else:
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
        static = {"/": ("index.html", "text/html; charset=utf-8"),
                  "/app.js": ("app.js", "text/javascript; charset=utf-8"),
                  "/style.css": ("style.css", "text/css; charset=utf-8")}
        if INVITE:
            if path == "/entry-qr.png":
                return self.json(404, {"error": "私享内测不提供转发码"})
            if not self.session:
                static = {"/": ("invite.html", static["/"][1]),
                          "/invite.js": ("invite.js", static["/app.js"][1]),
                          "/style.css": static["/style.css"]}
                if path not in static:
                    return self.json(401, {"error": "请重新扫描邀请二维码"})
        if path in static:
            name, mime = static[path]
            return self.send(200, mime, (APP / name).read_bytes())
        if path == "/entry-qr.png":
            host = self.headers.get("Host", "")
            if len(host) > 255 or not re.fullmatch(r"[a-zA-Z0-9.-]+(?::[0-9]{1,5})?", host):
                return self.json(400, {"error": "入口地址无效"})
            scheme = parse_qs(urlsplit(self.path).query).get("scheme", ["https"])[0]
            if scheme not in ("http", "https"):
                return self.json(400, {"error": "入口协议无效"})
            return self.send(200, "image/png", entry_qr(scheme + "://" + host))
        if path == "/favicon.ico":
            return self.send(204, "image/x-icon", b"")
        if path == "/cover.jpg":
            return self.send(200, "image/jpeg", (APP / "assets/cover.jpg").read_bytes())
        if path == "/api/config":
            route = active_route()
            label = ROUTES[route]
            if TRIAL_DETECTOR:
                name = "H4.7" if TRIAL_RECIPE == local_portrait.RECIPE else "H4.7 · 32%"
                if TRIAL_FIT:
                    name = "H4.7 · 颈肩校正"
                if TRIAL_STUDIO:
                    name += " · 人车互动"
                label += f"（{name}，自拍裁切和去头服装图）"
            if INVITE:
                try:
                    trial = INVITE.status()
                except ValueError:
                    return self.json(503, {"error": "试用额度暂不可用"})
                return self.json(200, {"mode": label, "consent": consent_id(route), "trial": trial,
                    "looks": {k: {"name": person.specs()["looks"][k]["name"]} for k in WEB_LOOKS.values()},
                    "photo_minutes": 30, "result_hours": 24})
            return self.json(200, {"mode": label, "consent": consent_id(route),
                "looks": {k: person.specs()["looks"][k] for k in WEB_LOOKS.values()}, "photo_minutes": 30, "result_hours": 24})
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
                "ahead": ahead, "error": row["error"], "choice": {
                    "model": MANIFEST["vehicles"][choice["model"]]["model"], "color": choice["color"],
                    "look": person.specs()["looks"][choice["look"]]["name"], "background": choice["background"]},
                "result_url": "/api/result/" + tid + ".png"})
        return self.json(404, {"error": "页面不存在"})

    def do_POST(self):
        self.session = self.owner()
        try:
            origin = self.headers.get("Origin")
            if origin and urlsplit(origin).netloc != self.headers.get("Host"):
                return self.json(403, {"error": "请从当前网页提交"})
            path = urlsplit(self.path).path
            if INVITE and not self.session and path != "/api/invite":
                return self.json(401, {"error": "请重新扫描邀请二维码"})
            length = int(self.headers.get("Content-Length", "0"))
            if INVITE and path == "/api/invite" and length > 256:
                return self.json(413, {"error": "邀请格式有误"})
            if not 0 < length <= 5_000_000:
                return self.json(413, {"error": "请选择较小的照片"})
            if "application/json" not in self.headers.get("Content-Type", ""):
                return self.json(415, {"error": "提交格式不正确"})
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                return self.json(422, {"error": "请求格式不正确"})
            if INVITE and path == "/api/invite":
                if not INVITE.accepts(data.get("ticket")):
                    return self.json(403, {"error": "邀请无效或已过期"})
                self.session = self.session or secrets.token_hex(32)
                return self.json(200, {"ok": True})
            if path == "/api/photos":
                if INVITE:
                    if data.get("consent") != consent_id(active_route()):
                        raise ValueError("请确认本轮照片使用说明和试用费用")
                    INVITE.check_open()
                image = data.get("image")
                if not isinstance(image, str) or "," not in image:
                    return self.json(422, {"error": "请重新选择照片"})
                if not UPLOAD_SLOTS.acquire(blocking=False):
                    return self.json(429, {"error": "照片处理中，请稍后再试"})
                try:
                    raw = base64.b64decode(image.split(",", 1)[1], validate=True)
                    if image.partition(",")[0] == "data:image/heic;base64":
                        if data.get("consent") != consent_id(active_route()):
                            raise ValueError("请确认 HEIC 原图的照片使用说明")
                        raw = decode_heic(raw)
                    photo = (local_portrait.crop(raw, TRIAL_DETECTOR) if TRIAL_DETECTOR
                             else identity_crop(raw, require_single=True))
                    pid = store_photo(photo, self.session)
                finally:
                    UPLOAD_SLOTS.release()
                if not pid:
                    return self.json(429, {"error": "照片上传较多，请稍后再来"})
                return self.json(200, {"photo_id": pid})
            if path == "/api/tasks":
                key = str(data.get("request_id", ""))
                if not re.fullmatch("[a-f0-9-]{20,64}", key):
                    raise ValueError("请刷新页面后重试")
                with SUBMIT_LOCK, connection() as db:
                    found = db.execute("SELECT id,choice FROM jobs WHERE owner=? AND request_key=?",
                                       (self.session, key)).fetchone()
                    if found:
                        _check_fit_version(json.loads(found["choice"]))
                        if TRIAL_FIT and data.get("consent") != consent_id(active_route()):
                            raise ValueError("请刷新并确认当前绘图服务的照片使用说明")
                        return self.json(200, {"task_id": found["id"]})
                    if INVITE:
                        INVITE.check_open()
                    photo = db.execute("SELECT * FROM photos WHERE id=? AND owner=? AND created>?",
                        (data.get("photo_id"), self.session, time.time() - PHOTO_TTL)).fetchone()
                    if not photo:
                        raise ValueError("照片已过期，请重新上传")
                    active = db.execute("SELECT COUNT(*) FROM jobs WHERE stage IN ('queued','generating','composing')").fetchone()[0]
                    own = db.execute("SELECT COUNT(*) FROM jobs WHERE owner=? AND created>?",
                                     (self.session, time.time() - 1800)).fetchone()[0]
                    if active >= 12 or own >= 6:
                        return self.json(429, {"error": "创作任务较多，请稍后再试"})
                    route = active_route()
                    if data.get("consent") != consent_id(route):
                        raise ValueError("请刷新并确认当前绘图服务的照片使用说明")
                    choice = choose(data.get("gender"))
                    choice.update(provider=route, person_model=route_model(route), consent=consent_id(route), reference_mode="photo_only",
                                  prompt_version=PHOTO_PROMPT_VERSION)
                    if TRIAL_DETECTOR:
                        choice.update(reference_mode="T03", prompt_version=TRIAL_RECIPE)
                        if TRIAL_FIT:
                            choice["local_proportions"] = FIT_VERSION
                        if TRIAL_STUDIO:
                            choice["studio"] = STUDIO_VERSION
                    budget = configured_budget(os.environ, route)
                    if budget:
                        choice["web_budget"] = budget
                    tid = uuid.uuid4().hex
                    db.execute("INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (tid, self.session, key, photo["id"], time.time(), time.time() + RESULT_TTL,
                         "queued", json.dumps(choice, ensure_ascii=False), None, None))
                WAKE.set()
                return self.json(202, {"task_id": tid})
            return self.json(404, {"error": "接口不存在"})
        except (OSError, sqlite3.Error):
            return self.json(503, {"error": "存储暂时不可用，请稍后重试"})
        except (ValueError, KeyError, TypeError) as exc:
            return self.json(422, {"error": str(exc)[:160]})


def main():
    global TRIAL_DETECTOR, TRIAL_RECIPE, TRIAL_FIT, TRIAL_STUDIO, ROOT, DB, INVITE
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8790)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--h47-local", type=Path, metavar="YUNET_ONNX",
                        help="仅在 127.0.0.1 开启 H4.7 双图试验，需独立预算与本机检测器")
    parser.add_argument("--h47-recipe", choices=tuple(local_portrait.PROMPTS),
                        help="选择已冻结的本机双图配方，默认保留 H4.7 薄涂原版")
    parser.add_argument("--h47-fit", action="store_true",
                        help="仅在本机 H4.7 薄涂原版试验中保存原图并进行本地颈肩校正")
    parser.add_argument("--h47-studio", action="store_true",
                        help="仅在 --h47-local 与 --h47-fit 同时开启时，为成片增加人车互动和题签")
    parser.add_argument("--studio-invite", type=Path, metavar="PRIVATE_JSON",
                        help="仅供已启用 HTTPS 转发的限额私享互动试用，服务仍绑定回环地址")
    args = parser.parse_args()
    if args.studio_invite and not args.h47_studio:
        parser.error("--studio-invite 需要 --h47-studio")
    if args.h47_studio and not args.h47_fit:
        parser.error("--h47-studio 需要同时开启 --h47-local 和 --h47-fit")
    if args.h47_fit and (not args.h47_local or args.h47_recipe not in (None, local_portrait.RECIPE)):
        parser.error("--h47-fit 仅适用于 --h47-local 的 H4.7 薄涂原版")
    if args.h47_studio and not labeling._font(22)[1]:
        parser.error("--h47-studio 题签需要本机中文字体，请检查 labeling.FONT_CANDIDATES")
    if args.h47_recipe and not args.h47_local:
        parser.error("--h47-recipe 只能用于 --h47-local 试验")
    route = active_route()
    if args.h47_local:
        name = local_portrait.trial_id(args.host, route, os.environ, args.h47_local)
        TRIAL_DETECTOR = args.h47_local.resolve()
        TRIAL_RECIPE = args.h47_recipe or local_portrait.RECIPE
        TRIAL_FIT = args.h47_fit
        TRIAL_STUDIO = args.h47_studio
        ROOT = REPO / "output" / "portrait_upload_trials" / name
        DB = ROOT / "jobs.sqlite3"
        if args.studio_invite:
            if not local_portrait.get_provider(route).available():
                parser.error("请配置手机试用所需的服务端凭证")
            INVITE = StudioInvite.load(args.studio_invite, ROOT, configured_budget(os.environ, route))
    if not configured_budget(os.environ, route) and route != "comfyui":
        print("警告：当前网页试用未配置独立的模型总费用上限。", file=sys.stderr)
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    initialize()
    threading.Thread(target=work, daemon=True).start()
    print(f"合照测试版 http://{args.host}:{args.port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
