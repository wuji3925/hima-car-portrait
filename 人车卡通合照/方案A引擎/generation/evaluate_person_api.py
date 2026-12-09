"""独立云端整人评测；默认只展示计划，不调用 API、不切换网页。"""
from __future__ import annotations

import argparse
import os
import json
import tempfile
from pathlib import Path

import build_manifest
import compose
import qa
from . import person
from .contracts import ValidationFailed
from .paths import REPO

from .person_request import (PROVIDERS, PROMPT_VERSIONS, REVIEWED_BODY_LOOKS, digest,
                             get_provider, make_request, normalize_person)
from .person_runner import run_person


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=PROVIDERS, required=True)
    parser.add_argument("--photo", type=Path, action="append", required=True,
                        help="已获授权用于该云服务的照片；建议使用已选脸裁切")
    parser.add_argument("--look", choices=list(person.specs()["looks"]), action="append")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--reference-mode", choices=tuple(PROMPT_VERSIONS), default="photo_only",
                        help="默认仅传自拍。body_below_head 加领口以下身体图，headless/full 用于复现旧对照")
    parser.add_argument("--execute", action="store_true", help="实际上传照片并产生 API 费用")
    parser.add_argument("--purpose", choices=("full_person", "bust_p1", "bust_p2"), default="full_person")
    args = parser.parse_args()
    if args.purpose != "full_person" and args.reference_mode != "photo_only":
        parser.error("半身对照只接受自拍")
    if not 1 <= args.repeat <= 3 or not all(p.is_file() for p in args.photo):
        parser.error("请核对照片路径；每组重复次数为 1 至 3")
    looks = list(dict.fromkeys(args.look or ["M3"]))
    if args.reference_mode == "body_below_head" and any(look not in REVIEWED_BODY_LOOKS for look in looks):
        parser.error("头部以下身体参考当前已审阅的穿搭为 M3")
    provider = get_provider(args.provider)
    plan = {"provider": args.provider, "model": provider.cfg["model"],
            "purpose": args.purpose, "prompt_version": (PROMPT_VERSIONS[args.reference_mode] if args.purpose == "full_person" else args.purpose),
            "reference_mode": args.reference_mode, "looks": looks,
            "input_images_per_request": 1 if args.reference_mode == "photo_only" else 2,
            "photos": len(args.photo), "requests": len(args.photo) * len(looks) * args.repeat,
            "credentials_present": provider.available(), "execute": args.execute}
    print(json.dumps(plan, ensure_ascii=False, indent=2), flush=True)
    if not args.execute:
        return 0
    if not provider.available():
        parser.error("缺少本机环境变量配置；本次 API 调用数为零")
    manifest = build_manifest.load_or_build()
    output = REPO / "output" / "cloud_person_reviews"
    output.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir=output))
    print(folder, flush=True)
    records = []
    for i, path in enumerate(args.photo, 1):
        photo = path.read_bytes()
        photo_hash = digest(photo)
        for look in looks:
            req = make_request(photo, look, manifest, args.reference_mode, purpose=args.purpose)
            for repeat in range(1, args.repeat + 1):
                case = f"P{i:02}_{look}_{repeat:02}"
                record = {"case": case, "technical_pass": False,
                          "style_review": "待审", "identity_review": "待审",
                          "pose_review": "待审", "prompt_hash": req.prompt_hash,
                          "reference_mode": args.reference_mode,
                          "photo_sha256": photo_hash, "prompt": req.prompt}
                try:
                    case_dir = folder / case
                    layer_path, info = run_person(req, args.provider, case_dir)
                    record.update(model=info["model"], latency_ms=info["latency_ms"], provenance=info,
                                  image=str(layer_path.relative_to(folder)), technical_pass=True)
                    if args.purpose == "full_person":
                        os.link(case_dir / "raw_person.png", folder / f"{case}_raw.png")
                        os.link(layer_path, folder / f"{case}_person.png")
                        poster = compose.compose(manifest, model_id="stelato-g9", color="墨岭绿",
                                                 background="茶卡盐湖", look_id=look,
                                                 person_override=layer_path)
                        check = qa.verify(poster, manifest["rules"])
                        poster.image.save(folder / f"{case}_poster.png")
                        record.update(technical_pass=check["verdict"] == "PASS", vehicle_qa=check)
                except Exception as exc:
                    # 不打印第三方异常正文，防止其中夹带图片、凭证或私有 URL。
                    record["error_type"] = type(exc).__name__
                    if isinstance(exc, ValidationFailed):
                        record["error"] = str(exc)
                records.append(record)
                (folder / "report.json").write_text(json.dumps(
                    {"plan": plan, "results": records}, ensure_ascii=False, indent=2), encoding="utf-8")
                # 首次技术失败即停止，避免错误配置继续扣费；不自动重试或换供应商。
                if not record["technical_pass"]:
                    return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
