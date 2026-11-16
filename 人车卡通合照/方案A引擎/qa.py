"""方案 A 的运行时 QA 闸门：证明「车型没被改动」这件事。

判定不是靠相似度分数，而是逐像素相等：
  车层合成完成后立刻拍一张参考快照；
  最终成片（含人物、版式、AI 角标）出来后，
  在「车的不透明像素 ∩ 未被任何后续图层覆盖」区域内比对 RGB。
  只要有一个像素不一致就 REJECT。
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

import numpy as np


def verify(result, rules: dict) -> dict:
    lock_rule = rules["car_lock"]
    alpha_threshold = int(lock_rule["alpha_threshold"])
    tolerance = int(lock_rule["rgb_tolerance"])
    min_locked = int(lock_rule["min_locked_pixels"])
    max_overlay_ratio = float(lock_rule["max_overlay_ratio"])

    car = result.car_alpha
    overlay = result.overlay_alpha
    final_rgb = np.asarray(result.image.convert("RGB"), dtype=np.int16)
    ref_rgb = result.ref_rgb.astype(np.int16)

    car_visible = car >= alpha_threshold
    # 任何非零的后续图层痕迹都要排除：alpha=1..7 的发丝羽化仍会与底图做 alpha
    # 混合，产生 1~6 个色阶的变化。锁定区必须是「只有车层」的像素。
    covered = overlay >= 1
    locked = car_visible & ~covered
    overlaid_car = car_visible & covered
    feathered = int(np.count_nonzero(car_visible & (overlay >= 1) & (overlay < 8)))

    locked_count = int(locked.sum())
    overlaid_count = int(overlaid_car.sum())
    car_total = int(car_visible.sum())
    overlay_ratio = overlaid_count / car_total if car_total else 1.0

    if locked_count:
        delta = np.abs(final_rgb[locked] - ref_rgb[locked])
        per_pixel_max = delta.max(axis=1)
        mismatched = int(np.count_nonzero(per_pixel_max > tolerance))
        max_channel_delta = int(per_pixel_max.max())
    else:
        mismatched, max_channel_delta = 0, 0

    assets_ok = all(c["ok"] for c in result.asset_checks)
    checks = {
        "asset_sha256_match": assets_ok,
        "lock_region_sufficient": locked_count >= min_locked,
        "pixel_identical": mismatched == 0,
        "overlay_ratio_acceptable": overlay_ratio <= max_overlay_ratio,
    }
    reject_reasons = []
    if not checks["asset_sha256_match"]:
        reject_reasons.append("有素材文件的 SHA-256 与真值包不一致")
    if not checks["lock_region_sufficient"]:
        reject_reasons.append(
            f"车锁定区像素不足（{locked_count} < {min_locked}），无法证明车型未变"
        )
    if not checks["pixel_identical"]:
        reject_reasons.append(
            f"车锁定区出现 {mismatched} 个像素差异，最大通道差 {max_channel_delta}"
        )
    if not checks["overlay_ratio_acceptable"]:
        reject_reasons.append(
            f"人物/版式遮挡了 {overlay_ratio:.1%} 的车，超过 {max_overlay_ratio:.0%} 上限"
        )

    verdict = "PASS" if not reject_reasons else "REJECT"
    return {
        "schema_version": "1.0",
        "verdict": verdict,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "combination": result.combo,
        "rules": {
            "alpha_threshold": alpha_threshold,
            "rgb_tolerance": tolerance,
            "min_locked_pixels": min_locked,
            "max_overlay_ratio": max_overlay_ratio,
        },
        "measurements": {
            "car_visible_pixels": car_total,
            "locked_pixels": locked_count,
            "overlaid_car_pixels": overlaid_count,
            "feathered_edge_pixels": feathered,
            "overlay_ratio": round(overlay_ratio, 6),
            "mismatched_pixels": mismatched,
            "max_channel_delta": max_channel_delta,
        },
        "checks": checks,
        "reject_reasons": reject_reasons,
        "asset_checks": result.asset_checks,
        "fault_injection": result.fault,
        "statement": (
            "车层在合成后未发生任何像素变化；车型外观与已验收母版逐像素一致"
            if verdict == "PASS"
            else "未通过车型一致性校验，该成片不得交付"
        ),
    }


def report_signature(report: dict) -> str:
    return hashlib.sha256(
        json.dumps(report, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()[:16]
