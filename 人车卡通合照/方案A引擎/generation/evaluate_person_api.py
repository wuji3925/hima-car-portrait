"""独立云端整人评测；默认只展示计划，不调用 API、不切换网页。"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

import build_manifest
import compose
import head_pipeline as hp
import qa
from . import person
from .contracts import GenerationRequest, ReferenceImage, ValidationFailed
from .paths import GENERATION, REPO
from .providers.http_json import HttpJsonProvider

PROVIDERS = ("seedream55_person", "qwen30_person")
PROMPT_VERSION = "cartoon-person-cloud-1"
HEADLESS_VERSION = "cartoon-person-cloud-2-headless"
CONSTRAINED_VERSION = "cartoon-person-cloud-3-constraints"
IDENTITY_FIELDS = {"hair": "发型", "face": "脸型眉眼", "eyewear": "眼镜"}


def get_provider(name):
    config = json.loads((GENERATION / "person_api_config.json").read_text(encoding="utf-8"))
    return HttpJsonProvider(name, config["providers"][name])


def digest(data):
    return hashlib.sha256(data).hexdigest()


def image_ref(image, role):
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return ReferenceImage("data:image/png;base64," + base64.b64encode(
        buffer.getvalue()).decode(), role)


def identity_clause(constraints):
    if not isinstance(constraints, dict) or constraints.keys() != IDENTITY_FIELDS.keys():
        raise ValueError("每张自拍须提供 hair、face、eyewear 三项生成约束")
    if any(not isinstance(value, str) or not value.strip() for value in constraints.values()):
        raise ValueError("生成约束须为非空文字")
    return "。".join(f"{label}：{constraints[field].strip().rstrip('。')}"
                    for field, label in IDENTITY_FIELDS.items()) + "。"


def make_request(photo_bytes, look_id, manifest, reference_mode="full", *, constraints=None):
    source = person.specs()["looks"][look_id]
    if reference_mode not in ("full", "headless"):
        raise ValueError("未知人物参考模式")
    if constraints is not None and reference_mode != "headless":
        raise ValueError("本人特征约束须配合去头参考")
    if reference_mode == "headless":
        from .identity_person import body_reference, identity_crop
        photo = identity_crop(photo_bytes)
        style = body_reference(manifest, look_id)
        reference_clause = "图2为去头服装动作参考，不含身份信息，头部留空处需要按图1创作。"
        render_clause = "采用约三头身比例、柔和明亮的立体动画材质，头颈身体"
        version = HEADLESS_VERSION
    else:
        photo = hp.decode_photo(photo_bytes)
        style = person.template(manifest, look_id)
        reference_clause = "图2只提供卡通画风、头身比例、服装动作，其中的脸、头发、眼镜不作为身份参考。"
        render_clause = "采用图2的约三头身比例、柔和明亮材质，头颈身体"
        version = PROMPT_VERSION
    photo.thumbnail((1536, 1536))
    style.thumbnail((1024, 1536))
    prompt = (
        "生成一个完整、可爱的立体卡通人物。图1是唯一的本人身份来源：保留脸型、眉眼特点、"
        "发型发色、眼镜及年龄感，以简洁圆润五官表达。"
        + reference_clause
        + render_clause
        + "自然连贯，表情生动，保持成年人的身份感。"
        + source["instruction"]
        + ("仅在图1本人佩戴眼镜时绘制同款眼镜。" if reference_mode == "headless" else "")
        + "输出竖幅单人立绘，透明背景，头顶至鞋底完整入画，四周留安全间距。仅人物，无车辆、"
        "道具、地面或投影。"
    )
    if constraints is not None:
        version = CONSTRAINED_VERSION
        prompt = (
            "图1提供本人特征。"
            + identity_clause(constraints)
            + "穿搭明确指定墨镜时按穿搭执行。图2提供服装与动作。"
            "画成约三头身的可爱立体卡通，保留发际线和五官相对比例，柔和明亮，头颈衔接自然。"
            + source["instruction"]
            + "透明底竖幅单人全身，发顶至鞋底留边，无车辆、道具或投影。"
        )
    return GenerationRequest(
        prompt=prompt, prompt_hash=digest(prompt.encode()),
        references=[image_ref(photo, "identity"), image_ref(style, "style_pose")],
        photo_bytes=photo_bytes, look_id=look_id,
        spec_version=person.specs()["version"],
        output={"size": "1024x1536", "transparent": True, "format": "png"},
        parameters={}, metadata={"prompt_version": version, "reference_mode": reference_mode,
                                  "photo_sha256": digest(photo_bytes)},
    )


def normalize_person(image):
    """仅检查透明度、主体占比和裁边；语义、本人特征和审美必须另行看图。"""
    image = image.convert("RGBA")
    alpha = np.asarray(image.getchannel("A"))
    visible = alpha > 32
    if visible.mean() > .85 or not (alpha < 8).any():
        raise ValidationFailed("人物缺少可用透明背景，拒绝自动切成头像或伪装通过")
    rows, cols = np.where(visible)
    if not len(rows) or rows.max() - rows.min() < image.height * .5:
        raise ValidationFailed("人物主体为空或过小")
    margin = max(2, round(min(image.size) * .005))
    if (rows.min() < margin or cols.min() < margin
            or rows.max() >= image.height - margin or cols.max() >= image.width - margin):
        raise ValidationFailed("人物触及画布边缘，需检查头发或鞋底裁切")
    return image.crop(image.getchannel("A").getbbox())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=PROVIDERS, required=True)
    parser.add_argument("--photo", type=Path, action="append", required=True,
                        help="已获授权用于该云服务的照片；建议使用已选脸裁切")
    parser.add_argument("--look", choices=list(person.specs()["looks"]), action="append")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--reference-mode", choices=("headless", "full"), default="headless",
                        help="默认移除母图头部；full 仅用于复现首轮失败基线")
    parser.add_argument("--identity-constraints", type=Path,
                        help="本机 JSON，按原始自拍 SHA-256 绑定 hair、face、eyewear")
    parser.add_argument("--execute", action="store_true", help="实际上传照片并产生 API 费用")
    args = parser.parse_args()
    if not 1 <= args.repeat <= 2 or not all(p.is_file() for p in args.photo):
        parser.error("请核对照片路径；每组重复次数为 1 或 2")
    looks = list(dict.fromkeys(args.look or ["M3"]))
    provider = get_provider(args.provider)
    version = HEADLESS_VERSION if args.reference_mode == "headless" else PROMPT_VERSION
    profiles = {}
    photos = []
    if args.identity_constraints:
        if args.reference_mode != "headless":
            parser.error("本人特征约束须配合去头参考")
        try:
            profiles = json.loads(args.identity_constraints.read_text(encoding="utf-8"))
            photos = [path.read_bytes() for path in args.photo]
            if not isinstance(profiles, dict) or profiles.keys() != {digest(photo) for photo in photos}:
                raise ValueError("约束文件必须与本次自拍的 SHA-256 一一对应")
            for profile in profiles.values():
                identity_clause(profile)
        except (OSError, UnicodeError, json.JSONDecodeError):
            parser.error("无法读取本人特征约束 JSON")
        except ValueError as exc:
            parser.error(str(exc))
        version = CONSTRAINED_VERSION
    plan = {"provider": args.provider, "model": provider.cfg["model"],
            "prompt_version": version,
            "reference_mode": args.reference_mode, "looks": looks,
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
    if not photos:
        photos = [path.read_bytes() for path in args.photo]
    for i, photo in enumerate(photos, 1):
        photo_hash = digest(photo)
        for look in looks:
            req = make_request(photo, look, manifest, args.reference_mode,
                               constraints=profiles.get(photo_hash))
            for repeat in range(1, args.repeat + 1):
                case = f"P{i:02}_{look}_{repeat:02}"
                record = {"case": case, "technical_pass": False,
                          "style_review": "待审", "identity_review": "待审",
                          "pose_review": "待审", "prompt_hash": req.prompt_hash,
                          "reference_mode": args.reference_mode,
                          "photo_sha256": photo_hash, "prompt": req.prompt}
                try:
                    # 直接使用传输层原始输出，不进入头像编排器的裁切/归一化。
                    raw = provider.generate(req)
                    raw.image.save(folder / f"{case}_raw.png")
                    record.update(model=raw.model, latency_ms=raw.latency_ms,
                                  provenance=raw.parameters)
                    layer = normalize_person(raw.image)
                    layer_path = folder / f"{case}_person.png"
                    layer.save(layer_path)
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
