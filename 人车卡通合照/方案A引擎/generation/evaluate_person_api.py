"""独立云端整人评测；默认只展示计划，不调用 API、不切换网页。"""
from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path

import build_manifest
import compose
import labeling
import qa
from . import person, poster_prompts
from .contracts import ValidationFailed
from .paths import REPO
from .trial_budget import TrialBudget

from .person_request import (PROVIDERS, PROMPT_VERSIONS, digest, get_provider, make_request,
                             pending_review, resolve_version)
from .person_runner import reviewed_portrait, run_person, write_state


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=PROVIDERS, required=True)
    parser.add_argument("--photo", type=Path, action="append", required=True,
                        help="已获授权用于该云服务的照片；建议使用已选脸裁切")
    parser.add_argument("--look", choices=list(person.specs()["looks"]), action="append")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--reference-mode", choices=tuple(PROMPT_VERSIONS),
                        help="无配方时默认仅传自拍。整人配方绑定 T03，不接受额外参考模式")
    parser.add_argument("--execute", action="store_true", help="实际上传照片并产生 API 费用")
    parser.add_argument("--recipe", choices=("h4-t03", "h4.1-portrait", "h4.2-portrait", *poster_prompts.RECIPES),
                        help="H4 可评审后续作 T03，H4.1 和 H4.2 仅限肖像，整人配方直接从自拍与 T03 画整人")
    parser.add_argument("--purpose", choices=("full_person", "identity_portrait", "bust_p1", "bust_p2"),
                        default="full_person")
    parser.add_argument("--cropped", action="store_true", help="复用已检查的单人脸裁切，跳过二次检测")
    parser.add_argument("--prompt-version", help="指定与用途、参考模式兼容的版本")
    parser.add_argument("--from-portrait", type=Path, help="已通过评审的单个肖像案例目录")
    parser.add_argument("--run-id", help="首次执行使用唯一批次名，禁止重复提交同批次")
    parser.add_argument("--max-calls", type=int, help="本次命令获准的最大调用数")
    parser.add_argument("--budget-id", help="同一授权的所有批次复用此编号")
    parser.add_argument("--budget-fen", type=int, help="跨批次总费用上限，单位分")
    parser.add_argument("--budget-calls", type=int, help="同一授权的累计请求上限")
    parser.add_argument("--unit-fen", type=int, help="每次请求按供应商单价保守预占，单位分")
    args = parser.parse_args(argv)
    if not 1 <= args.repeat <= 3 or not all(p.is_file() for p in args.photo):
        parser.error("请核对照片路径；每组重复次数为 1 至 3")
    looks = list(dict.fromkeys(args.look or ["M3"]))
    if (args.purpose == "identity_portrait" or args.from_portrait) and (
            len(looks) != 1 or looks[0] not in ("M3", "F1")):
        parser.error("肖像实验每批只绑定一种造型 M3 或 F1")
    poster_trial = args.recipe in poster_prompts.RECIPES
    if poster_trial and args.reference_mode is not None:
        parser.error("整人配方固定上传自拍和 T03 两张图，不能同时指定 --reference-mode")
    args.reference_mode = args.reference_mode or "photo_only"
    if poster_trial:
        if (args.from_portrait or args.prompt_version is not None
                or args.purpose != "full_person" or len(looks) != 1 or looks[0] not in poster_prompts.LOOKS):
            parser.error("整人配方只允许单款 M3 或 F1 整人实验，自动配对 T03，不可附加其他参考或续作")
    elif args.recipe:
        from . import h4_t03
        if args.recipe != "h4-t03" and (args.from_portrait or args.purpose != "identity_portrait"):
            parser.error("H4.1 和 H4.2 仅支持单张参考图的肖像评测")
        if (args.reference_mode != "photo_only" or args.prompt_version is not None
                or (not args.from_portrait and args.purpose != "identity_portrait")):
            parser.error("H4 只支持单自拍肖像和评审后的 T03 续作，不能混用其他指令或参考")
    count = len(args.photo) * len(looks) * args.repeat
    if args.execute and (args.max_calls is None or count > args.max_calls):
        parser.error("付费执行需明确 --max-calls 且计划不得超过上限")
    output = REPO / "output" / "cloud_person_reviews"
    provider = get_provider(args.provider)
    continuation = None
    prepared = []
    if args.from_portrait:
        if (count != 1 or args.purpose != "full_person" or args.reference_mode != "photo_only"
                or args.run_id or args.prompt_version):
            parser.error("第二阶段限一张、一款、一次，沿用原批次并锁定版本")
        parent = args.from_portrait.resolve()
        if not parent.is_relative_to(output.resolve()):
            parser.error("请选择评测输出下的肖像案例目录")
        try:
            source_bytes = args.photo[0].read_bytes()
            if args.recipe:
                original = h4_t03.portrait(source_bytes, looks[0], cropped=args.cropped)
                continuation = h4_t03.continuation(original, args.provider, parent)
            else:
                original = make_request(source_bytes, looks[0], {}, cropped=args.cropped,
                                        purpose="identity_portrait")
                continuation = reviewed_portrait(original, args.provider, parent)
        except (ValidationFailed, OSError, ValueError, AttributeError, KeyError) as exc:
            parser.error(str(exc) if isinstance(exc, ValidationFailed) else "请核对肖像、原始输入或评审文件")
        version = continuation.metadata["prompt_version"]
        folder = parent / "continuation"
    else:
        if args.run_id and not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", args.run_id):
            parser.error("批次名限 1 至 64 个字母、数字、下划线或短横线")
        if args.execute and not args.run_id:
            parser.error("首次付费执行请指定 --run-id")
        folder = output / (args.run_id or "preview")
        if args.recipe:
            if poster_trial:
                version = args.recipe
            else:
                version = {"h4-t03": h4_t03.PORTRAIT, "h4.1-portrait": h4_t03.H41,
                           "h4.2-portrait": h4_t03.H42}[args.recipe]
            # Check all samples before charging, then use these exact requests.
            batch_description = None
            for index, path in enumerate(args.photo, 1):
                try:
                    if poster_trial:
                        req = poster_prompts.request(path.read_bytes(), looks[0], args.recipe, cropped=args.cropped)
                    else:
                        req = h4_t03.portrait(path.read_bytes(), looks[0], cropped=args.cropped, version=version)
                    provider.validate_output(req)
                    if poster_trial:
                        description = poster_prompts.describe(req, provider)
                        if batch_description is not None and description != batch_description:
                            raise ValueError("同批次的提示词或身体参考发生变化")
                        batch_description = description
                    prepared.append(req)
                except ValueError as exc:
                    parser.error(f"样本 {index} 未通过本地预检，本批未提交。{exc}")
                except (OSError, ValidationFailed):
                    parser.error(f"请复核样本 {index} 和输出配置，本批未提交")
        else:
            try:
                for look in looks:
                    version = resolve_version(args.purpose, args.reference_mode, look, args.prompt_version)
            except ValueError as exc:
                parser.error(str(exc))
    example = continuation or (prepared[0] if prepared else None)
    mode = example.metadata["reference_mode"] if example else args.reference_mode
    images = len(example.references) if example else (1 if mode == "photo_only" else 2)
    plan = {"provider": args.provider, "model": provider.cfg["model"],
            "purpose": args.purpose, "prompt_version": version, "cropped": args.cropped,
            "reference_mode": mode, "looks": looks,
            "input_images_per_request": images,
            "photos": len(args.photo), "requests": count, "max_calls": args.max_calls,
            "credentials_present": provider.available(), "execute": args.execute}
    if args.recipe:
        plan.update(recipe=args.recipe, roles=[r.role for r in example.references],
                    prompt=provider.prompt(example))
    if poster_trial:
        plan.update(batch_description)
    budget = None
    limits = (args.budget_fen, args.budget_calls, args.unit_fen)
    if (args.budget_id is not None or any(x is not None for x in limits)
            or (args.execute and args.recipe in poster_prompts.VARIANTS)):
        if (not poster_trial or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", args.budget_id or "")
                or not all(x and x > 0 for x in limits)):
            parser.error("整人实验预算需同时指定 --budget-id、--budget-fen、--budget-calls、--unit-fen")
        if args.provider == "seedream55_person" and args.unit_fen < 5 * images + 13:
            parser.error("单次预占不足以支付当前输入与 1024×1536 输出")
        total = count * args.unit_fen
        if count > args.budget_calls or total > args.budget_fen:
            parser.error("本批超出授权的费用或次数")
        plan["budget"] = dict(id=args.budget_id, max_fen=args.budget_fen, max_calls=args.budget_calls,
                              unit_fen=args.unit_fen, batch_fen=total)
    print(json.dumps(plan, ensure_ascii=False, indent=2), flush=True)
    if not args.execute:
        return 0
    if not provider.available():
        parser.error("缺少本机环境变量配置；本次 API 调用数为零")
    if "budget" in plan:
        try:
            budget = TrialBudget(REPO / "output" / "trial_budgets" / args.budget_id,
                                 max_fen=args.budget_fen, max_calls=args.budget_calls)
            spent = budget.summary()
        except ValueError as exc:
            parser.error(str(exc))
        if spent["fen"] + total > args.budget_fen or spent["calls"] + count > args.budget_calls:
            parser.error("该授权剩余费用或次数不足以执行整批请求")
    manifest = build_manifest.load_or_build()
    try:
        folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    except FileExistsError:
        parser.error("批次已存在，停止重复提交，请先核查已有记录")
    print(folder, flush=True)
    records = []
    for i, path in enumerate(args.photo, 1):
        for look in looks:
            req = continuation
            for repeat in range(1, args.repeat + 1):
                case = f"P{i:02}_{look}_{repeat:02}"
                record = {"case": case, "technical_pass": False}
                try:
                    if repeat == 1:
                        if prepared:
                            req = prepared[i - 1]
                            photo = req.photo_bytes
                        else:
                            photo = source_bytes if continuation else path.read_bytes()
                            req = continuation or make_request(
                                photo, look, manifest, args.reference_mode, purpose=args.purpose,
                                cropped=args.cropped, prompt_version=version)
                    record.update(prompt_hash=req.prompt_hash, prompt=req.prompt, photo_sha256=digest(photo),
                                  reference_mode=req.metadata["reference_mode"])
                    case_dir = folder / case
                    if budget:
                        budget.reserve(f"{args.run_id}/{case}", args.unit_fen)
                        record["reserved_fen"] = args.unit_fen
                    layer_path, info = run_person(req, args.provider, case_dir, expected_model=plan["model"])
                    record.update(model=info["model"], latency_ms=info["latency_ms"], provenance=info,
                                  image=str(layer_path.relative_to(folder)), review_file=f"{case}/review.json")
                    if budget and args.provider == "seedream55_person" and info.get("usage") != {
                            "input_images": images, "generated_images": 1}:
                        raise ValidationFailed("计费回执不完整或与预检不符，停止本批")
                    write_state(case_dir / "review.json", dict(pending_review(args.purpose),
                                                               result_sha256=info["result_sha256"]))
                    if args.purpose == "full_person":
                        os.link(case_dir / "raw_person.png", folder / f"{case}_raw.png")
                        os.link(layer_path, folder / f"{case}_person.png")
                        poster = compose.compose(manifest, model_id="stelato-g9", color="墨岭绿",
                                                 background="茶卡盐湖", look_id=look,
                                                 person_override=layer_path)
                        check = qa.verify(poster, manifest["rules"])
                        record["vehicle_qa"] = check
                        if check["verdict"] != "PASS":
                            raise ValidationFailed("车身校验失败")
                        labeling.save_person_poster(poster, folder / f"{case}_poster.png",
                                                    info, info["spec_version"])
                    record["technical_pass"] = True
                except Exception as exc:
                    # 不打印第三方异常正文，防止其中夹带图片、凭证或私有 URL。
                    record["error_type"] = type(exc).__name__
                    if isinstance(exc, ValidationFailed):
                        record["error"] = str(exc)
                records.append(record)
                write_state(folder / "report.json", {"plan": plan, "results": records})
                # 首次技术失败即停止，避免错误配置继续扣费；不自动重试或换供应商。
                if not record["technical_pass"]:
                    return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
