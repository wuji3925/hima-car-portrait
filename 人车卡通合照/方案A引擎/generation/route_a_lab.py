"""Isolated reference-only ablation. Planning and offline previews never load a selfie."""

import argparse
import base64
import json
import re
from pathlib import Path

import build_manifest
import compose
import labeling
import qa
from PIL import Image

from .paths import REPO
from .person_request import PROVIDERS, digest, get_provider, image_ref, make_request
from .person_runner import run_person, write_state

LAB = REPO / "Route-A-Lab"
PRIVATE = REPO / "output" / "route-a-lab"
DEFAULT = LAB / "experiments/reference-v1.json"
SCENE = {"model_id": "stelato-g9", "color": "墨岭绿", "background": "茶卡盐湖"}


class MissingCredentials(RuntimeError):
    pass


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


PROTOCOL = read(LAB / "protocol.json")


def matrix(config):
    if set(config) != set(read(DEFAULT)) or config["version"] != PROTOCOL["version"]:
        raise ValueError("实验字段或版本不匹配")
    if config["provider"] not in PROVIDERS:
        raise ValueError("只允许已配置的在线评测模型")
    if type(config["repeat"]) is not int or not 1 <= config["repeat"] <= 3:
        raise ValueError("每组重复 1 至 3 次")
    for key in ("looks", "groups"):
        ids = config[key]
        if (
            not isinstance(ids, list)
            or not ids
            or any(x not in PROTOCOL[key] for x in ids)
            or len(set(ids)) != len(ids)
        ):
            raise ValueError("造型或组别无效")
    return [
        (look, group, n)
        for n in range(1, config["repeat"] + 1)
        for group in config["groups"]
        for look in config["looks"]
    ]


def prompt(look):
    return "\n\n".join([PROTOCOL["identity"], PROTOCOL["style"], PROTOCOL["looks"][look]["action"]])


def reference(look, group):
    if group == "T01":
        return None
    path = LAB / "references" / look / f"{group}.png"
    if digest(path.read_bytes()) != read(LAB / "references/index.json")[look]["files"][path.name]:
        raise ValueError("参考图与登记版本不符")
    with Image.open(path) as im:
        if im.size != (768, 1152):
            raise ValueError("参考图画布错误")
        return image_ref(im.convert("RGB"), "style_pose")


def request(crop, look, group):
    req = make_request(crop, look, {}, cropped=True)
    plate = reference(look, group)
    if plate:
        req.references.append(plate)
    req.prompt = prompt(look)
    req.prompt_hash = digest(req.prompt.encode())
    req.metadata.update(prompt_version=PROTOCOL["version"], reference_mode=group)
    return req


def render(folder, config, results=None):
    data = {
        "protocol": PROTOCOL,
        "config": config,
        "results": results,
        "models": {name: get_provider(name).cfg["model"] for name in PROVIDERS},
    }
    template = (LAB / "workbench.html").read_text(encoding="utf-8")
    payload = json.dumps(data, ensure_ascii=False).replace("<", r"\u003c")
    (folder / "index.html").write_text(template.replace("/*LAB_DATA*/", payload), encoding="utf-8")


def save_poster(manifest, look, layer, case, info):
    poster = compose.compose(manifest, **SCENE, look_id=look, person_override=layer)
    check = qa.verify(poster, manifest["rules"])
    if check["verdict"] != "PASS":
        raise ValueError("车身检查未通过")
    labeling.save_person_poster(poster, case / "poster.png", info, info["spec_version"])
    return check


def execute(config, args):
    cases = matrix(config)
    provider = get_provider(config["provider"])
    for look, group in {(l, g) for l, g, n in cases}:
        reference(look, group)
    print(
        json.dumps(
            {
                "provider": config["provider"],
                "model": provider.cfg["model"],
                "requests": len(cases),
                "input_images": sum(1 + (g != "T01") for l, g, n in cases),
                "execute": args.execute,
                "credentials_present": provider.available(),
            },
            ensure_ascii=False,
        )
    )
    if not args.execute:
        render(LAB, config)
        return 0
    if (
        not args.run_id
        or not re.fullmatch("[a-zA-Z0-9_-]{1,64}", args.run_id)
        or not args.max_calls
        or len(cases) > args.max_calls
        or not args.unit_fen
        or args.unit_fen <= 0
        or not args.budget_fen
        or len(cases) * args.unit_fen > args.budget_fen
    ):
        raise ValueError("请核实独立批次名、调用上限、每次预估上限和总预算（分）")
    if not provider.available():
        raise MissingCredentials("当前进程未配置所选服务，未发出请求")
    manifest = build_manifest.load_or_build()
    inputs = {}
    for look in config["looks"]:
        path = getattr(args, look.lower())
        if not path or not path.is_file():
            raise ValueError(f"缺少 {look} 已授权的单人自拍")
        original = path.read_bytes()
        # Detect once. The archived input is the actual validated crop, never the uncropped original.
        ref = make_request(original, look, manifest).references[0]
        inputs[look] = base64.b64decode(ref.data_url.split(",")[1])
    folder = PRIVATE / args.run_id
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    rows = []
    plan = {
        "config": config,
        "budget_fen": args.budget_fen,
        "unit_ceiling_fen": args.unit_fen,
        "max_calls": args.max_calls,
        "scene": SCENE,
        "manifest": manifest["generated_at"],
        "model": provider.cfg["model"],
        "results": rows,
    }
    for look, group, n in cases:
        name = f"{look}-{group}-{n}"
        case = folder / name
        case.mkdir()
        req = request(inputs[look], look, group)
        sent = provider.prompt(req)
        for ref in req.references:
            (case / (ref.role + ".png")).write_bytes(base64.b64decode(ref.data_url.split(",")[1]))
        row = {
            "id": name,
            "look": look,
            "group": group,
            "n": n,
            "prompt": sent,
            "model": plan["model"],
            "actual_fen": None,
            "status": "待确认",
        }
        rows.append(row)
        write_state(folder / "report.json", plan)
        try:
            layer, info = run_person(req, config["provider"], case, expected_model=plan["model"])
            row["source"] = info
            if info["sent_prompt_hash"] != digest(sent.encode()):
                raise ValueError("实发提示词发生变化")
            row["vehicle_qa"] = save_poster(manifest, look, layer, case, info)
            row["status"] = "待人工评审"
        except Exception as exc:  # noqa: BLE001 - 不将第三方异常正文中的私有信息写入报告
            row.update(status="已停止", error=type(exc).__name__)
        row["assets"] = [p.name for p in case.glob("*.png")]
        write_state(folder / "report.json", plan)
        render(folder, config, rows)
        if "error" in row:
            return 1
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--m3", type=Path)
    parser.add_argument("--f2", type=Path)
    parser.add_argument("--run-id")
    for flag in ("--max-calls", "--unit-fen", "--budget-fen"):
        parser.add_argument(flag, type=int)
    args = parser.parse_args(argv)
    try:
        return execute(read(args.config), args)
    except MissingCredentials as exc:
        parser.error(str(exc))
    except FileExistsError:
        parser.error("批次已存在，不重复调用")
    except (ValueError, KeyError, TypeError, OSError):
        parser.error("请核对配置、素材、单人照片、凭证与预算，异常时先检查本地任务记录")


if __name__ == "__main__":
    raise SystemExit(main())
