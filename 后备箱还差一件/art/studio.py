"""Miniature prop studio for Blender 5.2. Coordinates are in game tiles."""
import bpy, math, os, sys, random
from pathlib import Path
from math import pi, cos, sin, radians as rad
from mathutils import Vector, Matrix
from functools import lru_cache
from contextlib import contextmanager
ROOT = Path(__file__).resolve().parents[1]
OUT = Path(os.getenv("ART_DIR",str(ROOT.parent/'output/game/render')))
OUT.mkdir(parents=True,exist_ok=True)
QUICK = os.environ.get('QUICK')=='1'
bpy.ops.wm.read_factory_settings(use_empty=True)
S=bpy.context.scene
S.render.engine='CYCLES'
S.cycles.samples=int(os.getenv('SAMPLES', '6' if QUICK else '28'))
S.cycles.max_bounces=5
S.cycles.diffuse_bounces=3
S.cycles.glossy_bounces=3
S.cycles.use_denoising=True
S.cycles.use_adaptive_sampling=True
S.cycles.adaptive_threshold=.035
S.render.film_transparent=True
S.render.image_settings.file_format='PNG'
S.render.image_settings.color_mode='RGBA'
S.render.resolution_percentage=55 if QUICK else 100
S.view_settings.view_transform='Khronos PBR Neutral'
S.view_settings.exposure=.02
S.render.use_persistent_data=False
try:
    prefs=bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type="METAL"
    prefs.refresh_devices()
    if any(d.type=='METAL' for d in prefs.devices) and not os.getenv('CPU'):
        for d in prefs.devices:d.use=d.type=='METAL'
        S.cycles.device='GPU'
except Exception: pass
S.world=bpy.data.worlds.new('softbox')
S.world.use_nodes=True
sky=S.world.node_tree.nodes.get('Background')
sky.inputs['Color'].default_value=(.91,.95,1,1)
sky.inputs['Strength'].default_value=.54
INK='21354b';DARK='192239';COAL='344356';GOLD='ffac16';SUN='ffcc34';ORANGE='ff6820';RED='fa4436'
MINT='61d6b7';TEAL='129c95';SEA='27b9dd';GRASS='83c347';FROST='e8f9ff';CREAM='fff3d6';BROWN='693627';PINK='ff878d';TAN='ec9e48';SILVER='bac9dc'
def rgba(c):
    v=[int(c[i:i+2],16)/255 for i in (0,2,4)]
    return tuple(k/12.92 if k<=.04045 else ((k+.055)/1.055)**2.4 for k in v)+(1,)
@lru_cache(None)
def mat(color='ffffff',rough=.36,metal=0,shine=0,glow=0):
    m=bpy.data.materials.new('finish-'+color)
    m.use_nodes=True
    bs=m.node_tree.nodes.get('Principled BSDF')
    bs.inputs['Base Color'].default_value=rgba(color)
    bs.inputs['Roughness'].default_value=rough
    bs.inputs['Metallic'].default_value=metal
    bs.inputs['Coat Weight'].default_value=shine
    bs.inputs['Coat Roughness'].default_value=.22
    if glow:
        bs.inputs['Emission Color'].default_value=rgba(color)
        bs.inputs['Emission Strength'].default_value=glow
    return m
chrome=mat('e5f7f8',.23,.68)
rubber=mat('1d2940',.67)
glass=mat('18395a',.2,.12,.35)
eye=mat('2d1716',.18,.05,.18)
lens=mat('244777',.1,.4,.33)
glint=mat('ffffff',.3,0,0,.85)
xf=Matrix.Identity(4)
@contextmanager
def place(x=0,y=0,z=0,rx=0,ry=0,rz=0,s=1):
    global xf
    prev=xf.copy()
    xf=xf@Matrix.Translation(Vector((x,y,z)))@Matrix.Rotation(rad(rz),4,'Z')@Matrix.Rotation(rad(ry),4,'Y')@Matrix.Rotation(rad(rx),4,'X')@Matrix.Scale(s,4)
    try:yield
    finally:xf=prev
def finish(o,m,bevel=0,smooth=True,weight=False):
    if m:o.data.materials.append(mat(m) if isinstance(m,str) else m)
    if smooth:
        for f in o.data.polygons:f.use_smooth=True
    if bevel:
        b=o.modifiers.new('Moulded edges','BEVEL')
        b.width=bevel;b.segments=6;b.harden_normals=True
    if weight or bevel:
        q=o.modifiers.new('Product normals','WEIGHTED_NORMAL')
        q.keep_sharp=True
    o.matrix_world=xf@o.matrix_basis
    return o
def box(x,y,z,w,h,d,m,b=.025):
    bpy.ops.mesh.primitive_cube_add(size=1,location=(x,y,z))
    o=bpy.context.object
    o.data.transform(Matrix.Diagonal((w,h,d,1)))
    return finish(o,m,min(b,min(w,h,d)*.496),weight=True)
def ball(x,y,z,a,b,h,m):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=40,ring_count=24,location=(x,y,z))
    o=bpy.context.object;o.data.transform(Matrix.Diagonal((a,b,h,1)))
    return finish(o,m)
