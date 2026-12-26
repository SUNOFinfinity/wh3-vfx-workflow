"""L2 adapters for the installed WH3 SM5 native routes. No GLSL is exported into a pack."""
import ctypes
import struct
import xml.etree.ElementTree as ET
import numpy as np
from native_vfx_profiles import SHADERS,TYPES,SLOTS,MESH,FLOW,DISSOLVE,FOG,check,canonical

# GLES3 enums. Same context/targets as wh3_true_preview; never create a second GPU context.
T0,TEX,FBO=0x84C0,0x0DE1,0x8D40
CULL,DEPTH,BLEND=0x0B44,0x0B71,0x0BE2
RGBA16F,RGBA,FLOAT,NEAREST=0x881A,0x1908,0x1406,0x2600

def get_profile(mat):
    return SHADERS.get(canonical(mat["shader"]))

def upload(renderer,res,mat,raw,expected):
    check(ET.fromstring(raw),expected)
    ids={}
    for name in SLOTS[expected]:
        path=mat["textures"][name]
        data=res.read(path)
        if not data or data[:4]!=b"DDS " or len(data)<128:
            raise ValueError("Missing or invalid native DDS: "+path)
        dxgi=struct.unpack_from("<I",data,128)[0] if data[84:88]==b"DX10" else None
        # Respect typed resources. Legacy colour maps follow the baker's sRGB convention.
        linear=(dxgi not in {29,72,75,78,91,93,99} if dxgi is not None else
                name in {"t_xml_normal","t_xml_material_map","t_xml_dither"} or "material_map" in path.lower())
        key=path+("|LIN" if linear else "|srgb")
        ids[name]=renderer.upload_texture(key,res.decode_dds_rgba_u8(path,linear=linear),tileable=True)
    return ids

def prepare_particle(renderer,res,em,parse):
    path=em.custom_material
    if not hasattr(res,"flow_materials"):res.flow_materials={}
    if path not in res.flow_materials:
        raw=res.read(path)
        if raw is None:raise ValueError("Missing ps_custom_shader material: "+path)
        mat=parse(raw)
        if get_profile(mat)!=FLOW:raise ValueError("Unsupported ps_custom_shader: "+mat["shader"])
        ids=upload(renderer,res,mat,raw,FLOW)
        res.flow_materials[path]=(mat["params"],ids)
        if str(mat["params"][FOG]).lower()=="true":
            res.omissions.add(path+": scene fog attachment not calibrated; preview has no battle fog")
    if em.render_pass!="FULLRES_DEFERRED_ALPHA" or em.restriction not in (0,2) or em.velocity_stretch_mul>0 or em.fb_mode=="static" or em.diffuse_dds:
        res.omissions.add(em.id+": uncalibrated custom particle modifiers")
    em.flow=res.flow_materials[path]
    em.has_soft_edge=True

def declarations(name):
    return "\n".join(["uniform "+(ty.replace("float","vec") if ty[-1].isdigit() else ty)+" "+k+";" for k,ty in TYPES[name].items()]+
                     ["uniform highp sampler2D "+k+";" for k in SLOTS[name]])

def bind(r,prog,name,params,textures):
    g=r.gl
    for i,k in enumerate(SLOTS[name]):
        g.glActiveTexture(T0+i); g.glBindTexture(TEX,textures[k]);r._u1i(prog,k,i)
    for k,ty in TYPES[name].items():
        v=params[k]
        if ty=="float":r._u1f(prog,k,v)
        elif ty=="float2":r._u2f(prog,k,*v)
        elif ty=="float3":r._u3f(prog,k,*v)
        elif ty=="float4":g.glUniform4f(g.glGetUniformLocation(prog,k.encode()),*v)
        elif ty=="bool":r._u1i(prog,k,str(v).lower()=="true")

