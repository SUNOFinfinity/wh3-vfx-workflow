import os,sys,struct,json,re
from pathlib import Path
from xml.etree import ElementTree as ET
base=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(base),str(base/'shader_port')]
from compile9 import compile_shader
from bridge_private import parse,dependencies,address,signature,need
from lrci_dx import disassemble
import lrci,shader_bridge as bridge
from pfh5 import guard_output, PFH5Pack,write_standalone_pfh5

import numpy as np
import argparse,subprocess,shutil
from pack9 import dds
from PIL import Image
from review import review
HERE=Path(__file__).resolve().parent
HOST="shaders/weighted4_character.xml."
PASSES={'ps_main_gbuffer':'gbuffer','ps_main_ui':'ui'}
def save(p,obj):p.write_text(json.dumps(obj,indent=2,ensure_ascii=False),encoding='utf8')
def encode(h,code):
    def string(x):
        b=x.encode('ascii')
        return struct.pack('<H',len(b))+b
    head=b'FASTBIN0\x01\x00'+b''.join(string(h[n]) for n in ('api','src','entry','stage','sm','flags','token'))
    head+=struct.pack('<I',len(h['defines']))+b''.join(string(k)+string(v) for k,v in h['defines'])
    return head+struct.pack('<II',1,len(code))+code
def inputs(asm):
    lines=asm.split('Input signature:')[1].split('Output signature:')[0].splitlines()
    return [s.split()[:7] for s in lines if re.match(r'^// \w+\s+\d+ ',s)]
def bindings(asm):
    lines=asm.split('Resource Bindings:')[1].split('Input signature:')[0].splitlines()
    return {x.split()[1]:x.split()[-2] for x in lines if re.search(r'\s(?:cb|[st])\d+\s+1\s*$',x)}
def compile_passes(stock,spec,source,out):
    deps=dependencies(stock.read('fxc/shaders.manifest'))
    name=spec['name'];shader='shaders/'+name+'.xml.shader'
    root=ET.fromstring(stock.read(HOST+'shader'))
    wrapper=(HERE/'weighted4.hlsl').read_text(encoding='utf8')
    if spec.get('use_surface_f0'):
        need(0 <= spec['specular'] <= 1,'Expect specular control in [0,1]')
        wrapper='#define USE_SURFACE_F0\n'+wrapper
    assets={};programs={};records=[]
    for t in root.findall('.//TECHNIQUE'):
        if t.findtext('ps') in PASSES:
            t.find('ps').text+='_'+name
    assets[shader]=ET.tostring(root)
    for k,h,z in lrci.stock_variants(stock,HOST+'hlsl'):
        old=h['entry']
        if old=='vs40_main_4_bones':
            programs['vs']=z[0]
        if old not in PASSES:continue
        need(address(h,deps)==k,'Source address mismatch')
        slot=PASSES[old];shadow=any(x=='ENABLE_SHADOWS' for x,y in h['defines'])
        tag=slot+('_shadow' if shadow else '')
        entry=old+'_'+name
        src=('#define ENTRY '+entry+'\n'+('#define UI_PASS\n' if slot=='ui' else '')+
             ('#define ENABLE_SHADOWS\n' if shadow else '')+wrapper.replace('// MATERIAL',source))
        (out/(tag+'.hlsl')).write_text(src,encoding='utf8')
        code=compile_shader(src.encode(),entry)
        ref=disassemble(code);orig=disassemble(z[0])
        need(inputs(ref)==inputs(orig) and len(inputs(ref))==16 and signature(z)==signature([code]),'Incompatible I/O '+tag)
        slots=bindings(ref)
        need(slots and all(bindings(orig).get(n)==v for n,v in slots.items()),'Unknown resource or slot drift: '+str(slots))
        (out/(tag+'.asm')).write_text(ref,encoding='utf8')
        h=dict(h,entry=entry);key=address(h,deps)
        need(key not in assets and not stock.locate(key),'Shader address collision')
        assets[key]=encode(h,code)
        need(parse(assets[key])==(h,[code]),'FASTBIN round trip')
        programs['stock_'+tag]=z[0]
        records.append(dict(tag=tag,entry=entry,bindings=slots,compiled=key,io_match=True))
    need(len(records)==4 and 'vs' in programs and not stock.locate(shader),'Missing pass or occupied shader')
    save(out/'shader_pass.json',dict(vertex='vs40_main_4_bones',variant=records,shader=shader))
    return assets,programs,records,shader