def bead(x,y,z,r,m):return ball(x,y,z,r,r,r,m)
def disc(x,y,z,r,d,m,b=.01):
    bpy.ops.mesh.primitive_cylinder_add(vertices=48,radius=r,depth=d,location=(x,y,z))
    return finish(bpy.context.object,m,min(r*.49,d*.48,b),weight=True)
def ring(x,y,z,r,t,m):
    bpy.ops.mesh.primitive_torus_add(major_radius=r,minor_radius=t,major_segments=52,minor_segments=12,location=(x,y,z))
    return finish(bpy.context.object,m)
def stick(a,b,r,m,r2=None):
    a,b=Vector(a),Vector(b)
    d=b-a
    bpy.ops.mesh.primitive_cone_add(vertices=24,location=(a+b)/2,radius1=r,radius2=r if r2 is None else r2,depth=d.length)
    o=bpy.context.object;o.rotation_mode='QUATERNION';o.rotation_quaternion=d.to_track_quat('Z','Y')
    return finish(o,m,min(.014,r*.23))
def mesh(name,verts,faces,m,bevel=0):
    data=bpy.data.meshes.new(name)
    data.from_pydata(verts,[],faces);data.update()
    ob=bpy.data.objects.new(name,data)
    S.collection.objects.link(ob)
    return finish(ob,m,bevel)
def slab(coords,z,t,m,b=.01):
    pts=coords[:]
    if sum(x*pts[(i+1)%len(pts)][1]-y*pts[(i+1)%len(pts)][0] for i,(x,y) in enumerate(pts))<0:pts.reverse()
    n=len(pts)
    vert=[(x,y,z+h*t/2) for h in [-1,1] for x,y in pts]
    faces=[tuple(reversed(range(n))),tuple(range(n,n*2))]+[(k,(k+1)%n,(k+1)%n+n,k+n) for k in range(n)]
    return mesh('plate',vert,faces,m,b)
def rr(x,y,z,w,h,t,r,m,b=.008):
    r=min(r,w*.497,h*.497)
    pts=[]
    for i,(a,k) in enumerate([(1,1),(-1,1),(-1,-1),(1,-1)]):
        for j in range(8):
            theta=(i+j/7)*pi/2
            pts.append((x+a*(w/2-r)+r*cos(theta),y+k*(h/2-r)+r*sin(theta)))
    return slab(pts,z,t,m,min(b,t*.48))
def wire(coords,r,m,loop=False,curved=True):
    c=bpy.data.curves.new('tubing','CURVE');c.dimensions='3D'
    c.resolution_u=16;c.bevel_depth=r;c.bevel_resolution=4;c.use_fill_caps=True
    spline=c.splines.new('BEZIER' if curved else 'POLY')
    pts=spline.bezier_points if curved else spline.points
    pts.add(len(coords)-1)
    for a,p in zip(pts,coords):
        if curved:a.co=p;a.handle_left_type=a.handle_right_type='AUTO'
        else:a.co=tuple(p)+(1,)
    spline.use_cyclic_u=loop
    ob=bpy.data.objects.new('tubing',c);S.collection.objects.link(ob)
    c.materials.append(mat(m) if isinstance(m,str) else m);ob.matrix_world=xf.copy()
    return ob
def look(obj,target):
    obj.rotation_euler=(Vector(target)-obj.location).to_track_quat('-Z','Y').to_euler()
def area(co,size,energy,color,target=(0,0,0)):
    bpy.ops.object.light_add(type='AREA',location=co)
    o=bpy.context.object;o.data.shape='DISK';o.data.size=size;o.data.energy=energy;o.data.color=color
    look(o,target)
def render(name,wh,span,at=(0,0,0),cam=(0,0,12),pers=False,light=1,keep=False):
    S.render.resolution_x,S.render.resolution_y=wh
    bpy.ops.object.camera_add(location=cam)
    camera=bpy.context.object;S.camera=camera
    if pers:camera.data.lens=span
    else:
        camera.data.type='ORTHO';camera.data.ortho_scale=span
    look(camera,at)
    if not pers and cam[0]==cam[1]==0:camera.rotation_euler=(0,0,0)
    def lum(p):
        return [at[j]+light*v for j,v in enumerate(p)]
    area(lum((-3.6,-2.8,6.4) if pers else (-3.8,3.6,6.8)),4.4*light,660*light**2,(1,.865,.695),at)
    area(lum((4.1,-1.3,4)),3.3*light,222*light**2,(.66,.82,1),at)
    area(lum((2.3,4.3,3.8)),2.8*light,432*light**2,(1,.974,.82),at)
    if pers:area(lum((-.4,-5,1)),4*light,160*light**2,(1,.96,.91),at)
    S.render.filepath=str(OUT/(name+'.png'));bpy.ops.render.render(write_still=True)
    print('Rendered',name,flush=True)
    if keep:return
    bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
    for collection in [bpy.data.meshes,bpy.data.curves,bpy.data.cameras,bpy.data.lights]:
        for datablock in list(collection):
            if datablock.users==0:collection.remove(datablock)
