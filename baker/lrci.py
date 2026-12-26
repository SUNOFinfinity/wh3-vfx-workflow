"""LRCI: discover native SM5 rigid techniques and bind only supported input contracts."""
import ctypes as C
import re
import struct
import xml.etree.ElementTree as ET
import numpy as np
from bridge_private import parse, signature, import_program, need, text, canonical, dependencies, address
from lrci_dx import disassemble, Warp

REFERENCE='shaders/wh3_vfx_basic_mesh.xml.shader'

def geometry(raw,model,mat):
    """LOD0 static 32-byte vertices only. Merge groups only for identical bindings."""
    need(raw[:4]==b'RMV2' and struct.unpack_from('<I',raw,4)[0] in (7,8),'Unknown RMV2')
    count,_,_,start=struct.unpack_from('<4I',raw,140)
    bindings=[a for a in model.findall('.//material') if a.get('lod_index','0')=='0']
    need(count and len(bindings)==count and
         sorted(int(a.get('part_index','0')) for a in bindings)==list(range(count)) and
         all(canonical(a.text or '')==canonical(mat) for a in bindings),'Mixed or unbound LOD0 groups')
    verts=[];indices=[];pivots=[];total=0
    for _ in range(count):
        kind,length,vo,n,io,m=struct.unpack_from('<6I',raw,start)
        need(kind==68 and vo>=640 and io-vo==32*n and io+2*m<=length and start+length<=len(raw)
             and 0<n<=65536-total and m>0 and m%3==0,'Unsupported static vertex/index stream')
        pivot=struct.unpack_from('<3f',raw,start+628)
        pivots.append(pivot)
        b=np.frombuffer(raw,'u1',32*n,start+vo).reshape(n,32)
        values=b[:,:16].copy().view('<f2').astype('<f4')
        # POSITION.w encodes the multiplier on v8. Fold it and each part's local
        # offset into XYZ before instancing; the native VS then sees a unit factor.
        values[:,:3]=values[:,:3]*np.maximum(1.,values[:,3:4])+pivot
        values[:,3]=1.
        attrs=b[:,16:].reshape(n,4,4)[:,:,[2,1,0,3]].reshape(n,16).astype('<f4')/255.
        verts.append(np.concatenate((values,attrs),axis=1))
        idx=np.frombuffer(raw,'<u2',m,start+io)
        need(idx.max()<n,'Out-of-range RMV2 index')
        indices.append(idx+total)
        total+=n
        start+=length
    v=np.concatenate(verts)
    bounds=dict(bb_min=v[:,:3].min(0),bb_max=v[:,:3].max(0),pivot=pivots[0] if count==1 else pivots)
    return dict(dx_vertices=v,idx=np.concatenate(indices),bounds=bounds)

def stock_variants(stock,src):
    prefix='fxc\\'+re.sub(r'[/\\.]','_',src)+'_'
    keys=set()
    for p in stock.paths:
        if p.lower().endswith(('shaders.pack','shaders_bl.pack')):
            keys.update(k for k, in stock.db.execute(
                'select key from entries where pack=? and key>=? and key<?',(p,prefix,prefix+'\uffff')))
    for k in sorted(keys):
        h,blobs=parse(stock.read(k))
        if canonical(h['src'])==src:
            yield canonical(k),h,blobs

def standard(stock):
    if not hasattr(stock,'_lrci_standard'):
        tech=ET.fromstring(stock.read(REFERENCE)).find('.//TECHNIQUE')
        vs,={blobs[0] for k,h,blobs in stock_variants(stock,text(tech,'source')) if h['entry']==text(tech,'vs')}
        stock._lrci_standard=tech,disassemble(vs).split('vs_5_0')[1]
    return stock._lrci_standard

