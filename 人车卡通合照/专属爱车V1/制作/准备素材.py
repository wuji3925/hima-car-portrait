"""Build offline assets, selection manifest and the production inventory."""
from pathlib import Path
import csv
import json
from PIL import Image, ImageDraw, ImageFilter
root=Path(__file__).resolve().parents[1]
project=root.parents[1]
previous=root.parent/'首轮可切换样张'
src=previous/'assets'
target=root/'移动网页/assets'
models={'g9':('享界 G9',{'green':'墨岭绿','gold':'旷野金','red':'寰宇红','grey':'极地灰','black':'曜石黑'}),
        's800':('尊界 S800 Grand Design 典藏大观',{'gold':'旭日曜金'})}
layout=json.loads((src/'layout.json').read_text())
data={'vehicles':[],'layers':{},'styles':['varsity','workwear'],'scenes':['court','coast']}
S=1254
def cut(im):
    return im.getchannel('A').point(lambda x:255 if x>10 else 0).getbbox()
def pack(k,im,area=None):
    if area is None:area=cut(im) if im.mode=='RGBA' else (0,0,S,S)
    x,y,r,b=area
    im=im.crop(area);im.thumbnail((1000,1000),Image.Resampling.LANCZOS)
    # Clear RGB values under transparent pixels before lossy encoding.
    if im.mode=='RGBA':
        clean=Image.new('RGBA',im.size);clean.alpha_composite(im);im=clean
    im.save(target/(k+'.webp'),quality=92,method=5)
    data['layers'][k]=[x,y,r-x,b-y]
for code,(name,colors) in models.items():
    data['vehicles'].append({'id':code,'name':name,'colors':colors,'person':layout[code+'-'+next(iter(colors))]['person']})
    for color in colors:
        k=code+'-'+color
        img=Image.open(src/(k+'.png')).convert('RGBA');img=img.crop(cut(img))
        x,y,w=layout[k]['car'];img=img.resize((w,round(w*img.height/img.width)),Image.Resampling.LANCZOS)
        bottom=y+img.height; mask=Image.new('L',(S,S))
        ImageDraw.Draw(mask).polygon([(x+20,bottom-26),(x+80,bottom+9),(x+w*.49,bottom+12),(x+w*.98,bottom-68),(x+w,bottom-104),(x+w*.69,bottom-107)],fill=108)
        layer=Image.new('RGBA',(S,S),(45,31,23));layer.putalpha(mask.filter(ImageFilter.GaussianBlur(10)))
        contacts=[(.12,.955,.07),(.51,.992,.075),(.927,.892,.05)] if code=='g9' else [(.12,.94,.065),(.433,.996,.072),(.91,.93,.05)]
        m=Image.new('L',(S,S))
        for cx,cy,half in contacts:
            px=x+cx*w;py=y+cy*img.height
            ImageDraw.Draw(m).ellipse((px-half*w,py-7,px+half*w,py+5),fill=154)
        sh=Image.new('RGBA',(S,S),(46,30,18));sh.putalpha(m.filter(ImageFilter.GaussianBlur(3)))
        layer.alpha_composite(sh); layer.alpha_composite(img,(x,y));pack(k,layer)
for k,f in [('court',src/'court.png'),('coast',root/'制作/海岸平台.png')]:
    pack(k,Image.open(f).convert('RGB').resize((S,S),Image.Resampling.LANCZOS))
for k in ('new-head','original-head'):pack(k,Image.open(src/(k+'.png')).convert('RGBA'))
pack('varsity',Image.open(src/'body.png').convert('RGBA'))
raw=Image.open(root/'制作/工装身体.png').convert('RGBA');raw=raw.crop(cut(raw));h=650
raw=raw.resize((round(raw.width*h/raw.height),h),Image.Resampling.LANCZOS)
body=Image.new('RGBA',(S,S));body.alpha_composite(raw,(728,408))
# The rear half of a generated collar may cover the neck. Open its inner seam
# so the skin layer ends behind the shirt's real front lip.
alpha=body.getchannel('A')
opening=Image.new('L',(S,S),255)
ImageDraw.Draw(opening).polygon([(830,397),(888,401),(902,422),(902,437),(897,441),(890,442),(878,441),(865,438),(854,433),(846,427),(841,421),(837,417)],fill=0)
from PIL import ImageChops
body.putalpha(ImageChops.multiply(alpha,opening.filter(ImageFilter.GaussianBlur(.6))))
pack('workwear',body)
hero=Image.open(previous/'成片/享界G9_墨岭绿_原型人物.png');hero.thumbnail((840,840));hero.save(target/'cover.webp',quality=90)
known=(previous/'catalog.js').read_text().split('const preparedPhotos = ')[1].strip().rstrip(';')
data['photos']=json.loads(known)
(root/'移动网页/catalog.js').write_text('window.Garage = '+json.dumps(data,ensure_ascii=False)+';\n')
with (project/'车型及颜色参考_归档记录/车型颜色汇总.csv').open(encoding='utf-8-sig') as f, (root/'车型制作台账.csv').open('w',encoding='utf-8-sig',newline='') as out:
    writer=csv.writer(out);writer.writerow(['车型','车色','归档参考图数','样机车辆ID','制作状态','上线审核','参考图目录'])
    for row in csv.DictReader(f):
        name,col=row['车型'],row['颜色']
        key=next((k+'-'+c for k,(n,cols) in models.items() for c,val in cols.items() if n==name and val==col),'')
        source=project/'车型及颜色参考'/name/col
        assert len([p for p in source.iterdir() if p.suffix.lower() in ('.jpg','.jpeg','.png','.webp')])==int(row['图片数'])
        writer.writerow([name,col,row['图片数'],key,'母版样张已入开发池' if key else '待制作','待品牌核对' if key else '未提交',str(source.relative_to(project))])