def field(a,i,n,v):
    b=v.encode('ascii');need(len(b)<n,'Fixed field overflow')
    a[i:i+n]=b.ljust(n,b'\0')
def fixture(root,spec,shader):
    name=spec['name'];prefix='variantmeshes/character_port/'+name+'/'
    t=(root/'template.bin').read_bytes()
    need(len(t)==2500 and t[:4]==b'RMV2' and struct.unpack_from('<I',t,260)[0]==2248,'Expect WH3 V8 marker-free 36B reference headers')
    head=bytearray(t[:168]);struct.pack_into('<I',head,8,1);field(head,12,128,spec['skeleton'])
    ws=ET.Element('model',version='1')
    rm=prefix+name+'.rigid_model_v2';mt=prefix+name+'.xml.material'
    ET.SubElement(ws,'geometry').text=rm
    mats=ET.SubElement(ws,'materials')
    blocks=[];nv=ni=0
    pieces=list(root.glob('part*.bin'))
    need(1<=len(pieces)<=32,'Expected part0.bin ... partN.bin')
    for part in range(len(pieces)):
        a=(root/f'part{part}.bin').read_bytes()
        v,k=struct.unpack_from('<II',a);need(0<v<=65535 and k>0 and len(a)==8+v*36+k*2 and k%3==0,'Bad vertex block')
        q=bytearray(t[252:])
        field(q,82,32,name+'_'+str(part));field(q,114,256,prefix)
        for j,tx in enumerate(['b','n','m','m']):field(q,944+260*j,256,prefix+tx+'.dds')
        xyz=np.ndarray((v,3),'<f2',a,8,(36,2))
        struct.pack_into('<6f',q,24,*xyz.min(0),*xyz.max(0))
        struct.pack_into('<5I',q,4,2248+36*v+2*k,2248,v,2248+36*v,k)
        blocks.append(q+a[8:]);nv+=v;ni+=k
        ET.SubElement(mats,'material',part_index=str(part),lod_index='0').text=mt
    struct.pack_into('<4I',head,140,len(blocks),36*nv,ni*2,168)
    m=ET.parse(root/'template.xml').getroot()
    m.find('shader').text=shader;m.find('name').text=name+'.xml'
    for tex in m.findall('textures/texture'):
        key={'t_xml_base_colour':'b','t_xml_normal':'n','t_xml_material_map':'m'}.get(tex.findtext('slot'))
        if key:tex.find('source').text=prefix+key+'.dds'
    for p in m.findall('params/param'):
        if p.findtext('name')=='receives_blood':p.find('value').text='0'
    mat=dds(Image.new('RGBA',(4,4),(round(spec['metalness']*255),round(spec['roughness']*255),255,255)))
    return {prefix+name+'.wsmodel':ET.tostring(ws),rm:bytes(head)+b''.join(blocks),mt:ET.tostring(m),
            prefix+'b.dds':(root/'b.dds').read_bytes(),prefix+'n.dds':(root/'n.dds').read_bytes(),prefix+'m.dds':mat},prefix+name+'.wsmodel'