def reflect(code,*,bounded_cloud=False,suite=None):
    listing=disassemble(code)
    _,body=listing.split('ps_5_0')
    # Only byte-matched, installed volumetric programs use one bounded loop.
    loops=len(re.findall(r'^\s*loop\b',body,re.M))
    need(loops==int(bounded_cloud) and not re.search(r'^\s*(?:call|interface_call|dcl_(?:uav|interface|tgsm))',body,re.M),
         'Indirect, writable or unbounded PS')
    need(re.findall(r'^dcl_output (.*)',body,re.M)==['o0.xyzw'],'Requires different render targets')
    inputs=re.findall(r'^dcl_input_ps\w* .*? v(\d+)\.(\w+)',body,re.M)
    need(len(inputs)==len(re.findall('^dcl_input',body,re.M)),'Unknown input signature')
    sig=listing.split('Input signature:')[-1].split('Output signature:')[0]
    for reg,mask in inputs:
        known={'0':'xy','2':'xyz','3':('xyzw' if suite else 'xy'),'4':'xyz','5':'xyz','6':'xyz','7':'w','9':'w','10':'x','13':'xyzw','14':'xyz'}
        need(set(mask)<=set(known.get(reg,'')),f'Unknown interpolant v{reg}.{mask}')
        semantic={'0':('SV_Position',0),'13':('COLOR',2),'14':('NORMAL',0)}.get(reg,('TEXCOORD',int(reg)-1))
        need(re.search(rf'^// {semantic[0]}\s+{semantic[1]}\s+\w+\s+{reg}\s+\w+\s+'
                       +('uint' if reg=='10' else 'float')+r'\b',sig,re.M),'PS/VS linkage mismatch v'+reg)
    for reg,length in re.findall(r'dcl_constantbuffer CB(\d+)\[(\d+)\]',body):
        name={'0':'camera','1':'rigid_config_PS'}.get(reg)
        need(name and int(length)<= (64 if reg=='0' else 16) and
             re.search(rf'^// {name}\s+cbuffer\s+NA\s+NA\s+cb{reg}\s+1\s*$',listing,re.M),
             'Requires extra scene inputs: cb'+reg)
    need(len(body.splitlines())<(({'hl_sf9_volume':1060,'hl_ub_breath':1010,'hl_ub_wake':650}.get((suite or '').removesuffix('_r2'),1000)) if bounded_cloud else 650),'PS exceeds offline instruction budget')
    for n,i,mask in re.findall(r'cb(\d+)\[(.*?)\]\.(\w+)',body):
        known={'0':{'0':'xyz','30':'xyzw','31':'xyzw','32':'xyzw','33':'xyzw','35':'x',
                    '37':'xyzw','38':'x','39':'xyzw','40':'xy'},'1':{'5':'y'}}
        need(set(mask)<=set(known.get(n,{}).get(i,'')),f'Unbound scene constant cb{n}[{i}].{mask}')
    need(not re.search(r'dynamicIndexed|dcl_sampler (?!s(?:[0-9]|1[0-5]), mode_default)',body),'Unsupported sampler or indexing')
    slots={}
    for name,typ,dim,slot in re.findall(r'^// (\w+)\s+texture\s+(\w+)\s+(\S+)\s+t(\d+)\s+1\s*$',listing,re.M):
        need(int(slot)<16 and ((typ=='float4' and dim=='2d' and
            (name.startswith('t_xml_') or name=='gbuffer_channel_4_texture')) or
            (typ=='struct' and name=='xml_auto_array_parameters')),'Unsupported resource '+name)
        slots[int(slot)]=name
    need(len(slots)==len(re.findall('^dcl_resource_',body,re.M)),'Missing resource reflection')
    stride=0
    fields=[]
    if 'xml_auto_array_parameters' in slots.values():
        strides=re.findall(r'dcl_resource_structured t\d+, (\d+)',body)
        need(len(strides)==1,'Unsupported structured buffer')
        stride=int(strides[0])
        fields=[(n,int(size or 1),int(off),typ) for typ,size,n,off in
                re.findall(r'(float|bool)([234]?) sp_(\w+);\s*// Offset:\s*(\d+)',listing)]
        need(0<stride<=4096 and [i for _,size,off,_ in fields for i in range(off,off+size*4)]==list(range(stride)),
             'Incomplete material structure')
    return slots,stride,fields,'v9.w' in body

