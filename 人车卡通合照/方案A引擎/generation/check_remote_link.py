"""Tailscale 远程链路自检：在跑真实生成之前先量一下这条链路。

检查：地址是否为 Tailscale 网段、/system_stats 探活与 RTT、
上传一张测试图的耗时与吞吐、取回图片的耗时，并给出超时与 DERP 中继提示。

运行：
  cd 人车卡通合照/方案A引擎
  COMFYUI_BASE_URL=http://100.x.y.z:8188 ../../.venv/bin/python -m generation.check_remote_link
"""
from __future__ import annotations

import argparse
import io
import ipaddress
import json
import os
import statistics
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from generation import registry  # noqa: E402
from generation.providers.comfy import _multipart  # noqa: E402

TAILSCALE_NET = ipaddress.ip_network("100.64.0.0/10")
OUT = ENGINE / "output" / "remote_link_report.json"


def _probe_image() -> bytes:
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (512, 512), (235, 231, 224))
    d = ImageDraw.Draw(im)
    d.ellipse((140, 110, 372, 400), fill=(196, 168, 140))
    d.rectangle((60, 430, 452, 470), fill=(120, 132, 148))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def timed(fn, repeat: int = 3):
    samples, result = [], None
    for _ in range(max(1, repeat)):
        t0 = time.perf_counter()
        result = fn()
        samples.append((time.perf_counter() - t0) * 1000)
    return result, round(statistics.median(samples), 1), [round(x, 1) for x in samples]


def run(base: str) -> dict:
    cfg = registry.get_provider("comfyui").cfg
    remote = cfg.get("remote", {})
    parsed = urllib.parse.urlsplit(base)
    host = parsed.hostname or ""
    is_tailscale = False
    try:
        is_tailscale = ipaddress.ip_address(host) in TAILSCALE_NET
    except ValueError:
        pass
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "base_url": base,
        "host": host,
        "tailscale_cgnat": is_tailscale,
        "configured_transport": remote.get("transport"),
        "stats": None, "upload": None, "download": None,
        "problems": [], "advice": [], "ok": False,
    }

    if is_tailscale:
        report["advice"].append("地址在 Tailscale 100.64/10 网段，符合预期")
    elif host in ("127.0.0.1", "localhost"):
        report["advice"].append("当前是本机地址；远程调用请把 COMFYUI_BASE_URL 换成那台机器的 Tailscale IP")
    else:
        report["advice"].append("非 Tailscale 网段：确认这是可信内网地址，不要暴露到公网")

    def stats():
        with urllib.request.urlopen(base + "/system_stats", timeout=10) as res:
            return json.load(res)

    try:
        data, rtt, samples = timed(stats)
        report["stats"] = {
            "rtt_ms_median": rtt, "rtt_ms_samples": samples,
            "comfyui_version": data.get("system", {}).get("comfyui_version"),
            "devices": [d.get("name") for d in data.get("devices", [])],
        }
    except Exception as exc:
        report["problems"].append(f"探活失败：{type(exc).__name__}: {exc}")
        report["advice"].append("确认 ComfyUI 已启动、Tailscale 两端在线、那台机器用 --listen 127.0.0.1,<TailscaleIP> 绑定")
        return report

    payload = _probe_image()
    body, ctype = _multipart({"type": "input", "overwrite": "true"},
                             {"image": ("remote_probe.png", payload, "image/png")})

    def upload():
        req = urllib.request.Request(base + "/upload/image", data=body,
                                     headers={"Content-Type": ctype})
        with urllib.request.urlopen(req, timeout=60) as res:
            return json.load(res)

    try:
        info, ms, samples = timed(upload, repeat=2)
        kb = len(body) / 1024
        report["upload"] = {
            "bytes": len(body), "ms_median": ms, "ms_samples": samples,
            "kb_per_s": round(kb / (ms / 1000), 1), "returned_name": info.get("name"),
        }
    except Exception as exc:
        report["problems"].append(f"上传测试失败：{type(exc).__name__}: {exc}")
        return report

    name = report["upload"]["returned_name"]
    if name:
        q = urllib.parse.urlencode({"filename": name, "subfolder": "", "type": "input"})

        def download():
            with urllib.request.urlopen(base + "/view?" + q, timeout=60) as res:
                return res.read()

        try:
            raw, ms, samples = timed(download, repeat=2)
            report["download"] = {"bytes": len(raw), "ms_median": ms,
                                  "ms_samples": samples}
        except Exception as exc:
            report["advice"].append(f"取回测试未成功（不影响生成，仅提示）：{type(exc).__name__}")

    rtt = report["stats"]["rtt_ms_median"]
    up_ms = report["upload"]["ms_median"]
    if rtt > 250:
        report["advice"].append("RTT 偏高，可能走了 DERP 中继；检查 Tailscale 是否打通直连（tailscale ping / status）")
    if up_ms > 5000:
        report["advice"].append("上传较慢：建议在上传前把头部图压到 1024px 内，并确认 max_upload_mb")
    if rtt + up_ms > float(cfg.get("timeout_seconds", 600)) * 1000 * 0.2:
        report["advice"].append("链路延迟相对超时预算偏高，建议把 timeout_seconds 提到 600 以上")
    report["advice"].append(
        f"当前 timeout_seconds={cfg.get('timeout_seconds')}、poll_interval_seconds={cfg.get('poll_interval_seconds')}；"
        "生成耗时应另测 P50/P95")
    report["advice"].append("确认那台机器：--listen 127.0.0.1,<TailscaleIP>（不要裸 --listen），且未启用 tailscale funnel")
    report["ok"] = not report["problems"]
    return report


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default=os.getenv("COMFYUI_BASE_URL", "http://127.0.0.1:8188"))
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    report = run(args.base_url.rstrip("/"))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("地址:", report["base_url"], "| Tailscale 网段:", report["tailscale_cgnat"])
    print("探活:", report["stats"])
    print("上传:", report["upload"])
    print("问题:", report["problems"] or "无")
    for a in report["advice"]:
        print(" -", a)
    print("报告:", args.out)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    main()
