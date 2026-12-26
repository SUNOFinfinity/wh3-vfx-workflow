"""One typed material interface shared by IR validation, sandbox baking and authoring tools."""
import argparse,json,re
from functools import lru_cache
from pathlib import Path
import xml.etree.ElementTree as ET

from bridge_index import layout,old,packs,text,textures
from native_vfx_profiles import canonical,check_path,convert
from pfh5 import guard_output,PFH5Pack,write_standalone_pfh5
from vanilla_index import VanillaIndex
from bridge_private import collect,need

@lru_cache(maxsize=1)
def registry():
    d=json.loads(Path(__file__).with_name('shader_registry.json').read_text('utf8'))
    need(d['format']==2 and len(d['programs'])==150,'Unsupported registry format')
    return d['programs']

@lru_cache(maxsize=1)
def resources():
    return VanillaIndex(packs())

def path_ok(path,ext):
    check_path(path,ext)
    need(bool(re.fullmatch(r'[\w ./()\-+]+',path.replace('\\','/'))) and path==path.strip(),'Bad path: '+path)

def verify_layout(default,material):
    params,slots=layout(material)
    need({k:v[0] for k,v in params.items()}==default['param_types']
         and list(slots)==default['slot_names'],'Stock material layout changed: '+default['path'])
    return params,slots

def local_defaults(row):
    default=row['default']
    data=resources().read(default['path'])
    need(data,'Missing local material: '+default['path'])
    material=ET.fromstring(data)
    need(canonical(text(material,'shader'))==row['path'],'Stock shader changed: '+default['path'])
    params,slots=verify_layout(default,material)
    return dict(default,params=params,slots=slots,sort=text(material,'sort_override'))

def resolve(spec,ir=None):
    shader=spec['shader']
    need(not old(shader),'Use existing typed profile for '+shader)
    need(re.fullmatch('[a-z0-9_]+',shader),'Expected lowercase shader key')
    stock=resources()
    if spec['bridge']=='private':
        need(shader not in registry(),'Cannot shadow an installed material')
        key=spec['shader_bundle']
        path_ok(key,'.pack')
        import authored_programs as ap
        if canonical(key).startswith(ap.PREFIX):
            need(ap.builtin(spec),'Invalid installed shader reference')
            file=ap.source(shader)
        else:
            base=Path(ir).resolve()
            file=(base/key).resolve()
            need(file.is_relative_to(base) and file.is_file(),'Private bundle must be inside the IR directory')
        root,parts=collect(stock,file,spec['stock_material'],shader)
        if shader in ap.PROGRAMS:
            ap.identify(canonical(text(root,'shader')),{k:b for k,b in parts.items() if not k.endswith('.dds')})
        return 'mesh',root,parts
    need(spec['bridge']=='vanilla' and 'shader_bundle' not in spec,'Expected vanilla or private bridge')
    profile=registry().get(shader)
    need(profile,'No registered VFX path: '+shader)
    path=canonical(spec.get('stock_material',profile['default']['path']))
    need(path in profile['candidates'],'Stock material is not bound to this shader')
    data=stock.read(path)
    need(data,'Missing donor material: '+path)
    x=ET.fromstring(data)
    need(canonical(text(x,'shader'))==profile['path'] and stock.locate(profile['path']),'Stock shader changed: refresh registry')
    if path==profile['default']['path']:
        verify_layout(profile['default'],x)
    return profile['route'],x,{}

def record(spec):
    return dict(shader=spec['shader'],bridge=spec['bridge'],route='mesh' if spec['bridge']=='private' else registry()[spec['shader']]['route'],
                l2='NOT_EVALUATED',release=False)

def describe(manifest):
    return {mid:record(s) for mid,s in manifest.get('materials',{}).items() if 'bridge' in s}

def check_paths(*maps):
    paths=set()
    for assets in maps:
        for key in assets:
            path=canonical(key)
            need(path not in paths,'Colliding material/texture path: '+path)
            paths.add(path)

def host(mesh,manifest):
    need(set(mesh)=={'stock_wsmodel','wsmodel_pack_path','material_id'},'Stock host cannot be combined with mesh rebuilding')
    mat=manifest['materials'][mesh['material_id']]
    need(mat.get('bridge')=='vanilla','Stock host requires registered vanilla profile')
    row=registry()[mat['shader']]
    source=mesh['stock_wsmodel']
    path_ok(source,'.wsmodel')
    path_ok(mesh['wsmodel_pack_path'],'.wsmodel')
    need(canonical(mesh['wsmodel_pack_path']).startswith('vfx/') and not resources().locate(mesh['wsmodel_pack_path']),'Use a new vfx/ WSModel path')
    raw=resources().read(source)
    need(raw,'Missing stock model: '+source)
    x=ET.fromstring(raw)
    geo=text(x,'geometry')
    need(geo and resources().locate(geo),'Missing geometry: '+geo)
    target=canonical(mat.get('stock_material',row['default']['path']))
    count=0
    for node in x.iter('material'):
        if canonical(node.text or '')==target:
            node.text=mat['pack_path'].replace('\\','/')
            count+=1
        else:need(node.text and resources().locate(node.text),'Missing other material on '+source)
    need(count,'Material not used by '+source)
    return ET.tostring(x,encoding='utf-8')

