"""Rebuild the declarative Route-A registry from extracted vanilla evidence; no HLSL execution."""
import argparse,csv,json,sqlite3,collections
from pathlib import Path
import xml.etree.ElementTree as ET
from functools import lru_cache
from pfh5 import guard_output
from vanilla_index import VanillaIndex,game_packs
from baker_config import WH3_DATA_DIR
from native_vfx_profiles import canonical,TEMPLATES
LEGACY={"wh_vfx_mesh_vertex_anim","wh3_rigid_baked_fluid_simulation","vfx_rigid_unlit_emissive_fresnel","wh3_vfx_distortion_mesh"}
def old(n):
    return n in LEGACY or n in TEMPLATES

def packs():
    data=Path(WH3_DATA_DIR)
    return game_packs()+sorted(data.glob('variants*.pack'))+sorted(data.glob('warmachines*.pack'))
def text(x,k):
    return x.findtext(k,'').strip()
def textures(x):
    seen=collections.Counter()
    for node in x.findall("textures/texture"):
        slot=text(node,'slot')
        if not slot or '#' in slot:raise ValueError("Invalid slot: "+slot)
        seen[slot]+=1
        yield (slot if seen[slot]==1 else slot+'#'+str(seen[slot])),node

def layout(x):
    params={}; slots={}
    for node in x.findall("params/param"):
        name=text(node,'name')
        if not name or name in params:raise ValueError("Duplicate or unnamed parameter: "+name)
        kind=text(node,'type')
        if kind not in ('float','float2','float3','float4','bool'):raise ValueError("Unsupported type: "+kind)
        params[name]=[kind,text(node,'value')]
    for name,node in textures(x):
        attrs=node.find('slot').attrib
        slots[name]=[text(node,'source'),attrs]
    return params,slots

def build(folder,out):
    def table(n):
        with (folder/(n+'.csv')).open(encoding='utf-8-sig') as f:yield from csv.DictReader(f)
    stats=json.loads((folder/'summary.json').read_text(encoding='utf-8-sig'))
    if stats['unavailable']:raise ValueError('Incomplete game index')
    db=sqlite3.connect((folder/'inventory.sqlite').resolve().as_uri()+'?mode=ro',uri=True)
    group=collections.defaultdict(lambda:collections.defaultdict(list))
    for row in table('vfx_routes'):group[row['shader']][row['material']].append(row)
    particle=collections.defaultdict(set)
    for mat,p in db.execute("SELECT c.material,e.pass FROM custom_materials c JOIN emitters e USING(lib,em,q) WHERE e.pass!=''"):
        particle[mat].add(p)
    db.close()
    # Read current assets, not the union of parameter names in the search index.
    idx=VanillaIndex(packs())
    @lru_cache(None)
    def complete(ws):
        if ws=='[ps_custom_shader]':return True
        raw=idx.read(ws)
        if not raw:return False
        geometry=text(ET.fromstring(raw),'geometry')
        return bool(geometry and idx.locate(geometry))
    programs={}; skipped=[]
    for row in table('shaders'):
        if not int(row['wc']):continue
        path=row['p']; n=row['n']
        if n in programs or not int(row['exact']):raise ValueError("Ambiguous or unmatched shader "+path)
        via=row['via']
        if via not in ('WSModel','ps_custom_shader'):raise ValueError("Multiple routes require disambiguation: "+path)
        vs=[s for s in row['entries'].split(' · ') if s.startswith('VS:')]
        mode=('decal' if 'SVT_DEFERRED_DECAL' in row['sv'] else 'particle') if via=='ps_custom_shader' else (
            'weighted' if any('bones' in s for s in vs) or 'weighted' in n.replace('non_weighted','') or n.endswith(('_w2','_w4')) else
            'terrain' if any('grass' in s or 'terrain' in s for s in vs) else 'mesh')
        choices=[]
        if not idx.locate(path):raise ValueError("Shader not found: "+path)
        for mat,links in group[path].items():
            raw=idx.read(mat)
            if not raw:
                skipped.append([mat,"not in resource resolver"]);continue
            root=ET.fromstring(raw)
            if canonical(text(root,'shader'))!=path:raise ValueError('Stale reference: '+mat)
            try:params,slots=layout(root)
            except ValueError as e:
                skipped.append([mat,str(e)]);continue
            missing=[]
            for slot,(src,attrs) in slots.items():
                if src.lower().endswith('.dds') and not idx.locate(src):missing.append(src)
            links.sort(key=lambda l:('test' in l['wrapper'],not l['wrapper'].startswith('wh'),len(l['wrapper']),l['wrapper']))
            link=next((l for l in links if complete(l['wsmodel'])),links[0])
            passes=sorted(particle[mat]) if via=='ps_custom_shader' else []
            choice=dict(path=mat,missing=missing,example=[link[k] for k in ['wrapper','library','emitter','wsmodel']],passes=passes,
                        params=params,slots=slots,sort=text(root,'sort_override'))
            rank=(len(missing),not complete(link['wsmodel']),mode=='particle' and 'FULLRES_DEFERRED_ALPHA' not in passes,
                  mat!=TEMPLATES.get(n),not mat.startswith(('vfx/','materials/vfx/')), -len(links),mat)
            choices.append((rank,choice))
        choices=[c for k,c in sorted(choices,key=lambda x:x[0])]
        if not choices:raise ValueError("No usable template: "+path)
        default=choices[0]
        if mode=='mesh' and any(not src.lower().endswith('.dds') for src,_ in default['slots'].values()):
            mode='terrain'
        programs[n]=dict(path=path,route=mode,vs=vs,views=row['sv'],wrappers=int(row['wc']),
                         l2=row['s'] if old(n) else '',legacy=old(n),
                         candidates=[c['path'] for c in choices],default=default)
    idx.close()
    if len(programs)!=stats['active_chains']:raise ValueError('Catalog incomplete')
    if len(programs)!=150:raise ValueError('Review the release catalog before changing its scope')
    for row in programs.values():
        d=row['default']
        d['param_types']={k:v[0] for k,v in d.pop('params').items()}
        d['slot_names']=list(d.pop('slots'))
        d.pop('sort')
    data=dict(format=2,game=stats['version'],programs=programs)
    dest=guard_output(out)
    dest.parent.mkdir(exist_ok=True,parents=True)
    dest.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print('Shaders',len(programs),'templates',sum(len(x['candidates']) for x in programs.values()),'skipped',len(skipped))
    print('New routes',collections.Counter(x['route'] for x in programs.values() if not x['legacy']))
    print('Missing external DDS',[(k,len(v['default']['missing'])) for k,v in programs.items() if v['default']['missing']])
if __name__=='__main__':
    a=argparse.ArgumentParser()
    a.add_argument('--catalog',type=Path,required=True);a.add_argument('--out',type=Path,required=True)
    args=a.parse_args();build(args.catalog,args.out)
