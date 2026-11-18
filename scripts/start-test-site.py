"""启动或复用网页服务，配置 HTTPS 入口。固定入口需先在 Tailscale 账户开通 Funnel。"""
import argparse
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--port", type=int, default=8791)
parser.add_argument("--entry", choices=("funnel", "quick"), default="funnel")
parser.add_argument("--reuse-app", action="store_true", help="复用该端口上已运行的本项目网页")
args = parser.parse_args()
root = Path(__file__).resolve().parent.parent
engine = root / "人车卡通合照/方案A引擎"
binary = shutil.which("tailscale" if args.entry == "funnel" else "cloudflared")
if not binary:
    parser.error("请先安装 " + ("Tailscale" if args.entry == "funnel" else "cloudflared"))
logs = engine / "output/deploy"
logs.mkdir(parents=True, exist_ok=True)
address = "http://127.0.0.1:" + str(args.port)
http = urllib.request.build_opener(urllib.request.ProxyHandler({}))
if args.reuse_app:
    import json
    with http.open(address + "/api/config", timeout=3) as response:
        config = json.load(response)
    if "looks" not in config or "photo_minutes" not in config:
        parser.error("该端口的服务不是当前随机合照网页")
    print("复用已有网页服务", address)
else:
    try:
        with socket.create_connection(("127.0.0.1", args.port), timeout=1):
            parser.error("该端口已有服务，请使用 --reuse-app 或改用其他端口")
    except OSError:
        pass
    env = os.environ.copy()
    env.setdefault("COMFYUI_BASE_URL", "http://100.75.128.77:8188")
    with (logs / "app.log").open("a") as log:
        app = subprocess.Popen([sys.executable, str(engine / "app/server.py"),
                                "--port", str(args.port)], env=env,
                               stdout=log, stderr=log, start_new_session=True)
    for _ in range(30):
        if app.poll() is not None:
            parser.error("网页启动失败，请查看 app.log")
        try:
            with http.open(address + "/api/config", timeout=1):
                break
        except OSError:
            time.sleep(.5)
    else:
        app.terminate()
        parser.error("网页未能启动，请查看 app.log")
    if sys.platform == "darwin":
        subprocess.Popen(["/usr/bin/caffeinate", "-i", "-w", str(app.pid)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    print("网页进程", app.pid)
if args.entry == "funnel":
    subprocess.run([binary, "funnel", "--bg", address], check=True)
    print("用 tailscale funnel status 查看固定网址；首次开通后请实测公网 HTTPS。")
else:
    with (logs / "tunnel.log").open("a") as log:
        tunnel = subprocess.Popen([binary, "tunnel", "--url", address,
            "--protocol", "http2", "--no-autoupdate"],
            stdout=log, stderr=log, start_new_session=True)
    print("临时隧道进程", tunnel.pid)
    print("临时地址会写入", logs / "tunnel.log")
