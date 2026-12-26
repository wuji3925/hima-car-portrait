"""供 road_ark.cjs 使用。零凭证、本机临时端口，禁用所有真实模型请求。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import server
from app.road.films import Lab


class Offline:
    unit = 25
    consent = "browser-fixture"

    def available(self):
        return 5

    def reserve(self, *args):
        raise AssertionError("浏览器回归不允许访问绘图接口")


if __name__ == "__main__":
    with server.StudioServer(("127.0.0.1", 0), server.Handler) as http:
        http.films = Lab(server.MANIFEST, Offline())
        http.portraits = None
        http.road_review = True
        print(http.server_port, flush=True)
        try:
            http.serve_forever()
        finally:
            http.films.close()
