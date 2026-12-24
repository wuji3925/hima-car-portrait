"""Miniature 享界 G9 with a working side-hinged tailgate. The nose points to +Y."""
import sys,os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import studio
from studio import *
from haima import pony
from luggage import shell,roll,cooler

colors={'green':'157161','red':'ae2042','gold':'dcad78','gray':'526689','black':'25334c'}
name=os.getenv('PAINT','green')
paint=mat(colors[name],.228,.25,.486)
edge=mat('d8e4ef',.214,.5,.258)
silver=mat('e4eff4',.271,.22,.16)
obsidian=mat('142537',.29,.16,.21)
shade=mat('203b50',.24,.22,.29)
highlight=mat('476579',.28,.19,.14)
red=mat('fa1b19',.23,0,.29,.57)

def label(x,y,z,content,size,color,spacing=1):
    f=ROOT.parent/'output/game/resources/maoken.ttf'
    font=bpy.data.curves.new("lettering","FONT")
    font.body=content
    if f.exists():font.font=bpy.data.fonts.load(str(f)) if not bpy.data.fonts.get('Trip') else bpy.data.fonts['Trip']
    font.font.name='Trip'
    font.align_x='CENTER';font.align_y='CENTER'
    font.size=size;font.space_character=spacing;font.extrude=.006
    font.materials.append(mat(color) if isinstance(color,str) else color)
    ob=bpy.data.objects.new('letters',font);S.collection.objects.link(ob)
    ob.matrix_world=studio.xf@Matrix.Translation((x,y,z))

def tyre(d,y):
    with place(2.275*d,y,.762,ry=90*d):
        disc(0,0,0,.766,.602,'182130',.145)
        ring(0,0,.253,.632,.075,'202736')
        ring(0,0,.281,.571,.026,'101b27')
        disc(0,0,.313,.525,.07,'435060')
        disc(0,0,.345,.493,.054,edge)
        disc(0,0,.381,.444,.042,'283445')
        for n in range(6):
            with place(rz=n*60):
                slab([(-.081,.133),(-.122,.371),(-.036,.458),(.147,.402),(.05,.146)],.411,.061,silver,.021)
                box(-.071,.362,.446,.025,.151,.012,'7c8a91')
        disc(0,0,.441,.233,.084,silver,.025)
        disc(0,0,.491,.13,.046,shade)
        disc(0,0,.518,.091,.021,chrome)
    with place(d*2.428,y,.772,ry=d*90):
        for r,v,m in [(.869,.082,paint),(.811,.052,obsidian)]:
            wire([(-d*r*sin(i*pi/16),r*cos(i*pi/16),0) for i in range(17)],v,m)

def lamp(d):
    with place(d*2.082,-2.662,2.015,rx=90):
        rr(0,0,0,.594,1.256,.219,.138,edge,.066)
        rr(0,0,.096,.526,1.189,.166,.117,'501626',.054)
        rr(0,0,.159,.487,1.134,.099,.109,'241c2d',.047)
        for i in [-1,1]:
            for j in range(3):
                rr(0,.057*(j-1),.207,.283-.045*abs(j-1),.024,.013,.011,'ab1922')
            with place(0,.302*i,.182):
                disc(0,0,.021,.243,.07,'820e18',.027)
                ring(0,0,.068,.192,.043,red)
                ring(0,0,.101,.199,.012,'ff9c70')
                disc(0,0,.071,.139,.067,'182335')
                ring(0,0,.11,.086,.019,chrome)
                disc(0,0,.119,.071,.026,'8ba3b1')
                bead(-.048,.039,.139,.019,glint)

