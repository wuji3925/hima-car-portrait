"""与车型和姿态无关的单人头像。原图只在上传请求内存中出现。"""

from __future__ import annotations

import io
import math
import threading
import time
from hashlib import sha256
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

import head_pipeline as hp

from . import travel_paint
from .contracts import GenerationRequest, RawGeneration
from .providers.base import HeadGenerator

# 检测器与 #17 固定版本一致，分割模型的类别和归一化由模型元数据指定。
FILES = {
    "yunet.onnx": "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
    "selfie.tflite": "c6748b1253a99067ef71f7e26ca71096cd449baefa8f101900ea23016507e0e0",
}
RECIPE = "travel-cutout-v1"
SIZE = 512


def prepare(photo: Image.Image, model: bytes) -> GenerationRequest:
    """上传时只判单脸和摆正方向。后续仅使用去元信息的正方形裁切。"""
    rgb = np.asarray(photo)
    width, height = photo.size
    if min(width, height) < 110:
        raise ValueError("照片太小了，请选一张清晰的正面照")
    scale = min(1.0, 720 / max(width, height))
    bgr = cv2.resize(
        cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR),
        None,
        fx=scale,
        fy=scale,
        interpolation=cv2.INTER_AREA,
    )
    detector = cv2.FaceDetectorYN.create(
        "onnx", model, b"", bgr.shape[1::-1], 0.65, 0.30, 5000
    )
    _, faces = detector.detect(bgr)
    if faces is not None and len(faces) > 1:
        raise ValueError("照片里有几张脸，请换一张只有你自己的照片")
    if faces is None or len(faces) != 1 or faces[0][-1] < 0.85:
        raise ValueError("没看清你的脸，试试光线均匀的正面单人照")
    x, y, w, h, lx, ly, rx, ry, nx, _ny, *_ = (faces[0] / scale).tolist()
    if w < 72 or w * h < width * height * 0.015:
        raise ValueError("人脸有些远，请选一张更近的半身照")
    if (
        w * h > width * height * 0.64
        or min(x, y, width - x - w, height - y - h) < -w * 0.025
    ):
        raise ValueError("请换一张能看到完整脸部和头发的照片")
    if (
        not (0.50 <= w / h <= 1.65)
        or rx - lx < w * 0.22
        or not lx - 0.05 * w <= nx <= rx + 0.05 * w
    ):
        raise ValueError("试试双眼清晰、正对镜头的照片")
    # 以双眼为基准校正歪斜。保留耳侧、发顶和肩膀一小段，框外不使用镜像补脸。
    angle = math.degrees(math.atan2(ry - ly, rx - lx))
    center = ((lx + rx) / 2, (ly + ry) / 2)
    ratio = SIZE / max(2.34 * h, 2.80 * w)
    transform = cv2.getRotationMatrix2D(center, angle, ratio)
    transform[:, 2] += np.array([SIZE * 0.50, SIZE * 0.495]) - center
    cut = cv2.warpAffine(
        rgb,
        transform,
        (SIZE, SIZE),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(238, 238, 238),
    )
    stream = io.BytesIO()
    Image.fromarray(cut).save(stream, "PNG", compress_level=1)
    return GenerationRequest(
        "",
        sha256(RECIPE.encode()).hexdigest(),
        [],
        stream.getvalue(),
        "travel-neutral",
        RECIPE,
        {"size": "512x512", "transparent": True},
        {},
        metadata={
            "face_width": w * ratio,
            "face_height": h * ratio,
            "eye_distance": math.hypot(ry - ly, rx - lx) * ratio,
        },
    )


