"""WH3 stock-only extended L2 material passes. Never substitutes a different PS."""
import re,struct,weakref
import xml.etree.ElementTree as ET
from functools import lru_cache
import numpy as np
import lrci
from lrci import need,canonical,stock_variants,text,disassemble,signature,address,dependencies
from shader_bridge import registry,resources
from lrci_dx import Warp,P,U,F,ref
import ctypes as c

ORDER=('DEFERRED_ALPHA','GBUFFER','DEFERRED_ALPHA_PRE_MBOIT','DEFERRED_OPAQUE',
       'DISTORTION_VIEW','ALPHA_FULLRES_MBOIT_STEP2','DEFERRED_DECAL_LAYER2')
PFX='ALPHA_FULLRES_MBOIT_STEP2'
DEC='DEFERRED_DECAL_LAYER2'
DIST='DISTORTION_VIEW'
VAT=('wh3_rigid_baked_fluid_simulation','rigid_baked_fluid_simulation')

def read(res,path):
    return res.target.read(path) if res.target.has(path) else resources().read(path)

def select(path):
    key=canonical(path).split('/')[-1].removesuffix('.xml.shader')
    need(key in registry() and canonical(registry()[key]['path'])==canonical(path),'Not a registered stock shader')
    return key

@lru_cache(None)
def reference_vs():
    stock=resources()
    vs={b[0] for _,h,b in stock_variants(stock,'shaders/wh3_vfx_basic_mesh.xml.hlsl') if h['entry']=='vs40_main'}
    need(len(vs)==1,'Reference VS changed')
    return vs.pop()

