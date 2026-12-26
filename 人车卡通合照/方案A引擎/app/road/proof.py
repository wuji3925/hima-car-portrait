"""第四期留存样片。只读回环服务，无需密钥、试画账本或第三方网络。"""

from __future__ import annotations

import argparse
import io
import json
import re
import sys
import webbrowser
from functools import lru_cache
from hashlib import sha256
from http.client import HTTPConnection
from pathlib import Path
from typing import ClassVar
from urllib.parse import urlsplit

from PIL import Image

ENGINE = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ENGINE))

from app import server
from app.road import ROOT, edition, local_review
from generation.travel_person import normalized
from lookbook.traveller import Traveller

HOST = "127.0.0.1"
INDEX = json.loads((ROOT / "proof-index.json").read_text(encoding="utf-8"))


class Dossier:
    """仅提供本地审片页清单内的静态文件。无目录浏览，不解析任意路径。"""

    TYPES: ClassVar = {
        "html": "text/html; charset=utf-8",
        "js": "text/javascript; charset=utf-8",
        "css": "text/css; charset=utf-8",
        "png": "image/png",
        "jpg": "image/jpeg",
        "webp": "image/webp",
    }

    def __init__(self, folder: Path):
        self.folder = folder.resolve(strict=True)
        self.assets = json.loads((self.folder / "files.json").read_text(encoding="utf-8"))
        if not {"index.html", "review.js", "review.css", "data.js"} <= self.assets.keys():
            raise ValueError("缺少审片文件")
        for name in self.assets:
            if name not in {"index.html", "review.js", "review.css", "data.js"} and not re.fullmatch(
                r"art/[a-z0-9-]+\.(png|jpg|webp)", name
            ):
                raise ValueError("包含非审片文件")

    def read(self, name):
        name = name or "index.html"
        if name in self.assets:
            path = self.folder / name
            if path.is_file() and path.resolve() == path:
                data = path.read_bytes()
                if sha256(data).hexdigest() == self.assets[name]:
                    return self.TYPES[path.suffix[1:]], data
        return None


class Proof:
    """只接收锁定的十二张虚构试画。输入不能替换为个人自拍。"""

    def __init__(self, folder: Path, detector: Path, review=None):
        self.review = review
        self.print_saved = lru_cache(maxsize=8)(self._print_saved)
        if INDEX["layers"].keys() != edition.PLAN["spots"].keys():
            raise ValueError("样片目录与版式不一致")
        self.cast = {}
        for look, digest in INDEX["layers"].items():
            data = (folder / f"{look}.png").read_bytes()
            if sha256(data).hexdigest() != digest:
                raise ValueError(f"虚构图层 {look} 的来源与记录不一致")
            with Image.open(io.BytesIO(data)) as image:
                self.cast[look] = Traveller.prepare(normalized(image, look), look, detector)

    @staticmethod
    def options(review):
        return {
            "proof": True,
            "cases": INDEX["cases"],
            "remaining": 0,
            "unit": 0,
            "minutes": 0,
            "consent": None,
            "review": bool(review),
        }

    def config(self):
        return self.options(self.review)

    def _print_saved(self, key, layout):
        look = edition.CHOICES[key][2]
        return edition.print_photo(key, server.MANIFEST, self.cast[look], layout=layout, proof=True)[0]


class ReadOnly(server.Handler):
    def do_POST(self):
        self.session = self.owner()
        self.close_connection = True
        return self.json(405, {"error": "本机校样没有上传和绘制接口"})

    do_DELETE = do_POST

    def do_GET(self):
        self.session = self.owner()
        path = urlsplit(self.path).path
        if not local_review(self) or path.startswith(("/road/films", "/road/portraits")):
            return self.json(404, {"error": "仅限本机虚构试装"})
        if path == "/favicon.ico":
            return self.send(204, "image/x-icon", b"")
        if path in {"/road", "/road/"}:
            # URL 里的 ?case= 由页面读取。此进程不暴露旧入口或允许切换到选照服务。
            self.path = path
        if path == "/road/review" and self.server.films.review:
            self.send_response(302)
            self.send_header("Location", "/road/review/")
            self.end_headers()
            return
        if path.startswith("/road/review/") and self.server.films.review:
            content = self.server.films.review.read(path.removeprefix("/road/review/"))
            if content is not None:
                return self.send(200, *content)
            return self.json(404, {"error": "没有这份审片资料或内容校验失败"})
        if path.startswith("/road/print/") and path.endswith(".png"):
            try:
                key, layout = edition.parse_print(path[len("/road/print/") : -4])
            except ValueError:
                return self.json(404, {"error": "没有这张试样"})
            try:
                return self.send(200, "image/png", self.server.films.print_saved(key, layout))
            except (OSError, ValueError):
                return self.json(503, {"error": "本机样片没有印出来，请再次冲印"})
        if path.startswith("/road/issue/") and path.endswith(".webp"):
            code = path[len("/road/issue/") : -5]
            cast = self.server.films.cast.get(code)
            if cast is not None:
                return self.send(200, "image/webp", cast.thumbnail())
        if (
            path == "/"
            or path
            in {
                "/road",
                "/road/",
                "/road/road.css",
                "/road/studio.css",
                "/road/studio.js",
                "/road/itinerary.js",
                "/road/match.js",
                "/road/guide",
                "/road/guide-book",
                "/road/gallery.js",
                "/road/gallery.css",
                "/road/portrait-card.webp",
                "/road/portrait-preview.webp",
                "/road/portrait-source.webp",
                "/road/studio-book",
            }
            or (path.startswith("/road/issue/") and path.endswith(".webp"))
        ):
            return super().do_GET()
        return self.json(404, {"error": "没有该样片资源"})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--layers", required=True, type=Path)
    parser.add_argument("--detector", required=True, type=Path)
    parser.add_argument("--review", type=Path)
    parser.add_argument("--port", type=int, default=8897)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    url = f"http://{HOST}:{args.port}/road"

    def visit():
        print(url, "仅限虚构样片 · 只读", flush=True)
        if not args.no_browser:
            webbrowser.open(url)

    try:
        app = server.StudioServer((HOST, args.port), ReadOnly)
    except OSError as exc:
        conn = HTTPConnection(HOST, args.port, timeout=2)
        try:
            conn.request("GET", "/road/studio-book")
            config = json.loads(conn.getresponse().read(1_000_000))
            if config.get("studio") == Proof.options(args.review) and config.get("plan") == edition.PLAN:
                return visit()
        finally:
            conn.close()
        raise SystemExit("端口已有不同服务，请指定空闲端口") from exc
    with app:
        app.films = Proof(args.layers, args.detector, Dossier(args.review) if args.review else None)
        app.portraits = None
        app.road_review = True
        visit()
        try:
            app.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
