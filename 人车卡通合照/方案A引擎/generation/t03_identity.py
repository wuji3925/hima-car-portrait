"""T03 身份实验。默认只核对本地基线，肖像与全身分开执行。"""

import argparse
import itertools
import re
from pathlib import Path

from . import route_a_lab as lab
from .person_request import digest, get_provider, make_request, pending_review
from .person_runner import request_key, reviewed_portrait, run_person, write_state

ROUTE = "seedream55_person"
MODEL = "doubao-seedream-5-5-261028"
LOOKS = ("M3", "F2")
EDIT = (
    "编辑这张原照，保留原来这颗头的全部轮廓和表情。只把真实表面转换成柔和明亮的三维动画材质。"
    "先沿原图描准头发的外缘和额头的边界，保持头发距头皮的厚度、发长、发色、鬓角与耳朵露出的范围。"
    "原照露出的额头仍然露出；有刘海或分缝才照原来的位置和形状画。"
    "沿脸颊到下巴保留脸宽和转折，眉毛照原图的粗细、走势和浓淡，保持眼裂的宽高、眼距、鼻翼宽度、"
    "唇形和嘴角高低。保留左右细微差别。眼镜、耳饰、发饰按原照有无、尺寸、形状和位置复现。"
    "用哑光色块和柔和侧光表现立体卡通感，头发只简化表面纹理。"
    "居中单人，朝向不变，发顶到下颌完整留边，带少量肩部，透明底，无文字。"
)


def baseline(folder, look, provider):
    case = folder / f"{look}-T03-1"
    crop = (case / "identity.png").read_bytes()
    info = lab.read(case / "generation.json")
    key = request_key(lab.request(crop, look, "T03"), ROUTE, MODEL, provider)
    if info.get("stage") != "ready" or any(info.get(k) != v for k, v in key.items()):
        raise ValueError("基线与本次 T03 请求不匹配")
    for role, expected in key["inputs"]:
        if digest((case / f"{role}.png").read_bytes()) != expected:
            raise ValueError("基线素材已变化")
    return crop, key


def portrait(crop, look, mode):
    req = make_request(crop, look, {}, cropped=True, purpose="identity_portrait")
    if mode == "edit":
        req.prompt = EDIT
        req.prompt_hash = digest(EDIT.encode())
        req.metadata["prompt_version"] = "identity-edit-1"
    return req


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--select", help="已评审的肖像编号，每款仅能选一次")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--max-calls", type=int, default=0)
    parser.add_argument("--budget-fen", type=int, default=0)
    args = parser.parse_args(argv)
    if not re.fullmatch("[a-zA-Z0-9_-]{1,64}", args.run_id):
        parser.error("批次名无效")
    folder = lab.PRIVATE / args.run_id
    provider = get_provider(ROUTE)
    if provider.cfg["model"] != MODEL or lab.read(args.baseline / "report.json")["scene"] != lab.SCENE:
        raise ValueError("实验模型或场景变化")
    bases = {look: baseline(args.baseline, look, provider) for look in LOOKS}
    cases = {
        f"{look}-{mode}-{n}": portrait(bases[look][0], look, mode)
        for n, mode, look in itertools.product((1, 2), ("direct", "edit"), LOOKS)
    }
    keys = {name: request_key(req, ROUTE, MODEL, provider) for name, req in cases.items()}
    for name, req in cases.items():
        if keys[name]["inputs"] != bases[req.look_id][1]["inputs"][:1]:
            raise ValueError("肖像必须只使用基线自拍")
    plan = {"portraits": keys, "baseline": {look: key for look, (_, key) in bases.items()}}
    target = folder
    if args.select is not None:
        if (folder / "geometry-v1").exists():
            raise ValueError("该批次已用于几何诊断，禁止追加全身调用")
        if args.select not in cases or lab.read(folder / "plan.json") != plan:
            raise ValueError("所选样本或批次不匹配")
        chosen = cases[args.select]
        look = chosen.look_id
        approved = reviewed_portrait(chosen, ROUTE, folder / args.select)
        req = lab.request(approved.photo_bytes, look, "T03")
        req.metadata["parent"] = approved.metadata["parent"]
        key = request_key(req, ROUTE, MODEL, provider)
        prev = bases[look][1]
        if key["inputs"][1:] != prev["inputs"][1:] or key["sent_prompt_hash"] != prev["sent_prompt_hash"]:
            raise ValueError("T03 身体或全身指令变化")
        target = folder / f"{look}-full"
        cases = {f"{look}-T03-{n}": req for n in (1, 2)}
        plan = {"selected": args.select, "request": key, "scene": lab.SCENE}
    cost = len(cases) * (23 if args.select else 18)
    print(MODEL, list(cases), "预计费用（分）", cost, "执行", args.execute, flush=True)
    if not args.execute:
        return 0
    if args.max_calls < len(cases) or args.budget_fen < cost:
        parser.error("次数或费用上限不足")
    if not provider.available():
        raise lab.MissingCredentials("未配置服务，未发出请求")
    manifest = lab.build_manifest.load_or_build() if args.select else None
    target.mkdir(mode=0o700, parents=not args.select, exist_ok=False)
    write_state(target / "plan.json", plan)
    for name, req in cases.items():
        case = target / name
        case.mkdir()
        (case / "prompt.txt").write_text(provider.prompt(req), encoding="utf-8")
        try:
            layer, info = run_person(req, ROUTE, case, expected_model=MODEL)
            if manifest is not None:
                qa = lab.save_poster(manifest, req.look_id, layer, case, info)
                write_state(case / "vehicle_qa.json", qa)
            review = pending_review(info["purpose"])
            write_state(case / "review.json", dict(review, result_sha256=info["result_sha256"]))
            print(name, "待人工评审", flush=True)
        except Exception as exc:  # 不记录可能包含私有数据的服务商错误正文
            print(name, type(exc).__name__, "停止，不自动重试", flush=True)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
