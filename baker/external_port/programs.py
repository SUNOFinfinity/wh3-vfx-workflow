"""Compile using the game's actual static-mesh PS permutations, before creating effect IR."""
import os, re, shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
from PIL import Image
from inputs import local, save
from lower import translate
from bridge_private import need
from pfh5 import PFH5Pack,write_standalone_pfh5
import authored_programs as ap, shader_bridge as bridge, lrci
from workflow_shaders import template
from compile9 import compile_shader,pack_program
from pack9 import dds

def name_ok(s):
    need(isinstance(s,str) and re.fullmatch('[a-z][a-z0-9_]{1,38}',s),'Use a lowercase ASCII identifier (2–39 characters)')
    return s

def material(name):return 'vfx/external/'+name+'/sample.xml.material'

def build_one(spec,n,root,dest,ir,name,known):
    mid='m'+str(n)
    path=f'vfx/xp/{name}/{mid}.xml.material'
    if 'shader' in spec:
        need(not {'fragment','source','textures','uniforms'}&spec.keys(),'Use an existing shader OR supply source')
        key=spec['shader']
        need(key in ap.PROGRAMS or key in bridge.registry(),'Unknown installed shader: '+str(key))
        return template(key,path),dict(route='reuse',shader=key)
    if 'fragment' in spec:
        src=spec['fragment'];kind='glsl'
    else:
        f=local(root,spec['source'])
        src=f.read_text('utf-8-sig')
        kind={'.glsl':'glsl','.frag':'glsl','.hlsl':'hlsl','.fx':'hlsl'}.get(f.suffix.lower())
    need(kind and isinstance(src,str),'Provide a fragment shader or an HLSL fx function')
    target=dest/mid;target.mkdir()
    (target/('original.'+kind)).write_text(src,'utf8')
    h,slots=translate(src,kind,spec)
    image=None
    if slots:
        need(slots[0] in spec.get('textures',{}),'Bind a local texture for '+slots[0])
        with Image.open(local(root,spec['textures'][slots[0]])) as im:
            need(im.width*im.height<=16777216,'Texture too large')
            image=dds(im.convert('RGBA'))
    key='hl_xp_'+name_ok(spec.get('id',name if n==0 else name+'_'+str(n)))
    # Reuse by normalized translated program AND bound texture, not by a display label.
    for existing,folder in known.items():
        if (folder/'kernel.hlsl').read_text('utf8')!=h:continue
        p=PFH5Pack(folder/'donor.pack')
        tex='vfx/external/'+existing+'/diffuse.dds'
        if (p.read(tex) if p.has(tex) else None)==image:
            key=existing
            break
    (target/'kernel.hlsl').write_text(h,'utf8')
    h=h.replace('ps_main_deferred_alpha_XP_ENTRY','ps_main_deferred_alpha_'+key)
    (target/'source.hlsl').write_text(h,'utf8')
    code=compile_shader(h.encode('utf8'),'ps_main_deferred_alpha_'+key)
    bound,_,_,_=lrci.reflect(code)
    need(set(bound.values())==({'t_xml_diffuse_1'} if image else set()),'Sampler missing, optimized away or not mapped to WH3 diffuse_1')
    assets=pack_program(code,key,basic=True)
    stock=bridge.resources()
    need(key not in bridge.registry() and not stock.locate('shaders/'+key+'.xml.shader'),'Original program cannot be replaced')
    t=ET.Element('material')
    ET.SubElement(t,'name').text='sample.xml'
    ET.SubElement(t,'shader').text='shaders/'+key+'.xml.shader'
    ET.SubElement(t,'sort_override').text='9'
    tx=ET.SubElement(t,'textures')
    if image:
        src_path='vfx/external/'+key+'/diffuse.dds'
        entry=ET.SubElement(tx,'texture')
        ET.SubElement(entry,'slot',version='2').text='t_xml_diffuse_1'
        ET.SubElement(entry,'source').text=src_path
        assets[src_path]=image
    ET.SubElement(t,'params')
    assets[material(key)]=ET.tostring(t)
    file=target/'donor.pack'
    write_standalone_pfh5(file,assets)
    p=PFH5Pack(file)
    if key in known:
        prev=PFH5Pack(known[key]/'donor.pack')
        need(prev._lookup.keys()==p._lookup.keys() and all(prev.read(n)==p.read(n) for n in p._lookup),
             'Shader collision: '+key+' — choose a new versioned name')
    else:need(key not in ap.PROGRAMS,'Cannot overwrite existing program')
    report=lrci.resolve(stock,p,'shaders/'+key+'.xml.shader')[0]
    save(target/'reflection.json',report)
    save(target/'external.json',dict(version=1,shader=key))
    if key in ap.PROGRAMS:
        result=template(key,path);route='reuse'
    else:
        route='new' if key not in known else 'reuse-in-batch'
        known[key]=target
        bundle=key+'.pack'
        if not (ir/bundle).exists():shutil.copyfile(file,ir/bundle)
        result=dict(shader=key,bridge='private',shader_bundle=bundle,stock_material=material(key),pack_path=path,
                    texture_slots={},parameters={})
    return result,dict(route=route,shader=key,variants=report['ps'],slots=report['slots'])

def register(pending):
    """Atomic group visibility on Windows: stage one complete batch, never replace a live entry."""
    from vfx_publish import publish_lock
    import uuid
    if not pending:return
    from pfh5 import guard_output
    root=ap.LOCAL/'external'
    need(guard_output(root)==root,'Expected a physical registry')
    root.mkdir(parents=True,exist_ok=True)
    with publish_lock(root/'catalog'), TemporaryDirectory(dir=root,prefix='.incoming-') as scratch:
        for key,src in pending.items():
            need(not any(root.glob('batch-*/'+key+'/external.json')),'Concurrent registration: '+key)
            dst=Path(scratch)/'batch'/key
            shutil.copytree(src,dst)
            for q in src.iterdir():
                need(q.read_bytes()==(dst/q.name).read_bytes(),'Installation copy failed')
        os.rename(Path(scratch)/'batch',root/('batch-'+uuid.uuid4().hex))
