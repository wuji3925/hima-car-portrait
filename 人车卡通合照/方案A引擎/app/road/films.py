"""仅本机火山版。先验照片，再以具体姿势一次提交。刷新、取景、冲印只读已画角色。"""

from __future__ import annotations

import base64
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from hashlib import sha256
from threading import BoundedSemaphore, RLock

import cv2
from PIL import Image

from generation import travel_person
from generation.contracts import ValidationFailed
from generation.heic_upload import decode_heic
from lookbook.traveller import Traveller

from . import edition, local_review

TTL = 1800
ID = re.compile(r"[a-f0-9]{32}")
PATH = re.compile(
    r"/road/films/([a-f0-9]{32})(?:/(draw|[MF][0-9]{1,2}\.webp|[a-z0-9]{3}-B[0-9]{2}-[MF][0-9]{1,2}(?:-social)?\.png))?"
)
PHOTO = re.compile(r"data:image/(jpeg|png|webp|heic|heif);base64,")
LOG = logging.getLogger(__name__)


class Failure(Exception):
    def __init__(self, status, reason):
        self.status = status
        super().__init__(reason)


@dataclass
class Drawing:
    op: str
    stage: str = "queued"
    error: str = ""
    cast: Traveller | None = None


@dataclass
class Film:
    digest: bytes
    photo: bytes
    expires: float
    shots: dict = field(default_factory=dict)
    operations: dict = field(default_factory=dict)
    # 只复用当轮最近两个印件。返回原片时保留相同的隐式 AIGC 标识。
    prints: dict = field(default_factory=dict)

    def erase(self):
        self.photo = self.digest = b""
        self.shots.clear()
        self.operations.clear()
        self.prints.clear()


def _matches(value):
    return isinstance(value, str) and ID.fullmatch(value)


