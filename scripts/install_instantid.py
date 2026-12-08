"""Run with the Windows research ComfyUI interpreter; installs into the specified copy."""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

PLUGIN = "https://github.com/cubiq/ComfyUI_InstantID.git"
REVISION = "72495e806bc2ab9c41581e15ccaa1bcf83c477e8"


def digest(path):
    with path.open("rb") as stream:
        checksum = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(chunk)
        return checksum.hexdigest()


def install_weights(repo, paths, models):
    # Resolve one immutable revision per repository; verify the published LFS digest.
    with urllib.request.urlopen(f"https://huggingface.co/api/models/{repo}?blobs=true", timeout=60) as response:
        info = json.load(response)
    entries = {file["rfilename"]: file for file in info["siblings"]}
    for source, relative in paths.items():
        expected = entries[source]["lfs"]["sha256"]
        target = models / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            url = f"https://huggingface.co/{repo}/resolve/{info['sha']}/{source}"
            with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
                part = Path(tmp) / "download"
                with urllib.request.urlopen(url, timeout=180) as response, part.open("wb") as out:
                    shutil.copyfileobj(response, out)
                if digest(part) != expected:
                    raise ValueError(f"Download checksum mismatch: {relative}")
                part.rename(target)
        if digest(target) != expected:
            raise ValueError(f"Different existing model at {relative}; inspect before retry")
        print(repo, info["sha"], relative, expected, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("comfy_root", type=Path)
    args = parser.parse_args()
    root = args.comfy_root.resolve()
    if not (root / "main.py").is_file() or not (root / "custom_nodes").is_dir():
        parser.error("Expected research ComfyUI root containing main.py and custom_nodes")
    node = root / "custom_nodes" / "ComfyUI_InstantID"
    if not node.exists():
        subprocess.run(["git", "clone", "--no-checkout", PLUGIN, str(node)], check=True)
        subprocess.run(["git", "-C", str(node), "checkout", "--detach", REVISION], check=True)
    def git(*args):
        return subprocess.check_output(["git", "-C", str(node), *args], text=True).strip()
    if git("rev-parse", "HEAD") != REVISION or git("status", "--porcelain"):
        raise SystemExit("Different or modified plugin already exists; use a clean research copy")
    # The graph uses CPU face analysis and CUDA diffusion.
    subprocess.run([sys.executable, "-m", "pip", "install", "insightface==0.7.3", "onnxruntime"], check=True)
    subprocess.run([sys.executable, "-c", "from insightface.app import FaceAnalysis; import torch; assert torch.cuda.is_available()"], check=True)
    install_weights("InstantX/InstantID", {
        "ip-adapter.bin": "instantid/ip-adapter.bin",
        "ControlNetModel/diffusion_pytorch_model.safetensors": "controlnet/instantid-controlnet.safetensors",
    }, root / "models")
    names = ["1k3d68.onnx", "2d106det.onnx", "genderage.onnx", "glintr100.onnx", "scrfd_10g_bnkps.onnx"]
    install_weights("MonsterMMORPG/tools", {name: "insightface/models/antelopev2/" + name for name in names}, root / "models")
    print("Plugin and weights ready for ComfyUI startup:", REVISION)


if __name__ == "__main__":
    main()
