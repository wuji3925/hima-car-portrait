"""在当前电脑打开旅行人格自拍版。仅启用本机绘制，不读取旧试用参数。"""

import json
import subprocess
import sys
import time
import webbrowser
from argparse import ArgumentParser
from http.client import HTTPConnection, HTTPException
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "人车卡通合照" / "方案A引擎"
MODELS = ROOT / "output" / "road-portrait-models"
HOST = "127.0.0.1"


def local_studio(port, *, starting=False):
    client = HTTPConnection(HOST, port, timeout=2)
    try:
        client.request("GET", "/road/book")
        result = client.getresponse()
        if result.status == 200:
            book = json.loads(result.read(1_000_000))
            if book.get("album") and book.get("selfie", {}).get("provider") == "travel-local":
                return True
    except ConnectionRefusedError:
        return False
    except TimeoutError:
        if starting:
            return False
    except (HTTPException, OSError, ValueError, AttributeError):
        pass
    finally:
        client.close()
    raise SystemExit("当前端口运行了其他服务，请先关闭原服务再试。")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--no-browser", action="store_true", help="只启动服务，不打开浏览器")
    parser.add_argument("--port", type=int, default=8876)
    args = parser.parse_args()
    address = f"http://{HOST}:{args.port}/road"
    process = None
    try:
        if not local_studio(args.port):
            print("正在整理十二套旅行造型，请稍候…", flush=True)
            process = subprocess.Popen(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    "app/server.py",
                    "--port",
                    str(args.port),
                    "--road-review",
                    "--road-selfie",
                    str(MODELS),
                ],
                cwd=ENGINE,
            )
            for _ in range(200):
                if process.poll() is not None:
                    raise SystemExit("照相馆启动失败，请核对本机模型和依赖。")
                if local_studio(args.port, starting=True):
                    break
                time.sleep(0.15)
            else:
                raise SystemExit("启动超时，请稍后重试。")
        print("旅行人格自拍版", address, flush=True)
        if not args.no_browser:
            webbrowser.open(address)
        if process:
            print("请在体验期间保留此窗口，按 Control + C 结束。", flush=True)
            process.wait()
    except KeyboardInterrupt:
        pass
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
            process.wait()


if __name__ == "__main__":
    main()
