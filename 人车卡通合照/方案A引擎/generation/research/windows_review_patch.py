"""从已审阅的 Windows ZIP 生成可回退修正包；不会执行 ZIP 中的代码。

python -m generation.research.windows_review_patch --review REVIEW.zip --out output/windows_cartoon_fix
私有原照/成片不复制到修正包。Windows 用 apply_windows.py 验证旧文件哈希后应用。
"""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parent
NEGATIVE = "photorealistic, photograph, realistic skin texture, skin pores, text, watermark, extra limbs, duplicate person, baby, toddler"
PROMPT = (
    "Cute stylized 3D full-body adult man img, collectible character, oversized head, "
    "simplified expressive features, recognizable hairstyle and facial character, "
    "cream varsity jacket, dark shirt, wide blue jeans, burgundy sneakers, "
    "hands in pockets, loosely crossed legs, slight backward lean, "
    "head turned slightly left, both eyes visible, relaxed smile, "
    "soft warm light, plain white background, complete shoes"
)


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError("审阅代码与预期不符，停止生成补丁: " + old[:70])
    return source.replace(old, new, 1)


def fix_analyzer(source):
    source = replace_once(source, "import onnxruntime as ort", "import onnxruntime as ort\nfrom .face_geometry import anchor_centers, warp_face, DETECTOR_STD")
    start = source.index("        # insightface SCRFD anchors:")
    end = source.index("        n = min(", start)
    source = source[:start] + "        anchors = anchor_centers(feat_h, feat_w, stride, num_anchors)\n" + source[end:]
    start = source.index("def _warp_face(")
    end = source.index("\n\nclass FaceAnalysis2", start)
    source = source[:start] + "def _warp_face(img, pts):\n    return warp_face(img, pts)\n" + source[end:]
    source = replace_once(source, "padded, 1.0 / _INPUT_STD,", "padded, 1.0 / DETECTOR_STD,")
    # 修正注释中的等价声明；ArcFace 的 127.5 和未归一化 embedding 保持原状。
    source = source.replace("with proper anchor decoding", "with reviewed anchor decoding")
    source = source.replace("# Match official SCRFD _prepare_input_blob: scale 1/127.5, mean 127.5,", "# SCRFD detector uses scale 1/128.0, mean 127.5;")
    return source


def fix_probe(source):
    tree = ast.parse(source)
    prompt_line = next(n for n in ast.walk(tree) if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call)
                       and isinstance(n.value.func, ast.Attribute) and n.value.func.attr == "add_argument"
                       and n.value.args and isinstance(n.value.args[0], ast.Constant) and n.value.args[0].value == "--prompt")
    lines = source.splitlines(keepends=True)
    lines[prompt_line.lineno - 1:prompt_line.end_lineno] = ['    ap.add_argument("--prompt", required=True)\n']
    source = ''.join(lines)
    start = source.index('    ap.add_argument("--negative"')
    end = source.index('\n', start)
    source = source[:start] + '    ap.add_argument("--negative", default=' + repr(NEGATIVE) + ')' + source[end:]
    source = replace_once(source, '    args = ap.parse_args()', '    ap.add_argument("--width", type=int, default=512)\n    ap.add_argument("--height", type=int, default=896)\n    args = ap.parse_args()\n    if args.width % 64 or args.height % 64 or min(args.width, args.height) < 512:\n        ap.error("width/height must be multiples of 64 and at least 512")\n    if not 0 <= args.start_merge_step < args.steps:\n        ap.error("start-merge-step must be smaller than steps")')
    source = replace_once(source, '"size": "768x768"', '"size": [args.width, args.height], "prompt": args.prompt, "negative": args.negative')
    source = replace_once(source, '            height=768,\n            width=768,', '            height=args.height,\n            width=args.width,')
    source = source.replace('log("generating 768x768, batch=1, steps=%d" % args.steps)', 'log("generating %dx%d, steps=%d" % (args.width, args.height, args.steps))')
    source = replace_once(source, '"peak_vram_gb": round(torch.cuda.max_memory_allocated() / 1024 ** 3, 2),', '"peak_vram_gb": round(torch.cuda.max_memory_allocated() / 1024 ** 3, 2),\n            "peak_vram_unit": "GiB (torch allocated, not physical dedicated usage)",\n            "peak_allocated_bytes": torch.cuda.max_memory_allocated(),\n            "peak_reserved_bytes": torch.cuda.max_memory_reserved(),\n            "style_review": "pending", "identity_review": "pending",')
    source = replace_once(source, 'report = os.path.join(HERE, "outputs", "probe_result.json")', 'report = os.path.splitext(args.out)[0] + ".json"')
    source = source.replace('os.path.join(HERE, "code")', 'os.path.join(LAB, "code")')
    source = replace_once(source, '"package": "insightface==0.7.3"', '"package": "reviewed custom Python/ONNX adapter"')
    start = source.index('        # The panel requires aborting')
    end = source.index('        id_embeds =', start)
    source = source[:start] + '        if len(faces) != 1:\n            raise ValueError("Expected exactly one face after NMS; refusing identity ambiguity")\n        result["distinct_people"] = 1\n' + source[end:]
    source = replace_once(source, '    result = {', '    import hashlib\n    result = {\n        "input_sha256": hashlib.sha256(open(args.id_image, "rb").read()).hexdigest(),\n        "script_sha256": hashlib.sha256(open(__file__, "rb").read()).hexdigest(),')
    # 反例留作历史诊断，不保留在新入口的使用示例中。
    source = source.replace('"instagram photo, portrait photo of a woman img, ..."', '"Cute stylized 3D full-body adult man img, ..."')
    return source