@lru_cache(None)
def program(name,only=None):
    stock=resources()
    row=registry()[name]
    ts=ET.fromstring(stock.read(row['path'])).findall('.//TECHNIQUE')
    matches=[(kind,t) for kind in ([only] if only else ORDER) for t in ts if text(t,'svt')=='SVT_'+kind]
    need(matches,'Unsupported stock technique')
    kind,tech=matches[0]
    src=canonical(text(tech,'source'))
    entry=text(tech,'ps')
    options=[(k,h,b) for k,h,b in stock_variants(stock,src) if h['entry']==entry and h['stage']=='PS']
    need(options,'No stock PS found')
    key,head,codes=min(options,key=lambda x:(len(x[1]['defines']),x[0]))
    signature(codes)
    if not hasattr(stock,'_lrci_deps'):stock._lrci_deps=dependencies(stock.read('fxc/shaders.manifest'))
    need(address(head,stock._lrci_deps)==key,'Stock address mismatch')
    code=codes[0]; listing=disassemble(code)
    slots={int(slot):(n,dim) for n,dim,slot in re.findall(r'^// (\w+)\s+texture\s+\w+\s+(\S+)\s+t(\d+)\s+1\s*$',listing,re.M)}
    sizes={int(i):int(n) for i,n in re.findall(r'dcl_resource_structured t(\d+), (\d+)',listing)}
    cb={int(i):n for n,i in re.findall(r'^// (\w+)\s+cbuffer\s+NA\s+NA\s+cb(\d+)',listing,re.M)}
    fields=[(typ,int(size or 1),n,int(off)//4) for typ,size,n,off in
            re.findall(r'(float|bool|int|uint)([234]?) sp_(\w+);\s*// Offset:\s*(\d+)',listing)]
    need(max(slots,default=0)<32 and max(cb,default=0)<8,'Unsupported binding range')
    # The converted sun input is in scene-light units, not display-linear units.
    # Use a neutral unit sun *before* the stock PS conversion; do not amplify emissives.
    converted='0.000076' in listing and (
        re.search(r'^mul [^\n]*cb\d\[1\][^\n]*0\.000076',listing,re.M) is not None
        or name.endswith('_deferred_alpha_flow') or name.startswith('wh3_vfx_custom_basic_pre_lit'))
    return dict(sun_factor=(1./.000076 if converted else 1.),weighted=bool(re.search(r'^// POSITION\s+4\s+xy\s+14\s+NONE\s+uint',listing,re.M)),kind=kind,code=code,key=key,entry=entry,slots=slots,sizes=sizes,cb=cb,fields=fields,
                extra=[text(t,'svt') for t in ts if t is not tech],variant=head['defines'],
                cull=tech.findtext('.//cull_mode'))

def geometry(raw,model,mat):
    need(raw and raw[:4]==b'RMV2' and struct.unpack_from('<I',raw,4)[0] in (7,8),'Expected RMV2 v7/v8')
    bindings=[m for m in model.findall('.//material') if canonical(m.text or '')==canonical(mat)]
    lod=min(int(m.get('lod_index',0)) for m in bindings)
    parts={int(m.get('part_index',0)) for m in bindings if int(m.get('lod_index',0))==lod}
    count,_,_,start=struct.unpack_from('<4I',raw,140+28*lod)
    need(parts and max(parts)<count and count<4096,'Invalid LOD material mapping')
    vertices=[];indices=[];pivots=[];formats=[];total=0
    for part in range(count):
        kind,length,vo,n,io,m=struct.unpack_from('<6I',raw,start)
        if part in parts:
            fmt=struct.unpack_from('<H',raw,start+80)[0]
            stride=(io-vo)//n if n else 0
            need((fmt,stride) in [(0,32),(3,28),(3,32),(4,32),(4,36)] and vo>=640 and
                 io-vo==n*stride and io+2*m<=length and start+length<=len(raw) and m>0 and m%3==0,
                 'Unsupported RMV2 format '+str((fmt,stride)))
            b=np.frombuffer(raw,'u1',n*stride,start+vo).reshape(n,stride)
            p=np.ones((n,24),'<f4')
            p[:,:4]=b[:,:8].copy().view('<f2')
            pivot=struct.unpack_from('<3f',raw,start+628)
            p[:,:3]=p[:,:3]*np.maximum(1.,p[:,3:4])+pivot
            p[:,3]=1.
            if fmt==0:
                p[:,4:8]=b[:,8:16].copy().view('<f2')
                p[:,8:]=b[:,16:].reshape(n,4,4)[:,:,[2,1,0,3]].reshape(n,16).astype('f')/255
            else:
                norm=12 if fmt==3 else 16
                p[:,4:6]=b[:,norm+4:norm+8].copy().view('<f2')
                p[:,6:8]=p[:,4:6]
                p[:,8:12]=b[:,norm:norm+4]/255.
                p[:,12:20]=b[:,norm+8:norm+16]/255.
                if stride==norm+20:p[:,20:]=b[:,norm+16:norm+20]/255.
            idx=np.frombuffer(raw,'<u2',m,start+io)
            need(idx.max()<n,'Out-of-range index')
            vertices.append(p);indices.append(idx.astype('u4')+total)
            total+=n;pivots.append(pivot);formats.append(fmt)
        start+=length
    v=np.concatenate(vertices)
    return dict(dx_vertices=v,idx=np.concatenate(indices).astype('<u4' if total>65535 else '<u2'),
                bounds=dict(bb_min=v[:,:3].min(0),bb_max=v[:,:3].max(0),pivot=pivots[0]),
                host=dict(lod=lod,parts=sorted(parts),formats=formats,groups=count))

def quad():
    v=np.ones((4,24),'<f4')
    v[:,:3]=[[-.5,.5,0],[.5,.5,0],[.5,-.5,0],[-.5,-.5,0]]
    v[:,4:6]=[[0,0],[1,0],[1,1],[0,1]]
    return dict(dx_vertices=v,idx=np.array([0,1,2,0,2,3],'<u2'),
                host=dict(quad=True),bounds=dict(bb_min=v[:,:3].min(0),bb_max=v[:,:3].max(0),pivot=(0,0,0)))

def material_buffer(pg,mat,size,notes):
    need(0<size<=65536 and size%4==0,'Invalid parameter stride')
    values=np.zeros(size//4,'<f4')
    for typ,num,name,i in pg['fields']:
        v=mat['params'].get(name)
        if v is None:
            notes.append('unset:'+name)
            if name=='colour_tint' or name.endswith(('_tiling','_power')):values[i:i+num]=1.
            continue
        if typ=='bool':values.view('u4')[i]=int(str(v).lower() in ('1','true'))
        else:
            a=np.atleast_1d(v).astype('f')
            need(a.shape==(num,) and np.isfinite(a).all(),'Invalid parameter '+name)
            values[i:i+num]=a
    return values

def animate(vat,time):
    from vat_native import texels
    verts,uv,atlases,n,fps=vat
    h,w=atlases[0].shape[:2]
    y,x=texels(uv,w,h,n,int(time*fps)%n)
    verts[:,:3]=atlases[0][y,x,:3]
    verts[:,8:11]=atlases[1][y,x,:3]*.5+.5
    verts[:,4:6]=atlases[2][y,x,:2]
    return verts

def animation(res,mesh,mat):
    from vat_native import atlas
    maps=[atlas(read(res,mat['textures']['t_xml_baked_'+x])) for x in ('animation','normal','uv')]
    n=int(mat['params']['num_frames']);fps=float(mat['params']['fps'])
    need(n>0 and fps>0 and all(a.shape==maps[0].shape for a in maps),'Bad VAT frame data')
    v=mesh['dx_vertices']
    vat=(v,v[:,4:6].copy(),maps,n,fps)
    pts=np.concatenate([animate(vat,t/fps)[:,:3].copy() for t in (0,n//2,n-1)])
    mesh['bounds'].update(bb_min=pts.min(0),bb_max=pts.max(0))
    return vat



@lru_cache(None)
def quad_vs(decal):
    # Adapt the simulated WH3 emitter to the packed particle PS inputs.
    src=b"""
cbuffer scene:register(b0){float4 cam[64];};
struct Out {
 float4 pos:SV_Position;float4 col:COLOR0;nointerpolation uint4 ids:TEXCOORD0;
 float4 uv:TEXCOORD1;nointerpolation float4 size:TEXCOORD2;
 float4 z:TEXCOORD3;float4 world:TEXCOORD4;
 nointerpolation float4 right:TEXCOORD5;nointerpolation float4 up:TEXCOORD6;
 nointerpolation float4 look:TEXCOORD7;float3 lit:TEXCOORD8;float3 light:TEXCOORD9;
};
Out main(float4 p:POSITION0,float4 uv:TEXCOORD0,float4 x:POSITION1,float4 y:POSITION2,float4 z:POSITION3,
         float4 age:POSITION6,float4 tint:POSITION7,float4 frame:POSITION5) {
 Out o=(Out)0; float3 right=float3(x.x,y.x,z.x), up=float3(x.y,y.y,z.y), look=float3(x.z,y.z,z.z);
 float3 size=max(float3(length(right),length(up),length(look)),.001);
 float3 ctr=float3(x.w,y.w,z.w);
 float3 wp=ctr+p.x*right+p.y*up;
 float4 q=float4(wp,1);
 o.pos=float4(dot(cam[10],q),dot(cam[11],q),dot(cam[12],q),dot(cam[13],q));
 o.right=float4(right/size.x,0);o.up=float4(up/size.y,0);o.look=float4(look/size.z,0);
 o.col=tint; o.uv=float4(frame.xy+uv.xy*frame.zw,frame.zw);o.size=float4(1,1,1,age.w);
 o.world=q; o.z.w=clamp(log2(max(.25,o.pos.w))*.15-.5,-.95,.95);
 o.lit=1; o.light=.45;
 #ifdef DECAL
 o.col.xy=uv.xy;o.uv=float4(0,0,1,1);o.size.xyz=size;o.world=float4(ctr,1);
 #endif
 return o;
}"""
    if decal:src=b'#define DECAL 1\n'+src
    return compile_vs(src)

@lru_cache(None)
def weighted_vs():
    return compile_vs(b"""
cbuffer scene:register(b0){float4 cam[64];};
struct Out {
 float4 pos:SV_Position;float4 local:TEXCOORD10;float4 world:TEXCOORD0;float4 uv:TEXCOORD1;
 float4 n:TEXCOORD2;float4 t:TEXCOORD3;float3 uv2:TEXCOORD4;float4 b:TEXCOORD5;
 nointerpolation float4 fade:TEXCOORD6;nointerpolation float2 mask:TEXCOORD7;
 nointerpolation uint id:POSITION2;nointerpolation float4 size:TEXCOORD8;
 nointerpolation float4 time:TEXCOORD9;nointerpolation float4 tint:POSITION1;
 float4 vertex:COLOR0;nointerpolation uint2 ids:POSITION4;
};
Out main(float4 p:POSITION0,float4 uv:TEXCOORD0,float4 n:NORMAL0,float4 t:NORMAL1,float4 b:NORMAL2,
 float4 col:COLOR0,float4 x:POSITION1,float4 y:POSITION2,float4 z:POSITION3,float4 age:POSITION6,float4 tint:POSITION7){
 Out o=(Out)0;
 float3x3 rot=float3x3(x.xyz,y.xyz,z.xyz);
 float4 q=float4(dot(p,x),dot(p,y),dot(p,z),1);
 o.pos=float4(dot(cam[10],q),dot(cam[11],q),dot(cam[12],q),dot(cam[13],q));
 o.local=p;o.world=q;o.uv=uv;
 o.n=float4(normalize(mul(rot,2*n.xyz-1)),uv.x);
 o.t=float4(normalize(mul(rot,2*t.xyz-1)),uv.y);
 o.b=float4(normalize(mul(rot,2*b.xyz-1)),1);
 o.fade=float4(0,0,0,tint.w);o.size.xy=1;o.uv2.xy=uv.xy;
 o.tint=tint;o.time.z=age.w;o.vertex=col;
 return o;
}""")

def compile_vs(src):
    from lrci_dx import Z,I,release,method,check
    fn=c.WinDLL('d3dcompiler_47.dll').D3DCompile
    fn.argtypes=[P,Z,P,P,P,c.c_char_p,c.c_char_p,U,U,P,P]
    obj,err=P(),P()
    try:
        hr=fn(src,len(src),None,None,None,b'main',b'vs_5_0',0,0,ref(obj),ref(err))
        if hr<0 and err:raise ValueError(c.string_at(method(err,3,P)(err)).decode())
        check(hr)
        return c.string_at(method(obj,3,P)(obj),method(obj,4,Z)(obj))
    finally:
        release(obj);release(err)

class Attachments:
    """Scene buffers and MRTs are local to the renderer. No global GPU handles."""
    def __init__(self,dx):
        self.dx=weakref.proxy(dx)
        self.cb=[dx.buffer(None,4,size=16*576) for _ in range(8)]
        self.targets=[dx.tex(2,40) for _ in range(3)]
        self.rtvs=[dx.mk(9,[P,P],t,None) for t in self.targets]
        self.srvs=[dx.mk(7,[P,P],t,None) for t in self.targets]
        self.write_depth=dx.mk(21,[P],(U*14)(1,1,4,0,65535,1,1,1,8,1,1,1,8))
        self.no_depth=dx.mk(21,[P],(U*14)(0,0,8,0,65535,1,1,1,8,1,1,1,8))
        self.ground=dx.tex(2,8)
        self.normal=dx.mk(7,[P,P],self.ground,None)
        self.last=None
        self.defaults={}

    def flat(self,name):
        if name not in self.defaults:
            value={'full_height_map':[0,0,0,1],'terrain_far_albedo':[.35,.32,.26,1],
                   'terrain_far_normal':[.5,.5,1,1],'t_shroud':[1,1,1,1]}[name]
            dx=self.dx
            tex=dx.mk(5,[P,P],(U*11)(1,1,1,1,2,1,0,0,8,0,0),None)
            dx.update(tex,np.array(value,'f'),16)
            self.defaults[name]=dx.mk(7,[P,P],tex,None)
        return self.defaults[name]

    def scene(self):
        dx=self.dx
        if self.last is dx.camera:return
        self.last=dx.camera
        cam=dx.camera.copy()
        vp=cam[10:14]
        forward=vp[3,:3]
        right=vp[0,:3]/np.linalg.norm(vp[0,:3])
        up=vp[1,:3]/np.linalg.norm(vp[1,:3])
        view=np.eye(4,dtype='f')
        view[:3,:3]=[right,up,forward]
        view[:3,3]=-view[:3,:3]@cam[0,:3]
        proj=vp@np.linalg.inv(view)
        cam[2:6]=view;cam[6:10]=proj
        cam[18:22]=np.linalg.inv(view);cam[26:30]=np.linalg.inv(proj)
        cam[34]=[.25,1200,4,1/1200];cam[41]=cam[37]
        cam[1]=cam[0];cam[14:18]=vp;cam[22:26]=cam[18:22]
        cam[35,1:]=cam[35,0]
        self.cam=cam
        dx.update(dx.cb[0],cam)
        # Ground normal in the same stereographic packing as the G-buffer.
        normal=view[:3,1]
        enc=.5+.5*normal[:2]/max(.0001,np.linalg.norm(normal[:2]))*np.sqrt(np.clip((1-normal[2])*.5,0,1))
        flat=np.zeros((dx.h,dx.w,4),'f');flat[:,:,:2]=enc
        dx.update(self.ground,flat,dx.w*16)

    def constants(self,pg):
        dx=self.dx;cam=self.cam
        for i,n in pg['cb'].items():
            a=np.zeros((576,4),'f')
            if n=='camera':a[:64]=cam
            elif n=='cb_vfx_camera':
                a[0]=cam[0]
                for j,k in enumerate([2,6,10,18,26,30]):a[21+j*84:25+j*84]=cam[k:k+4]
                a[525]=cam[37]
            elif n=='MBOIT_CB':a[1]=[.1,.0005,1.,.001001]
            elif n=='lighting_VS_PS':
                a[0,1:]=[-.36,.8,.48];a[1,:3]=[1,.94,.81];a[2:8,:3]=[.38,.42,.5]
                a[1,:3]*=pg["sun_factor"]
                a[17]=[-4096,-4096,4096,4096];a[18,2:]=1;a[21:25,0]=1
            elif n=='rigid_faction_colours':a[:,:3]=[.75,.68,.5]
            elif n=='fog_legacy':a[0,3]=1;a[1]=[0,0,-10,100];a[3,:2]=[1000,1200]
            elif n=='fog':a[0,1:]=1
            dx.update(self.cb[i],a)
        dx.call(16,[U,U,P],0,8,(P*8)(*self.cb))

    def bind(self,state,world,particle):
        dx=self.dx;pg=state['pg'];kind=pg['kind']
        self.constants(pg)
        mrt=kind in ('GBUFFER','ALPHA_FULLRES_MBOIT_STEP1',DEC)
        dx.call(8,[U,U,P],0,32,(P*32)())
        if mrt:
            dx.call(33,[U,P,P],3,(P*3)(*self.rtvs),dx.dsv)
            for rt in self.rtvs:dx.call(50,[P,P],rt,(F*4)())
        else:dx.call(33,[U,P,P],1,ref(dx.rtv),dx.dsv)
        ds=self.write_depth if kind in ('GBUFFER','DEFERRED_OPAQUE') else self.no_depth if kind==DEC else dx.ds
        dx.call(36,[P,U],ds,0)
        dx.call(35,[P,P,U],None if mrt or kind==DIST else dx.blend,None,0xffffffff)
        dx.submit(state['gpu'],world,particle,True)

    def draw(self,state,world,particle):
        dx=self.dx;kind=state['pg']['kind']
        self.scene()
        if state.get('vat'):
            dx.update(state['gpu'][3],animate(state['vat'],particle['age']))
        if 'pre' in state:self.bind(state['pre'],world,particle)
        self.bind(state,world,particle)
        dx.call(35,[P,P,U],dx.blend,None,0xffffffff)
        dx.call(36,[P,U],dx.ds,0)
        dx.call(33,[U,P,P],1,ref(dx.rtv),dx.dsv)
        dx.call(16,[U,U,P],0,3,(P*3)(*dx.cb))
        if kind in ('GBUFFER',DEC):
            normal=dx.read_color(self.targets[0]).copy()
            surface=dx.read_color(self.targets[2]).copy()
            base=dx.read_color(self.targets[1])
            if kind==DEC:
                base[:,:,:3]*=np.clip(base[:,:,3:],0.,1.)
                return base
            # Preview directional resolve: decode the normal pair and emissive magnitude.
            mask=np.any(normal!=0,axis=-1)|np.any(base!=0,axis=-1)
            a=normal[mask];xy=2*a[:,:2]-1
            s=np.clip(np.sum(xy*xy,axis=1),0,1)
            N=np.column_stack([xy*2*np.sqrt(1-s[:,None]),1-2*s])
            sun=self.cam[2:5,:3]@np.array([-.36,.8,.48],dtype='f')
            diffuse=.33+.82*np.maximum(0.,N@sun)
            glow=np.clip(a[:,2],0,1)*50
            base[mask,:3]*=(diffuse+glow)[:,None]
            # Approximate studio environment, specular from normal and material MRT.
            rough=np.clip(surface[mask,0],.06,1)
            metal=np.clip(surface[mask,1],0,1)
            half=sun+np.array([0,0,-1],'f')
            half/=max(1.e-5,np.linalg.norm(half))
            lobe=np.maximum(0,N@half)**(2/rough**2)
            ndv=np.clip(np.abs(N[:,2]),0,1)
            f0=.04*(1-metal[:,None])+metal[:,None]*base[mask,:3]
            fresnel=f0+(1-f0)*(1-ndv[:,None])**5
            base[mask,:3]+=fresnel*(.16+.14*N[:,1]+lobe/(rough+.14))[:,None]
            base[:,:,3]=mask
            return base
        return dx.read_color(dx.target)

def packet(dx,res,pg,mat,mesh,notes):
    slots={};kind=pg['kind']
    for i,(key,dim) in pg['slots'].items():
        if key=='xml_auto_array_parameters':slots[i]=material_buffer(pg,mat,pg['sizes'][i],notes)
        elif key in ('gbuffer_channel_4_texture','g_tex_depth'):slots[i]=dx.gbuffer
        elif key=='g_tex_gbuffer_normal':slots[i]=dx.extended.normal
        elif key in ('moments','extra_moments','zeroth_moment'):
            slots[i]=dx.extended.srvs[{'moments':2,'extra_moments':1,'zeroth_moment':0}[key]]
        elif key in ('g_emitter_constant_buffer_shared','g_constant_buffer_ps'):
            buf=np.zeros(pg['sizes'][i]//4,'<u4')
            if key=='g_constant_buffer_ps':
                buf[3]=0x3c003c00
            slots[i]=buf
        elif key.startswith('t_xml_'):
            path=mat['textures'].get(key)
            if not path:
                notes.append('unbound:'+key);continue
            if path in ('full_height_map','terrain_far_albedo','terrain_far_normal'):
                slots[i]=dx.extended.flat(path);notes.append('flat:'+path);continue
            raw=read(res,path)
            need(raw,'Missing DDS: '+path)
            slots[i]=dx.image(path,raw,dim=='2darray')
        elif key=='t_shroud':
            slots[i]=dx.extended.flat(key);notes.append('flat:'+key)
        else:notes.append('scene:'+key)
    vs=quad_vs(kind==DEC) if kind in (PFX,DEC,'ALPHA_FULLRES_MBOIT_STEP1') else weighted_vs() if pg['weighted'] else reference_vs()
    mode={'CULL_MODE_CCW':3,'CULL_MODE_CW':2}.get(pg['cull'],1)
    if kind in (PFX,DEC,'ALPHA_FULLRES_MBOIT_STEP1'):mode=1
    return dict(pg=pg,gpu=dx.prepare(vs,pg['code'],mesh,slots,mode))

def prepare(renderer,res,mesh,mat,material):
    path=canonical(mat['shader'])
    name=select(path);pg=program(name)
    need(not res.target.has(path) and not res.target.has(pg['key']),'Stock override refused')
    if not hasattr(renderer,'lrci'):renderer.lrci=lrci.Pass(renderer)
    dx=renderer.lrci.dx
    if not hasattr(dx,'extended'):dx.extended=Attachments(dx)
    notes=['preview scene constants','simplified lighting','selected material groups']
    if pg['sun_factor']!=1.:notes.append('unit sun before PS light conversion (0.000076)')
    if registry()[name]['route']=='weighted':notes.append('bind pose')
    if pg['kind'] in (DEC,PFX):notes.append('simulated emitter inputs')
    if pg['kind']==PFX:notes.append('per-particle moments')
    if pg['kind']==DEC:notes.append('planar normals')
    vat=animation(res,mesh,mat) if name in VAT else None
    if name.startswith('wh3_vfx_weighted') and name.endswith('_deferred_alpha_flow') and canonical(mat['textures'].get('t_xml_extra_alpha_mask',''))=='commontextures/default_black.dds':
        notes.append('zero alpha mask: t_xml_extra_alpha_mask')
    state=packet(dx,res,pg,mat,mesh,notes)
    ps=[pg['key']]
    if pg['kind']==PFX:
        first=program(name,'ALPHA_FULLRES_MBOIT_STEP1')
        need(not res.target.has(first['key']),'Stock override refused')
        state['pre']=packet(dx,res,first,mat,mesh,notes)
        ps.insert(0,first['key'])
    if vat:state['vat']=vat
    report=dict(shader=path,engine='DX11_WARP',private=False,ps=ps,entry=pg['entry'],technique=pg['kind'],
        material=canonical(material),host=mesh['host'],vs='preview quad' if pg['kind'] in (PFX,DEC) else 'VAT decode' if vat else 'bind pose' if pg['weighted'] else 'static RMV2',
        slots=[n for n,_ in pg['slots'].values()],
        parameter_bytes=next((pg['sizes'][i] for i,(k,_) in pg['slots'].items() if k=='xml_auto_array_parameters'),0),
        omissions_other_passes=[k for k in pg['extra'] if not ('pre' in state and k=='SVT_ALPHA_FULLRES_MBOIT_STEP1')],approximations=sorted(set(notes)),calibrated=False,
        draws=0,visible_draws=0,peak=0.,variant=pg['variant'])
    return dict(state=state,report=report)


def emit_draws(em,entry,t,res,right,up,trs):
    decal=entry['lrci']['report']['technique']==DEC
    wrap=trs(em.wrapper_pos,em.wrapper_rot_deg,np.full(3,em.wrapper_scale))
    for p in em.simulate_particles(t,resolver=res):
        sx,sy=p['scale'][:2]*em.wrapper_scale
        if min(sx,sy)<=0 or p['alpha']<=1e-5:continue
        pos=p['pos'] if p.get('world_space') else wrap[:3,:3]@p['pos']+wrap[:3,3]
        M=np.eye(4,dtype='f');M[:3,3]=pos
        if decal or em.restriction==2:
            M[:3,:3]=trs(np.zeros(3),p['rot_deg'],np.ones(3))[:3,:3][:,[0,2,1]]*[sx,sy,max(sx,sy)]
        else:
            M[:3,:3]=np.stack([right*sx,up*sy,np.cross(right,up)],axis=1)
            M[:3,:3]=M[:3,:3]@trs(np.zeros(3),[0,0,p['rot_deg'][2]],np.ones(3))[:3,:3]
        if not decal:
            cols,rows=em.fb_cols,em.fb_rows
            cells=cols*(1 if em.fb_row is not None or em.fb_random_row else rows)
            row=int(p['random_u']*rows)%rows if em.fb_random_row else (em.fb_row or 0)
            u=p['life_u'];rate=em.fb_loops[0]+u*(em.fb_loops[1]-em.fb_loops[0])
            anim=(p['age']*rate if em.fb_mode=='fixed_animation_speed' else
                  (p['particle_id']%cells)/cells if em.fb_mode=='trail_distribution' else u*rate)
            if em.fb_random:anim+=p['random_u']
            frame=min(int((anim%1 if em.fb_loop else max(0.,anim))*cells),cells-1)
            if em.fb_mode=='static':frame=(em.fb_base+int(p['random_u']*cells)*int(em.fb_random))%cells
            p=dict(p,atlas=((frame%cols)/cols,(frame//cols+row)/rows,1/cols,1/rows))
        yield p,M
