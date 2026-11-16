"""ComfyUI 端环境自检：接力第一步先跑它。

探测服务、GPU、工作流里每个 class_type 是否安装、checkpoint 是否存在、
node_map 指向的节点 ID 与类型是否匹配，输出 output/comfy_env_report.json。

运行：
  cd 人车卡通合照/方案A引擎
  COMFYUI_BASE_URL=http://127.0.0.1:8188 ../../.venv/bin/python -m generation.check_comfy_env
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from generation import registry  # noqa: E402
from generation.paths import GENERATION  # noqa: E402

EXPECTED_NODE_TYPES = {
    "load_image": {"LoadImage"},
    "style_image": {"LoadImage"},
    "positive": {"CLIPTextEncode"},
    "negative": {"CLIPTextEncode"},
    "sampler": {"KSampler", "KSamplerAdvanced"},
    "save": {"SaveImage", "PreviewImage"},
    "output_node": {"SaveImage", "PreviewImage", "ImageScale", "VAEDecode"},
}


def fetch(base: str, path: str, timeout: int = 15):
    with urllib.request.urlopen(base + path, timeout=timeout) as res:
        return json.load(res)


def run(base: str) -> dict:
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "base_url": base,
        "server": None, "workflow": None, "node_checks": [], "checkpoint": None,
        "node_map": None, "problems": [], "ok": False, "next_steps": [],
    }
    try:
        stats = fetch(base, "/system_stats", timeout=5)
        report["server"] = {
            "comfyui_version": stats.get("system", {}).get("comfyui_version"),
            "python": stats.get("system", {}).get("python_version", stats.get("system", {}).get("python")),
            "devices": [{"name": d.get("name"),
                         "vram_total_GB": round(d.get("vram_total", 0) / 1024 ** 3, 1),
                         "vram_free_GB": round(d.get("vram_free", 0) / 1024 ** 3, 1)}
                        for d in stats.get("devices", [])],
        }
    except Exception as exc:
        report["problems"].append(f"ComfyUI 不可达：{type(exc).__name__}: {exc}")
        report["next_steps"].append("先启动 ComfyUI（--listen 127.0.0.1 --port 8188），检查 COMFYUI_BASE_URL")
        return report

    raw = json.loads((GENERATION / "config.json").read_text(encoding="utf-8"))["providers"]["comfyui"]
    cfg = registry.get_provider("comfyui").cfg  # 已合并 active_profile
    report["active_profile"] = raw.get("active_profile")
    report["available_profiles"] = sorted(raw.get("profiles", {}))
    wf_path = GENERATION / cfg.get("workflow", "workflows/head_img2img_api.json")
    if not wf_path.exists():
        report["problems"].append(f"工作流模板不存在：{wf_path}")
        return report
    graph = json.loads(wf_path.read_text(encoding="utf-8"))
    report["workflow"] = str(wf_path.relative_to(ENGINE))
    report["node_map"] = cfg.get("node_map", {})
    report["injections"] = registry.get_provider("comfyui")._injections()

    classes = sorted({str(n.get("class_type")) for n in graph.values() if isinstance(n, dict)})
    for cls in classes:
        try:
            info = fetch(base, "/object_info/" + urllib.parse.quote(cls), timeout=20)
            installed = bool(info)
            detail = list(info.keys())[:2] if isinstance(info, dict) else []
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, ValueError) as exc:
            installed, detail = False, [type(exc).__name__]
        report["node_checks"].append({"class_type": cls, "installed": installed,
                                      "info_keys": detail})
        if not installed:
            report["problems"].append(f"缺少节点 {cls}，请用 ComfyUI-Manager 安装对应自定义节点")

    # checkpoint 实际可用列表
    try:
        loader = fetch(base, "/object_info/CheckpointLoaderSimple", timeout=20)
        ckpts = loader["CheckpointLoaderSimple"]["input"]["required"]["ckpt_name"][0]
        wanted = next((n["inputs"].get("ckpt_name") for n in graph.values()
                       if isinstance(n, dict) and n.get("class_type") == "CheckpointLoaderSimple"), None)
        report["checkpoint"] = {"workflow_uses": wanted,
                                "available_count": len(ckpts) if isinstance(ckpts, list) else 0,
                                "available_sample": list(ckpts)[:8] if isinstance(ckpts, list) else []}
        if wanted and isinstance(ckpts, list) and wanted not in ckpts:
            report["problems"].append(
                f"工作流里的 ckpt_name={wanted!r} 不在本机模型列表中，请改成实际存在的 checkpoint")
    except Exception as exc:
        report["checkpoint"] = {"error": f"{type(exc).__name__}: {exc}"}

    # injections / 旧 node_map 指向的节点 ID 是否存在
    valid_sources = {"uploaded_identity", "uploaded_style", "prompt",
                     "negative_prompt", "seed", "denoise", "filename_prefix"}
    for inj in registry.get_provider("comfyui")._injections():
        nid = str(inj["node_id"])
        node = graph.get(nid)
        actual = node.get("class_type") if isinstance(node, dict) else None
        source_ok = inj["source"] in valid_sources
        node_ok = node is not None
        optional = bool(inj.get("optional"))
        ok = source_ok and (node_ok or optional)
        report["node_checks"].append({"injection": inj, "node_id": nid,
                                      "class_type": actual, "ok": ok})
        if not source_ok:
            report["problems"].append(f"injections 的 source={inj['source']!r} 不在允许值内")
        elif not node_ok and not optional:
            report["problems"].append(
                f"injections 节点 {nid}.{inj['field']} 不存在；"
                "请按 Export(API) 的实际节点 ID 替换占位符")
        elif not node_ok:
            report["next_steps"].append(f"可选注入 {nid} 节点不存在，运行时会跳过")

    report["ok"] = not report["problems"]
    report["next_steps"] = (
        ["环境自检通过：下一步按 workflows/README.md 升级工作流并 Export (API)"]
        if report["ok"] else
        ["先按 problems 补齐节点/模型/ckpt_name 与 node_map，再重跑本脚本"]
    )
    return report


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default=os.getenv("COMFYUI_BASE_URL", "http://127.0.0.1:8188"))
    ap.add_argument("--out", type=Path, default=ENGINE / "output" / "comfy_env_report.json")
    args = ap.parse_args()
    report = run(args.base_url.rstrip("/"))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    srv = report["server"]
    print("ComfyUI:", "可达" if srv else "不可达",
          "| 版本", (srv or {}).get("comfyui_version"),
          "| GPU", [d["name"] for d in (srv or {}).get("devices", [])])
    print("工作流:", report["workflow"], "| 节点类型", len(report["node_checks"]))
    print("checkpoint:", report["checkpoint"])
    print("问题:", report["problems"] or "无")
    print("结论:", "PASS" if report["ok"] else "需先修复")
    print("报告:", args.out)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
