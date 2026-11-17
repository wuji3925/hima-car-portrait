"""在仓库根用项目虚拟环境运行，启动网页与临时 HTTPS 隧道。"""
import argparse
import os
import shutil
import socket
import time
import subprocess
import sys
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--port", type=int, default=8791)
args = parser.parse_args()
root = Path(__file__).resolve().parent.parent
engine = root / "人车卡通合照/方案A引擎"
cloudflared = shutil.which("cloudflared")
if not cloudflared:
    parser.error("请先安装 cloudflared")
try:
    with socket.create_connection(("127.0.0.1", args.port), timeout=1):
        parser.error("该端口已有服务运行，请先检查原进程或使用其他端口")
except OSError:
    pass
logs = engine / "output/deploy"
logs.mkdir(parents=True, exist_ok=True)
env = os.environ.copy()
env.setdefault("COMFYUI_BASE_URL", "http://100.75.128.77:8188")
with (logs / "app.log").open("a") as log:
    app = subprocess.Popen([sys.executable, str(engine / "app/server.py"),
                            "--port", str(args.port)],
                           env=env, stdout=log, stderr=log, start_new_session=True)
for _ in range(30):
    if app.poll() is not None:
        parser.error("网页启动失败，请查看 app.log")
    try:
        with socket.create_connection(("127.0.0.1", args.port), timeout=1):
            break
    except OSError:
        time.sleep(.5)
else:
    app.terminate()
    parser.error("网页未能启动，请查看 app.log")
if sys.platform == "darwin":
    subprocess.Popen(["/usr/bin/caffeinate", "-i", "-w", str(app.pid)],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)
with (logs / "tunnel.log").open("a") as log:
    tunnel = subprocess.Popen([cloudflared, "tunnel", "--url",
        "http://127.0.0.1:" + str(args.port), "--protocol", "http2", "--no-autoupdate"],
        stdout=log, stderr=log, start_new_session=True)
print("网页进程", app.pid, "隧道进程", tunnel.pid)
print("HTTPS 地址会写入", logs / "tunnel.log")
