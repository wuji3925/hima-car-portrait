"""本机自拍支线。裁切不落盘，人物仅由当前会话持有，收卷时才知道海报编号。"""

from __future__ import annotations

import base64
import io
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from hashlib import sha256
from threading import BoundedSemaphore, Event, RLock

import cv2

import labeling
from generation.contracts import GenerationRequest
from lookbook import personal, retouch

from . import RENDERS, album, local_review

TTL = 1800
IDENTIFIER = re.compile(r"[a-f0-9]{32}")
PATH = re.compile(
    r"/road/portraits/([a-f0-9]{32})(?:/(?:([a-z0-9]{3}-[01]-[MF][0-9]{1,2})\.png|([MF][0-9]{1,2})\.webp))?"
)
PHOTO = re.compile(r"data:image/(?:jpeg|webp|png);base64,")
LOG = logging.getLogger(__name__)


class Failure(Exception):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


@dataclass
class Ticket:
    fingerprint: bytes
    expires: float
    crop: GenerationRequest | None
    stage: str = "queued"
    steps: tuple[int, int] | None = None
    cast: personal.Cast | None = None
    error: str = ""
    finished: Event = field(default_factory=Event)
    pending: list[str] = field(default_factory=list)
    focus: str = ""
    waiting: dict[str, Event] = field(default_factory=dict)

    def wake(self):
        self.finished.set()
        for event in self.waiting.values():
            event.set()
        self.waiting.clear()
        self.pending.clear()

    def discard(self):
        self.stage = "deleted"
        self.crop = self.cast = self.steps = None
        self.fingerprint = b""
        self.wake()

    def result(self, key):
        return {
            "id": key,
            "stage": self.stage,
            "error": self.error,
            **(
                {"steps": self.steps} if self.stage == "painting" and self.steps else {}
            ),
            "seconds_left": max(0, int(self.expires - time.monotonic())),
        }


