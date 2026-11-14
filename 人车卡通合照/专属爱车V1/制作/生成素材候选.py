"""Generate a single new body/scene candidate from the versioned preset. No promotion."""
import argparse,base64,io,json,os,urllib.request,uuid
from pathlib import Path
from PIL import Image
HERE=Path(__file__).resolve().parent
presets=json.loads((HERE/'素材提示词.json').read_text())
p=argparse.ArgumentParser();p.add_argument('preset',choices=presets);p.add_argument('--generate',action='store_true');args=p.parse_args()
spec=presets[args.preset];ref=Image.open(HERE/spec['reference'])
if spec['kind']=='body':ref=ref.crop(ref.getchannel('A').getbbox())
ref.thumbnail((1152,1152));buf=io.BytesIO();ref.save(buf,'PNG')
if not args.generate:
    print(spec['kind'],args.preset,ref.size,spec['prompt']);raise SystemExit()
key=os.environ.get('DASHSCOPE_API_KEY');ws=os.environ.get('DASHSCOPE_WORKSPACE_ID')
if not(key and ws):raise SystemExit('需要配置北京地域百炼 API Key 和业务空间 ID。')
uri='data:image/png;base64,'+base64.b64encode(buf.getvalue()).decode()
payload={'model':'qwen-image-2.1-pro','input':{'messages':[{'role':'user','content':[{'image':uri},{'text':spec['prompt']}]}]},'parameters':{'size':'1024*1536' if spec['kind']=='body' else '1254*1254','n':1,'watermark':False}}
endpoint=f'https://{ws}.cn-beijing.maas.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation'
req=urllib.request.Request(endpoint,headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'},data=json.dumps(payload).encode())
with urllib.request.urlopen(req,timeout=220) as f:result=json.load(f)
url=next(x['image'] for x in result['output']['choices'][0]['message']['content'] if 'image' in x)
if not url.startswith('https://'):raise ValueError('结果不是 HTTPS 图片。')
with urllib.request.urlopen(url,timeout=60) as f:im=Image.open(io.BytesIO(f.read())).copy()
if spec['kind']=='body' and ('A' not in im.getbands() or im.getchannel('A').getextrema()[0]!=0):raise ValueError('身体缺少透明背景，未入库。')
out=HERE/'待审素材'/f'{args.preset}-{uuid.uuid4().hex[:10]}.png';out.parent.mkdir(exist_ok=True);im.save(out);print(out)
