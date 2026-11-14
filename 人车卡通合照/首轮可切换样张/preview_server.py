"""Local review server. Cloud requests happen only after the Generate action."""
import base64
import io
import json
import os
import threading
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from PIL import Image, ImageOps, UnidentifiedImageError

ROOT = Path(__file__).resolve().parent
TOKEN = os.getenv('DASHSCOPE_API_KEY','')
WORKSPACE = os.getenv('DASHSCOPE_WORKSPACE_ID','')
MODEL = 'qwen-image-2.1-pro'
PORT = int(os.getenv('PORTRAIT_PREVIEW_PORT','8765'))
PROMPT = ('图一提供本人特征，图二只提供三头半身比例的可爱立体公仔风格和朝向。'
          '保持图一本人脸型、眉眼、发型和原有眼镜。生成完整孤立的卡通头部和一小段窄脖子，'
          '无肩膀、衣服、底座。头和视线向画面左侧转35度，轻微闭嘴笑，左上暖阳，'
          '与图二相同的圆润脸颊、成束头发与玩偶质感。头发、耳朵完整，四周留白，'
          '背景必须是真实的透明通道，输出包含alpha的PNG。')
def data_url(data, mime):
    return 'data:'+mime+';base64,'+base64.b64encode(data).decode()
def generate(photo):
    with Image.open(io.BytesIO(photo)) as im:
        if im.width*im.height>40_000_000:raise ValueError('照片尺寸过大。')
        im=ImageOps.exif_transpose(im).convert('RGB')
        im.thumbnail((1400,1400));buffer=io.BytesIO();im.save(buffer,'JPEG',quality=90)
    style=(ROOT/'制作/风格与朝向.png').read_bytes()
    content=[{'image':data_url(buffer.getvalue(),'image/jpeg')},{'image':data_url(style,'image/png')},{'text':PROMPT}]
    payload={'model':MODEL,'input':{'messages':[{'role':'user','content':content}]},'parameters':{'n':1,'size':'1024*1024','watermark':False}}
    url='https://'+WORKSPACE+'.cn-beijing.maas.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation'
    req=urllib.request.Request(url,data=json.dumps(payload).encode(),headers={'Authorization':'Bearer '+TOKEN,'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=220) as res:result=json.load(res)
    parts=result['output']['choices'][0]['message']['content']
    output=next(p['image'] for p in parts if 'image'in p)
    if not output.startswith('https://'):raise ValueError('服务没有返回可读取的结果图。')
    with urllib.request.urlopen(output,timeout=60) as res: raw=Image.open(io.BytesIO(res.read(25_000_000))).convert('RGBA')
    alpha=raw.getchannel('A');box=alpha.point(lambda a:255 if a>150 else 0).getbbox()
    if alpha.histogram()[0]<raw.width*raw.height*.07 or not box:raise ValueError('此次返回的头部缺少透明背景，请重新生成。')
    head=raw.crop(box);head=head.resize((round(287*head.width/head.height),287),Image.Resampling.LANCZOS)
    if head.width>460:raise ValueError('此次结果的头部比例异常，请重新生成。')
    layer=Image.new('RGBA',(1254,1254));layer.alpha_composite(head,(870-head.width//2,158))
    buf=io.BytesIO();layer.save(buf,'PNG');return buf.getvalue()
class Handler(SimpleHTTPRequestHandler):
    def __init__(self,*args,**kwargs):super().__init__(*args,directory=str(ROOT),**kwargs)
    def reply(self,status,mime,body):
        self.send_response(status);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(body)
    def json_reply(self,status,obj):self.reply(status,'application/json; charset=utf-8',json.dumps(obj).encode())
    def do_GET(self):
        if self.path=='/api/status':return self.json_reply(200,{'configured':bool(TOKEN and WORKSPACE)})
        p=urllib.parse.unquote(urllib.parse.urlsplit(self.path).path)
        if '..' in p.split('/') or not (p in ('/','/index.html','/style.css','/catalog.js','/preview.js') or
            (p.startswith(('/assets/','/成片/')) and Path(p).suffix in ('.png','.jpg'))):
            return self.send_error(404)
        super().do_GET()
    def allowed_origins(self):
        return [f'http://{host}:{PORT}' for host in ('localhost','127.0.0.1')]
    def do_POST(self):
        if self.path!='/api/head':return self.send_error(404)
        if self.headers.get('Origin') not in self.allowed_origins():
            return self.json_reply(403,{'error':'请在本地预览页发起生成。'})
        if not (TOKEN and WORKSPACE):return self.json_reply(503,{'error':'尚未配置百炼账号。'})
        try:
            n=int(self.headers.get('Content-Length','0'))
            if not 0<n<=16_000_000:raise ValueError('请选择小于 16 MB 的照片。')
            output=generate(self.rfile.read(n));self.reply(200,'image/png',output)
        except (UnidentifiedImageError,Image.DecompressionBombError):self.json_reply(400,{'error':'无法读取该照片。'})
        except ValueError as e:self.json_reply(422,{'error':str(e)})
        except urllib.error.HTTPError as e:self.json_reply(502,{'error':f'生图服务返回 {e.code}，请核查地域、模型权限与余额。'})
        except (OSError,KeyError,IndexError,StopIteration):self.json_reply(502,{'error':'生图服务未返回可用头部，请重试。'})
if __name__=='__main__':
    httpd=ThreadingHTTPServer(('127.0.0.1',PORT),Handler)
    url=f'http://127.0.0.1:{PORT}/'
    print('本地预览 '+url,flush=True)
    if os.getenv('PORTRAIT_OPEN_BROWSER','1')=='1':threading.Timer(.3,webbrowser.open,args=(url,)).start()
    httpd.serve_forever()