class Studio:
    """单次授权生成一组人物。限定本机内存，不写原站相册、全局图片缓存或磁盘日志。"""

    def __init__(self, manifest, provider):
        self.manifest = manifest
        self.book = album.studio(manifest["generated_at"])
        self.masks = personal.skin_masks(self.book, provider.segment)
        self.provider = provider
        self.pool = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="travel-portrait"
        )
        self.lock = RLock()
        self.decoding = BoundedSemaphore(2)
        self.tickets = {}
        self.warming = None

    def warm(self):
        painter = getattr(self.provider, "local_painter", None)
        if painter is None:
            raise Failure(404, "当前入口不使用本机绘图")

        def load():
            try:
                painter.warm()
            except Exception as exc:  # noqa: BLE001 - 选照前的预载失败不阻断答题，上传仍会检查模型
                LOG.warning("本机模型未能提前载入 (%s)", type(exc).__name__)

        with self.lock:
            if any(
                t.stage in ("queued", "painting", "finishing")
                for t in self.tickets.values()
            ):
                return
            if self.warming is None or self.warming.done():
                self.warming = self.pool.submit(load)

    def config(self):
        return {
            "consent": f"{album.ALBUM['version']}-{self.provider.version}",
            "minutes": TTL // 60,
            "provider": self.provider.name,
            "drawing": self.provider.version,
            "preload": getattr(self.provider, "local_painter", None) is not None,
        }

    def sweep(self):
        with self.lock:
            now = time.monotonic()
            for key, ticket in list(self.tickets.items()):
                if ticket.expires <= now:
                    self.tickets.pop(key)
                    ticket.discard()

    def _get(self, slot):
        ticket = self.tickets.get(slot)
        if (
            not ticket
            or ticket.expires <= time.monotonic()
            or ticket.stage == "deleted"
        ):
            raise Failure(404, "人物已清除或不属于当前浏览器，重新选照片即可保留答卷")
        return ticket

    def status(self, slot):
        with self.lock:
            return self._get(slot).result(slot[1])

    def remove(self, slot):
        with self.lock:
            self._get(slot).discard()

    def close(self):
        with self.lock:
            for ticket in self.tickets.values():
                ticket.discard()
            self.tickets.clear()
        self.pool.shutdown(wait=True, cancel_futures=True)

    def accept(self, owner, data):
        if (
            set(data) != {"consent", "image", "request_id"}
            or data.get("consent") != self.config()["consent"]
            or not isinstance(data["request_id"], str)
            or not IDENTIFIER.fullmatch(data["request_id"])
        ):
            raise Failure(422, "请重新确认照片用途")
        text = data["image"]
        prefix = PHOTO.match(text) if isinstance(text, str) else None
        if not prefix or len(text) > 4_900_000:
            raise Failure(422, "请重新选择 JPG、PNG 或 WebP 单人照")
        try:
            raw = base64.b64decode(text[prefix.end() :], validate=True)
        except ValueError:
            raise Failure(422, "照片没有读完整，请重新选择") from None
        slot = (owner, data["request_id"])
        fingerprint = sha256(raw).digest()
        self.sweep()

        def repeated():
            if slot in self.tickets:
                previous = self._get(slot)
                if previous.fingerprint != fingerprint:
                    raise Failure(409, "已提交的照片发生变化，请重新选图")
                return previous.result(slot[1])
            live = [k for k, v in self.tickets.items() if v.stage != "deleted"]
            if len(live) >= 12 or sum(k[0] == owner for k in live) >= 4:
                raise Failure(429, "照相馆有点忙，请先清除不再使用的人物")

        with self.lock:
            found = repeated()
            if found:
                return found
        if not self.decoding.acquire(blocking=False):
            raise Failure(429, "正在检查其他照片，请稍后再试")
        try:
            req = self.provider.request(raw)
        except ValueError as exc:
            raise Failure(422, str(exc)) from None
        except (cv2.error, OSError, OverflowError):
            raise Failure(422, "照片无法处理，请换一张清晰的单人照") from None
        finally:
            self.decoding.release()
        with self.lock:
            found = repeated()
            if found:
                return found
            try:
                self.provider.reserve(slot[1], req)
            except ValueError:
                raise Failure(
                    429, "这次试用额度不可用，请保留答卷或使用示例人物"
                ) from None
            ticket = self.tickets[slot] = Ticket(
                fingerprint, time.monotonic() + TTL, req
            )
            self.pool.submit(self._draw, slot, ticket)
            return ticket.result(slot[1])

    def _draw(self, slot, ticket):
        with self.lock:
            if (
                self.tickets.get(slot) is not ticket
                or ticket.stage != "queued"
                or ticket.expires <= time.monotonic()
            ):
                ticket.discard()
                return
            req, ticket.crop = ticket.crop, None
            ticket.stage = "painting"

        def progress(done, total):
            with self.lock:
                if ticket.stage != "painting" or ticket.expires <= time.monotonic():
                    raise InterruptedError("人物已清除")
                ticket.steps = int(done), int(total)

        try:
            if getattr(self.provider, "local_painter", None) is not None:
                head = self.provider.generate(req, progress=progress)
            else:
                head = self.provider.generate(req)
            del req
            with self.lock:
                if ticket.stage == "deleted":
                    return
            cast = personal.dress(self.book, head, self.masks)
            error = ""
        except Exception as exc:  # noqa: BLE001 - 后台任务必须终结并唤醒所有等待中的页面
            with self.lock:
                if ticket.stage == "deleted":
                    return
            LOG.warning("自拍绘制中断 (%s)", type(exc).__name__)
            cast = None
            error = "这张照片没能画好。换张照片继续，答过的题都会保留。"
        with self.lock:
            # 删除、过期或换图之后，迟到的生成结果不得复活。
            if (
                self.tickets.get(slot) is ticket
                and ticket.stage == "painting"
                and ticket.expires > time.monotonic()
            ):
                ticket.cast = cast
                ticket.error = error
                if cast and getattr(self.provider, "local_painter", None) is not None:
                    ticket.stage = "finishing"
                    ticket.pending = list(cast.layers)
                    self.pool.submit(self._finish_one, slot, ticket)
                    return
                ticket.stage = "ready" if cast else "failed"
            ticket.wake()

    def _finish_one(self, slot, ticket):
        # 一次只排一张。每次重看交卷时请求的造型，新上传和删除无需等十二套都完成。
        with self.lock:
            if not self._active(slot, ticket):
                return
            key = ticket.focus if ticket.focus in ticket.pending else ticket.pending[0]
            source = ticket.cast.layers[key]
        try:
            layer = retouch.finish(
                self.book, key, source, self.provider.local_painter.finish
            )
        except Exception as exc:  # noqa: BLE001 - 第一遍已经过模型绘制和单脸校验
            LOG.warning("造型光影调整未完成，保留首遍绘图 (%s)", type(exc).__name__)
            layer = source
        with self.lock:
            if not self._active(slot, ticket):
                return
            # 已可下载的图层不再修改。换场景或切回同一动作使用同一张人物图。
            ticket.cast.layers[key] = layer
            ticket.pending.remove(key)
            event = ticket.waiting.pop(key, None)
            if event:
                event.set()
            if ticket.pending:
                self.pool.submit(self._finish_one, slot, ticket)
            else:
                ticket.stage = "ready"
                ticket.wake()

    def _active(self, slot, ticket):
        if (
            self.tickets.get(slot) is ticket
            and ticket.stage == "finishing"
            and ticket.expires > time.monotonic()
        ):
            return True
        ticket.discard()
        return False

    def thumbnail(self, slot, look):
        with self.lock:
            cast = self._get(slot).cast
            if not cast or look not in cast.layers:
                raise Failure(404, "人物造型尚未准备好")
            thumb = cast.layers[look].copy()
        thumb.thumbnail((155, 190))
        stream = io.BytesIO()
        thumb.save(stream, "WEBP", quality=88, method=2)
        with self.lock:
            if self._get(slot).cast is not cast:
                raise Failure(404, "人物已清除")
        return stream.getvalue()

    def poster(self, slot, key):
        if key not in album.CHOICES:
            raise Failure(404, "没有这套海报")
        look = album.CHOICES[key][2]
        with self.lock:
            pending = self._get(slot)
            if pending.stage in ("queued", "painting") or look in pending.pending:
                pending.focus = look
                event = pending.waiting.setdefault(look, Event())
            else:
                event = None
        if event:
            event.wait(1)
        with self.lock:
            current = self._get(slot)
            if current.stage == "failed":
                raise Failure(422, current.error)
            if not current.cast or look in current.pending:
                return None
            cast = current.cast
        # 只允许既有的 194 个编号，绝不把自拍成片放进公共 issue_card 缓存。
        with RENDERS:
            card, meta, _ = album.render(key, self.manifest, cast=cast)
            stream = io.BytesIO()
            labeling.save_png(card, stream, meta)
        with self.lock:
            if self._get(slot).cast is not cast:
                raise Failure(404, "人物已清除")
        return stream.getvalue()


