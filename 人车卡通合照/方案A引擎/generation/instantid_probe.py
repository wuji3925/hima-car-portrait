"""Private Windows InstantID full-person experiment; run from the engine directory."""
import argparse
import io
import json
import uuid
from pathlib import Path

import build_manifest
import compose
import head_pipeline
import labeling
import qa
from . import person
from .paths import REPO
from .providers.comfy import ComfyUIProvider


def node(kind, **inputs):
    return {"class_type": kind, "inputs": inputs}


def graph(checkpoint, seed, weight, identity=None, pose=None):
    positive = ("One adult man, full-length cute stylized 3D figurine, sculpted hair, "
                "expressive facial features, soft studio light, plain white backdrop. "
                "Beige varsity jacket, dark shirt, wide denim jeans, sneakers. Hands near waist, "
                "ankles loosely crossed, head turned slightly left, gentle smile. Both shoes visible, ample margins.")
    g = {
        "1": node("CheckpointLoaderSimple", ckpt_name=checkpoint),
        "2": node("CLIPTextEncode", clip=["1", 1], text=positive),
        "3": node("CLIPTextEncode", clip=["1", 1], text="portrait closeup, photo, cropped feet, duplicate, child, watermark, text, car"),
        "4": node("EmptyLatentImage", width=704, height=1024, batch_size=1),
        "5": node("KSampler", model=["1", 0], positive=["2", 0], negative=["3", 0],
                  latent_image=["4", 0], seed=seed, steps=24, cfg=4.5,
                  sampler_name="euler", scheduler="normal", denoise=1.0),
        "6": node("VAEDecode", samples=["5", 0], vae=["1", 2]),
        "7": node("SaveImage", images=["6", 0], filename_prefix="hima_instantid/M3"),
    }
    if identity:
        g.update({
            "8": node("LoadImage", image=identity),
            "9": node("InstantIDFaceAnalysis", provider="CPU"),
            "10": node("InstantIDModelLoader", instantid_file="ip-adapter.bin"),
            "11": node("ControlNetLoader", control_net_name="instantid-controlnet.safetensors"),
            "12": node("ApplyInstantIDAdvanced", instantid=["10", 0], insightface=["9", 0],
                       control_net=["11", 0], image=["8", 0], image_kps=["13", 0],
                       model=["1", 0], positive=["2", 0], negative=["3", 0],
                       ip_weight=weight, cn_strength=0.65, noise=0.0, combine_embeds="average",
                       start_at=0.0, end_at=1.0),
            "13": node("LoadImage", image=pose),
        })
        g["5"]["inputs"].update(model=["12", 0], positive=["12", 1], negative=["12", 2])
    return g


def upload(provider, path):
    photo = head_pipeline.decode_photo(path.read_bytes())
    photo.thumbnail((1280, 1280))
    buffer = io.BytesIO()
    photo.convert("RGB").save(buffer, "PNG")
    return provider._upload("hima_id_" + uuid.uuid4().hex + ".png", buffer.getvalue())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", help="exact SDXL checkpoint name from ComfyUI")
    parser.add_argument("--photo", type=Path, help="authorized single-face crop; omit for no-ID control")
    parser.add_argument("--pose", type=Path, help="fixed full-body layout image with one detectable face")
    parser.add_argument("--seed", type=int, default=3181)
    parser.add_argument("--weight", type=float, default=0.8)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--resume", type=Path, help="collect existing run directory; never resubmit")
    args = parser.parse_args()
    provider = ComfyUIProvider("instantid_research", {"node_map": {"output_node": "7"}, "timeout_seconds": 1200})
    if args.resume:
        folder = args.resume
        ticket = json.loads((folder / "remote.json").read_text())
        if ticket["server"] != provider.base_url():
            parser.error("Set COMFYUI_BASE_URL to the original research service")
    else:
        if not args.checkpoint or bool(args.photo) != bool(args.pose) or not 0 <= args.weight <= 3:
            parser.error("Supply checkpoint and either both photo/pose or neither; weight range 0..3")
        g = graph(args.checkpoint, args.seed, args.weight, "identity.png" if args.photo else None, "layout.png")
        if not args.execute:
            print(json.dumps(g, indent=2))
            return
        with provider.http.open(provider.base_url() + "/object_info", timeout=15) as response:
            available = json.load(response)
        for item in g.values():
            kind = item["class_type"]
            if kind not in available:
                raise ValueError(f"Missing ComfyUI node {kind}")
            required = available[kind]["input"]["required"]
            for key in ("ckpt_name", "instantid_file", "control_net_name"):
                if key not in item["inputs"]:
                    continue
                spec = required[key]
                options = spec[1]["options"] if spec[0] == "COMBO" else spec[0]
                if item["inputs"][key] not in options:
                    raise ValueError(f"Missing {key}: {item['inputs'][key]}")
        folder = REPO / "output" / "instantid" / uuid.uuid4().hex
        folder.mkdir(parents=True)
        print(folder, flush=True)
        if args.photo:
            g["8"]["inputs"]["image"] = upload(provider, args.photo)
            g["13"]["inputs"]["image"] = upload(provider, args.pose)
        (folder / "graph.json").write_text(json.dumps(g, indent=2))
        ticket = {"server": provider.base_url(), "prompt_id": provider._submit(g)}
        (folder / "remote.json").write_text(json.dumps(ticket))
    raw = provider._fetch_image(provider._wait(ticket["prompt_id"]))
    raw.save(folder / "raw.png")
    layer = folder / "person.png"
    person.segment(raw).save(layer)
    manifest = build_manifest.load_or_build()
    result = compose.compose(manifest, model_id="stelato-g9", color="墨岭绿", look_id="M3",
                             background="茶卡盐湖", person_override=layer)
    result.combo["head_source"] = "随整人生成"
    report = qa.verify(result, manifest["rules"])
    (folder / "qa.json").write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
    if report["verdict"] != "PASS":
        raise SystemExit("Vehicle QA failed")
    labeling.save_png(result.image, folder / "poster.png", labeling.build_metadata(result.combo))
    print(folder)


if __name__ == "__main__":
    main()
