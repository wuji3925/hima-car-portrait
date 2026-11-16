"""按同一套用户照片、穿搭和车景评审候选云 API。默认仅打印计划。"""
from __future__ import annotations

import argparse
import json
import tempfile
import time
from pathlib import Path

import build_manifest
import compose
import qa
from . import orchestrator, registry, specs


def main() -> int:
    config = registry.load_config()["providers"]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=[p for p in config if config[p]["kind"] == "http_json"],
                        required=True)
    parser.add_argument("--photo", type=Path, action="append", required=True,
                        help="已获授权用于该供应商评测的照片，可多次指定")
    parser.add_argument("--look", choices=list(specs.load_specs()["looks"]), action="append")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--execute", action="store_true", help="发送照片并实际调用指定 API")
    args = parser.parse_args()
    if args.repeat < 1 or not all(p.is_file() for p in args.photo):
        parser.error("请核对照片路径和重复次数")
    looks = list(dict.fromkeys(args.look or specs.load_specs()["looks"]))
    hashes = {lid: specs.assemble_prompt(specs.get_spec(lid),
                                        with_style_ref=orchestrator.style_reference_enabled())[1]
              for lid in looks}
    plan = {"provider": args.provider, "model": config[args.provider]["model"],
            "spec_version": specs.spec_version(), "prompts": hashes,
            "photos": len(args.photo), "repeat": args.repeat,
            "requests": len(args.photo) * len(looks) * args.repeat}
    print(json.dumps(plan, ensure_ascii=False, indent=2))
    if not args.execute:
        return 0
    if not registry.get_provider(args.provider).available():
        parser.error("指定 API 缺少配置，本次调用数为零")
    manifest = build_manifest.load_or_build()
    output = Path(__file__).resolve().parents[1] / "output" / "api_reviews"
    output.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir=output))
    print(folder, flush=True)
    results = []
    for i, path in enumerate(args.photo, 1):
        photo = path.read_bytes()
        for look in looks:
            for n in range(1, args.repeat + 1):
                case = f"P{i:02}_{look}_{n:02}"
                record = {"case": case, "technical_pass": False}
                start = time.monotonic()
                try:
                    head = orchestrator.generate_head(photo, look, provider_override=args.provider,
                                                      allow_fallback=False)
                    if head.provider != args.provider or head.provenance["prompt_hash"] != hashes[look]:
                        raise ValueError("实际服务或提示词与计划不符")
                    head_path = folder / f"{case}_head.png"
                    head.image.save(head_path)
                    poster = compose.compose(manifest, model_id="stelato-g9", color="墨岭绿",
                                             background="茶卡盐湖", look_id=look, head_override=head_path)
                    check = qa.verify(poster, manifest["rules"])
                    poster.image.save(folder / f"{case}_poster.png")
                    record.update(technical_pass=check["verdict"] == "PASS", vehicle_qa=check,
                                  model=head.provenance["model"], alpha_source=head.provenance["alpha_source"],
                                  visual_review="待审")
                except Exception as exc:
                    record["error"] = str(exc)[:300]
                record["elapsed_seconds"] = round(time.monotonic() - start, 2)
                results.append(record)
                (folder / "report.json").write_text(json.dumps(
                    {"plan": plan, "results": results}, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if all(r["technical_pass"] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