def resolve(stock,target,path):
    private=not stock.locate(path)
    if private:
        need(target is not None,'No private bundle')
        assets=import_program(stock,target,path)
        raw=assets[path]
    else:
        need(not target or not target.has(path),'Stock declaration overridden')
        raw=stock.read(path)
    techs=ET.fromstring(raw).findall('TECHNIQUES/TECHNIQUE')
    need(len(techs)==1,'Multiple techniques or missing technique')
    tech=techs[0]
    need(text(tech,'svt')=='SVT_DEFERRED_ALPHA' and text(tech,'vs')=='vs40_main','Requires different pass or VS')
    ref,baseline=standard(stock)
    def states(t):
        return [(a.tag,(a.text or '').strip()) for a in t.iter() if not len(a)
                and a.tag not in ('source','ps','name','cull_mode')]
    need(states(tech)==states(ref),'Nonstandard blend/depth/topology')
    cull={'CULL_MODE_CCW':3,'CULL_MODE_CW':2,'CULL_MODE_NONE':1}.get(tech.findtext('.//cull_mode'))
    need(cull,'Unknown rasterizer')
    src=canonical(text(tech,'source'))
    if not hasattr(stock,'_lrci_deps'):stock._lrci_deps=dependencies(stock.read('fxc/shaders.manifest'))
    vs={};ps={}
    for key,h,blobs in stock_variants(stock,src):
        if h['entry'] not in (text(tech,'vs'),text(tech,'ps')):continue
        need(not target or not target.has(key),'Stock binary overridden')
        need(address(h,stock._lrci_deps)==key,'Shader address mismatch')
        if h['stage']=='VS':vs[key]=blobs[0]
        if h['stage']=='PS':
            signature(blobs)
            ps[key]=blobs[0]
    if private:
        for k,b in assets.items():
            if k!=path:ps[k]=parse(b)[1][0]
    need(len(set(vs.values()))==1 and len(set(ps.values()))==1,'Missing or divergent permutations')
    vert=next(iter(vs.values()))
    pixel=next(iter(ps.values()))
    import authored_programs as ap
    authored=ap.identify(path,assets) if private else None
    suite=authored if authored in ap.SUITE else None
    static=authored in (ap.E7,ap.E8) or suite is not None
    if static:
        listing=disassemble(vert)
        need(src=='shaders/wh_vfx_mesh_vertex_anim.xml.hlsl' and
             'dcl_resource_structured t3, 252' in listing and
             re.search(r'sp_vertex_anim;\s*// Offset:\s*184\b',listing) and
             re.search(r'sp_vertex_displacement;\s*// Offset:\s*216\b',listing),
             'Prism vertex layout changed')
    else:
        need(disassemble(vert).split('vs_5_0')[-1]==baseline,'Unsupported vertex transform')
    slots,stride,fields,age=reflect(pixel,bounded_cloud=authored==ap.E8 or (suite or '').removesuffix('_r2') in ('hl_sf9_volume','hl_ub_breath','hl_ub_wake'),suite=suite)
    info=dict(shader=path,engine='DX11_WARP',private=private,vs=list(vs),ps=sorted(ps),
              entry=text(tech,'ps'),slots=list(slots.values()),parameter_bytes=stride,
              age_input=age,calibrated=False)
    if authored:info.update(authored=authored,static_vertex_anim=static)
    return info,vert,pixel,cull,slots,fields