APPLY = r'''import argparse, hashlib, json, shutil
from pathlib import Path
p=argparse.ArgumentParser()
p.add_argument('--lab', type=Path, required=True)
p.add_argument('--probe', type=Path, required=True)
a=p.parse_args();root=Path(__file__).resolve().parent
manifest=json.loads((root/'manifest.json').read_text())
targets={'analyzer':a.lab/'code/photomaker/insightface_package.py', 'probe':a.probe}
changes=[]
for role,path in targets.items():
 item=manifest[role];old=path.read_bytes();new=(root/item['payload']).read_bytes()
 current=hashlib.sha256(old).hexdigest()
 if current==item['after_sha256']:continue
 if current!=item['before_sha256']:raise SystemExit('Source changed; re-export review before applying: '+str(path))
 backup=path.with_name(path.name+'.before_cartoon_review.bak')
 if backup.exists():raise SystemExit('Existing backup; inspect manually: '+str(backup))
 changes.append((path,backup,new))
helper=a.lab/'code/photomaker/face_geometry.py'
helper_bytes=(root/'face_geometry.py').read_bytes()
if helper.exists() and helper.read_bytes()!=helper_bytes:raise SystemExit('Different helper exists; inspect manually')
for path,backup,new in changes:
 shutil.copy2(path,backup)
 path.write_bytes(new)
helper.write_bytes(helper_bytes)
print('Applied research patch; original files backed up; no service restarted.')
'''

RUN = r'''import argparse,json,os,subprocess,sys,urllib.request
from pathlib import Path
p=argparse.ArgumentParser()
p.add_argument('--lab',type=Path,required=True)
p.add_argument('--probe',type=Path,required=True)
p.add_argument('--photo-a',type=Path,required=True)
p.add_argument('--photo-b',type=Path,required=True)
p.add_argument('--out',type=Path,required=True)
a=p.parse_args();root=Path(__file__).resolve().parent
case=json.loads((root/'cartoon_case.json').read_text());a.out.mkdir(parents=True,exist_ok=True)
http=urllib.request.build_opener(urllib.request.ProxyHandler({}))
for label,photo in [('A',a.photo_a),('B',a.photo_b)]:
 queue=json.load(http.open('http://127.0.0.1:8188/queue',timeout=10))
 if queue.get('queue_running') or queue.get('queue_pending'):raise SystemExit('ComfyUI busy; coordinate GPU before running')
 cmd=[sys.executable,str(a.probe),'--id-image',str(photo),'--prompt',case['prompt'],
      '--negative',case['negative'],'--steps','30','--seed','123456789',
      '--start-merge-step','5','--guidance-scale','5','--width','512','--height','896',
      '--out',str(a.out/(label+'_M3_cartoon.png'))]
 env=dict(os.environ,PHOTOMAKER_LAB=str(a.lab))
 result=subprocess.run(cmd,env=env)
 if result.returncode:raise SystemExit(result.returncode)
print('Return both raw PNGs and per-image JSON reports. Cartoon and identity reviews remain pending.')
'''


def build(review, out):
    with zipfile.ZipFile(review) as archive:
        originals = {'analyzer': archive.read('code_photomaker_insightface_package.py'),
                     'probe': archive.read('photomaker_probe.py')}
    edits = {'analyzer': fix_analyzer, 'probe': fix_probe}
    out.mkdir(parents=True, exist_ok=False)
    manifest = {}
    for role, data in originals.items():
        source = data.decode('utf-8').replace('\r\n', '\n')
        patched = edits[role](source).encode('utf-8')
        compile(patched, role, 'exec')
        name = role + '_patched.py'
        (out/name).write_bytes(patched)
        manifest[role] = {'payload':name, 'before_sha256':hashlib.sha256(data).hexdigest(),
                          'after_sha256':hashlib.sha256(patched).hexdigest()}
    (out/'manifest.json').write_text(json.dumps(manifest, indent=2))
    (out/'face_geometry.py').write_bytes((ROOT/'face_geometry.py').read_bytes())
    (out/'apply_windows.py').write_text(APPLY)
    (out/'run_cartoons.py').write_text(RUN)
    (out/'cartoon_case.json').write_text(json.dumps({'look':'M3','prompt':PROMPT,'negative':NEGATIVE,
        'reference_usage':'approved style target is for visual review only; not an input ID image',
        'status':'research_candidate_unreviewed'}, indent=2))
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--review', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    print(build(a.review, a.out))


if __name__ == '__main__':
    main()
