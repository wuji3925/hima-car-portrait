"""Serve the same test flow locally with the project's existing photo-to-head provider."""
import ipaddress
import subprocess
import os
import sys
import threading
import webbrowser
from pathlib import Path
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote,urlsplit
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'首轮可切换样张'))
import preview_server as provider
PORT=int(os.environ.get('GARAGE_PORT','8786'))
provider.PORT=PORT
class Handler(provider.Handler):
    def __init__(self,*args,**kwargs):
        SimpleHTTPRequestHandler.__init__(self,*args,directory=str(ROOT/'移动网页'),**kwargs)
    def allowed_origins(self):
        return super().allowed_origins()+[f'http://{self.server.server_address[0]}:{PORT}']
    def do_GET(self):
        path=unquote(urlsplit(self.path).path)
        if path=='/runtime.js':
            code=(ROOT/'制作/联调适配.js').read_text()
            if not (provider.TOKEN and provider.WORKSPACE):code+='\nwindow.createPersonalHead=null;'
            return self.reply(200,'application/javascript;charset=utf-8',code.encode())
        if path=='/api/status':return self.json_reply(200,{'configured':bool(provider.TOKEN and provider.WORKSPACE)})
        if path not in ('/','/index.html','/style.css','/catalog.js','/app.js','/vendor/sha256.min.js') and not (path.startswith('/assets/') and '..' not in path and path.endswith('.webp')):
            return self.send_error(404)
        SimpleHTTPRequestHandler.do_GET(self)
if __name__=='__main__':
    server=ThreadingHTTPServer(('127.0.0.1',PORT),Handler);url=f'http://127.0.0.1:{PORT}/'
    print(url,flush=True)
    if '--lan' in sys.argv:
        # Bind only the current private Wi-Fi address, in addition to loopback.
        iface=subprocess.run(['route','-n','get','default'],capture_output=True,text=True).stdout
        network=next((line.split()[-1] for line in iface.splitlines() if 'interface:' in line),'en0')
        addr=subprocess.run(['ipconfig','getifaddr',network],capture_output=True,text=True).stdout.strip()
        if addr and ipaddress.ip_address(addr).is_private and not ipaddress.ip_address(addr).is_loopback:
            peer=ThreadingHTTPServer((addr,PORT),Handler)
            threading.Thread(target=peer.serve_forever,daemon=True).start()
            print(f'同一 Wi-Fi 的手机访问 http://{addr}:{PORT}/',flush=True)
    if os.getenv('GARAGE_OPEN_BROWSER','1')=='1':threading.Timer(.4,webbrowser.open,args=(url,)).start()
    server.serve_forever()