def material(name,spec,paths,ir=None):
    invalid=set(spec)-{'pack_path','shader','stock_material','bridge','shader_bundle','parameters','texture_slots','sort_override'}
    need(not invalid,'Unknown bridge fields: '+str(sorted(invalid)))
    path=spec['pack_path']
    path_ok(path,'.xml.material')
    need(canonical(path).startswith('vfx/') and not resources().locate(path),'Choose a new vfx/ material path')
    route,x,parts=resolve(spec,ir)
    params,slots=layout(x)
    need(x.tag=='material' and x.find('name') is not None,'Bad material root')
    x.find('name').text=name+'.xml'
    if 'sort_override' in spec:
        value=spec['sort_override']
        need(type(value) is int and 0<=value<=255 and x.find('sort_override') is not None,'Invalid sort_override')
        x.find('sort_override').text=str(value)
    patch=spec.get('parameters',{})
    maps=spec.get('texture_slots',{})
    need(type(patch) is dict and type(maps) is dict,'Expected parameter / texture dictionaries')
    unknown=(patch.keys()-params.keys())|(maps.keys()-slots.keys())
    need(not unknown,'Unknown parameter or texture: '+str(sorted(unknown)))
    for item in x.findall('params/param'):
        k=text(item,'name')
        kind,value=params[k]
        if k in patch:
            v=convert(kind,patch[k])
            item.find('value').text=','.join(format(x,'.9g') for x in v) if isinstance(v,list) else str(v).lower()
        else:
            convert(kind,value,True)
    import authored_programs as ap
    if spec['shader'] in (ap.E7,ap.E8) or spec['shader'] in ap.SUITE:
        ap.check_static({k:v for k,(_,v) in layout(x)[0].items()})
    used=set()
    for key,item in textures(x):
        source,attrs=slots[key]
        if key in maps:
            value=maps[key]
            need(isinstance(value,str),'Expected texture ID or .dds path')
            target=paths.get(value,value)
            path_ok(target,'.dds')
            need(attrs.get('auto_array')!='1' or canonical(source)==canonical(target),'Cannot edit a packed texture array')
            need(source.lower().endswith('.dds'),'Cannot remap a runtime scene attachment')
            source=target.replace('\\','/')
            item.find('source').text=source
        if not source.lower().endswith('.dds'):
            need(route=='terrain','Unresolved runtime attachment '+source)
            continue
        p=canonical(source);used.add(p)
        if p not in parts and not any(canonical(v)==p for v in paths.values()):
            need(resources().locate(p),'Missing DDS; supply texture_slots.'+key+' for '+source)
    parts={k:v for k,v in parts.items() if not k.endswith('.dds') or k in used}
    return ET.tostring(x,encoding='utf-8'),parts

def validate_binding(mid,spec,manifest):
    route=record(spec)['route']
    meshes={k for k,x in manifest['meshes'].items() if x.get('material_id')==mid}
    emitters=[e for e in manifest.get('particle_emitters',[]) if e.get('custom_material_id')==mid]
    if route in ('mesh','terrain','weighted'):
        need(not emitters and any(e.get('mesh_id') in meshes for e in manifest.get('rigid_emitters',[])),
             'Mesh material requires a referenced rigid mesh')
        if route!='mesh':
            need(all('stock_wsmodel' in manifest['meshes'][k] for k in meshes),'Retain the original weighted/terrain geometry')
    else:
        need(route in ('particle','decal') and not meshes and emitters,'Material needs its matching emitter/host')

def validate_particle(spec,mat):
    route=record(mat)['route']
    need(route in ('particle','decal'),'Expected a particle shader')
    rp=spec.get('render_pass')
    passes=registry()[mat['shader']]['default']['passes']
    need(rp in passes and rp in ('FULLRES_DEFERRED_ALPHA','DEFERRED_DECAL','DEFERRED_DECAL_EMISSIVE'),'Unsupported scene view: '+str(rp))
    need((rp=='FULLRES_DEFERRED_ALPHA')==(route=='particle'),'Wrong emitter family')

def stage(manifest,ir,tex_paths,entries):
    # Enforce exact compiled bytes and all private dependencies on the staged PFH5.
    out={}
    for mid,s in manifest['materials'].items():
        if 'bridge' not in s:continue
        blob,deps=material(mid,s,tex_paths,ir)
        path=s['pack_path']
        for k,data in {**deps,path:blob}.items():
            need(entries.has(k) and entries.read(k)==data,'Bridge readback differs: '+k)
        out[canonical(path)]=record(s)
    for mesh in manifest['meshes'].values():
        if 'stock_wsmodel' in mesh:
            path=mesh['wsmodel_pack_path']
            need(entries.has(path) and entries.read(path)==host(mesh,manifest),'WSModel readback differs: '+path)
    return out