def read_model(pack,ws,shader,work,names):
    model=ET.fromstring(pack.read(ws));rm=pack.read(model.findtext('geometry'))
    mats=model.findall('materials/material')
    need(1<=len(mats)<=32 and all(x.text==mats[0].text for x in mats),'one material required')
    mat=ET.fromstring(pack.read(mats[0].text));need(mat.findtext('shader')==shader,'Shader link')
    slots={t.findtext('slot'):t.findtext('source') for t in mat.findall('textures/texture')}
    for slot,key in [('base_colour','b'),('normal','n'),('material_map','m')]:
        data=pack.read(slots['t_xml_'+slot])
        if key!='m':
            h=np.frombuffer(data,'<u4',33)
            need(h[4]==h[3] and h[4] in [256,512,1024,2048,4096] and 1<=h[7]<=13 and h[32]==(99 if key=='b' else 98),'BC7 DX10 format')
        else:need(data[84:88]==bytes(4) and len(data)>=192,'material map format')
        (work/(key+'.dds')).write_bytes(data)
    off=struct.unpack_from('<I',rm,152)[0];vv=[]
    for i in range(len(mats)):
        size,header,v,end,k=struct.unpack_from('<5I',rm,off+4)
        need(end==header+36*v and size==end+2*k and np.frombuffer(rm,'<u2',k,off+end).max()<v,'Bad indices')
        (work/f'part{i}.bin').write_bytes(struct.pack('<II',v,k)+rm[off+header:off+size])
        vv.append(np.frombuffer(rm,'u1',36*v,off+header).reshape(v,36));off+=size
    a=np.vstack(vv)
    need(off==len(rm) and len(a)<=65535*len(mats) and np.all(a[:,12:16].sum(1)==255) and a[:,8:12].max()<len(names),'Skin readback')
    return a,len(mats)