def shellbody():
    box(0,.282,1.094,4.762,5.932,.832,obsidian,.314)
    box(0,.434,1.863,4.886,6.112,1.615,paint,.364)
    box(0,.598,2.224,4.805,5.923,1.016,paint,.243)
    box(0,-.194,2.979,4.585,4.864,1.858,paint,.284)
    with place(0,2.095,3.213,rx=21):
        box(0,0,0,4.468,.619,1.449,paint,.17)
        box(0,.19,0,4.404,.35,1.25,obsidian,.149)
    box(0,-.238,3.852,4.598,4.861,.357,paint,.166)
    roof=mat('233c52',.567)
    roof.node_tree.nodes['Principled BSDF'].inputs['Specular IOR Level'].default_value=.034
    box(0,-.24,4.015,3.424,3.948,.061,roof,.029)
    box(0,2.064,3.971,.745,.426,.185,paint,.084)
    box(0,2.26,3.982,.585,.062,.091,obsidian,.028)
    box(0,-2.488,3.838,4.203,.514,.209,paint,.097)
    box(0,-2.726,3.826,1.682,.069,.086,'9e1b2a',.032)
    # Side glass, reverse L-pillar, flush handles and bright rocker panel.
    for d in [-1,1]:
        for y in [-1.492,2.301]:tyre(d,y)
        box(d*2.272,.205,3.212,.144,3.718,1.084,obsidian,.07)
        for y,w in [(-.443,1.407),(.979,1.33)]:
            box(2.332*d,y,3.216,.079,w,1.007,shade,.039)
        with place(d*2.330,0,0,ry=d*90):
            slab([(-d*z,y) for y,z in [(1.58,2.695),(2.41,2.695),(2.06,3.73),(1.58,3.73)]],0,.087,shade,.031)
        for y in [-1.384,.277,1.689]:
            box(2.349*d,y,3.183,.102,.098,1.006,obsidian,.047)
        for y in [-.844,.618]:
            with place(d*2.374,y,3.248,ry=90*d):
                for j in [0,.193]:
                    with place(0,j,0,rz=21*d):box(0,0,0,.863,.079 if j else .146,.014,highlight,.007)
        box(d*2.372,.425,2.687,.083,3.716,.086,silver,.041)
        box(d*2.345,-1.384,3.226,.132,.388,1.179,edge,.064)
        box(d*2.246,-1.998,3.14,.156,.807,1.279,paint,.069)
        with place(d*2.328,-1.97,2.782,ry=90*d,rz=0):
            with place(rz=-90*d):label(0,0,0,'STELATO',.106,chrome,1.04)
        box(d*2.388,-.466,2.196,.13,1.595,.806,paint,.061)
        box(d*2.388,1.229,2.196,.13,1.696,.806,paint,.061)
        for yy in [-.871,.809]:
            box(2.461*d,yy,2.409,.08,.487,.166,obsidian,.039)
            box(2.514*d,yy,2.437,.066,.433,.08,chrome,.029)
        box(d*2.413,.359,.918,.194,2.124,.294,edge,.093)
        box(d*2.519,.359,.914,.039,1.949,.039,'576378',.017)
        stick((2.352*d,1.885,2.731),(2.667*d,1.841,2.916),.089,obsidian)
        box(2.767*d,1.929,2.944,.564,.342,.397,paint,.148)
        box(2.76*d,1.794,2.944,.465,.196,.326,obsidian,.091)
        box(2.761*d,1.689,2.941,.387,.063,.225,'91b8c8',.029)
        for yy in [-1.728,1.537]:box(d*1.79,yy,4.011,.184,.461,.105,edge,.045)
        box(d*1.79,-.083,4.064,.144,3.77,.095,obsidian,.046)
        box(d*2.033,-2.367,2.647,.648,.552,2.212,paint,.236)
        lamp(d)
    # Back sill with two reflectors and model plate.
    box(0,-2.549,.998,4.829,.654,.716,obsidian,.205)
    box(0,-2.631,1.136,4.621,.624,.511,edge,.147)
    box(0,-2.617,.772,3.337,.453,.208,'212b3b',.091)
    for d in [-1,1]:
        box(d*1.553,-2.939,1.205,.914,.091,.121,'782026',.045)
        box(d*1.553,-2.981,1.21,.796,.042,.067,red,.019)
        with place(d*1.535,-2.942,1.028,rx=90):disc(0,0,0,.047,.02,'58687a')
    with place(0,-2.944,1.068,rx=90):
        rr(0,0,0,1.683,.561,.137,.113,silver,.052)
        rr(0,0,.086,1.568,.466,.092,.082,obsidian,.038)
        label(0,.015,.14,'享界 G9',.341,'fff8dc',1.025)
        for x in [-.679,.679]:disc(x,.032,.15,.026,.039,chrome)
    # Deep boot cutaway.
    with place(0,-2.566,2.565,rx=90):
        rr(0,0,0,3.784,2.402,.23,.269,'17232e',.085)
        rr(0,0,.095,3.634,2.302,.176,.24,'2f4252',.065)
        rr(0,0,.177,3.492,2.148,.091,.166,'142a3a',.043)
        for x in [-1.113,0,1.113]:
            rr(x,.633,.235,.929,.53,.19,.13,'9d7348',.07)
            rr(x,.645,.285,.852,.439,.12,.087,'bd915e',.052)
    box(0,-2.795,1.476,3.538,.479,.196,obsidian,.086)
    with place(-1.262,-2.668,2.104,rx=90,rz=2,ry=-4,s=.54):
        shell('ffba1d','c47212')
    with place(1.064,-2.627,2.053,rx=90,rz=8,ry=2,s=.543):
        cooler()
    with place(1.101,-2.619,2.832,rx=90,rz=-5,ry=-4,s=.49):
        roll('fe785c','7a331d')

