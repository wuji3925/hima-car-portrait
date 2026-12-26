"""本机打开旅行照相馆第四期。只允许使用已存在的独立试画账本。"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import time
import webbrowser
from argparse import ArgumentParser
from http.client import HTTPConnection, HTTPException
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "人车卡通合照" / "方案A引擎"
HOST = "127.0.0.1"


def local_studio(port, *, starting=False):
    client = HTTPConnection(HOST, port, timeout=2)
    try:
        client.request("GET", "/road/studio-book")
        result = client.getresponse()
        if result.status == 200:
            book = json.loads(result.read(1_000_000))
            studio = book.get("studio", {})
            if (
                book.get("album")
                and book.get("plan", {}).get("version") == "road-4.0"
                and studio.get("provider") == "seedream55_person"
                and studio.get("recipe") == "h47-travel-1"
                and "/doubao-seedream-5-5-261028/" in studio.get("consent", "")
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
    raise SystemExit("端口已有不同版本的服务，请改用 --port 指定空闲端口。")


def settings():
    """子进程从环境取得凭证，不放在命令、链接、日志或静态资源中。"""
    env = os.environ.copy()
    env.pop("APP_VERBOSE", None)
    try:
        ledger = Path(env["HIMA_ROAD_LEDGER"]).resolve(strict=True)
        if not (ledger / "trial_budget.sqlite3").is_file():
            raise ValueError()
        unit, cap = int(env["HIMA_ARK_UNIT_FEN"]), int(env["HIMA_ARK_TRIAL_FEN"])
        if not 23 <= unit <= cap <= 2000:
            raise ValueError()
    except (ValueError, OSError, KeyError):
        raise SystemExit("请指定原有授权账本和本轮限额。程序不会自动创建或重置余额。") from None
    try:
        if file := env.pop("HIMA_ARK_FILE", None):
            source = Path(file).resolve(strict=True)
            if not source.is_file() or source.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO):
                raise ValueError()
            env["ARK_API_KEY"] = json.loads(source.read_text(encoding="utf-8"))["ARK_API_KEY"].strip()
        if not env["ARK_API_KEY"].strip():
            raise ValueError()
    except (KeyError, TypeError, AttributeError, OSError, ValueError):
        raise SystemExit("请核对火山方舟本机凭证及私有文件权限。") from None
    return ledger, env


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--no-browser", action="store_true", help="只启动服务")
    parser.add_argument("--port", type=int, default=8896)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("端口无效")
    url = f"http://{HOST}:{args.port}/road"
    service = None
    try:
        if not local_studio(args.port):
            ledger, env = settings()
            detector = Path(
                env.get("HIMA_ROAD_DETECTOR", ROOT / "output" / "road-portrait-models" / "yunet.onnx")
            )
            print("正在准备旅行新刊的十二套造型…", flush=True)
            service = subprocess.Popen(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    "app/server.py",
                    "--host",
                    HOST,
                    "--port",
                    str(args.port),
                    "--road-review",
                    "--road-ark",
                    str(detector.resolve()),
                    "--road-ledger",
                    str(ledger),
                ],
                cwd=ENGINE,
                env=env,
            )
            for _ in range(160):
                if service.poll() is not None:
                    raise SystemExit("照相馆启动失败，请核对配置与依赖。")
                if local_studio(args.port, starting=True):
                    break
                time.sleep(0.2)
            else:
                raise SystemExit("启动超时，请稍后重试。")
        print("旅行人格照相馆 · 火山版", url, flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        if service:
            print("请在体验期间保留此窗口，按 Control + C 结束。", flush=True)
            service.wait()
    except KeyboardInterrupt:
        pass
    finally:
        if service is not None and service.poll() is None:
            service.terminate()
            service.wait()


if __name__ == "__main__":
    main()