def bind(program,mat):
    info,_,_,_,slots,fields=program
    if info.get('static_vertex_anim'):
        from authored_programs import check_static
        check_static(mat['params'])
    data=np.empty(info['parameter_bytes']//4,'<f4')
    for name,size,off,typ in fields:
        if typ=='bool':
            val=str(mat['params'].get(name)).lower()
            need(size==1 and val in ('true','false','0','1'),'Invalid bool '+name)
            data.view('<u4')[off//4]=int(val in ('true','1'))
            continue
        val=np.atleast_1d(mat['params'].get(name,[])).astype('<f4')
        need(val.shape==(size,) and np.isfinite(val).all(),'Missing or invalid field '+name)
        data[off//4:off//4+size]=val
    for name in slots.values():
        if name.startswith('t_xml_'):need(mat['textures'].get(name),'Missing texture '+name)
    return data

def prepare(renderer,resolver,mesh,mat,material):
    path=canonical(mat['shader'])
    if not hasattr(resolver,'lrci_programs'):resolver.lrci_programs={}
    if path not in resolver.lrci_programs:
        resolver.lrci_programs[path]=resolve(resolver.vanilla,resolver.target,path)
    program=resolver.lrci_programs[path]
    info,vs,ps,cull,slots,fields=program
    params=bind(program,mat)
    if not hasattr(renderer,'lrci'):renderer.lrci=Pass(renderer)
    dx=renderer.lrci.dx
    resources={}
    for i,name in slots.items():
        if name=='xml_auto_array_parameters':resources[i]=params
        elif name=='gbuffer_channel_4_texture':resources[i]=dx.gbuffer
        else:
            path=mat['textures'][name]
            raw=resolver.read(path)
            need(raw and raw[:4]==b'DDS ','Missing DDS '+path)
            resources[i]=dx.image(path,raw)
    return dict(state=dx.prepare(vs,ps,mesh,resources,cull,static_vertex_anim=info.get('static_vertex_anim',False)),
                report=dict(info,material=canonical(material),draws=0,visible_draws=0,peak=0.))

DEPTH="""#version 300 es
precision highp float;
uniform highp sampler2D src;
layout(location=0) out vec4 outD;
void main(){outD=vec4(texelFetch(src,ivec2(gl_FragCoord.xy),0).r);}
"""
COMPOSE="""#version 300 es
precision highp float;
uniform highp sampler2D src;
layout(location=0) out vec4 hdr;
layout(location=1) out vec4 mask;
void main(){
    ivec2 p=ivec2(gl_FragCoord.xy);
    hdr=texelFetch(src,ivec2(p.x,textureSize(src,0).y-1-p.y),0);
    if(all(equal(hdr,vec4(0)))) discard;
    mask=vec4(1.,0.,0.,1.);
}
"""
class Pass:
    def __init__(self,r):
        import wh3_true_preview as gl
        self.gl=gl
        self.dx=Warp(r.w,r.h)
        self.depth=r._compile_prog(gl.FS_QUAD_VS,DEPTH)
        self.compose=r._compile_prog(gl.FS_QUAD_VS,COMPOSE)
        self.fbo=r._make_fbo([r._make_tex(r.w,r.h,0x8814,gl.GL_RGBA,gl.GL_FLOAT,gl.GL_NEAREST)])
        self.layer=r._make_tex(r.w,r.h,gl.GL_RGBA16F,gl.GL_RGBA,gl.GL_FLOAT,gl.GL_NEAREST)
        self.depth_pixels=np.empty((r.h,r.w,4),'<f4')

    def begin(self,r,vp,eye,time):
        g=r.gl;gl=self.gl
        g.glBindFramebuffer(gl.GL_FRAMEBUFFER,self.fbo)
        g.glDisable(gl.GL_BLEND);g.glDisable(gl.GL_DEPTH_TEST)
        g.glUseProgram(self.depth);r._u1i(self.depth,'src',0)
        g.glActiveTexture(gl.GL_TEXTURE0);g.glBindTexture(gl.GL_TEXTURE_2D,r.t_depth_ro)
        g.glBindVertexArray(r.vao_empty)
        g.glDrawArrays(gl.GL_TRIANGLES,0,3)
        g.glReadPixels(0,0,r.w,r.h,gl.GL_RGBA,gl.GL_FLOAT,C.c_void_p(self.depth_pixels.ctypes.data))
        g.glBindFramebuffer(gl.GL_FRAMEBUFFER,r.fbo_hdr)
        g.glEnable(gl.GL_BLEND);g.glEnable(gl.GL_DEPTH_TEST)
        self.dx.begin(self.depth_pixels[::-1,:,0],vp,eye,time)

    def draw(self,r,item,world,p):
        g=r.gl;gl=self.gl
        out=self.dx.draw(item['state'],world,p)
        report=item['report']
        report['draws']+=1
        peak=float(np.max(np.abs(out[:,:,:2])) if report.get('technique')=='DISTORTION_VIEW' else np.max(out[:,:,:3]))
        report['alpha_peak']=max(report.get('alpha_peak',0.),float(np.max(out[:,:,3])))
        need(np.isfinite(out).all() and np.max(np.abs(out))<=65504,'Non-finite or overflowing LRCI HDR')
        if peak>0:
            report['visible_draws']+=1
            report['peak']=max(peak,report['peak']) if peak<.00001 else round(max(peak,report['peak']),5)
        g.glDisable(gl.GL_DEPTH_TEST)
        g.glUseProgram(self.compose);r._u1i(self.compose,'src',0)
        g.glActiveTexture(gl.GL_TEXTURE0);g.glBindTexture(gl.GL_TEXTURE_2D,self.layer)
        g.glTexImage2D(gl.GL_TEXTURE_2D,0,gl.GL_RGBA16F,r.w,r.h,0,gl.GL_RGBA,gl.GL_FLOAT,C.c_void_p(out.ctypes.data))
        g.glBindVertexArray(r.vao_empty);g.glDrawArrays(gl.GL_TRIANGLES,0,3)
        g.glEnable(gl.GL_DEPTH_TEST)
        g.glUseProgram(r.p_mesh)
