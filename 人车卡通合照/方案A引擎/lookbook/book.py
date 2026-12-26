"""离线试装复用方案 A 的母版、门位、落影、合成与 QA。"""
from __future__ import annotations

from functools import lru_cache

import numpy as np
from PIL import Image

import build_manifest as mf
import compose
import labeling
import qa
from generation import door_contact

from . import catalog, layout, lettering


def metadata(combo):
    meta = labeling.build_metadata(combo, template_version=catalog.EDITION)
    meta.update(AIGC_Pipeline="虚构人物和插画空景分层合成，车辆来自本地车型库",
                AIGC_Disclaimer="创意试装，含待审车色。非实拍，不代表车辆配置。",
                AIGC_Preview="1")
    if combo and not combo["look"]:
        meta["AIGC_Pipeline"] = "插画空景与本地车辆图层合成"
    return meta


class Book:
    def __init__(self, *, allow_unreviewed=False):
        self.manifest = mf.load_or_build()
        self.index = catalog.read_index()
        self.size = tuple(self.manifest["canvas"])
        if self.size != tuple(self.index["canvas"]) or self.size != lettering.SIZE:
            raise ValueError("画布与项目不匹配")
        # 此版本仅供显式选择离线预览，不更改真值包的状态。
        if not allow_unreviewed:
            raise ValueError("新刊为待审素材，仅可显式启用离线试装")
        self.models = self.manifest["vehicles"]
        self.scenes = {**self.index["scenes"], **self.index["archive"]}
        self.looks = self.index["looks"]
        for scene in self.index["scenes"].values():
            preset = scene["hero"]
            if (preset["color"] not in self.models[preset["model"]]["variants"]
                    or not {preset["look"], *scene["also"]} <= self.looks.keys()):
                raise ValueError("不完整的推荐搭配")

    @lru_cache(maxsize=8)
    def scene(self, key):
        if key in self.index["archive"]:
            legacy = self.manifest["backgrounds"][self.scenes[key]["place"]]
            check = catalog.existing(legacy["file"], "background")
            image = compose.background_layer(legacy)
        else:
            image, check = catalog.asset(catalog.ROOT, self.scenes[key], "scene")
            if image.width * 3 != image.height * 4:
                raise ValueError("空景要求 4:3")
            image = image.resize(self.size, Image.Resampling.LANCZOS).convert("RGBA")
        if image.size != self.size:
            raise ValueError("空景错误")
        return image, check

    @lru_cache(maxsize=12)
    def subject(self, look):
        spec = self.looks[look]
        image, check = catalog.asset(catalog.ROOT, spec, "character")
        return layout.prepare(image, spec["layout"]), check

    @lru_cache(maxsize=4)
    def car(self, model, color):
        v = self.models[model]["variants"][color]
        profile = door_contact.checked_profile(self.manifest, model, v)
        check = catalog.existing(v["layer"], "vehicle_master")
        car, origin = compose.vehicle_layer(v)
        if origin[1] + car.height >= lettering.START:
            raise ValueError("车辆与题签区域冲突")
        return car, origin, profile, check

    @lru_cache(maxsize=24)
    def pose(self, model, look):
        subject, check = self.subject(look)
        profile = self.manifest["door_contact"]["anchors"][model]
        person, xy, note = layout.fit(subject, self.looks[look]["layout"], profile, self.size)
        return person, xy, note, check

    def render(self, scene, look, model, color, *, signed=True, cast=None):
        car, origin, _, car_check = self.car(model, color)
        bg, bg_check = self.scene(scene)
        checks = [car_check, bg_check]
        note = None
        lock = self.manifest["rules"]["car_lock"]["alpha_threshold"]
        car_shadow = layout.vehicle_shade(self.size, car, origin, lock)
        image = Image.alpha_composite(bg, car_shadow)
        if look is not None:
            if cast is not None and hasattr(cast, "place_whole"):
                # 只有车景和虚构衣装可以共享缓存。新生成的整人用自己的轮廓和脚底重算站位。
                _, person_check = self.subject(look)
                person, position, note = cast.place_whole(
                    look, self.looks[look]["layout"], self.manifest["door_contact"]["anchors"][model],
                    self.size, scene, model=model)
            else:
                person, position, note, person_check = self.pose(model, look)
            if cast is not None and not hasattr(cast, "place_whole"):
                # 原站位仍按官方模板计算，自拍层不参与车辆定位或共享的 pose 缓存。
                person, position = cast.place(look, person, position)
                if (position[0] < self.size[0]//2 or position[0] + person.width > self.size[0]
                        or position[1] < 0 or position[1] + person.height > self.size[1]):
                    raise ValueError("人物超出画面")
                note = dict(note, xy=list(position), size=list(person.size))
            checks.append(person_check)
            shade = layout.foot_shade(self.size, car, origin, person, position, recessed=note.get("back_sole"))
            image.alpha_composite(shade)
        mask = compose._paste_alpha(image, car, origin)
        if np.any((mask >= lock) & (np.asarray(car_shadow.getchannel("A")) > 0)):
            raise ValueError("车底影越过车身锁定区域")
        ref = np.asarray(image.convert("RGB"))
        cover = np.zeros(mask.shape, dtype=np.uint8)
        name = self.models[model]["model"]
        for layer, xy in lettering.overlays(scene, self.scenes[scene], name, color, signed):
            np.maximum(cover, compose._paste_alpha(image, layer, xy), out=cover)
        if np.any((mask > 0) & (cover > 0)):
            raise ValueError("题签碰到车辆轮廓")
        if look is not None:
            if np.any((mask > 0) & (np.asarray(shade.getchannel("A")) > 0)):
                raise ValueError("人物落影碰到车辆轮廓")
            np.maximum(cover, compose._paste_alpha(image, person, position), out=cover)
        combo = {
            "model_id": model, "model": name, "color": color,
            "variant_status": self.models[model]["variants"][color]["status"],
            "look": look, "background": scene, "preview_only": True, "signed": signed,
            "person_source": ("自拍人物" if cast is not None else "虚构人物样张") if look else None, "blocking": note, "canvas": list(self.size),
            "vehicle_sha256": car_check["actual"], "template_version": catalog.EDITION,
        }
        return compose.ComposeResult(image, ref, mask, cover, combo,
                                     checks, None,
                                     (0, lettering.START, *self.size) if signed else ())

    def verify(self, result):
        report = qa.verify(result, self.manifest["rules"])
        if report["verdict"] != "PASS":
            raise ValueError(report["reject_reasons"])
        # 附加规则覆盖原门禁 alpha<200 的边缘，并禁止挡住车头。
        visible = (result.car_alpha > 0) & (result.overlay_alpha == 0)
        final = np.asarray(result.image)[:, :, :3]
        if np.any(visible & np.any(final != result.ref_rgb, axis=-1)):
            raise ValueError("可见车身或边缘发生变化")
        covered = (result.car_alpha > 0) & (result.overlay_alpha > 0)
        if covered[:, :self.size[0]//2].any():
            raise ValueError("车头保护区发生遮挡")
        return report

    def save(self, result, path):
        report = self.verify(result)
        labeling.save_png(result.image, path, metadata(result.combo))
        return report
