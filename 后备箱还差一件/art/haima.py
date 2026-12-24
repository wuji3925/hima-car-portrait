"""嗨马 — a travelling white pony with wave-shaped forelock and enamel pin."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from studio import *

COAT=mat('fff9f4',.68)
EAR=mat('ffdfd7',.73)

SEAFOAM=mat('0bd5d9',.38,0,.065)
AZURE=mat('00bdd0',.36,0,.055)
BLUE=mat('008fbd',.43)
NAVY=mat('142742',.3,.12,.33)
GLAZE=mat('fffdf4',.22,.01,.28)
CINNAMON=mat('7b382c',.46)
BERRY=mat('ff4b32',.4)
BRASS=mat('ffb915',.23,.35,.45)

def pin():
    # Hand-built relief. Circular white field, arched HIMA, lower tracks,
    # navigation arrow and its concentric hub. Sized to remain clear in motion.
    disc(0,0,-.035,1.08,.20,BRASS,.055)
    disc(0,0,.056,1.002,.129,GLAZE,.046)
    ring(0,0,.12,.939,.032,NAVY)
    ring(0,0,.121,.632,.025,NAVY)
    for r in [.744,.845]:
        wire([(r*cos(n*pi/32),-r*sin(n*pi/32),.124) for n in range(33)],.021,NAVY)
    pts=[(0,.517),(.047,.511),(.099,.467),(.406,-.19),(.425,-.249),(.416,-.323),(.379,-.365),
         (.32,-.385),(.265,-.378),(.129,-.318),(.054,-.294),(0,-.289)]
    slab(pts+[(-x,y) for x,y in pts[-2:0:-1]],.129,.056,NAVY,.013)
    disc(0,0,.165,.174,.04,GLAZE)
    disc(0,0,.189,.088,.032,NAVY)
    glyphs=[
      [[(-.065,.081),(-.065,-.081)],[(.065,.081),(.065,-.081)],[(-.065,0),(.065,0)]],
      [[(0,.081),(0,-.081)]],
      [[(-.081,-.081),(-.081,.081),(0,-.027),(.081,.081),(.081,-.081)]],
      [[(-.079,-.081),(-.012,.081),(.012,.081),(.079,-.081)],[(-.05,-.027),(.05,-.027)]]
    ]
    for paths,angle in zip(glyphs,[38,14,-10,-36]):
        with place(rz=angle):
            for path in paths:wire([(x,y+.783,.123) for x,y in path],.023,NAVY,curved=False)

def lock(curve,m):
    # Sculpt tapered locks using elliptical sections normal to their centre line.
    verts=[];faces=[]
    for i,(x,y,z,r,t) in enumerate(curve):
        a,b=curve[max(0,i-1)],curve[min(i+1,len(curve)-1)]
        side=Vector((a[1]-b[1],b[0]-a[0],0)).normalized()
        for j in range(16):
            angle=j*pi/8
            v=Vector((x,y,z+t*sin(angle)))+side*r*cos(angle)
            verts.append(tuple(v))
            if i:
                k=i*16+j;n=i*16+(j+1)%16
                faces.append((k-16,n-16,n,k))
    faces += [tuple(range(15,-1,-1)),tuple(range(len(verts)-16,len(verts)))]
    ob=mesh('windswept',verts,faces,m)
    smooth=ob.modifiers.new('smooth','SUBSURF');smooth.levels=2;smooth.render_levels=2

# Final version of 嗨马. Pose based on the closed-eye laughing design.
# Keep the bridge continuous with the cheeks. All features follow the surface.
import bisect
STROKE=mat("391f24",.57)
CURL=mat('008de0',.422,0,.05)
WAVE=mat('04bfcf',.427,0,.058)
ICE=mat('20e4dc',.388,0,.049)
PROFILE=[
 (-.670,.015,.021),(-.659,.221,.199),(-.618,.427,.365),(-.537,.6,.49),(-.419,.712,.572),
 (-.278,.776,.633),(-.128,.786,.642),(.056,.745,.604),(.259,.688,.572),
 (.414,.626,.523),(.559,.519,.443),(.665,.404,.366),(.754,.241,.233),(.796,.03,.019)]
def shape_at(y):
    idx=max(0,min(len(PROFILE)-2,bisect.bisect_right([x[0] for x in PROFILE],y)-1))
    l=PROFILE[max(idx-1,0)]
    a,b=PROFILE[idx:idx+2]
    r=PROFILE[min(idx+2,len(PROFILE)-1)]
    t=(y-a[0])/(b[0]-a[0])
    def interp(i):
        k=a[i];j=b[i];u=(b[i]-l[i])/(b[0]-l[0])*(b[0]-a[0]);v=(r[i]-a[i])/(r[0]-a[0])*(b[0]-a[0])
        return (1-t)**2*((1+2*t)*k+t*u) + t*t*((3-2*t)*j-(1-t)*v)
    return interp(1),interp(2)
def front(x,y):
    w,h=shape_at(y)
    return h*(max(0,1-(x/w)**2)**.5)
def cheek():
    import math
    verts=[];faces=[];count=96
    for i in range(80):
        y=-.67+i*(.796+.67)/79
        w,t=shape_at(y)
        for j in range(count):
            a=j*2*pi/count;x=w*sin(a);z=t*cos(a)
            verts.append((x,y,z))
            if i:
                k=i*count+j;n=i*count+(j+1)%count
                faces.append((k-count,n-count,n,k))
    faces.extend([tuple(reversed(range(count))),tuple(range(len(verts)-count,len(verts)))])
    face=COAT.copy()
    tree=face.node_tree
    bs=tree.nodes.get('Principled BSDF')
    attr=tree.nodes.new('ShaderNodeVertexColor')
    attr.layer_name='warmth'
    tree.links.new(attr.outputs[0],bs.inputs['Base Color'])
    shape=mesh('smiling cheeks',verts,faces,face)
    cols=shape.data.color_attributes.new('warmth','FLOAT_COLOR','POINT')
    for i,(x,y,z) in enumerate(verts):
        blush=min(1,math.exp(-((abs(x)-.557)**2/.022+(y+.283)**2/.014))) if z>0 else 0
        cols.data[i].color=tuple(a+(b-a)*blush for a,b in zip(rgba('fff9f4'),rgba('ff9992')))
def painted(contour,z,m):
    center=(sum(x for x,y in contour)/len(contour),sum(y for x,y in contour)/len(contour))
    verts=[(*center,front(*center)+z)]
    faces=[]
    n=len(contour)
    for k in range(1,9):
        for j,(x,y) in enumerate(contour):
            u=center[0]+(x-center[0])*k/8;v=center[1]+(y-center[1])*k/8
            verts.append((u,v,front(u,v)+z))
            i=1+(k-1)*n+j;b=1+(k-1)*n+(j+1)%n
            faces.append((0,i,b) if k==1 else (i-n,i,b,b-n))
    mesh("laugh",verts,faces,m)
def ear(d):
    with place(.456*d,.566,.213,rz=-d*17,ry=d*19,s=1.17):
        p=[(0,-.012,.015,.114,.123),(-d*.039,.148,.008,.242,.144),
           (-d*.018,.353,0,.213,.133),(d*.034,.534,0,.105,.077),
           (d*.081,.667,0,.035,.026),(d*.095,.671,0,.011,.008)]
        lock(p,COAT)
        lock([(x*.911,y*.774+.078,z+.077,r*.688,t*.644) for x,y,z,r,t in p],mat('ebd9d6',.721))

def mane():
    # Curled back locks. The volume and negative spaces survive at icon size.
    lock([(-.139,.714,-.207,.045,.07),(-.543,.683,-.157,.273,.273),(-.784,.385,-.159,.246,.322),
          (-.81,.065,-.188,.259,.236),(-1.016,-.147,-.207,.134,.159),(-1.174,-.11,-.178,.065,.071),(-1.199,.017,-.171,.009,.012)],CURL)
    lock([(-.34,.432,-.129,.092,.126),(-.71,.194,-.221,.318,.32),(-.81,-.131,-.153,.294,.283),
          (-1.131,-.393,-.161,.19,.219),(-1.219,-.562,-.167,.085,.096),(-1.13,-.651,-.124,.011,.01)],'019bd8')
    lock([(-.361,.239,-.221,.181,.137),(-.767,.087,-.166,.228,.3),(-.849,-.185,-.055,.256,.274),
          (-1.23,-.339,-.054,.168,.193),(-1.301,-.51,-.096,.087,.091),(-1.225,-.554,-.128,.013,.014)],WAVE)
    lock([(-.619,-.052,-.135,.119,.116),(-.882,-.344,-.083,.262,.302),(-.996,-.594,-.148,.243,.266),
          (-.704,-.877,-.072,.22,.239),(-.749,-1.145,-.104,.16,.167),(-.987,-1.194,-.139,.065,.086),(-.961,-1.021,-.094,.01,.01)],'008eb5')
    lock([(-.477,.124,-.053,.111,.134),(-.722,-.228,-.025,.22,.196),(-1.113,-.418,-.025,.184,.207),
          (-1.108,-.724,.009,.205,.215),(-.803,-.925,-.019,.192,.17),(-.875,-1.205,-.033,.109,.087),
          (-1.015,-1.211,-.037,.037,.032),(-1.045,-1.145,-.065,.007,.009)],SEAFOAM)
    lock([(-.423,-.312,-.074,.097,.147),(-.532,-.528,-.053,.341,.248),(-.563,-.942,-.153,.35,.216),
          (-.463,-1.193,-.051,.219,.217),(-.697,-1.384,-.066,.084,.126),(-.774,-1.251,-.04,.016,.016)],CURL)
    # Softly swept crest above the ears.
    lock([(-.451,.541,-.067,.121,.195),(-.324,.964,-.029,.244,.257),(.021,1.027,.026,.199,.249),
          (.267,.87,.072,.141,.081),(.379,.897,.058,.011,.008)],'006ebb')
    lock([(-.568,.623,.17,.046,.073),(-.359,.996,.164,.154,.169),(.014,.959,.298,.274,.233),
          (.273,.707,.373,.246,.229),(.501,.618,.308,.18,.209),(.713,.752,.256,.103,.098),
          (.642,.896,.273,.048,.058),(.567,.859,.267,.009,.011)],CURL)
    lock([(-.469,.64,.305,.042,.09),(-.292,.878,.372,.167,.19),(-.049,.804,.491,.226,.23),
          (.216,.531,.567,.184,.191),(.448,.391,.441,.157,.155),(.709,.401,.216,.106,.131),
          (.759,.562,.139,.061,.076),(.753,.611,.105,.01,.011)],SEAFOAM)
    lock([(-.39,.656,.259,.037,.05),(-.506,.595,.435,.153,.156),(-.614,.305,.414,.187,.204),
          (-.829,.159,.254,.136,.163),(-.975,.228,.147,.094,.101),(-.963,.35,.122,.007,.009)],AZURE)
    lock([(-.373,.643,.379,.012,.014),(-.358,.453,.601,.036,.069),(-.504,.243,.618,.068,.091),
          (-.757,.129,.45,.101,.098),(-.941,.148,.284,.08,.057),(-1.015,.313,.226,.014,.01)],ICE)

def smile():
    for d in [-1,1]:
        # Tapered closed lids, and two small freckles on the bridge.
        coords=[]
        for i in range(13):
            t=i/12
            x=d*(.187+.358*t)
            y=-.087+.112*(4*t*(1-t))-.034*t
            r=.006+(.035*sin(pi*(t**1.14))**.71)
            coords.append((x,y,front(x,y)+.012,r,r*.79))
        lock(coords,STROKE)
        x=.158*d;y=-.181
        ball(x,y,front(x,y)+.006,.021,.013,.012,'4a2926')
    lip=[(-.128,-.265),(-.095,-.279),(-.059,-.286),(0,-.292),(.059,-.286),(.095,-.279),(.128,-.265),
         (.127,-.315),(.115,-.362),(.096,-.405),(.069,-.438),(.042,-.452),(0,-.459),
         (-.042,-.452),(-.069,-.438),(-.096,-.405),(-.115,-.362),(-.127,-.315)]
    painted(lip,.011,'a22c2d')
    painted([(-.1,-.378),(-.08,-.353),(-.033,-.341),(.028,-.344),(.067,-.367),(.081,-.406),
             (.055,-.434),(.027,-.446),(0,-.451),(-.043,-.445),(-.077,-.428)],.018,'ff6a62')

def pony(tilt=12):
    with place(-.044,.014,-.04):
        ball(.014,-.916,-.039,.496,.391,.422,COAT)
        ball(.012,-.604,-.098,.352,.42,.329,COAT)
        with place(0,-.697,.171,rz=-4):
            ball(0,-.062,.149,.474,.144,.286,'e42b25')
            slab([(-.45,-.042),(.46,-.046),(.074,-.469),(.021,-.508),(-.06,-.474)],.423,.123,BERRY,.056)
            ball(.436,-.042,.188,.116,.123,.114,'d41617')
            for x,y,rot in [(.646,.023,-56),(.621,-.167,-112)]:
                with place(x,y,.168,rz=rot):
                    lock([(0,-.181,0,.055,.075),(0,-.017,0,.088,.082),(.044,.174,.016,.078,.049),(.081,.273,.039,.008,.011)],BERRY)
            with place(.064,-.207,.581,rz=4,s=.161):pin()
        for d in [-1,1]:
            with place(.346*d,-1.141,.248,rz=-d*4):
                ball(0,.075,.007,.243,.251,.252,COAT)
                ball(0,-.015,.176,.225,.217,.233,COAT)
                rr(0,-.074,.348,.403,.308,.243,.143,mat('293658',.49),.11)
                ball(0,-.045,.396,.193,.162,.111,'364465')
    with place(-.049,.087,.047,rz=tilt,ry=19,rx=-7,s=.991):
        cheek()
        for d in [-1,1]:ear(d)
        mane()
        smile()
if __name__=='__main__':
    for name in sys.argv[sys.argv.index('--')+1:] or ['haima','badge']:
        if name=='badge':
            pin()
            render(name,(448,448),2.23)
        else:
            pony(tilt=13)
            render(name,(728,764),3.091,at=(0,0,0))
