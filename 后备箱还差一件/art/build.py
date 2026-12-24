"""Package original renders and a renamed OFL UI subset. Run after text edits."""
import os, sys, subprocess, re
from pathlib import Path
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.misc.transform import Transform
from fontTools import subset
from math import radians

root=Path(__file__).resolve().parents[1]
work=root.parent/'output/game'
dist=root/'dist'
out=dist/'art'
src=Path(os.getenv('ART_DIR',work/'render'))
out.mkdir(exist_ok=True)
font=Path(os.getenv('UI_FONT',work/'resources/maoken.ttf'))

def title():
    f=TTFont(font)
    g=f.getGlyphSet()
    def glyph(char,x,y,size,rot,wide=1):
        p=SVGPathPen(g,ntos=lambda v:str(round(v,1)))
        # Size, slant, and offset are lettered individually.
        matrix=Transform().translate(x,y).rotate(radians(rot)).skew(radians(-5)).scale(size/900*wide,-size/900).translate(-512 if char!='！' else -213,-373)
        g[f.getBestCmap()[ord(char)]].draw(TransformPen(p,matrix))
        return p.getCommands()
    rows=[
        [('后',223,131,187,-6),('备',406,111,185,-1),('箱',591,103,185,4)],
        [('还',122,319,162,-7),('差',291,294,164,-4),('一',445,283,154,0,.83),('件',596,267,174,5),('！',722,246,179,8)]
    ]
    defs=''
    marks=''
    for i,row in enumerate(rows):
        path=''.join(glyph(*part) for part in row)
        defs+=f'<path id="r{i}" d="{path}"/>'
        def layer(x,y,color,d=0):
            attr=f' stroke="{color}" stroke-width="{d}"' if d else ''
            return f'<use xlink:href="#r{i}" x="{x}" y="{y}" fill="{color}"{attr}/>'
        marks+=layer(0,17,'#162b48',35)+layer(0,9,'#162b48',35)+layer(0,0,'#162b48',33)
        marks+=layer(0,9,'#126eab' if i==0 else '#cb5212',6)+layer(0,5,'#58c5fc' if i==0 else '#ff8223',2)
        marks+=layer(0,-1,'#fffbea' if i==0 else '#fff7b7')+layer(0,1,'url(#milk)' if i==0 else 'url(#honey)')
    svg=f'''<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 -26 799 505" width="799" height="505">
<defs><linearGradient id="milk" x1="0" x2="0" y1="0" y2="1"><stop stop-color="#fff"/><stop offset=".6" stop-color="#fffef1"/><stop offset="1" stop-color="#c3f2ff"/></linearGradient>
<linearGradient id="honey" x1="0" x2="0" y1="0" y2="1"><stop stop-color="#fff8a5"/><stop offset=".45" stop-color="#ffe02f"/><stop offset="1" stop-color="#ffac0a"/></linearGradient>{defs}</defs>
<g stroke-linecap="round" stroke-linejoin="round">{marks}</g></svg>'''
    (out/'title.svg').write_text(svg+'\n')

def letters():
    ui=''.join(p.read_text() for p in list(dist.glob('*.js'))+list(dist.glob('*.html'))+list(dist.glob('*.css')))
    keep=''.join(sorted(set(ui+'鸿蒙智行享界嗨马后备箱还差一件，。！？乘×－–第关步 %•←↑→↓·｜ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789')))
    f=TTFont(font)
    for tag in ['FFTM','GDEF','GPOS','GSUB','vhea','vmtx']:
        if tag in f:del f[tag]
    missing=[c for c in keep if ord(c)>256 and ord(c) not in f.getBestCmap()]
    if missing:print('Fallback',missing)
    opts=subset.Options()
    opts.name_IDs=[0,1,2,3,4,5,6,8,9,13,14]
    ss=subset.Subsetter(options=opts);ss.populate(text=keep);ss.subset(f)
    for a in f['name'].names:
        if a.nameID in [1,2,3,4,6,16,17]:
            val={1:'Roadtrip Heavy',2:'Regular',3:'Roadtrip Heavy 1',4:'Roadtrip Heavy',6:'RoadtripHeavy',16:'Roadtrip Heavy',17:'Regular'}[a.nameID]
            a.string=val.encode(a.getEncoding())
    f.flavor='woff2'
    f.save(out/'type.woff2')

def textures():
    names='case cooler sleep pack tote violet camera pink sage picnic scoot tripod orange surf guitar cake gift kite ski rod lake sea camp snow trunk badge star hint day hand map'.split()
    for n in names:
        photo=src/(n+'.png')
        if not photo.exists():raise FileNotFoundError(str(photo))
        large=n in ('lake','sea','camp','snow')
        subprocess.run(['cwebp','-quiet','-mt','-q','83' if large else '91','-m','5',str(photo),'-o',str(out/(n+'.webp'))],check=True)

def car():
    for i in range(17):
        # Smaller intermediate frames. A slow network can use the two end poses.
        still=i in (0,16)
        subprocess.run(['cwebp','-quiet','-q','91' if still else '78','-mt','-resize','0','800' if still else '452',str(src/f'g9-green-{i:02}.png'),'-o',str(out/f'g9-{i}.webp')],check=True)

if __name__=='__main__':
    for task in sys.argv[1:] or ['title','letters','textures','car']:
        {'title':title,'letters':letters,'textures':textures,'car':car}[task]()
