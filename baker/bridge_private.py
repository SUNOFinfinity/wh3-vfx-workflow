"""Read a private SM5 pixel entry from an authored PFH5. Never execute supplied code.
Only the selected declaration and its required, non-overriding variants can leave the input.
"""
from functools import lru_cache
import hashlib,io,re,struct
import xml.etree.ElementTree as ET
from native_vfx_profiles import canonical,check_path
from bridge_index import text
from pfh5 import PFH5Pack

def need(condition,msg):
    if not condition:raise ValueError(msg)

class Reader(io.BytesIO):
    def take(self,n):
        b=self.read(n)
        need(len(b)==n,'Incomplete binary field')
        return b
    def number(self,fmt='I'):
        return struct.unpack('<'+fmt,self.take(struct.calcsize('<'+fmt)))[0]
    def start(self):
        need(self.take(10)==b'FASTBIN0\x01\x00','Expected FASTBIN0 v1')
    def string(self):
        return self.take(self.number('H')).decode('ascii')

@lru_cache(maxsize=2)
def dependencies(raw):
    f=Reader(raw);f.start();out={}
    for _ in range(f.number()):
        src=canonical(f.string());f.string();f.string()
        data=f.take(32)
        out[src]=(''.join(f'{x&15:X}{x>>4:X}' for x in data[:16]),data[16:])
        for __ in range(3):
            for ___ in range(f.number()):f.string()
        need(f.number('H')==0,'Unknown manifest variant')
    need(not f.read(),'Unexpected manifest suffix')
    return out

def parse(raw):
    f=Reader(raw);f.start()
    h={k:f.string() for k in ('api','src','entry','stage','sm','flags','token')}
    h['defines']=[(f.string(),f.string()) for _ in range(f.number())]
    codes=[f.take(f.number()) for _ in range(f.number())]
    need(not f.read() and codes and h['api']=='dx11' and h['sm']=='SHADER_MODEL_5_0','Unsupported binary format')
    return h,codes

def signature(codes):
    need(len(codes)==1,'Expected one PS program')
    b=codes[0]
    need(len(b)>=32 and b[:4]==b'DXBC' and struct.unpack_from('<I',b,24)[0]==len(b),'Invalid DXBC')
    chunks={}
    for i in range(struct.unpack_from('<I',b,28)[0]):
        offset=struct.unpack_from('<I',b,32+4*i)[0]
        tag,n=struct.unpack_from('<4sI',b,offset)
        need(offset+8+n<=len(b),'Broken shader chunk')
        chunks[tag]=b[offset+8:offset+8+n]
    code=chunks.get(b'SHEX') or chunks.get(b'SHDR')
    need(code and struct.unpack_from('<I',code)[0]==0x50 and b'OSGN' in chunks,'Expected SM5 pixel shader')
    return chunks[b'OSGN']

def address(h,deps):
    src=canonical(h['src'])
    need(src in deps,'Unknown WH3 source identifier')
    token,dep=deps[src]
    need(h['token']==token,'Source version does not match current game')
    # CA's addressing algorithm uses MD5 over the dependency token and ordered defines.
    key=h['api']+h['entry']+h['stage']+''.join(a+b for a,b in h['defines'])
    raw=hashlib.md5(dep+key.encode('ascii')).digest()
    return 'fxc/'+re.sub(r'[/\\.]','_',src)+'_'+''.join(f'{x&15:x}{x>>4:x}' for x in raw)+'.hlsl_compiled'

def import_program(stock,pack,path):
    need(re.fullmatch(r'shaders/(?:[a-z0-9_]+/)*[a-z0-9_]+\.xml\.shader',path),'Private shader path required')
    need(not stock.locate(path) and pack.has(path),'Missing declaration or vanilla name collision: '+path)
    raw=pack.read(path);shader=ET.fromstring(raw)
    tech=shader.findall('TECHNIQUES/TECHNIQUE')
    need(shader.tag=='SHADER' and len(tech)==1,'Private adapter requires one technique')
    t=tech[0];src=canonical(text(t,'source'));ps=text(t,'ps')
    need(src.endswith('.xml.hlsl') and re.fullmatch(r'ps_[a-z0-9_]+',ps),'Invalid source or entry')
    check_path(src,'.xml.hlsl')
    base=stock.read(src.removesuffix('.hlsl')+'.shader')
    need(base,'No matching original shader declaration')
    original=ET.fromstring(base)
    matches=[a for a in original.iter('TECHNIQUE') if all(text(t,k)==text(a,k) for k in
              ('source','vs','gs','hs','ds','cs','model','svt','tt','primitive_topology'))]
    need(len(matches)==1 and text(t,'model')=='SHADER_MODEL_5_0' and text(t,'svt')=='SVT_DEFERRED_ALPHA'
         and text(t,'vs')=='vs40_main','Only static deferred-alpha PS extensions are enabled')
    parent=text(matches[0],'ps')
    need(ps not in {text(a,'ps') for a in original.iter('TECHNIQUE')},'Reusing a vanilla PS entry is not a private program')
    deps=dependencies(stock.read('fxc/shaders.manifest'))
    prefix='fxc/'+re.sub(r'[/\\.]','_',src)+'_'
    # Required permutations are derived from this installation, not guessed from filenames.
    keys=set()
    for file in stock.paths:
        if not file.lower().endswith(('shaders.pack','shaders_bl.pack')):continue
        start=prefix.replace('/','\\')
        keys.update(p for p, in stock.db.execute("select key from entries where pack=? and key>=? and key<?",(file,start,start+'\uffff')))
    chosen={path:raw}
    for key in keys:
        h,body=parse(stock.read(key))
        if canonical(h['src'])!=src or h['stage']!='PS' or h['entry']!=parent:continue
        h['entry']=ps
        addr=address(h,deps)
        need(not stock.locate(addr) and pack.has(addr),'Missing private permutation or conflict: '+addr)
        blob=pack.read(addr);other,newbody=parse(blob)
        need(h==other and signature(newbody)==signature(body),'Invalid permutation or render-target signature')
        chosen[addr]=blob
    need(len(chosen)>1,'No stock PS variants resolved')
    return chosen

def collect(stock,file,material,name):
    p=PFH5Pack(file)
    keys=[canonical(rec[0]) for rec in p.entries]
    need(len(set(keys))==len(keys),'Duplicate paths in shader source')
    check_path(material,'.xml.material')
    need(p.has(material),'No such private material: '+material)
    x=ET.fromstring(p.read(material))
    sh=canonical(text(x,'shader'))
    need(sh.split('/')[-1]==name+'.xml.shader','Private material does not reference requested shader')
    assets=import_program(stock,p,sh)
    for node in x.findall('textures/texture'):
        src=canonical(text(node,'source'))
        check_path(src,'.dds')
        if stock.locate(src):
            need(not p.has(src),'Vanilla texture override refused: '+src)
        else:
            need(src.startswith('vfx/') and p.has(src),'Unresolved private texture: '+src)
            blob=p.read(src)
            need(blob.startswith(b'DDS ') and len(blob)>128,'Invalid texture: '+src)
            assets[src]=blob
    return x,assets
