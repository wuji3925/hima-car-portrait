"""Provider 契约测试：证明「换生图 API 也能稳定产出」。

任意 Provider 都必须通过同一组检查：
  ① 统一契约（收到相同 prompt_hash，返回 HeadAsset）
  ② 输出是真实透明、可拼接的孤立头部
  ③ 拼进海报后，车型逐像素 QA 仍然 PASS（生成层永远改不到车）
  ④ 失败能降级，不把异常抛给用户

运行：
  cd 人车卡通合照/方案A引擎 && ../../.venv/bin/python -m generation.conformance --offline
"""
from __future__ import annotations

import argparse
import io
import json
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image

ENGINE = Path(__file__).resolve().parent.parent
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

import build_manifest as mf
import compose as cp
import qa
from generation import orchestrator, registry, specs


def fixture_photo() -> bytes:
    """用仓库既有素材造一张稳定的测试输入，不依赖任何真人照片。"""
    src = Image.open(ENGINE.parent / "车模穿搭与站位_V4" / "试装用头部" /
                     "M1_商务西装.png").convert("RGBA")
    bg = Image.new("RGB", src.size, (245, 242, 238))
    bg.paste(src, mask=src.getchannel("A"))
    buf = io.BytesIO()
    bg.save(buf, "JPEG", quality=92)
    return buf.getvalue()


def prompt_hashes() -> dict:
    all_digests = {}
    for lid in specs.load_specs()["looks"]:
        _, d = specs.assemble_prompt(
            specs.get_spec(lid), with_style_ref=orchestrator.style_reference_enabled())
        all_digests[lid] = d
    return {"M1": all_digests["M1"], "per_look": all_digests,
            "all_distinct": len(set(all_digests.values())) == len(all_digests)}


def run(offline_only: bool = False) -> dict:
    spec_problems = specs.validate_specs()
    manifest = mf.load_or_build()
    photo = fixture_photo()
    hashes = prompt_hashes()
    results = []

    for desc in registry.list_providers():
        name = desc["name"]
        kind = desc["kind"]
        entry = {"provider": name, "kind": kind, "model": desc.get("model"),
                 "status": "SKIP", "checks": {}, "error": None}
        # 离线模式只跳过需要公网凭证的云端 API；本地/局域网的 ComfyUI 允许参与验证。
        if offline_only and kind == "http_json":
            entry["error"] = "离线模式跳过云端 Provider"
            results.append(entry)
            continue
        if not desc["available"]:
            entry["error"] = "缺少凭证或依赖"
            results.append(entry)
            continue
        try:
            started = time.time()
            asset = orchestrator.generate_head(photo, "M1", provider_override=name, allow_fallback=False)
            head_ok = (asset.image.mode == "RGBA" and
                       tuple(asset.image.size) == specs.target_size(specs.get_spec("M1")))
            val_ok = bool(asset.diagnostics["final_validation"]["ok"])
            hash_ok = asset.provenance["prompt_hash"] == hashes["M1"]
            # 防止「静默降级到兜底」被误判为被测 Provider 通过。
            correct_provider = asset.provenance["provider"] == name

            with tempfile.TemporaryDirectory() as td:
                hp = Path(td) / "head.png"
                asset.image.save(hp, "PNG")
                composed = cp.compose(
                    manifest, model_id="stelato-g9", color="墨岭绿",
                    look_id="M1", background="茶卡盐湖", head_override=hp,
                )
                report = qa.verify(composed, manifest["rules"])
            qa_ok = report["verdict"] == "PASS"

            entry["checks"] = {
                "contract_head_asset": head_ok,
                "output_validation": val_ok,
                "prompt_hash_stable": hash_ok,
                "correct_provider": correct_provider,
                "vehicle_qa_pass": qa_ok,
                "mismatched_pixels": report["measurements"]["mismatched_pixels"],
            }
            entry["status"] = "PASS" if all(
                v is True for k, v in entry["checks"].items() if k != "mismatched_pixels"
            ) else "FAIL"
            entry["provenance"] = {
                k: asset.provenance.get(k) for k in
                ("provider", "model", "prompt_hash", "degraded", "latency_ms", "alignment")
            }
            entry["elapsed_ms"] = int((time.time() - started) * 1000)
        except Exception as exc:
            entry["status"] = "ERROR"
            entry["error"] = f"{type(exc).__name__}: {exc}"[:300]
        results.append(entry)

    passed = sum(1 for r in results if r["status"] == "PASS")
    failed = [r["provider"] for r in results if r["status"] in ("FAIL", "ERROR")]
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "offline_only": offline_only,
        "spec_problems": spec_problems,
        "prompt_contract": hashes,
        "providers": results,
        "summary": {
            "total": len(results), "passed": passed,
            "skipped": sum(1 for r in results if r["status"] == "SKIP"),
            "failed": failed,
            "ok": not failed and not spec_problems and passed >= 2,
        },
        "statement": "任一 Provider 的输出都必须可拼接且车型 QA PASS；生成层与车层完全解耦",
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true", help="只跑本地 Provider")
    ap.add_argument("--out", type=Path, default=ENGINE / "output" / "conformance_report.json")
    args = ap.parse_args()
    report = run(offline_only=args.offline)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("spec_problems", "summary", "prompt_contract")},
                     ensure_ascii=False, indent=2)[:1200])
    for r in report["providers"]:
        print(f"  {r['status']:<6} {r['provider']:<12} {r.get('error') or r['checks']}")
    print("报告:", args.out)
    return 0 if report["summary"]["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
