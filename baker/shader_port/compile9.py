from pathlib import Path
import ctypes as c,struct,os,re,json,sys
import xml.etree.ElementTree as ET
base=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(base))
import baker_config,lrci,shader_bridge as bridge
from lrci_dx import method,P,U,Z,check,release,disassemble
from bridge_private import parse,address,dependencies,signature

def compile_shader(src,entry):
    compiler=c.WinDLL('d3dcompiler_47.dll').D3DCompile
    compiler.argtypes=[P,Z,P,P,P,c.c_char_p,c.c_char_p,U,U,P,P]
    obj,err=P(),P()
    def content(blob):
        return c.string_at(method(blob,3,P)(blob),method(blob,4,Z)(blob))
    try:
        hr=compiler(src,len(src),None,None,None,entry.encode(),b'ps_5_0',(1<<11)|(1<<15),0,c.byref(obj),c.byref(err))
        if hr<0 and err:raise RuntimeError(content(err).decode(errors='replace'))
        check(hr);return content(obj)
    finally:
        if obj:release(obj)
        if err:release(err)
def pack_program(code,name,*,basic=False):
    stock=bridge.resources()
    fn='shaders/wh3_vfx_basic_mesh.xml.' if basic else 'shaders/wh_vfx_mesh_vertex_anim.xml.'
    deps=dependencies(stock.read('fxc/shaders.manifest'))
    root=ET.fromstring(stock.read(fn+'shader'))
    tech,=root.findall('TECHNIQUES/TECHNIQUE')
    old=tech.findtext('ps')
    entry=old+'_'+name
    tech.find('name').text=name
    tech.find('ps').text=entry
    assets={'shaders/'+name+'.xml.shader':ET.tostring(root)}
    def s(t):
        b=t.encode('ascii')
        return struct.pack('<H',len(b))+b
    for key,h,blobs in lrci.stock_variants(stock,fn+'hlsl'):
        if h['entry']!=old:continue
        assert address(h,deps)==key and signature(blobs)==signature([code])
        h['entry']=entry
        k=address(h,deps)
        assert k not in assets and not stock.locate(k)
        head=b'FASTBIN0\x01\x00'+b''.join(s(h[n]) for n in ('api','src','entry','stage','sm','flags','token'))
        head+=struct.pack('<I',len(h['defines']))+b''.join(s(x)+s(y) for x,y in h['defines'])
        assets[k]=head+struct.pack('<II',1,len(code))+code
        assert parse(assets[k])==(h,[code])
    assert len(assets)==3
    return assets
