"""One bounded diagnostic continuation of a T03 portrait batch, never an H5 recipe."""

import argparse
import base64
import re
from pathlib import Path

from . import route_a_lab as lab
from . import t03_identity as previous
from .person_request import digest, from_portrait_request, get_provider
from .person_runner import request_key, run_person, write_state

MODEL, ROUTE = previous.MODEL, previous.ROUTE
CONFIG = lab.LAB / "experiments/geometry-v1.json"
WIRE = {
    "model": MODEL,
    "size": "1024x1536",
    "output_format": "png",
    "response_format": "b64_json",
    "background": "transparent",
    "watermark": False,
}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def specialize(text, edits):
    for old, new in edits:
        require(text.count(old) == 1, "H2 版本不匹配")
        text = text.replace(old, new)
    return text


def prepare(folder, baseline, scope, provider):
    cfg = lab.read(CONFIG)
    require(
        scope["version"] == cfg["version"] == "geometry-v1"
        and scope["hair"].strip()
        and scope["fictional_candidate"] == "F2-edit-1"
        and scope["target"] == "F1"
        and scope["diagnostic_only"] is True,
        "仅限指定的虚构肖像与 F1 诊断",
    )
    require(
        provider.cfg["model"] == MODEL
        and provider.cfg["endpoint"] == "https://ark.cn-beijing.volces.com/api/v3/images/generations",
        "服务变化",
    )
    old = lab.read(folder / "plan.json")
    require(
        len(list(folder.glob("*/generation.json"))) == 8 and len(old["portraits"]) == 8,
        "已有调用数与原批次不符",
    )
    require(lab.read(baseline / "report.json")["scene"] == lab.SCENE, "场景变化")
    crops = {}
    for look in previous.LOOKS:
        crop, key = previous.baseline(baseline, look, provider)
        require(key == old["baseline"][look], "原始裁切或基线变化")
        crops[look] = crop
        for mode in ("direct", "edit"):
            req = previous.portrait(crop, look, mode)
            expected = request_key(req, ROUTE, MODEL, provider)
            for n in (1, 2):
                name = f"{look}-{mode}-{n}"
                case = folder / name
                info = lab.read(case / "generation.json")
                require(
                    expected == old["portraits"][name]
                    and info["stage"] == "ready"
                    and all(info[k] == v for k, v in expected.items())
                    and info["inputs"] == key["inputs"][:1]
                    and digest((case / "prompt.txt").read_bytes()) == info["sent_prompt_hash"]
                    and digest((case / "portrait.png").read_bytes()) == info["result_sha256"],
                    "原始实验记录不符",
                )
    base = (folder / "M3-edit-1/prompt.txt").read_text()
    hair = cfg["H3"]
    prompts = {
        "H3": specialize(base, [(hair["old"], hair["new"].format(hair=scope["hair"]))]),
        "H4": specialize(base, cfg["H4"]),
        "F-T03": cfg["F-T03"],
    }
    cases = {}
    for name in ("H3-1", "H3-2", "H4", "F-T03"):
        group = name if name == "F-T03" else name[:2]
        if group == "F-T03":
            # Explicitly designated fictional cross-look study. No A2 rating is granted or modified.
            source = folder / scope["fictional_candidate"]
            parent = lab.read(source / "generation.json")
            req = from_portrait_request(
                (source / "portrait.png").read_bytes(),
                "F1",
                {
                    "case": source.name,
                    "look": "F2",
                    "result_sha256": parent["result_sha256"],
                    "purpose": "fictional_diagnostic_only",
                },
            )
            req.references.append(lab.reference("F1", "T03"))
            req.metadata.update(reference_mode="T03")
        else:
            req = previous.portrait(crops["M3"], "M3", "edit")
        req.prompt = prompts[group]
        req.prompt_hash = digest(req.prompt.encode())
        req.metadata.update(prompt_version=f"geometry-v1-{group}")
        wire = provider._payload(req)
        images = wire.pop("image")
        require(wire.pop("prompt") == req.prompt and wire == WIRE, "请求参数变化")
        refs = [r.data_url for r in req.references]
        require(images == (refs if group == "F-T03" else refs[0]), "实发图片变化")
        cases[name] = req
    return cases


def run(folder, baseline, scope, execute=False):
    provider = get_provider(ROUTE)
    cases = prepare(folder, baseline, scope, provider)
    keys = {n: request_key(r, ROUTE, MODEL, provider) for n, r in cases.items()}
    cost = sum(13 + 5 * len(r.references) for r in cases.values())
    require(
        keys["H3-1"] == keys["H3-2"]
        and cost == 77
        and len(cases) <= scope["max_calls"] <= 4
        and cost <= scope["remaining_fen"] <= 92,
        "条件或预算变化",
    )
    print(list(cases), cost, "分", "执行" if execute else "预演", flush=True)
    if not execute:
        return 0
    require(
        len(list(folder.rglob("generation.json"))) == 8 and not any(folder.glob("*-full")),
        "已开始续作，禁止追加调用",
    )
    require(provider.available(), "缺少服务配置")
    manifest = lab.build_manifest.load_or_build()
    root = folder / "geometry-v1"
    root.mkdir(mode=0o700, exist_ok=False)
    write_state(
        root / "plan.json",
        {
            "scope": scope,
            "wire": WIRE,
            "cases": keys,
            "scene": lab.SCENE,
            "config": lab.read(CONFIG),
            "seed": None,
            "estimated_fen": cost,
        },
    )
    for name, req in cases.items():
        case = root / name
        case.mkdir()
        for ref in req.references:
            (case / (ref.role + ".png")).write_bytes(base64.b64decode(ref.data_url.split(",")[1]))
        (case / "prompt.txt").write_text(provider.prompt(req))
        try:
            layer, info = run_person(req, ROUTE, case, expected_model=MODEL)
            require(all(info[k] == v for k, v in keys[name].items()), "实发来源不符")
            if name == "F-T03":
                qa = lab.save_poster(manifest, "F1", layer, case, info)
                write_state(case / "vehicle_qa.json", qa)
        except Exception as exc:  # noqa: BLE001 - 停止调用，仅记录异常类型，避免泄露服务错误正文
            write_state(case / "stopped.json", {"error": type(exc).__name__})
            print(name, type(exc).__name__, "停止，不重试", flush=True)
            return 1
        print(name, info["latency_ms"], flush=True)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True, type=Path)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch("[a-zA-Z0-9_-]{1,64}", args.run_id):
        parser.error("批次名无效")
    folder = lab.PRIVATE / args.run_id
    return run(folder, args.baseline, lab.read(folder / "scope.json"), args.execute)


if __name__ == "__main__":
    raise SystemExit(main())