def execute(args,out):
    root=args.source.resolve()
    spec=json.loads((root/'character.json').read_text(encoding='utf-8-sig'))
    need(spec['format']=='wh3-weighted4-source/1','Unsupported source format')
    name=spec['name']
    need(re.fullmatch('[a-z][a-z0-9_]{2,24}',name) and re.fullmatch('[a-z][a-z0-9_]{1,40}',spec['skeleton']),'Bad key')
    src=(root/spec['material']).resolve()
    need(src.is_relative_to(root) and src.suffix=='.hlsl','Expected project HLSL')
    if not args.shader_only:
        for k in ['pose.bin','bones.json','template.bin','template.xml','b.dds','n.dds','reference.png']:
            need((root/k).resolve().is_relative_to(root),'Expected project file '+k)
        need(all(p.resolve().is_relative_to(root) for p in root.glob('part*.bin')),'Non-local mesh')
    source=src.read_text(encoding='utf-8-sig')
    need('#' not in source,'No preprocessor directives in material fragment')
    if args.inspect:
        return dict(status='INSPECTED',spec=spec,files={x.name:x.stat().st_size for x in root.iterdir() if x.is_file()})
    stock=bridge.resources()
    assets,programs,records,shader=compile_passes(stock,spec,source,out)
    ir=out/'ir';ir.mkdir()
    if not args.shader_only:
        fixture_files,ws=fixture(root,spec,shader)
        assets.update(fixture_files)
    for k in assets:need(not stock.locate(k),'Stock conflict: '+k)
    pf=ir/'character_sandbox.pack'
    write_standalone_pfh5(pf,assets)
    pack=PFH5Pack(pf)
    decl=ET.fromstring(pack.read(shader))
    deps=dependencies(stock.read('fxc/shaders.manifest'))
    for r in records:
        h,bc=parse(pack.read(r['compiled']))
        need(address(h,deps)==r['compiled'] and h['entry']==r['entry'] and
             any(t.findtext('ps')==h['entry'] and t.findtext('vs')=='vs40_main_4_bones' for t in decl.findall('.//TECHNIQUE')),'Unreachable PS')
        programs[r['tag']]=bc[0]
    manifest=dict(format='wh3-weighted4-sandbox/1',name=name,shader=shader,assets=list(assets),deployable=False)
    if args.shader_only:
        save(ir/'manifest.json',manifest)
        return dict(status='SHADER_ONLY')
    work=out/'audit';work.mkdir()
    names=json.loads((root/'bones.json').read_text())
    need(len(set(names))==len(names)<=256,'Bone table')
    v,parts=read_model(pack,ws,shader,work,names)
    for k in ['bones.json','pose.bin','character.json']:shutil.copyfile(root/k,ir/k)
    matrices=np.fromfile(ir/'pose.bin','<f4').reshape(-1,256,3,4)
    need(len(matrices)>0 and 0<spec['fps']<=240 and np.isfinite(matrices).all(),'Invalid matrices')
    shutil.copyfile(ir/'pose.bin',work/'pose.bin')
    manifest.update(model=ws,frames=len(matrices),bones=len(names),fps=spec['fps'])
    save(ir/'manifest.json',manifest)
    subprocess.run([str(HERE/'build.cmd')],cwd=work,check=True)
    from light import prepare
    lighting=prepare(stock,work)
    data=bytearray()
    exe=work/'weighted.exe'
    for key in ['vs','stock_gbuffer','stock_ui','gbuffer','ui','gbuffer_shadow','ui_shadow']:
        bc=programs[key]
        data.extend(struct.pack('<I',len(bc))+bc)
    data.extend(struct.pack("<I",parts))
    camera=[*spec['center'],spec['width'],*spec['detail']]
    need(len(camera)==6 and np.isfinite(camera).all() and min(camera[2],camera[5])>0,'Shot range')
    movie_mode=4 if spec.get('sunlit_review') else 3 if spec.get('oblique_review') else 2 if spec.get('battle_review') else 1
    data.extend((' '.join(map(str,camera+[movie_mode if args.video else 0]))+'\n').encode('ascii'))
    with (out/'draw.log').open('wb') as log:
        subprocess.run([str(exe)],input=data,cwd=work,check=True,stdout=log,stderr=subprocess.STDOUT)
    actual=np.fromfile(work/'gpu.bin','<f4').reshape(len(matrices),len(v),3)
    x=v[:,:8].copy().view('<f2').astype('f')
    worst=0.
    for st in range(0,len(matrices),6):
        poses=matrices[st:st+6]
        pred=sum(np.einsum('fnij,nj->fni',poses[:,v[:,8+j]],x)*(v[:,12+j]/255.)[None,:,None] for j in range(4))
        delta=np.linalg.norm(pred-actual[st:st+len(poses)],axis=2)
        need(np.isfinite(delta).all(),'Non-finite skinning')
        worst=max(worst,float(delta.max()))
    joints=v[:,8:12][v[:,12:16]>0]
    result=dict(parts=parts,vertices=len(v),frames=len(matrices),joints=[names[j] for j in np.unique(joints)],
        blended_vertices=int(((v[:,12:16]>0).sum(1)>1).sum()),max_skin_error=worst,
        motion=float(np.max(np.linalg.norm(actual-actual[:1],axis=2))),
        lighting=lighting,status='D3D11_OFFSCREEN',host='weighted4_character',battle_verified=False)
    save(out/'skin.json',result)
    need(worst<.00005 and result['blended_vertices']>0,'Skinning mismatch')
    if (root/'reference.png').exists():
        shutil.copyfile(root/'reference.png',out/'source.png')
    if args.video:result['video_light']={1:'key',2:'battle',3:'oblique',4:'sunlit'}[movie_mode]
    review(out,spec,result,args.video)
    return result

if __name__=='__main__':
    if sys.argv[1:]==['--check']:
        stock=bridge.resources()
        need(stock.locate(HOST+'shader'),'weighted4_character missing')
        from light import prepare
        for f in ['weighted4.hlsl','build.cmd','weighted.cpp','slm.h','light.py']:need((HERE/f).is_file(),f)
        need(len([h for _,h,_ in lrci.stock_variants(stock,HOST+'hlsl') if h['entry'] in PASSES])==4,'Unexpected PS variants')
        print('OK | weighted4_character | sandbox only')
        sys.exit(0)
    p=argparse.ArgumentParser()
    p.add_argument('--source',required=True,type=Path)
    p.add_argument('--out',required=True,type=Path)
    p.add_argument('--shader-only',action='store_true')
    p.add_argument('--video',action='store_true')
    p.add_argument('--inspect',action='store_true')

    a=p.parse_args();dest=guard_output(a.out);dest.mkdir(parents=True,exist_ok=False)
    try:
        result=execute(a,dest)
    except Exception as e:
        save(dest/'result.json',dict(status='BLOCKED',error=str(e)));raise
    save(dest/'result.json',result)
    print(result['status'])