def sample(n,pack_path):
    p=registry()[n]
    need(not p['legacy'],'This material has a dedicated authoring contract')
    return dict(shader=n,bridge='vanilla',pack_path=pack_path,stock_material=p['default']['path'],parameters={},texture_slots={})

def discover(file,out=None):
    """Extract only a private declaration's dependency closure. Never copy the host override."""
    p=PFH5Pack(file)
    result={'source':Path(file).name,'accepted':{},'rejected':{},'stock_materials_skipped':0}
    assets={};ids={}
    for path,*_ in p.entries:
        if not path.lower().endswith('.xml.material'):continue
        key=canonical(path)
        try:
            x=ET.fromstring(p.read(path))
            sh=canonical(text(x,'shader'))
            if resources().locate(sh):
                result['stock_materials_skipped']+=1
                continue
            name=sh.split('/')[-1].removesuffix('.xml.shader')
            need(name not in registry() and re.fullmatch('[a-z0-9_]+',name),'Shader name collision or invalid ID')
            path_ok(key,'.xml.material')
            x,extra=collect(resources(),file,key,name)
            params,slots=layout(x)
            for kind,value in params.values():convert(kind,value,True)
            ident=name+'_'+str(len(ids))
            need(not resources().locate(key) and key.startswith('vfx/'),'Material must have a private VFX path')
            spec=dict(shader=name,bridge="private",stock_material=key,shader_bundle='donor.pack',
                      pack_path='vfx/bridge_private/'+ident+'.xml.material',parameters={},texture_slots={})
            result['accepted'][ident]=dict(material=spec,params=params,slots=slots,
                       permutations=[k for k in extra if k.endswith('.hlsl_compiled')],l2='NOT_EVALUATED')
            ids[ident]=spec
            assets.update(extra);assets[key]=p.read(path)
        except (ValueError,ET.ParseError,KeyError,TypeError) as exc:
            result['rejected'][key]=str(exc)
    if out:
        root=guard_output(out)
        root.mkdir(parents=True,exist_ok=False)
        if assets:
            dest=root/'donor.pack'
            write_standalone_pfh5(str(dest),assets)
            isolated=PFH5Pack(dest)
            need(len(isolated.entries)==len(assets) and all(isolated.read(k)==b for k,b in assets.items()),'Subset readback mismatch')
            for k,s in ids.items():material(k,s,{},root)
            (root/'materials.json').write_text(json.dumps(ids,indent=2),encoding='utf8')
        (root/'discovery.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf8')
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    subs=parser.add_subparsers(dest='cmd',required=True)
    ls=subs.add_parser('list')
    ls.add_argument('--route',choices=['mesh','particle','decal','weighted','terrain'])
    ls.add_argument('--query',default='')
    sub=subs.add_parser('describe')
    sub.add_argument('shader')
    sub=subs.add_parser('discover',help='Inspect an authored pack and isolate private PS variants')
    sub.add_argument('--pack',type=Path,required=True);sub.add_argument('--out',type=Path)
    sub=subs.add_parser('template')
    sub.add_argument('shader');sub.add_argument('--path',required=True)
    sub.add_argument('--bundle',type=Path);sub.add_argument('--source-material')
    sub.add_argument('--out',type=Path)
    args=parser.parse_args()
    import authored_programs as ap
    if args.cmd=='list':
        for name,row in registry().items():
            if args.route and row['route']!=args.route:continue
            if args.query.lower() not in json.dumps([name,row['default']]).lower():continue
            print(name,row['route'],row['l2'] or 'NO_L2',sep='\t')
        for name,row in ap.PROGRAMS.items():
            if args.route in (None,'mesh') and args.query.lower() in name+' '+' '.join(row):
                print(name,'mesh',ap.capability(name)['status'],row[1],sep='\t')
    elif args.cmd=='discover':
        doc=discover(args.pack,args.out)
        print(json.dumps(doc,ensure_ascii=False,indent=2))
        if not doc['accepted']:raise SystemExit(2)
    elif args.cmd=='describe':
        if args.shader in ap.PROGRAMS:
            from workflow_shaders import info
            row=info(args.shader,{})
        else:
            row=registry()[args.shader]
            row=dict(row,default=local_defaults(row))
        print(json.dumps(row,ensure_ascii=False,indent=2))
    else:
        if args.bundle:
            need(args.source_material,'Specify the source material for a private program')
            spec=dict(shader=args.shader,bridge='private',shader_bundle=args.bundle.name,stock_material=args.source_material,
                      parameters={},texture_slots={},pack_path=args.path)
            material('probe',spec,{},args.bundle.parent)
        else:
            if args.shader in ap.PROGRAMS:
                from workflow_shaders import template
                spec=template(args.shader,args.path)
            else:spec=sample(args.shader,args.path)
        path_ok(args.path,'.xml.material')
        result=json.dumps(spec,ensure_ascii=False,indent=2)
        if args.out:
            with guard_output(args.out).open('x',encoding='utf8') as f:f.write(result+'\n')
        else:print(result)
if __name__=='__main__':main()
