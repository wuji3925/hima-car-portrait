"""在当前电脑打开旅行人格绘图版。仅启用本机绘制，不读取旧试用参数。"""

import json
import os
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
            studio = book.get("selfie", {})
            if (
                book.get("album")
                and studio.get("provider") == "travel-local"
                and studio.get("drawing") == "3d-cartoon-vision-softedge-v1"
            ):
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
    raise SystemExit("当前端口有其他版本或服务，请使用 --port 指定空闲端口。")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--no-browser", action="store_true", help="只启动服务，不打开浏览器"
    )
    parser.add_argument("--port", type=int, default=8886)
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
                env={
                    **os.environ,
                    "HF_HUB_OFFLINE": "1",
                    "HF_HUB_DISABLE_TELEMETRY": "1",
                    "HF_HUB_DISABLE_IMPLICIT_TOKEN": "1",
                },
            )
            for _ in range(400):
                if process.poll() is not None:
                    raise SystemExit("照相馆启动失败，请核对本机模型和依赖。")
                if local_studio(args.port, starting=True):
                    break
                time.sleep(0.15)
            else:
                raise SystemExit("启动超时，请稍后重试。")
        print("旅行人格绘图版", address, flush=True)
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