def dispatch(handler, path, data=None):
    service = getattr(handler.server, "portraits", None)
    if not service or not local_review(handler):
        return handler.json(404, {"error": "当前入口不提供自拍服务"})
    try:
        if data is not None and path == "/road/preload":
            if data:
                raise Failure(422, "提前加载仅接收空请求")
            service.warm()
            return handler.json(202, {"accepted": True})
        if data is not None and path == "/road/portraits":
            return handler.json(202, service.accept(handler.session, data))
        match = PATH.fullmatch(path)
        if not match:
            raise Failure(404, "人物不存在")
        key, poster, thumb = match.groups()
        slot = (handler.session, key)
        if handler.command == "DELETE" and not (poster or thumb):
            service.remove(slot)
            return handler.json(200, {"removed": True})
        if handler.command != "GET":
            raise Failure(405, "请从照相馆重新进入")
        if thumb:
            return handler.send(200, "image/webp", service.thumbnail(slot, thumb))
        if not poster:
            return handler.json(200, service.status(slot))
        payload = service.poster(slot, poster)
        if payload is None:
            return handler.json(202, service.status(slot))
        return handler.send(200, "image/png", payload)
    except Failure as exc:
        return handler.json(exc.status, {"error": str(exc)})
    except Exception as exc:  # noqa: BLE001 - 不向请求方暴露第三方错误、私有路径或请求正文
        LOG.warning("自拍合成中断 (%s)", type(exc).__name__)
        return handler.json(503, {"error": "冲印未完成，可用原人物再试一次"})