class Lab:
    def __init__(self, manifest, painter):
        self.manifest = manifest
        self.painter = painter
        self.version = edition.PLAN["version"] + "/" + painter.consent
        self.lock = RLock()
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="travel-ark")
        self.decoding = BoundedSemaphore(2)
        self.films = {}
        self.checking = {}  # 选照校验尚未结束，删除同一编号也要使其失效。
        self.busy = 0
        self.closed = False

    def remaining(self):
        try:
            return max(0, self.painter.available())
        except ValueError:
            return 0

    def config(self):
        return dict(
            consent=self.version,
            minutes=TTL // 60,
            remaining=self.remaining(),
            unit=self.painter.unit,
            provider=travel_person.PROVIDER,
            recipe=travel_person.RECIPE,
        )

    def sweep(self):
        with self.lock:
            now = time.monotonic()
            for key in list(self.films):
                if self.films[key].expires <= now:
                    self.films.pop(key).erase()

    def close(self):
        with self.lock:
            self.closed = True
            for film in self.films.values():
                film.erase()
            self.films.clear()
            self.checking.clear()
        self.pool.shutdown(wait=True, cancel_futures=True)

    def remove(self, key):
        with self.lock:
            if self.checking.pop(key, None) and key not in self.films:
                return
            self._get(key)
            self.films.pop(key).erase()

    def _get(self, key):
        item = self.films.get(key)
        if item and item.expires <= time.monotonic():
            self.films.pop(key).erase()
            item = None
        if not item or self.closed:
            raise Failure(404, "照片已清除或到期，答卷还在，可以重新选照")
        return item

    def status(self, key):
        with self.lock:
            film = self._get(key)
            return dict(
                id=key[1],
                seconds_left=max(0, int(film.expires - time.monotonic())),
                remaining=self.remaining(),
                shots={
                    look: dict(stage=s.stage, id=s.op, error=s.error) for look, s in film.shots.items()
                },
            )

    def _validate(self, data, fields):
        if (
            set(data) != {"consent", "request_id", *fields}
            or data.get("consent") != self.version
            or not _matches(data.get("request_id"))
        ):
            raise Failure(422, "请重新确认照片用途和本次绘制")

    def stage(self, owner, data):
        self._validate(data, {"image"})
        text = data["image"]
        prefix = PHOTO.match(text) if isinstance(text, str) else None
        if not prefix or len(text) > 4_900_000:
            raise Failure(422, "请选择清晰的单人照片")
        try:
            raw = base64.b64decode(text[prefix.end() :], validate=True)
        except ValueError:
            raise Failure(422, "照片不完整，请重新选图") from None
        key = owner, data["request_id"]
        digest = sha256(raw).digest()

        def check():
            self.sweep()
            if key in self.films:
                if self._get(key).digest != digest:
                    raise Failure(409, "选照编号已使用")
                return self.status(key)
            if self.closed or len(self.films) >= 10 or sum(k[0] == owner for k in self.films) >= 3:
                raise Failure(429, "请先清除上一次的照片，再试一次")

        with self.lock:
            found = check()
            if found:
                return found
            if not self.decoding.acquire(blocking=False):
                raise Failure(429, "正在检查其他照片，请稍后再试")
            pending = self.checking.setdefault(key, set())
            token = object()
            pending.add(token)
        try:
            if prefix[1] in ("heic", "heif"):
                raw = decode_heic(raw)
            photo = travel_person.crop(raw, self.painter.detector)
            with self.lock:
                if self.checking.get(key) is not pending:
                    raise Failure(404, "选照已取消")
                found = check()
                if found:
                    return found
                self.films[key] = Film(digest, photo, time.monotonic() + TTL)
                return self.status(key)
        except ValueError as exc:
            raise Failure(422, str(exc)) from None
        except (cv2.error, OSError, OverflowError, Image.DecompressionBombError):
            raise Failure(422, "照片没有读完整，请换一张清晰的单人照") from None
        finally:
            with self.lock:
                pending.discard(token)
                if not pending and self.checking.get(key) is pending:
                    self.checking.pop(key)
            self.decoding.release()

    def draw(self, key, data):
        self._validate(data, {"look"})
        look, op = data["look"], data["request_id"]
        if not isinstance(look, str) or look not in edition.PLAN["spots"]:
            raise Failure(422, "不支持这套穿搭")
        with self.lock:
            film = self._get(key)
            if op in film.operations:
                if film.operations[op] != look:
                    raise Failure(409, "本次绘制已锁定其他造型")
                return self.status(key)
            existing = film.shots.get(look)
            if existing and existing.stage != "failed":
                return self.status(key)
            if any(s.stage in ("queued", "drawing", "finishing") for s in film.shots.values()):
                raise Failure(409, "这一张还在画，请稍候")
            if self.busy >= 3 or film.expires - time.monotonic() < 240:
                raise Failure(429, "还有照片正在绘制，或照片即将到期。请稍后再试或重新选照")
            try:
                req = self.painter.reserve(op, film.photo, look)
            except ValueError:
                raise Failure(429, "本轮试画次数不足或不可用。答卷已保留，可先用示例人物") from None
            shot = Drawing(op)
            film.shots[look] = shot
            film.operations[op] = look
            self.busy += 1
            self.pool.submit(self._paint, key, shot, req)
            return self.status(key)

    def _paint(self, key, shot, req):
        look = req.look_id

        def live():
            film = self.films.get(key)
            return film and film.shots.get(look) is shot and film.expires > time.monotonic()

        try:
            with self.lock:
                if not live():
                    return
                shot.stage = "drawing"
            layer = self.painter.draw(req)
            with self.lock:
                if not live():
                    return
                shot.stage = "finishing"
            cast = Traveller.prepare(layer, look, self.painter.detector)
            with self.lock:
                if live():
                    shot.cast = cast
                    shot.stage = "ready"
        except Exception as exc:
            LOG.warning("整人未完成 (%s)", type(exc).__name__)
            with self.lock:
                if live():
                    shot.stage = "failed"
                    shot.error = (
                        "这次画面没通过完整性检查。"
                        if isinstance(exc, ValidationFailed)
                        else "这次没能收到完整画面。"
                    ) + "没有自动再画，答卷已保留。"
        finally:
            with self.lock:
                self.busy -= 1

    def fetch(self, key, item):
        thumbnail = item.endswith(".webp")
        if thumbnail:
            look = item[:-5]
        else:
            try:
                name, layout = edition.parse_print(item[:-4])
            except ValueError:
                raise Failure(404, "没有这张旅行海报") from None
            look = edition.CHOICES[name][2]
        with self.lock:
            film = self._get(key)
            if item in film.prints:
                return film.prints[item]
            shot = film.shots.get(look)
            if not shot:
                raise Failure(404, "这套造型还没画过")
            if shot.stage != "ready":
                return None
            cast = shot.cast
        if thumbnail:
            result = cast.thumbnail()
        else:
            result = edition.print_photo(name, self.manifest, cast, layout=layout)[0]
        with self.lock:
            if self._get(key).shots.get(look) is not shot:
                raise Failure(404, "人物已清除")
            if not thumbnail:
                result = film.prints.setdefault(item, result)
                while len(film.prints) > 2:
                    film.prints.pop(next(iter(film.prints)))
        return result


def dispatch(handler, path, data=None):
    lab = getattr(handler.server, "films", None)
    if not lab or not local_review(handler):
        return handler.json(404, {"error": "当前入口不支持整人绘制"})
    try:
        if handler.command in ("POST", "DELETE"):
            if (
                handler.headers.get("Origin") != "http://" + handler.headers.get("Host", "")
                or handler.headers.get("X-Road-Action") != "studio"
            ):
                raise Failure(403, "请在本机照相馆操作")
        if handler.command == "POST" and path == "/road/films":
            return handler.json(201, lab.stage(handler.session, data))
        match = PATH.fullmatch(path)
        if not match:
            raise Failure(404, "没有该任务")
        key = (handler.session, match[1])
        item = match[2]
        if handler.command == "POST" and item == "draw":
            return handler.json(202, lab.draw(key, data))
        if handler.command == "DELETE" and item is None:
            lab.remove(key)
            return handler.json(200, {"removed": True})
        if handler.command != "GET" or item == "draw":
            raise Failure(405, "请求方式不正确")
        if not item:
            return handler.json(200, lab.status(key))
        payload = lab.fetch(key, item)
        if payload is None:
            return handler.json(202, lab.status(key))
        return handler.send(200, "image/png" if item.endswith(".png") else "image/webp", payload)
    except Failure as exc:
        return handler.json(exc.status, {"error": str(exc)})
    except Exception as exc:
        LOG.warning("整人冲印中断 (%s)", type(exc).__name__)
        return handler.json(503, {"error": "这张海报没能冲印，可以用原人物再试一次"})
