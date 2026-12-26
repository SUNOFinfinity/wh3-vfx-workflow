"""ANGLE ES translator and the supported static UV/clock ABI."""
import ctypes as C
import re, math
from pathlib import Path
from bridge_private import need

HEADER="""cbuffer camera:register(b0) { float xp_clock:packoffset(c35.x); };
struct XPInput { float4 pos:SV_Position; float3 t0:TEXCOORD0; float4 world:TEXCOORD1; float4 tex:TEXCOORD2; };
"""
def driver():
    from wh3_true_preview import WH3TrueRenderer
    global _renderer
    if '_renderer' not in globals():
        _renderer=WH3TrueRenderer(96,64)
    return _renderer

def angle(src):
    r=driver()
    g=r.gl
    sh=g.glCreateShader(0x8B30)
    try:
        data=src.encode('utf8')
        g.glShaderSource(sh,1,C.byref(C.c_char_p(data)),None)
        g.glCompileShader(sh)
        size=C.c_int()
        g.glGetShaderiv(sh,0x8B81,C.byref(size))
        if not size.value:
            buf=C.create_string_buffer(4096)
            g.glGetShaderInfoLog(sh,len(buf),None,buf)
            raise ValueError('GLSL compile: '+buf.value.decode(errors='replace'))
        r.egl.eglGetProcAddress.restype=C.c_void_p
        fn=r.egl.eglGetProcAddress(b'glGetTranslatedShaderSourceANGLE')
        need(fn,'ANGLE translated source extension unavailable')
        buf=C.create_string_buffer(4*1024*1024)
        C.WINFUNCTYPE(None,C.c_uint,C.c_int,C.c_void_p,C.c_void_p)(fn)(sh,len(buf),None,buf)
        out=buf.value.decode()
        need('@@ PIXEL MAIN PARAMETERS @@' in out and 'return generateOutput();' in out,
             'This ANGLE backend did not return the expected SM5 translation')
        return out
    finally:g.glDeleteShader(sh)

def numeric(v):
    need(type(v) in (float,int) and math.isfinite(v),'Expected a finite numeric uniform')
    return str(float(v))

def literal(t,v):
    if isinstance(v,dict):v=v['value']
    if t=='float':return numeric(v)
    if t=='int' and type(v)==int:return str(v)
    if t=='bool' and type(v)==bool:return str(v).lower()
    need(t in ('float2','float3','float4') and isinstance(v,list) and len(v)==int(t[-1]),'Unsupported uniform '+t)
    return t+'('+','.join(map(numeric,v))+')'

def glsl(src,params,clock,uv,alpha):
    need(not re.search(r'\b(gl_FragCoord|gl_FragDepth|gl_FrontFacing|gl_PointCoord|gl_SampleID|gl_VertexID)\b',src),
         'Needs a screen, depth or point-sprite adapter, not UV coordinates')
    if not re.search(r'\bprecision\s+\w+\s+float',src):
        src=re.sub(r'\A(\s*#version[^\n]*\n)?',lambda m:(m[1] or '')+'precision highp float;\n',src,count=1)
    h=angle(src)
    # Never copy ANGLE driver buffers, register assignments, or implicit screen data.
    h=re.sub(r'cbuffer DriverConstants\s*:\s*register\(b1\)\s*\{.*?^\};', '', h,flags=re.S|re.M)
    binds=[]
    def uniform(m):
        t,name=m.groups()
        raw=name[1:]
        if raw in clock:
            need(t=='float','Clock must be float')
            slope,offset=clock[raw]
            value='xp_clock*'+numeric(slope)+'+'+numeric(offset)
        else:
            need(raw in params,'Missing uniform '+raw+'; provide uniforms in the source recipe')
            value=literal(t,params[raw])
        binds.append(name+'='+value+';')
        return 'static '+t+' '+name+';'
    h=re.sub(r'uniform\s+(\w+)\s+(_\w+)\s*:\s*register\(c\d+\);',uniform,h)
    vary=h.split('// Varyings')[-1].split('@@ PIXEL OUTPUT @@')[0]
    for typ,key in re.findall(r'^static\s+(\w+)\s+(_\w+)\s*=',vary,re.M):
        need(typ=='float2' and key[1:] in uv,'Unmapped varying '+key+'; export the actual UV input or a separate host adapter')
        binds.append(key+'=xp_in.tex.xy;')
    outputs=re.findall(r'^static\s+float4\s+(out_\w+)\s*=',h,re.M)
    if 'gl_Color[0]' in h and not outputs:outputs=['gl_Color[0]']
    need(len(outputs)==1,'One fragment output required')
    samplers=re.findall(r'\buniform\s+(?:(?:highp|lowp|mediump)\s+)?sampler2D\s+(\w+)\s*;',src)
    active=re.findall(r'static const uint _(\w+) = (\d+);',h)
    active=[(n,int(j)) for n,j in active if n in samplers]
    need(len(active)<=1,'More than one sampler requires explicit HLSL slot mapping')
    if active:
        need(active[0][1]==0,'Unsupported sampler register')
        h=h.replace('uniform Texture2D<float4> textures2D[1] : register(t0);','Texture2D<float4> t_xml_diffuse_1:register(t1);')
        h=h.replace('uniform SamplerState samplers2D[1] : register(s0);','SamplerState xp_sampler:register(s0);')
        h=re.sub(r'textures2D\[\w+\]','t_xml_diffuse_1',h)
        h=re.sub(r'samplers2D\[\w+\]','xp_sampler',h)
    need(not re.search(r'(^uniform |^cbuffer |^RW\w+|samplerMetadata|dx_Misc)',h,re.M),'Extra uniforms, scene buffers or unsupported sampler')
    h=h.replace('@@ PIXEL OUTPUT @@','').replace('PS_OUTPUT main(@@ PIXEL MAIN PARAMETERS @@)','float4 xp_fragment(XPInput xp_in)')
    h=h.replace('@@ MAIN PROLOGUE @@','\n'.join(binds)).replace('return generateOutput();','return '+outputs[0]+';')
    need('@@' not in h,'Unsupported ANGLE stage')
    return HEADER+h+'\n', [p[0] for p in active]

def translate(src,language,spec):
    need('\0' not in src and not re.search(r'^\s*#\s*include',src,re.M),'Provide self-contained source with includes resolved')
    alpha=spec.get('alpha','straight')
    need(alpha in ('straight','premultiplied','additive','additive_premul'),'Unknown blend convention')
    if language=='glsl':
        clock=spec.get('clock',{n:[1,0] for n in ['time','iTime','uTime','u_time']})
        h,tex=glsl(src,spec.get('uniforms',{}),clock,spec.get('uv',['uv','vUv','v_uv','vUV','texCoord','vTexCoord']),alpha)
        expr='xp_fragment(i)'
    else:
        need(language=='hlsl' and re.search(r'\bfloat4\s+fx\s*\(',src),'HLSL: expose float4 fx(float2 uv, float seconds)')
        tex=['diffuse'] if re.search(r'\bt_xml_diffuse_1\b',src) else []
        h=HEADER+src+'\n'
        expr='fx(i.tex.xy,xp_clock)'
    blend={'straight':'c.rgb*=c.a;', 'premultiplied':'', 'additive':'c.rgb*=c.a; c.a=0.;','additive_premul':'c.a=0.;'}[alpha]
    return h+'\nfloat4 ps_main_deferred_alpha_XP_ENTRY(XPInput i):SV_Target { float4 c='+expr+'; '+blend+' return c; }\n',tex
