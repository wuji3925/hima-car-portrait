"""供 road_ark.cjs 使用。零凭证、本机临时端口，禁用所有真实模型请求。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import server
from app.road import edition, local_review
from app.road.films import Lab


class Offline:
    unit = 25
    consent = "browser-fixture"

    def available(self):
        return 5

    def reserve(self, *args):
        raise AssertionError("浏览器回归不允许访问绘图接口")


class FixedSubject:
    """模拟 /films 契约。仅在本地单测中用已锁定的虚构人像代替本人，不对玩家提供。"""
    provider = "offline-fixture"
    model = "fixed-subject"

    @staticmethod
    def place(look, person, position):
        return person, position


class Handler(server.Handler):
    def do_GET(self):
        if self.path.startswith("/fixture/") and self.path.endswith(".png") and local_review(self):
            self.session = self.owner()
            key, layout = edition.parse_print(self.path[9:-4])
            payload, _ = edition.print_photo(key, server.MANIFEST, FixedSubject(), layout=layout)
            return self.send(200, "image/png", payload)
        return super().do_GET()


if __name__ == "__main__":
    with server.StudioServer(("127.0.0.1", 0), Handler) as http:
        http.films = Lab(server.MANIFEST, Offline())
        http.portraits = None
        http.road_review = True
        print(http.server_port, flush=True)
        try:
            http.serve_forever()
        finally:
            http.films.close()