ROCK_VS="""#version 300 es
precision highp float;
layout(location=0) in vec3 a_pos;
layout(location=1) in vec2 a_uv;
layout(location=2) in vec3 a_nrm;
layout(location=4) in vec3 a_tan;
layout(location=5) in vec3 a_bit;
uniform mat4 model,vp;
uniform vec3 pivot;
out vec3 N,T,B,world;
out vec2 uv;
void main(){
 world=(model*vec4(a_pos+pivot,1.)).xyz;
 N=normalize(mat3(model)*a_nrm); T=normalize(mat3(model)*a_tan); B=normalize(mat3(model)*a_bit);
 uv=a_uv;gl_Position=vp*vec4(world,1.);
}
"""
ROCK_PS="""#version 300 es
precision highp float;
in vec3 N,T,B,world;
in vec2 uv;
uniform float time,age,alpha,screenHeight;
uniform vec3 tint,eye,ambient;
layout(location=0) out vec4 hdr;
layout(location=1) out vec4 mask;
""" + declarations(DISSOLVE) + """
void main(){
 // WH3 ps_main_gbuffer. This profile has zero per-instance UV offset.
 vec2 ditherUV=vec2(gl_FragCoord.x,screenHeight-gl_FragCoord.y)*.125;
 vec3 dither=textureLod(t_xml_dither,ditherUV,0.).rgb;
 float gate=mix(1.-floor(1000.*alpha)*.001,threshold_value,threshold_source);
 float d=texture(t_xml_disintegrate_1_texture,(uv+time*disintegrate_1_direction)*disintegrate_1_tiling).r
       *texture(t_xml_disintegrate_mask_texture,(uv+age*disintegrate_mask_direction)*disintegrate_mask_tiling).r-gate;
 float edge=d>=0.?max(0.,1.-sqrt(max(d,0.))/.3):0.;
 float global=texture(t_xml_global_mask,(uv+time*global_mask_pan)*global_mask_tiling).r;
 vec3 cut=global*(ceil(clamp(d,0.,1.))+edge)-dither;
 if(cut.r<manual_dither_wangle)discard;
 vec3 coverage=max(ceil(global*cut),vec3(0.));
 float a=dot(texture(t_xml_emissive_a,(uv+age*emissive_a_direction)*emissive_a_tiling),emissive_a_channels);
 float b=dot(texture(t_xml_emissive_b,(uv+time*emissive_b_direction)*emissive_b_tiling),emissive_b_channels);
 float energy=a*b*emissive_a_brightness*emissive_b_brightness*texture(t_xml_emissive_mask,uv).a;
 vec3 e=(energy*emissive_tint*emissive_intensity*tint+edge*edge_emissive_colour*edge_emissive_intensity)*coverage;
 float mx=max(1.,max(e.r,max(e.g,e.b)));
 float lum=dot(e,vec3(.2126,.7152,.0722));
 float emissionCode=clamp(lum*mx*.02,0.,1.);
 vec3 base=texture(t_xml_base_colour,uv).rgb*diffuse_tint;
 vec3 diffuse=clamp(mix(1.-(1.-base)*(1.-e/mx),e,min(energy*max(0.,ceil(global*cut.r)),1.)),0.,1.);
 vec3 mr=texture(t_xml_material_map,uv).rga;
 mr.xy=mix(mr.xy,vec2(0.,1.),clamp(lum,0.,1.));
 vec2 xy=(texture(t_xml_normal,uv).ag+.00196078)*2.-1.;
 vec3 n=normalize(normalize(T)*xy.x+normalize(B)*xy.y+normalize(N)*sqrt(max(0.,1.-dot(xy,xy))));
 // L2 studio lighting substitute for deferred battlefield lighting, not a second exported effect.
 vec3 l=normalize(vec3(-.55,.93,.47)),v=normalize(eye-world);
 float sun=max(dot(l,n),0.);
 float spec=pow(max(dot(n,normalize(v+l)),0.),mix(64.,4.,mr.g));
 vec3 lit=diffuse*(.28+ambient*.32+sun*.67)*(1.-.55*mr.r)
          +mix(vec3(.04),diffuse,mr.r)*spec*(1.-mr.g)*sun;
 hdr=vec4(lit+diffuse*(emissionCode*50.),1.);
 mask=vec4(0.,0.,0.,1.);
}
"""

def draw_rocks(r,draws,vp,eye,time):
    if not draws:return
    g=r.gl
    if not hasattr(r,"p_crumble"):r.p_crumble=r._compile_prog(ROCK_VS,ROCK_PS)
    prog=r.p_crumble
    g.glUseProgram(prog)
    g.glEnable(CULL);g.glFrontFace(0x0901);g.glCullFace(0x0405)
    g.glEnable(DEPTH);g.glDepthMask(1);g.glDisable(BLEND)
    r._um4(prog,"vp",vp);r._u3f(prog,"eye",*eye);r._u1f(prog,"time",time)
    r._u1f(prog,"screenHeight",r.h);r._u3f(prog,"ambient",*r.env["sky_horizon"])
    for entry,model,p in draws:
        bind(r,prog,DISSOLVE,entry["mat"]["params"],entry["tex_ids"])
        gm=entry["gpu_mesh"];r._u3f(prog,"pivot",*gm["pivot"])
        r._um4(prog,"model",model);r._u1f(prog,"age",p["age"]);r._u1f(prog,"alpha",p["alpha"])
        r._u3f(prog,"tint",*p["rgb"])
        g.glBindVertexArray(gm["vao"]);g.glDrawElements(4,gm["icount"],0x1403,ctypes.c_void_p(0))
    g.glDisable(CULL);g.glActiveTexture(T0)

