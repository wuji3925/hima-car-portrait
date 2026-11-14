"""方案 A 一键流水线：真值包 → 合成 → QA 闸门 → AI 双标识 → 成片与报告。

示例：
  .venv/bin/python 人车卡通合照/方案A引擎/run_pipeline.py --self-test
  .venv/bin/python 人车卡通合照/方案A引擎/run_pipeline.py --model stelato-g9 \
      --color 墨岭绿 --look M1 --background 茶卡盐湖 --head /path/to/ai_head.png
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import build_manifest as mf
import compose as cp
import labeling
import qa

ENGINE = Path(__file__).resolve().parent
DEFAULT_OUT = ENGINE / "output"


def run(args, *, inject_fault: bool, suffix: str = "") -> dict:
    manifest = mf.load_or_build(refresh=args.refresh_manifest)
    result = cp.compose(
        manifest,
        model_id=args.model,
        color=args.color,
        look_id=args.look,
        background=args.background,
        head_override=Path(args.head).resolve() if args.head else None,
        allow_unreviewed=args.allow_unreviewed,
        inject_fault=inject_fault,
    )
    report = qa.verify(result, manifest["rules"])
    args.out.mkdir(parents=True, exist_ok=True)
    stem = "_".join(
        [args.model, args.color, args.look, args.background]
    ) + suffix
    stem = stem.replace("/", "-")
    image_path = args.out / f"{stem}.png"
    report_path = args.out / f"{stem}_qa.json"

    metadata = labeling.build_metadata(result.combo)
    metadata["AIGC_QA_Verdict"] = report["verdict"]
    metadata["AIGC_VehicleSHA256"] = result.combo["vehicle_sha256"]
    labeling.save_png(result.image, image_path, metadata)

    report["output_image"] = str(image_path.relative_to(mf.REPO))
    report["metadata"] = {k: v for k, v in metadata.items() if k.startswith("AIGC")}
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return {"image": image_path, "report": report, "report_path": report_path}


def print_coverage(manifest: dict, out: Path) -> dict:
    """把「全系上线」缺口变成可追踪清单。"""
    rows = []
    for mid, v in manifest["vehicles"].items():
        fitted_looks = [lid for lid, look in manifest["looks"].items() if mid in look["适配"]]
        accepted = [c for c, x in v["variants"].items() if x["accepted"]]
        rows.append({
            "model_id": mid,
            "model": v["model"],
            "variants": len(v["variants"]),
            "accepted_variants": len(accepted),
            "pending_review": len(v["variants"]) - len(accepted),
            "fitted_looks": len(fitted_looks),
            "ready": bool(accepted and fitted_looks),
        })
    summary = {
        "models_total": len(rows),
        "models_ready": sum(1 for r in rows if r["ready"]),
        "models_missing_fit": sum(1 for r in rows if r["fitted_looks"] == 0),
        "variants_total": sum(r["variants"] for r in rows),
        "variants_accepted": sum(r["accepted_variants"] for r in rows),
        "variants_pending_review": sum(r["pending_review"] for r in rows),
        "note": "ready = 至少一个已验收车色 且 至少一套穿搭有站位参数",
        "models": rows,
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / "coverage_report.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return summary


def main() -> int:
    try:
        return _run_cli()
    except (KeyError, ValueError, OSError, cp.AssetTamperedError) as exc:
        print(json.dumps({
            "verdict": "BLOCKED",
            "error_type": type(exc).__name__,
            "reason": str(exc),
        }, ensure_ascii=False, indent=2))
        return 2


def _run_cli() -> int:
    p = argparse.ArgumentParser(description="方案 A 确定性合成与车型一致性 QA")
    p.add_argument("--model", default="stelato-g9")
    p.add_argument("--color", default="墨岭绿")
    p.add_argument("--look", default="M1")
    p.add_argument("--background", default="茶卡盐湖")
    p.add_argument("--head", default=None, help="AI 生成的透明头部 PNG；省略则用示例头部")
    p.add_argument("--out", type=Path, default=DEFAULT_OUT)
    p.add_argument("--refresh-manifest", action="store_true")
    p.add_argument("--allow-unreviewed", action="store_true",
                   help="允许使用真值包里标记「待审」的车色，仅用于本地 POC")
    p.add_argument("--inject-fault", action="store_true",
                   help="故意改动车层一个像素，验证 QA 会拒收")
    p.add_argument("--self-test", action="store_true",
                   help="跑正常 + 故障注入两组，断言 PASS / REJECT 都成立")
    p.add_argument("--coverage", action="store_true",
                   help="输出全系车型/车色/站位的就绪度清单，不生成图片")
    args = p.parse_args()

    if args.coverage:
        manifest = mf.load_or_build(refresh=args.refresh_manifest)
        summary = print_coverage(manifest, args.out)
        print(json.dumps(
            {k: v for k, v in summary.items() if k != "models"},
            ensure_ascii=False, indent=2,
        ))
        print("逐款明细:", args.out / "coverage_report.json")
        return 0

    if args.self_test:
        clean = run(args, inject_fault=False)
        faulty = run(args, inject_fault=True, suffix="_fault")
        verdicts = {
            "clean": clean["report"]["verdict"],
            "fault_injected": faulty["report"]["verdict"],
            "clean_mismatched_pixels": clean["report"]["measurements"]["mismatched_pixels"],
            "fault_mismatched_pixels": faulty["report"]["measurements"]["mismatched_pixels"],
            "locked_pixels": clean["report"]["measurements"]["locked_pixels"],
            "car_visible_pixels": clean["report"]["measurements"]["car_visible_pixels"],
            "overlay_ratio": clean["report"]["measurements"]["overlay_ratio"],
        }
        # 第三道闸：伪造一个哈希不匹配的素材登记，确认会被拦下（不触碰真实文件）。
        manifest_now = mf.load_or_build()
        entry = dict(manifest_now["vehicles"][args.model]["variants"][args.color]["layer"])
        entry["sha256"] = "0" * 64
        tamper_detected = cp._check(entry, "tamper_probe")["ok"] is False

        ok = (
            verdicts["clean"] == "PASS"
            and verdicts["fault_injected"] == "REJECT"
            and tamper_detected
        )
        summary = {
            "self_test_passed": ok,
            "asset_tamper_detected": tamper_detected,
            "verdicts": verdicts,
            "clean_image": str(clean["image"].relative_to(mf.REPO)),
            "fault_image": str(faulty["image"].relative_to(mf.REPO)),
            "clean_report": str(clean["report_path"].relative_to(mf.REPO)),
            "fault_report": str(faulty["report_path"].relative_to(mf.REPO)),
        }
        (args.out / "selftest_report.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0 if ok else 1

    single = run(args, inject_fault=args.inject_fault)
    brief = {
        "verdict": single["report"]["verdict"],
        "image": str(single["image"].relative_to(mf.REPO)),
        "report": str(single["report_path"].relative_to(mf.REPO)),
        "measurements": single["report"]["measurements"],
        "reject_reasons": single["report"]["reject_reasons"],
    }
    print(json.dumps(brief, ensure_ascii=False, indent=2))
    return 0 if single["report"]["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
