"""A small lakeside set. One unit is 5% of the viewport height."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from studio import *
import studio, bmesh
theme = sys.argv[sys.argv.index('--')+1:][0] if '--' in sys.argv and sys.argv[-1]!='--' else 'lake'
def ball(x,y,z,a,b,h,m):
    key=(a,b,h,m)
    if key not in prototypes:
        bm=bmesh.new()
        bmesh.ops.create_uvsphere(bm,u_segments=28,v_segments=16,radius=1)
        mesh=bpy.data.meshes.new("clay")
        bm.to_mesh(mesh);bm.free()
        mesh.transform(Matrix.Diagonal((a,b,h,1)))
        mesh.materials.append(mat(m) if isinstance(m,str) else m)
        for f in mesh.polygons:f.use_smooth=True
        prototypes[key]=mesh
    o=bpy.data.objects.new('set',prototypes[key])
    S.collection.objects.link(o)
    o.matrix_world=studio.xf@Matrix.Translation((x,y,z))
    return o
prototypes={}
studio.ball=ball

rng=random.Random(362)
rand=rng.uniform
pick=rng.choice
moss='79bc35'
lemon='acd746'
pine='147451'
cedar='19865c'
green='359733'
water='48c8dc'
pale='c4f5ef'
latte='f4c980'
peach='edaf64'
flint='847965'

def peak(x,y,z,r,h,color,ratio=.2,rim=.1):
    bpy.ops.mesh.primitive_cone_add(vertices=44,radius1=r,radius2=r*ratio,depth=h,location=(x,y,z+h*.5))
    return finish(bpy.context.object,color,rim)

def fir(x,y,z,s,colors):
    with place(x,y,z,s=s):
        if theme=='sea':
            if s<.6:return
            lean=.23 if x>0 else -.23
            wire([(0,0,.02),(-lean*.23,0,.61),(lean*.29,0,1.14),(lean,0,1.71)],.082,'af602e')
            for n in range(8):
                with place(lean,0,1.69,rz=n*45,ry=27 if n%2 else -17):
                    ball(.365,0,0,.519,.174,.089,colors[n%3])
            for n in [-1,0,1]:bead(lean+n*.094,-.109,1.56,.075,'9b522f')
            return
        stick((0,0,.05),(0,0,.74),.117,'7e4925')
        for i,(r,h) in enumerate([(.61,.934),(.527,.891),(.411,.962)]):
            peak(0,0,.442+i*.412,r,h,colors[i],.069,.105)
            if theme=='snow':peak(0,0,.442+i*.412+h*.21,r*.887,h*.881,'f6ffff',.091,.089)

def clump(x,y,z,s,c):
    for i in range(3):
        with place(x,y,z,ry=(i-1)*28,rz=rand(-20,20),s=s):
            ball(0,0,.081,.036,.035,.143 if i==1 else .104,c)

def daisy(x,y,z,s,c):
    with place(x,y,z,rx=rand(-63,-20),rz=rand(-25,25),s=s):
        for i in range(5):
            with place(rz=i*72):
                ball(0,.099,0,.067,.101,.042,c)
        bead(0,0,.041,.081,'ffb01b')

def paintstrip(x,y,z,w,h,col):
    ball(x,y,z,w/2,h/2,.018,col)

def panorama():
    with place(0,0,0,rx=-60):
        rr(0,-1.68,-.37,44,8.01,.176,1,water,.062)
        # The far shore and alpine silhouettes recede into cyan haze.
        for s in [-1,1]:
            for x,h,w in [(-.04,3.07,2.7),(2.8,3.7,2.31),(5.4,5.35,3.1),(9.8,3.98,3.9),(12.7,6,2.79),(16.8,4.75,3.4),(19,5.22,3.84)]:
                p=x*s;y=4.68+rand(-.44,.02)
                h*=rand(.79,1.06)*(.52 if theme=='sea' else 1)
                peak(p,y,-1.29,w,h,'82ceda',.092,.395)
                if theme!='sea':
                    peak(p,y,h*.743-1.29,w*.357,h*.31,'eefcf9',.195,.296)
            for x in [1.74,3.97,5.61,8.31,10.96,13.89,16.12,19.0]:
                y=rand(2.34,3.56)
                c=pick(['45b9b2','5ec8ba','66c9bb'])
                ball(s*x,y,-.38,rand(1.71,2.67),.94,x**.4*rand(.79,1.21)*(.6 if theme=='sea' else 1),c)
            rr(9.8*s,1.87,-.28,17.9,1.32,.254,.65,'7ec857',.106)
            for i in range(27):
                x=rand(.83,19.8)
                ball(s*x,rand(1.39,1.69),-.066,rand(.4,.82),.457,rand(.21,.59),'59ad60')
            for i in range(16):
                x=rand(1.36,18.882)
                fir(s*x,rand(1.28,2.18),-.195,rand(.22,.49),['228a7b','29a087','40b490'])
        for i in range(63):
            paintstrip(rand(-15,15),rand(-4,1.19),-.28,rand(.151,1.612),rand(.045,.14),pick(['7adfe2','85e4df','a8f0e3']))
        # Past the water's edge, a curved double line of hills and a sandy track.
        rr(0,-11.3,-.26,44,17.22,.468,2.29,moss,.183)
        rr(0,-11.8,-.172,44,17.77,.461,3.17,'99ce41',.211)
        for s in [-1,1]:
            ball(s*10,-5,-.986,8.99,3.68,1.73,'95cc41')
            for x in [2.91,3.43,4.068,5.18,6.09,7.292,8.221,10.3,12.1,15.64]:
                ball(x*s,rand(-3.672,-3.136),.071,rand(.538,1.03),.637,rand(.341,.96),pick([moss,green,'5eab32']))
            for x,y,h in [(3.75,-2.14,1.42),(2.813,-2.368,.708),(5.13,-3.712,1.76),(6.59,-3.52,1.12),(8.114,-1.011,1.52),(9.531,-2.316,.98),(11.1,-3.619,2.34),(13.84,-3.256,1.5),(16.85,-2.6,2.31)]:
                fir(s*x,y,-.049,h*rand(.92,1.171),[pine,cedar,'3cac58'])
        for i in range(2):
            b=i*.243
            slab([(-.86,-3.4),(-2.217-b,-5.3),(-4.788-b,-7.788),(-5.342-b,-9.2),(-5.176-b,-10.5),(-1.76-b,-20.4),
                (2.386+b,-20.4),(4.917+b,-10.5),(5.071+b,-9.2),(4.688+b,-7.788),(2.285+b,-5.3),(.81,-3.4)],.16-i*.062,.105,peach if i else latte,.042)
        for i in range(89):
            y=rand(-20.1,-5.88)
            x=rand(-1,1)*max(1.231,(4.24-.264*abs(y+9.9)))
            paintstrip(x,y,.215,rand(.08,.521),rand(.059,.201),pick([peach,'ffe09a','f5bd73']))
        for s in [-1,1]:
            # split rail fence
            with place(4.966*s,-5.372,.055,rz=s*6):
                for h in [.364,.723]:
                    box(0,0,h,5.2,.12,.144,'ce7d38',.043)
                for dx in [-2.29,-.992,.36,1.701]:
                    box(dx,-.093,.481,.272,.289,.98,'df9149',.058)
                    box(dx,-.093,.914,.307,.314,.112,'ffe4ac',.033)
                    with place(dx,-.231,.726,rx=90):disc(0,0,0,.048,.029,flint)
            for i in range(99):
                y=rand(-20.63,-5.162)
                x=rand(max(2.51,5.92-.315*abs(y+9.4)),9)
                z=.21 if y>=-7.7 else .081
                if i%3:
                    clump(x*s,y,z,rand(.631,2.014),pick(['82bf32','64a331','bedf48','4ba845']))
                else:
                    daisy(x*s,y,z+.082,rand(.466,1.688),pick(['fff8ed','fff8ed','ff8820','ffe433','ff736a']))
            for x,y in [(4.046,-13.7),(3.58,-16.342),(2.697,-19.115),(5.314,-11.715)]:
                for i in range(3):
                    xx,yy=x+rand(-.19,.25),y+rand(-.26,.225)
                    ball(xx*s,yy,.065,rand(.25,.387),.314,rand(.113,.26),pick([moss,'7aba36',lemon]))
                    daisy(xx*s,yy,.318,rand(.646,1.231),'fff9df' if i else 'fda522')
    if theme!='lake':
        colors={
          'sea':[(moss,'ffdf91'),('99ce41','ffe399'),('95cc41','ffd96e'),(pine,'39a53b'),(cedar,'6abf39'),('3cac58','80d22d'),(water,'10b9df'),(latte,'f4bd6b'),(peach,'e3924f')],
          'snow':[(moss,'dbf5fd'),('99ce41','edfbff'),('95cc41','c6e6f7'),(pine,'196077'),(cedar,'327697'),('3cac58','70abb1'),(water,'51accd'),(latte,'a9cbe1'),(peach,'76a0cd'),('ffe09a','d9f0fb'),('f5bd73','bfdcee'),('5eab32','d6e9f8'),(green,'c0d9fc'),('4ba845','cfe8f9'),('64a331','b0d2e5'),('bedf48','daecf9'),('7ec857','c9e5f7'),('59ad60','acc9d7'),('82ceda','689add'),('66c9bb','739ac7'),('45b9b2','688ac1'),('5ec8ba','7d9ac2')],
          'camp':[(moss,'fbad40'),('99ce41','eb9f39'),('95cc41','ffe26b'),(pine,'b43843'),(cedar,'d65737'),('3cac58','fd8226'),(water,'8181db'),(latte,'e58450'),(peach,'c06040'),('ffe09a','feaf56'),('f5bd73','d37863'),('5eab32','f7822e'),(green,'f79619'),('4ba845','ea7429'),('64a331','c9572d'),('bedf48','fda01e'),('7ec857','ef8449'),('59ad60','e25838'),('82ceda','d881a3'),('66c9bb','c36688'),('45b9b2','b56495'),('5ec8ba','b65567'),('eefcf9','ffdbbc')]
        }
        for a,b in colors[theme]:
            mat(a).node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value=rgba(b)
    sky.inputs['Strength'].default_value=.781 if theme!='camp' else .53
    bpy.ops.object.light_add(type='SUN',location=(-10,9,11))
    sun=bpy.context.object
    sun.data.energy=2.81;sun.data.angle=.21;sun.data.color=(1,.948,.831);look(sun,(0,0,0))
    S.view_settings.exposure=-.075
    if theme=='camp':sun.data.color=(1,.63,.39)
    render(theme,(3200,1600),40,cam=(0,0,44),light=.67)
if __name__=='__main__':panorama()