def door():
    with place(0,-2.969,2.552,rx=90):
        rr(0,0,0,3.694,2.425,.318,.217,paint,.106)
        rr(0,.652,.139,3.53,1.049,.101,.174,obsidian,.047)
        rr(0,.66,.181,3.422,.926,.061,.152,shade,.029)
        for i in [-1,1]:
            with place(i*1.263,.635,.223,rz=-22):rr(0,0,0,.161,.746,.022,.055,highlight)
        rr(0,.004,.162,3.664,.305,.108,.047,edge,.029)
        rr(-1.491,-.578,.197,.193,.503,.073,.074,obsidian,.031)
        rr(-1.564,-.574,.237,.121,.471,.064,.058,paint,.024)
        disc(0,0,.341,1.106,.448,obsidian,.134)
        disc(0,0,.546,1.014,.195,paint,.082)
        rr(0,.009,.631,2.083,.314,.101,.059,silver,.036)
        label(0,.025,.697,'S T E L A T O',.202,obsidian,1.04)
        label(1.471,-.966,.172,'享界 G9',.133,edge)
        label(-1.463,-.966,.172,'北京汽车',.132,edge)
        # Inside trim visible when the door has swung out to the right.
        rr(0,.636,-.147,3.524,1.031,.123,.145,obsidian,.054)
        rr(0,.636,-.208,3.342,.893,.051,.119,shade,.023)
        rr(0,-.553,-.182,3.388,1.192,.181,.162,'4f5c64',.077)
        rr(0,-.516,-.269,3.096,.857,.096,.103,obsidian,.044)
        rr(0,-.516,-.343,2.863,.667,.069,.098,'ae7d4a',.032)
        for dx in [-1.123,1.123]:
            rr(dx,-.359,-.377,.189,.361,.058,.068,silver,.021)
        rr(-.092,-.154,-.337,.692,.157,.097,.051,'c2c5ce',.036)

def record(f):
    before=set(S.objects);f()
    return [(o,o.matrix_world.copy()) for o in set(S.objects)-before]

def passenger():
    with place(-.105,-3.13,2.61,rx=78,rz=-19,s=.878):
        pony(tilt=10)

def shoot(frames):
    shellbody()
    riders=record(passenger)
    lid=record(door)
    pivot=Vector((1.836,-2.969,2.552))
    area((-2,-8,4.77),4.4,272,(1,.948,.899),(-.17,-3,2.71))
    for idx in frames:
        frac=min(1,idx/12)
        a=81*(1-(1-frac)**2)
        hinge=Matrix.Translation(pivot)@Matrix.Rotation(rad(a),4,'Z')@Matrix.Translation(-pivot)
        for o,m in lid:o.matrix_world=hinge@m
        t=min(1,max(0,(idx-4)/12))
        t=1+2.31*(t-1)**3+1.31*(t-1)**2
        centre=Vector((-.18,-2.916,2.64))
        transform=Matrix.Translation(centre+Vector((0,.293*(1-t),-.293*(1-t))))@Matrix.Rotation(rad((1-t)*9),4,'X')@Matrix.Translation(-centre)
        for o,m in riders:
            o.matrix_world=transform@m
            o.hide_render=idx<3
        label_name=f'g9-{name}-{idx:02d}'
        if not S.camera:
            render(label_name,(1272,900),8.92,at=(.292,-.305,2.12),cam=(-7.28,-17.31,6.51),light=1.925,keep=True)
        else:
            S.render.filepath=str(OUT/(label_name+'.png'));bpy.ops.render.render(write_still=True)
            print('Rendered',label_name,flush=True)
if __name__=='__main__':
    args=sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []
    shoot([int(x) for x in args] or [0,16])