FLOW_COMMON="""#version 300 es
precision highp float;
precision highp sampler2D;
in vec2 v_uv;
in vec3 v_world_pos;
uniform sampler2D scene;
uniform float alpha,time,scale;
uniform vec3 rgb;
""" + declarations(FLOW) + """
float lin(float z){return 300./max(.0001,1200.-z*1199.75);}
void material(out vec3 c,out float optical,out float z){
 float src=lin(gl_FragCoord.z);
 float depth=lin(texelFetch(scene,ivec2(gl_FragCoord.xy),0).r);
 float softness=particle_vfx_func_depth_fade_soft_factor*mix(1.,clamp(scale,0.,1.),particle_vfx_func_depth_fade_scale_strength)+.001;
 float fade=clamp((depth-src)/softness,0.,1.);
 vec2 uv=v_uv;
 float x=texture(t_xml_alpha_1,(uv+time*alpha_direction_1)*alpha_scale_1).r;
 float y=texture(t_xml_alpha_2,(uv+time*alpha_direction_2)*alpha_scale_2).r;
 vec3 m=texture(t_xml_main_tex_diffuse_1,(uv+time*main_tex_direction_1)*main_tex_scale_1).rgb;
 vec3 n=texture(t_xml_main_tex_diffuse_2,(uv+time*main_tex_direction_2)*main_tex_scale_2).rgb;
 float opacity=clamp(x*y*m.r*n.r*texture(t_xml_global_opacity,uv).r*alpha*fade,0.,1.);
 vec2 duv=(uv+time*detail_direction)*detail_scale+n.xy;
 float extra=clamp(texture(t_xml_emissiveness_mask_1024_only,duv*detail_distortion).r,0.,1.);
 vec3 fine=abs(texture(t_xml_detail_tex,duv).rgb*detail_emission);
 vec3 col=(m+n+min(pow(max(fine,vec3(1e-12)),vec3(tex_power)),vec3(1.)))*rgb;
 c=col*emissive*opacity*(1.+opacity);
 optical=min(.999,opacity+extra*.0005+.001);
 if(-log(1.-optical)<.001001)discard;
 // Logarithmic camera distance normalized for the L2 near/far pair.
 z=clamp(2.*log(max(src,.25)/.25)/log(4800.)-1.,-.999,.999);
}
"""
MOMENT_PS=FLOW_COMMON+"""
layout(location=0) out vec4 lo;
layout(location=1) out vec4 hi;
void main(){
 vec3 c;float a,z;material(c,a,z);
 float b=-log(1.-a),zz=z*z;
 lo=b*vec4(1.,z,zz,zz*z);hi=b*vec4(zz*zz,zz*zz*z,zz*zz*zz,0.);
}
"""
RESOLVE_PS=FLOW_COMMON+"""
uniform sampler2D lowerMoments,higherMoments;
layout(location=0) out vec4 accum;
// Solve the biased 4x4 Hankel moment system, recover the three free
// quadrature nodes and interpolate the bounded transmittance step.
float visibility(float z) {
 ivec2 at=ivec2(gl_FragCoord.xy);
 vec4 lo=texelFetch(lowerMoments,at,0);
 vec3 hi=texelFetch(higherMoments,at,0).xyz;
 if(lo.x<.001001)discard;
 float bias=.023;
 vec3 m=mix(lo.yzw/lo.x,vec3(0.,.48,0.),bias);
 vec3 h=mix(hi/lo.x,vec3(.451,0.,.45),bias);
 mat4 A=mat4(vec4(1.,m),vec4(m,h.x),vec4(m.yz,h.xy),vec4(m.z,h));
 vec4 v=vec4(1.,z,z*z,z*z*z);
 vec4 poly=inverse(A)*v;
 // Clamp degenerate single-depth cases (16F moment buffers).
 if(abs(poly.w)<1.e-5)return exp(-.5*lo.x);
 vec3 p=poly.xyz/poly.w;
 float dc=p.z/3.;
 float rr=max(1.e-9,dc*dc-p.y/3.);
 float phi=acos(clamp((dc*(p.y-2.*dc*dc)-p.x)/max(2.*rr*sqrt(rr),1.e-10),-1.,1.))/3.;
 vec3 root=2.*sqrt(rr)*cos(phi+vec3(0.,2.0943951024,4.1887902048))-dc;
 vec4 nodes=vec4(z,root);
 vec4 stepValue=vec4(.5,step(root,vec3(z)));
 float weight=0.;
 for(int i=0;i<4;++i){
    vec3 u=vec3(nodes[(i+1)%4],nodes[(i+2)%4],nodes[(i+3)%4]);
    vec3 diff=vec3(nodes[i])-u;
    float denom=diff.x*diff.y*diff.z;
    if(abs(denom)<1.e-8)return exp(-.5*lo.x);
    float w=(m.z-(u.x+u.y+u.z)*m.y+dot(u,u.yzx)*m.x-u.x*u.y*u.z)/denom;
    weight+=w*stepValue[i];
 }
 return exp(-clamp(weight,0.,1.)*lo.x);
}
void main(){
 vec3 c;float a,z;material(c,a,z);
 accum=vec4(c,a)*visibility(z);
}
"""
COMPOSE_VS="""#version 300 es
void main(){
 vec2 p=vec2((gl_VertexID<<1)&2,gl_VertexID&2);
 gl_Position=vec4(p*2.-1.,0.,1.);
}
"""
COMPOSE_PS="""#version 300 es
precision highp float;
precision highp sampler2D;
uniform sampler2D moments,accum;
layout(location=0) out vec4 hdr;
layout(location=1) out vec4 mask;
void main(){
 ivec2 at=ivec2(gl_FragCoord.xy);
 float density=texelFetch(moments,at,0).r;
 vec4 v=texelFetch(accum,at,0);
 if(v.a<=0.)discard;
 float a=1.-exp(-density);
 hdr=vec4(v.rgb*(a/v.a),a);
 mask=vec4(a,0.,0.,a);
}
"""

