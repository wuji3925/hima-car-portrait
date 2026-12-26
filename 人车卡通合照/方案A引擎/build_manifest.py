"""把散落的三套索引收敛成方案 A 的统一「车型真值包」。

输入（均为仓库既有文件，只读）：
  卡通车型库_4比3_全色版/车型索引.json   139 个车型×车色组合
  车模穿搭与站位_V4/动作与定位.json       10 套人物分层素材
  车模穿搭与站位_V4/车门交互.json       可选的本地交互锚点
  旅行背景库/背景索引.json                10 张旅行背景

输出：真值包.json。每个素材登记 SHA-256，运行时任何素材被替换都会被 QA 拦下。
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ENGINE = Path(__file__).resolve().parent
HIMA = ENGINE.parent
REPO = HIMA.parent
CAR_LIB = HIMA / "卡通车型库_4比3_全色版"
LOOKS = HIMA / "车模穿搭与站位_V4"
SCENES = HIMA / "旅行背景库"
MANIFEST = ENGINE / "真值包.json"

# 默认拒绝：只有明确标记为已验收的状态才允许发布。
# 索引里目前 139 个组合中 132 个仍带「待审」，不能用「没写待审就算通过」的反向判断。
ACCEPTED_STATUS_MARKERS = ("已通过同框架对照", "沿用既有车色")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def asset(rel: str | Path, base: Path) -> dict:
    """登记一个素材的绝对路径基准、相对路径与哈希。"""
    p = base / str(rel)
    return {
        "base": base.name,
        "path": str(rel),
        "exists": p.exists(),
        "sha256": sha256(p) if p.exists() else None,
        "bytes": p.stat().st_size if p.exists() else None,
    }


def build() -> dict:
    car_index = json.loads((CAR_LIB / "车型索引.json").read_text(encoding="utf-8"))
    look_index = json.loads((LOOKS / "动作与定位.json").read_text(encoding="utf-8"))
    scene_index = json.loads((SCENES / "背景索引.json").read_text(encoding="utf-8"))

    canvas = car_index["canvas"]
    assert list(canvas) == list(scene_index["size"]) == list(look_index["画幅"]), (
        "三套索引的画布尺寸不一致，必须先统一坐标系再生成真值包"
    )

    vehicles: dict[str, dict] = {}
    coord_conflicts: list[dict] = []
    for model in car_index["models"]:
        entry = {
            "model": model["model"],
            "category": model.get("category"),
            "reference_length_mm": model.get("reference_length_mm"),
            "variants": {},
        }
        for v in model["variants"]:
            status = v.get("status", "")
            entry["variants"][v["color"]] = {
                "layer": asset(v["layer"], CAR_LIB),
                "preview": asset(v["preview"], CAR_LIB),
                "source_box": v["source_box"],
                "draw_xywh": v["draw_xywh"],
                "person_xy": v.get("person_xy"),
                "reference": v.get("reference"),
                "status": status,
                "accepted": any(m in status for m in ACCEPTED_STATUS_MARKERS),
            }
        vehicles[model["id"]] = entry

    contact = json.loads((LOOKS / "车门交互.json").read_text(encoding="utf-8"))
    if contact["canvas"] != canvas:
        raise ValueError("交互锚点画幅与车型库不同")
    for mid, profile in contact["anchors"].items():
        for variant in vehicles[mid]["variants"].values():
            if profile["frame"] != variant["draw_xywh"] or profile["crop"] != variant["source_box"]:
                raise ValueError(f"{mid} 车辆几何已变，需复核车门锚点")

    looks: dict[str, dict] = {}
    for s in look_index["样式"]:
        fit = {}
        for car_key, a in s["适配"].items():
            # M3 使用独立的头/身画布矩形；其余九套使用单张人物母图矩形。
            rect_schema = "separate" if "身体矩形" in a else "combined"
            fit[car_key] = {
                "车型": a["车型"],
                "车色": a["车色"],
                "车辆源": str(a["车辆源"]),
                "车辆矩形": a["车辆矩形"],
                "rect_schema": rect_schema,
                "人物矩形": a.get("人物矩形"),
                "身体矩形": a.get("身体矩形"),
                "示例头部矩形": a.get("示例头部矩形"),
                "脚底线": a.get("脚底线"),
                "预览": str(a["预览"]),
                **{k: a[k] for k in ("限定入口", "落影引用") if k in a},
            }
            # 车型库的 draw_xywh 与 V4 的车辆矩形必须一致，否则说明两套坐标已漂移。
            car = vehicles.get(car_key, {}).get("variants", {}).get(a["车色"])
            if car and car["draw_xywh"] != a["车辆矩形"]:
                coord_conflicts.append(
                    {"look": s["id"], "car": car_key, "color": a["车色"],
                     "draw_xywh": car["draw_xywh"], "车辆矩形": a["车辆矩形"]}
                )
        looks[s["id"]] = {
            "性别": s["性别"],
            "名称": s["名称"],
            "分层模式": (
                "separate"
                if any(v["rect_schema"] == "separate" for v in fit.values())
                else "combined"
            ),
            "身体": asset(s["身体"], LOOKS),
            "示例头部": asset(s["示例头部"], LOOKS),
            "人物母图": asset(s["人物母图"], LOOKS) if s.get("人物母图") else None,
            "身体原图框": s.get("身体原图框"),
            "示例头部原图框": s.get("示例头部原图框"),
            "领口接合线": s.get("领口接合线"),
            "身体图尺寸": s.get("身体图尺寸"),
            "领口锚点": s.get("领口锚点"),
            "头部锚点": s.get("头部锚点"),
            "适配": fit,
        }

    backgrounds = {}
    for b in scene_index["backgrounds"]:
        backgrounds[b["name"]] = {
            "id": b["id"],
            "kind": b["kind"],
            "file": asset(b["file"], SCENES),
            "preview": asset(b["preview"], SCENES),
            "placement": b["placement"],
            "brightness": b.get("brightness", 1.0),
            "saturation": b.get("saturation", 1.0),
            "shadowStrength": b.get("shadowStrength", 1.0),
        }

    # 落影是可选装饰层；试装图层把车预合成进了整层，只登记为对照，禁止作为生产输入。
    auxiliary = {"落影": {}, "试装图层_禁止生产使用": {}}
    car_keys = ("stelato-g9", "maextro-s800-grand-design", "maextro-v800")
    for look_id in looks:
        for car_key in car_keys:
            key = f"{look_id}_{car_key}"
            shadow_rel = Path("落影") / f"{key}.webp"
            fit_rel = Path("试装图层") / f"{key}.webp"
            if (SCENES / shadow_rel).exists():
                auxiliary["落影"][key] = asset(shadow_rel, SCENES)
            if (SCENES / fit_rel).exists():
                auxiliary["试装图层_禁止生产使用"][key] = asset(fit_rel, SCENES)

    # 同脚底线和接地面的支线站位可复用已登记落影，不复制素材文件。
    for lid, look in looks.items():
        for mid, fit in look["适配"].items():
            if "落影引用" in fit:
                auxiliary["落影"][f"{lid}_{mid}"] = auxiliary["落影"][fit["落影引用"]]

    manifest = {
        "schema_version": "1.0",
        "engine": "方案A · 车层零重绘的确定性分层合成",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "canvas": canvas,
        "sources": {
            "车型索引": "卡通车型库_4比3_全色版/车型索引.json",
            "车门交互": "车模穿搭与站位_V4/车门交互.json",
            "动作与定位": "车模穿搭与站位_V4/动作与定位.json",
            "背景索引": "旅行背景库/背景索引.json",
        },
        "rules": {
            "release_gate": {
                "strategy": "素材默认拒绝；只有 status 命中白名单的车型车色组合才允许生成",
                "accepted_status_markers": list(ACCEPTED_STATUS_MARKERS),
                "allow_unreviewed_override": "仅限本地 POC（--allow-unreviewed），线上禁用",
            },
            "car_lock": {
                "strategy": "车辆层由已验收母版按 source_box 裁切并等比缩放后原样 alpha 合成；不进入任何扩散采样、不做全图生成式润色",
                "alpha_threshold": 200,
                "rgb_tolerance": 0,
                "min_locked_pixels": 20000,
                "max_overlay_ratio": 0.45,
                "require_sha256_match": True,
                "forbidden_inputs": [
                    "旅行背景库/试装图层（已把车预合成进整层，无法单独校验车层）",
                    "任何对车辆区域做 inpaint / 图生图 / 全图重绘的结果",
                ],
            },
            "labeling": {
                "explicit": "成图右下角常驻「AI 生成 · 创意海报」角标",
                "implicit": "PNG tEXt 元数据写入 AIGC 字段、服务提供方、内容编号、生成时间、模板版本",
                "disclaimer": "创意视觉，非实车实拍；车型来自已验收官方母版",
            },
        },
        "statistics": {
            "models": len(vehicles),
            "variants": sum(len(v["variants"]) for v in vehicles.values()),
            "accepted_variants": sum(
                1 for v in vehicles.values() for x in v["variants"].values() if x["accepted"]
            ),
            "looks": len(looks),
            "backgrounds": len(backgrounds),
            "coordinate_conflicts": len(coord_conflicts),
            "ground_shadows": len(auxiliary["落影"]),
            "forbidden_fitting_layers": len(auxiliary["试装图层_禁止生产使用"]),
            "combined_schema_looks": sum(
                1 for v in looks.values() if v["分层模式"] == "combined"
            ),
            "separate_schema_looks": sum(
                1 for v in looks.values() if v["分层模式"] == "separate"
            ),
        },
        "coordinate_conflicts": coord_conflicts,
        "vehicles": vehicles,
        "looks": looks,
        "backgrounds": backgrounds,
        "auxiliary": auxiliary,
        "door_contact": contact,
    }
    return manifest


def load_or_build(refresh: bool = False) -> dict:
    if refresh or not MANIFEST.exists():
        MANIFEST.write_text(
            json.dumps(build(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def resolve(entry: dict) -> Path:
    """把 manifest 里的 {base, path} 还原成绝对路径。"""
    bases = {
        CAR_LIB.name: CAR_LIB,
        LOOKS.name: LOOKS,
        SCENES.name: SCENES,
    }
    return bases[entry["base"]] / entry["path"]


if __name__ == "__main__":
    m = load_or_build(refresh=True)
    print(json.dumps(m["statistics"], ensure_ascii=False, indent=2))
    print("真值包:", MANIFEST)
