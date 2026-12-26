"""python -m generation.prepare_selfie MODELS。只下载固定版本的本机检测和分割模型。"""

import argparse
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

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


def install(root):
    root.mkdir(parents=True, exist_ok=True)
    for name, digest in FILES.items():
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
    TravelPortrait(root)
    print("两份模型已校验，本机自拍可以启动")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", type=Path)
    install(parser.parse_args().models)