def head_mask(logits, *, face_width, face_height, eye_distance, rgb=None):
    # 前景保留头发、面部和靠近头部的饰品，排除躯干、衣物、背景与远处的手。
    y, x = np.ogrid[:SIZE, :SIZE]
    u, v = (x - SIZE * 0.5) / face_width, (y - SIZE * 0.495) / face_height
    scores = cv2.resize(logits, (SIZE, SIZE), interpolation=cv2.INTER_LINEAR)
    label = scores.argmax(axis=2)
    face = (label == 3) & (abs(u) < 0.70) & (abs(v) < 0.68)
    if face.sum() < 0.18 * face_width * face_height or not face[210:300, 225:286].any():
        raise ValueError("脸部轮廓不够清楚，请换一张无遮挡的照片")
    # 用面部下缘定义下巴，长发可以自然延伸到两侧的肩上。
    rows = (face & (abs(u) < 0.18)).sum(axis=1)
    chin_rows = np.flatnonzero(rows > face_width * 0.10)
    if not len(chin_rows):
        raise ValueError("请用一张能看见下巴的单人照")
    chin = int(chin_rows[-1])
    if not 0.59 * SIZE < chin < 0.84 * SIZE:
        raise ValueError("请用一张能看见额头和下巴的单人照")
    head = face | (label == 1) | ((label == 5) & (v < 0.42) & (abs(u) < 1.05))
    # 长发向肩线收束，避免在下巴和颈侧留下一条水平切口。
    # 尽量让分割出的自然卷曲决定发梢。只在画幅下缘、身体中线和外侧逐渐收束。
    fringe = np.clip((abs(u) - 0.17) * 3.6, 0, 1)
    fringe = fringe**2 * (3 - 2 * fringe)
    tail = np.clip(0.57 - 1.48 * (abs(u) - 0.525) ** 2, -0.37, 0.58)
    ends = 0.022 * np.cos(27 * u + 0.3) + 0.012 * np.sin(49 * u)
    reach = np.minimum(
        0.018 + fringe * tail,
        (SIZE - chin - 8) / face_width - 0.22 * (abs(u) - 0.51) ** 2,
    )
    limit = chin + face_width * (reach + fringe * ends)
    head |= (label == 3) & (v < 0.47) & (abs(u) < 0.94)
    # 胡须可能延伸到分割器的下颌线之外。保留中心的小段弧形轮廓。
    limit = limit + face_width * (label == 1) * np.maximum(0, 0.085 - u**2)
    head &= y <= limit
    # 画过的衣料有时会被认作一束头发。只在肩线附近，剔除与原衣物相连的异色边缘。
    if rgb is not None and (head & (y > chin + 0.09 * face_width)).any():
        locks = (label == 1) & (y < chin - 0.11 * face_height) & (abs(u) < 0.95)
        if locks.sum() > face_width * 2:
            chroma = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)[:, :, 1:].astype("float32")
            base = np.median(chroma[locks], axis=0)
            distance = np.linalg.norm(chroma - base, axis=2)
            nearby = cv2.distanceTransform((label != 4).astype("uint8"), cv2.DIST_L2, 5)
            spill = (
                (distance > 12)
                & (nearby < face_width * 0.22)
                & (label == 1)
                & (y > chin)
            )
            head &= ~spill
    # 优先保留穿过双眼中点的联通块，填回眼镜、瞳孔等小孔洞。
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    binary = cv2.morphologyEx(head.astype("uint8"), cv2.MORPH_CLOSE, kernel)
    _, components, stats, _ = cv2.connectedComponentsWithStats(binary)
    ids = components[225:285, 220:292]
    if not ids.any():
        raise ValueError("请换一张无遮挡的正面照")
    main = np.bincount(ids[ids > 0]).argmax()
    if stats[main, cv2.CC_STAT_AREA] < 0.08 * SIZE**2:
        raise ValueError("没能分离出清晰的人像，请换张照片")
    chosen = (components == main).astype("uint8") * 255
    contours = cv2.findContours(chosen, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
    cv2.drawContours(chosen, contours, -1, 255, cv2.FILLED)
    alpha = cv2.GaussianBlur(chosen, (7, 7), 1.38)
    return alpha, chin


class TravelPortrait(HeadGenerator):
    """独立本机模式，保持生成契约。不会从全局配置自动切换至云供应商。"""

    def __init__(self, root):
        super().__init__("travel-local", {"version": travel_paint.MODEL})
        self.root = Path(root) / "paint"
        self.local_painter = None
        from ai_edge_litert.interpreter import Interpreter

        blobs = {}
        for name, digest in FILES.items():
            data = (Path(root) / name).read_bytes()
            if sha256(data).hexdigest() != digest:
                raise ValueError(f"自拍模型版本不符，请重新安装 {name}")
            blobs[name] = data
        self.detector = blobs["yunet.onnx"]
        self.segmenter = Interpreter(
            model_content=blobs["selfie.tflite"], num_threads=2
        )
        self.segmenter.allocate_tensors()
        self.lock = threading.Lock()

    def prepare_painter(self):
        if self.local_painter is None:
            self.local_painter = travel_paint.Painter(self.root)

    def available(self):
        return self.local_painter is not None

    def request(self, raw):
        return prepare(hp.decode_photo(raw, max_pixels=10_000_000), self.detector)

    def reserve(self, request_id, req):
        """本机处理无消耗。可选云端子类在此处锁定一次独立额度。"""

    def segment(self, rgb):
        small = cv2.resize(rgb, (256, 256), interpolation=cv2.INTER_AREA)
        runner = self.segmenter
        with self.lock:
            runner.set_tensor(
                runner.get_input_details()[0]["index"],
                (small.astype("float32") / 127.5 - 1)[None, ...],
            )
            runner.invoke()
            return runner.get_tensor(runner.get_output_details()[0]["index"])[0]

    def isolate(self, req):
        rgb = np.asarray(Image.open(io.BytesIO(req.photo_bytes)).convert("RGB"))
        logits = self.segment(rgb)
        alpha, chin = head_mask(logits, rgb=rgb, **req.metadata)
        image = Image.fromarray(np.dstack([rgb, alpha]))
        return image, {
            "chin": chin,
            "eyes": [SIZE // 2, round(SIZE * 0.495)],
            "distance": round(req.metadata["eye_distance"], 2),
        }

    def generate(self, req, *, progress=None):
        started = time.monotonic()
        self.prepare_painter()
        rgb = np.asarray(Image.open(io.BytesIO(req.photo_bytes)).convert("RGB"))
        scores = cv2.resize(self.segment(rgb), (SIZE, SIZE))
        head_mask(scores, **req.metadata)
        draft = travel_paint.layout(
            rgb, scores.argmax(axis=2), req.metadata["eye_distance"]
        )
        painted = self.local_painter.paint(draft, progress=progress)
        # 仅分离实际回图。模型未画好或没能检测到人脸时，绝不以原照、滤镜或模板脸代替。
        aligned = prepare(painted, self.detector)
        image, anchors = self.isolate(aligned)
        return RawGeneration(
            image,
            self.name,
            self.version,
            int((time.monotonic() - started) * 1000),
            parameters=anchors,
        )
