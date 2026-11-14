"""Build calibrated PNG layers and sample composites from the reviewed prototype."""
from pathlib import Path
import json
import sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps
try:
    import cv2
except ImportError:
    sys.path.append('/Applications/DevEco_Testing_for_App.app/Contents/Python/lib/python3.12/site-packages')
    import cv2

ROOT = Path(__file__).resolve().parents[1]
PROJ = ROOT.parent
WORK = ROOT/'制作'
ASSETS = ROOT/'assets'
SIZE = 1254
G9 = PROJ/'车辆母版/享界G9/墨岭绿_母版候选_V1.png'
COLORS = [('green','墨岭绿'), ('red','寰宇红'), ('gold','旷野金'), ('grey','极地灰'), ('black','曜石黑')]

def prepare_cars():
    car = Image.open(G9).convert('RGBA')
    car.save(ASSETS/'g9-green.png')
    rgb = np.asarray(car.convert('RGB')).astype('float32')/255
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
    alpha = np.asarray(Image.open(WORK/'G9漆面.png').convert('L'))[...,None]/255
    # Paired official views use identical framing. Sample central painted panels only.
    def official(name):
        source = next((PROJ.parent/'车型及颜色参考/享界 G9'/name).glob('*_003.jpg'))
        im = Image.open(source).convert('RGB')
        w,h=im.size
        im=im.crop(((w-2050)//2,(h-1180)//2,(w+2050)//2,(h+1180)//2)).resize((1400,806))
        patches = [np.asarray(im.crop(r)).reshape(-1,3) for r in
                   [(202,357,250,461),(285,355,408,459),(844,392,946,503),(1028,392,1127,470),(535,310,700,319)]]
        data=np.concatenate(patches).astype('float32')[None,...]/255
        return cv2.cvtColor(data,cv2.COLOR_RGB2LAB)[0]
    src=official('墨岭绿')
    for code,name in COLORS[1:]:
        dst=official(name)
        # Select a matched midtone on each reference, preserve warm local reflections.
        keep=(src[:,0]>np.percentile(src[:,0],30)) & (src[:,0]<np.percentile(src[:,0],82))
        delta=np.median((dst-src)[keep],axis=0)
        l=lab[:,:,0]
        strength=np.minimum(1,l/13) * np.clip((99-l)/54,0,1)
        # Studio references have neutral illumination. Compensate the warm maquette
        # master in chroma while leaving specular highlights on the lit panels.
        color_trim={'gold':(-8,3,3),'black':(-2,1,-2),'grey':(1,1,-3),'red':(1,5,-4)}
        delta+=np.array(color_trim[code])
        corrected=lab+delta[None,None,:]*strength[...,None]
        out=cv2.cvtColor(corrected.astype('float32'),cv2.COLOR_LAB2RGB)*255
        base=np.asarray(car.convert('RGB'))
        picture=Image.fromarray(np.uint8(np.clip(np.rint(base*(1-alpha)+out*alpha),0,255)))
        picture.putalpha(car.getchannel('A'));picture.save(ASSETS/f'g9-{code}.png')
        print(name,delta)

def prepare_person():
    im=Image.open(PROJ/'享界G9_墨岭绿_可爱立体原型_V2.png').convert('RGB')
    rgb=np.array(im)
    # Initial outline for local foreground matting of the actual approved pose.
    outline=[(850,155),(872,160),(898,174),(921,183),(948,206),(965,233),(980,259),(983,286),(969,313),(953,333),(953,349),(944,366),(922,377),(909,392),(906,409),(913,422),(936,434),(956,448),(967,471),(979,494),(986,515),(1001,539),(1013,565),(1027,585),(1024,609),(1012,631),(991,645),(990,693),(988,735),(994,783),(1008,814),(1030,840),(1044,849),(1064,866),(1072,888),(1062,920),(1059,965),(1047,1004),(1027,1025),(1004,1034),(1007,1048),(990,1058),(956,1062),(903,1061),(852,1050),(844,1041),(847,1018),(854,1006),(843,992),(830,987),(825,973),(827,952),(821,935),(825,919),(819,901),(828,882),(832,861),(833,828),(837,792),(837,760),(834,733),(832,701),(824,675),(817,657),(795,665),(779,650),(774,629),(748,616),(723,603),(715,581),(706,561),(700,538),(702,517),(708,489),(718,467),(735,446),(758,431),(782,420),(812,412),(805,408),(784,404),(764,391),(751,374),(739,374),(728,368),(719,349),(718,331),(702,322),(696,311),(694,295),(689,283),(691,261),(698,239),(710,218),(729,206),(733,187),(750,176),(773,169),(797,165),(818,168)]
    seed=np.zeros((SIZE,SIZE),np.uint8)
    cv2.fillPoly(seed,[np.array(outline)],255)
    def kernel(n):return cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(n,n))
    trim=np.full(seed.shape,cv2.GC_BGD,np.uint8)
    trim[cv2.dilate(seed,kernel(21))>0]=cv2.GC_PR_BGD
    trim[seed>0]=cv2.GC_PR_FGD
    trim[cv2.erode(seed,kernel(25))>0]=cv2.GC_FGD
    cv2.setRNGSeed(1); cv2.grabCut(rgb,trim,None,np.zeros((1,65)),np.zeros((1,65)),6,cv2.GC_INIT_WITH_MASK)
    matte=np.uint8((trim%2)*255)
    # Keep only the main connected component.
    _,labels,stats,_=cv2.connectedComponentsWithStats(matte,8)
    matte=np.uint8((labels==1+np.argmax(stats[1:,cv2.CC_STAT_AREA]))*255)
    matte=cv2.GaussianBlur(matte,(3,3),0.55)
    cut=Image.fromarray(rgb).convert('RGBA');cut.putalpha(Image.fromarray(matte))
    collar=[(0,500),(696,487),(754,432),(783,421),(813,414),(819,409),(831,410),(844,415),(854,426),(869,435),(889,438),(901,436),(901,421),(899,411),(905,411),(912,422),(925,428),(962,447),(1254,510),(1254,1254),(0,1254)]
    m=Image.new('L',(SIZE,SIZE));ImageDraw.Draw(m).polygon(collar,fill=255)
    body=cut.copy();body.putalpha(Image.fromarray(np.minimum(matte,np.array(m))))
    head=cut.copy();head.putalpha(Image.fromarray(np.minimum(matte,255-np.array(m))))
    body.save(ASSETS/'body.png');head.save(ASSETS/'original-head.png')
    # The new head is fitted by its neck to the original collar; the shirt covers its base.
    raw=Image.open(WORK/'直发测试头部_生成原图.png').convert('RGBA')
    a=np.asarray(raw.getchannel('A')); ys,xs=np.where(a>160)
    bounds=(xs.min(),ys.min(),xs.max()+1,ys.max()+1)
    new=raw.crop(bounds)
    target_h=287; new=new.resize((round(target_h*new.width/new.height),target_h),Image.Resampling.LANCZOS)
    fitted=Image.new('RGBA',(SIZE,SIZE))
    fitted.alpha_composite(new,(870-new.width//2,445-target_h))
    fitted.save(ASSETS/'new-head.png')

def transformed(layer,scale,dx,dy):
    if scale==1 and dx==0 and dy==0:return layer
    r=Image.new('RGBA',(SIZE,SIZE))
    r.alpha_composite(layer.resize((round(SIZE*scale),round(SIZE*scale)),Image.Resampling.LANCZOS),(dx,dy))
    return r

def compose():
    jobs={}
    for code,name in COLORS:jobs['g9-'+code]=('享界G9',name,[17,320,1222],[0.94,91,57])
    jobs['s800-gold']=('尊界S800典藏大观','旭日曜金',[18,555,1220],[0.78,171,226])
    for key,(model,name,car_pos,pers_pos) in jobs.items():
        scene=Image.open(ASSETS/'court.png').convert('RGBA')
        car=Image.open(ASSETS/(key+'.png')).convert('RGBA')
        bbox=car.getchannel('A').point(lambda x:255 if x>10 else 0).getbbox();car=car.crop(bbox)
        x,y,w=car_pos; car=car.resize((w,round(w*car.height/car.width)),Image.Resampling.LANCZOS)
        # Soft underbody shadow follows this model's wheel ground plane.
        bottom=y+car.height
        mask=Image.new('L',scene.size);pen=ImageDraw.Draw(mask)
        pen.polygon([(x+20,bottom-26),(x+80,bottom+9),(x+w*.49,bottom+12),(x+w*.98,bottom-68),(x+w,bottom-104),(x+w*.69,bottom-107)],fill=108)
        shadow=Image.new('RGBA',scene.size,(45,31,23));shadow.putalpha(mask.filter(ImageFilter.GaussianBlur(10)))
        scene.alpha_composite(shadow)
        contacts=[(.12,.955,.07),(.51,.992,.075),(.927,.892,.05)] if key.startswith('g9-') else [(.12,.94,.065),(.433,.996,.072),(.91,.93,.05)]
        contact=Image.new('L',scene.size)
        for cx,cy,half in contacts:
            px=x+cx*w; py=y+cy*car.height
            ImageDraw.Draw(contact).ellipse((px-half*w,py-7,px+half*w,py+5),fill=154)
        local_shadow=Image.new('RGBA',scene.size,(46,30,18))
        local_shadow.putalpha(contact.filter(ImageFilter.GaussianBlur(3)))
        scene.alpha_composite(local_shadow);scene.alpha_composite(car,(x,y))
        body=Image.open(ASSETS/'body.png')
        scale,dx,dy=pers_pos
        shoe=Image.new('L',scene.size);ImageDraw.Draw(shoe).ellipse((839,1037,1020,1060),fill=119)
        sh=Image.new('RGBA',scene.size,(49,28,15));sh.putalpha(shoe.filter(ImageFilter.GaussianBlur(5)))
        scene.alpha_composite(transformed(sh,scale,dx,dy))
        # Store review bases for 1:1 browser and file composites.
        scene.convert('RGB').save(ASSETS/(key+'-scene.jpg'),quality=96,subsampling=0)
        scene=Image.open(ASSETS/(key+'-scene.jpg')).convert('RGBA')
        for head,tag in [('original-head','原型人物'),('new-head','新照片')]:
            person=Image.alpha_composite(Image.open(ASSETS/(head+'.png')),body)
            scene2=Image.alpha_composite(scene,transformed(person,*pers_pos))
            scene2.convert('RGB').save(ROOT/'成片'/f'{model}_{name}_{tag}.png')
    (ASSETS/'layout.json').write_text(json.dumps({k:{'car':v[2],'person':v[3]} for k,v in jobs.items()},ensure_ascii=False,indent=2))
if __name__=='__main__':
    prepare_cars();prepare_person();compose()