def flow_programs(r,vs):
    if not hasattr(r,'flow_oit'):
        def target():return r._make_tex(r.w,r.h,RGBA16F,RGBA,FLOAT,filt=NEAREST)
        lo,hi,acc=target(),target(),target()
        r.flow_oit=(r._compile_prog(vs,MOMENT_PS),r._compile_prog(vs,RESOLVE_PS),
                    r._compile_prog(COMPOSE_VS,COMPOSE_PS),lo,hi,acc,
                    r._make_fbo([lo,hi],r.t_depth),r._make_fbo([acc],r.t_depth))
    return r.flow_oit

def draw_flow(r,emitters,res,t,vp,right,up,trs,vs):
    active=[]
    for em in emitters:
        if not getattr(em,"flow",None):continue
        wrap=trs(em.wrapper_pos,em.wrapper_rot_deg,np.full(3,em.wrapper_scale))
        for p in em.simulate_particles(t,resolver=res):
            sx,sy=p["scale"][:2]*em.wrapper_scale
            if min(sx,sy)<=0 or p["alpha"]<=1.e-5:continue
            pos=p["pos"] if p.get("world_space") else wrap[:3,:3]@p["pos"]+wrap[:3,3]
            ax,ay=([sx,0.,0.],[0.,0.,sy]) if em.restriction==2 else (right*sx,up*sy)
            active.append((em.flow,pos,ax,ay,p,min(sx,sy)))
    if not active:return
    g=r.gl
    first,second,final,lo,hi,acc,f1,f2=flow_programs(r,vs)
    def sampler(prog,slot,k,tex):
        g.glActiveTexture(T0+slot);g.glBindTexture(TEX,tex);r._u1i(prog,k,slot)
    g.glDepthMask(0);g.glEnable(DEPTH);g.glDisable(CULL);g.glEnable(BLEND);g.glBlendFunc(1,1)
    g.glBindVertexArray(r.vao_quad)
    for prog,framebuffer in ((first,f1),(second,f2)):
        g.glBindFramebuffer(FBO,framebuffer);g.glClearColor(0.,0.,0.,0.);g.glClear(0x4000)
        g.glUseProgram(prog)
        r._um4(prog,"u_vp",vp);r._u1f(prog,"time",t)
        sampler(prog,7,"scene",r.t_depth_ro)
        if prog==second:
            sampler(prog,8,"lowerMoments",lo);sampler(prog,9,"higherMoments",hi)
        last=None
        for mat,pos,ax,ay,p,scale in active:
            if last is not mat:bind(r,prog,FLOW,*mat);last=mat
            for name,value in (("u_center",pos),("u_axis_x",ax),("u_axis_y",ay),("rgb",p["rgb"])):
                r._u3f(prog,name,*value)
            r._u1f(prog,"alpha",p["alpha"]);r._u1f(prog,"scale",scale)
            g.glDrawArrays(5,0,4)
    g.glBindFramebuffer(FBO,r.fbo_hdr);g.glUseProgram(final);g.glDisable(DEPTH)
    g.glBlendFunc(1,0x0303);g.glBindVertexArray(r.vao_empty)
    sampler(final,0,"moments",lo);sampler(final,1,"accum",acc)
    g.glDrawArrays(4,0,3)
    g.glEnable(DEPTH);g.glActiveTexture(T0)
