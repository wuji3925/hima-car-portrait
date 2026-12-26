"""python -m generation.prepare_selfie MODELS。安装固定版本的本机检测、分割和绘图模型。"""

import argparse
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

from .travel_paint import resources, valid
from .travel_portrait import FILES, TravelPortrait

URLS = {
    "yunet.onnx": (
        "https://media.githubusercontent.com/media/opencv/opencv_zoo/"
        "f12e12798e8314f7c074a6656816c048dcc95b7a/models/face_detection_yunet/"
        "face_detection_yunet_2023mar.onnx"
    ),
    "selfie.tflite": (
        "https://storage.googleapis.com/mediapipe-models/image_segmenter/"
        "selfie_multiclass_256x256/float32/1/selfie_multiclass_256x256.tflite"
    ),
}


def install_paint(root):
    """流式校验大权重。不完整的下载不能覆盖已安装的文件。"""
    for name, url, size, digest in resources():
        path = root / name
        if valid(path, size, digest):
            continue
        path.parent.mkdir(exist_ok=True, parents=True)
        print(f"准备 {name} · {size / 1_000_000:.1f} MB", flush=True)
        with NamedTemporaryFile(dir=path.parent, delete=False) as target:
            temp = Path(target.name)
            try:
                with urlopen(url, timeout=120) as response:
                    left = size
                    while left:
                        part = response.read(min(left, 2**20))
                        if not part:
                            break
                        left -= len(part)
                        target.write(part)
                    if left or response.read(1):
                        raise ValueError(f"{name} 文件长度不符")
                target.close()
                if not valid(temp, size, digest):
                    raise ValueError(f"{name} 校验失败，未替换本机文件")
                temp.replace(path)
            finally:
                target.close()
                temp.unlink(missing_ok=True)


def install(root, *, detector_only=False, face_only=False):
    root.mkdir(parents=True, exist_ok=True)
    for name, digest in FILES.items():
        if face_only and name != "yunet.onnx":
            continue
        path = root / name
        if path.is_file() and sha256(path.read_bytes()).hexdigest() == digest:
            continue
        print(f"准备 {name}", flush=True)
        with urlopen(URLS[name], timeout=90) as response:
            payload = response.read(20_000_000)
        if sha256(payload).hexdigest() != digest:
            raise ValueError(f"{name} 校验失败，未替换本机文件")
        with NamedTemporaryFile(dir=root, delete=False) as f:
            f.write(payload)
        Path(f.name).replace(path)
    if face_only:
        print("单脸检测模型已校验")
        return
    TravelPortrait(root)
    if detector_only:
        print("检测和分割模型已校验")
        return
    install_paint(root / "paint")
    print("检测、分割和本机绘图模型已校验")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--face-only", action="store_true", help="第四期火山整人只需单脸检测器")
    modes.add_argument(
        "--detector-only",
        action="store_true",
        help="仅准备单脸检测和分割，供独立云端配置使用",
    )
    args = parser.parse_args()
    install(args.models, detector_only=args.detector_only, face_only=args.face_only)
