"""One stock and authored shader catalog for the WH3 skills. Inspection never writes packs."""
import argparse
import json
from pathlib import Path
import xml.etree.ElementTree as ET
from shader_bridge import registry,sample,path_ok,canonical,guard_output,PFH5Pack,stage
from native_vfx_profiles import TEMPLATES
import authored_programs as authored

SKILLS={'wh3-vfx-shader-port':'external','wh3-action-vfx-from-pack':'action','wh3-vfx-author-preview':'author',
        'wh3-vfx-bake-pack':'bake'}
HOSTS={'mesh':'meshes.material_id → rigid_emitters.mesh_id',
       'weighted':'stock_wsmodel (weighted) → rigid_emitters.mesh_id',
       'terrain':'stock_wsmodel (terrain) → rigid_emitters.mesh_id',
       'particle':'particle_emitters.custom_material_id · FULLRES_DEFERRED_ALPHA',
       'decal':'particle_emitters.custom_material_id · DEFERRED_DECAL / DEFERRED_DECAL_EMISSIVE'}
VAT='wh3_rigid_baked_fluid_simulation'
TYPED={
    'wh_vfx_mesh_vertex_anim':dict(glow_strength=1.,glow_colour=[1,1,1],total_alpha_strength=1.),
    'vfx_rigid_unlit_emissive_fresnel':dict(glow_strength=0,glow_colour=[0,0,0],sort_override=64),
    'wh3_vfx_distortion_mesh':dict(depth_fade_distance=2.),
    VAT:dict(vat_pos_tex='vat_position',vat_nrm_tex='vat_normal',vat_uv_tex='vat_uv',vat_fps=30,vat_frame_count=60),
}

def template(name,path):
    path_ok(path,'.xml.material')
    if not canonical(path).startswith('vfx/'):
        raise ValueError('Choose a private vfx/ material path')
    if name in authored.PROGRAMS:return authored.template(name,path)
    row=registry()[name]
    if not row['legacy']:return sample(name,path)
    fields=(dict(parameters={},texture_slots={},stock_material=TEMPLATES[name])
            if name in TEMPLATES else TYPED[name])
    return dict(shader=name,pack_path=path,**fields)

def info(name,caps=None):
    if name in authored.PROGRAMS:
        _,label,usage=authored.PROGRAMS[name]
        data=dict(shader=name,route='mesh',family='authored',binding=HOSTS['mesh'],
                  bake='sandbox_only',candidate='--authored-candidate',l2='not_evaluated',label=label,usage=usage)
        if caps is not None:
            cap=authored.capability(name)
            data['l2']=cap['status']
            if 'reason' in cap:data['reason']=cap['reason']
        return data
    row=registry()[name]
    route=row['route']
    data=dict(shader=name,route=route,binding=HOSTS[route],
              family='dedicated' if row['legacy'] else 'bridge',
              bake='standard_checks' if row['legacy'] else 'sandbox_only',
              l2=row['l2'] if row['legacy'] else 'not_evaluated')
    if not row['legacy']:
        data['missing']=row['default']['missing']
        if caps is not None:
            cap=caps[name]
            data['l2']=cap['status']
            if 'reason' in cap:data['reason']=cap['reason']
    if caps is not None:
        cap=caps[name]
        data['stock_preview']=cap['status']
        if 'program' in cap:data['technique']=cap['program']['technique']
    if name==VAT:
        data['l2']='VAT · 三图集驱动 + 原版 PS / 缺图仅诊断'
        data['bake']='sandbox_only'
        data['required_atlases']=['vat_position','vat_normal','vat_uv']
    return data

def bindings(manifest):
    result={}
    for mid,s in manifest['materials'].items():
        name=s['shader']
        if s.get('bridge')=='private' and name in authored.PROGRAMS:
            data=info(name)
        elif s.get('bridge')=='private':
            data=dict(shader=name,family='private',route='mesh',binding=HOSTS['mesh'],
                      bake='sandbox_only',l2='not_evaluated')
        else:
            data=info(name)
            if ('bridge' in s)!=(data['family']=='bridge'):
                raise ValueError('Incorrect shader contract for '+name)
        result[mid]=dict(data,material=s['pack_path'])
    return result

def sandbox_only(manifest):
    return sorted({s['shader'] for s in manifest['materials'].values() if 'bridge' in s or s.get('shader')==VAT})

def review_inputs(reader,emitters,cache):
    """Inspect the actual reachable materials, including unsupported layers excluded from cache."""
    rows={}
    for e in emitters:
        if e.wsmodel:
            raw=reader.read(e.wsmodel)
            if not raw:continue
            try:paths=[t.text for t in ET.fromstring(raw).findall('.//material') if t.text]
            except ET.ParseError:continue
        else:paths=[e.custom_material] if e.custom_material else []
        for path in paths:
            key=canonical(path)
            if key in rows:continue
            raw=reader.read(path)
            if not raw:continue
            try:shader=canonical(ET.fromstring(raw).findtext('shader',''))
            except ET.ParseError:continue
            name=shader.rsplit('/',1)[-1].removesuffix('.xml.shader')
            row=registry().get(name)
            if row and canonical(row['path'])==shader:
                rows[key]=info(name)
            elif name in authored.PROGRAMS and shader=='shaders/'+name+'.xml.shader':
                rows[key]=dict(info(name),l2='NOT_SEEN')
            else:
                rows[key]=dict(shader=shader,family='external',bake='unclassified')
    draws={k:v['lrci']['report'] for k,v in cache.items() if 'lrci' in v}
    for report in draws.values():
        if report['material'] in rows:
            if report.get('authored'):
                rows[report['material']]=info(report['authored'])
            rows[report['material']]['l2']='RENDERED_UNCALIBRATED' if report['visible_draws'] else 'NOT_SEEN'
    return dict(materials=rows,lrci=draws,
                sandbox_only=bool(draws) or any(v['bake']=='sandbox_only' for v in rows.values()))

def inspect_ir(ir,pack=None):
    if json.loads((ir/'manifest.json').read_text('utf-8-sig')).get('schema')=='wh3-native-vfx/1':
        from native_ir import inspect_ir as inspect_native
        return inspect_native(ir,pack)
    from spec_validator import validate_ir
    from bake_from_ir import _compile_materials
    audit=validate_ir(str(ir))
    if not audit.passed:
        audit.print_summary()
        raise ValueError('L1 IR check failed')
    m=json.loads((ir/'manifest.json').read_text('utf-8-sig'))
    result=dict(materials=bindings(m),sandbox_only=sandbox_only(m),material_check='IR')
    import vfx_stability
    result["continuous_tracks"]=len(vfx_stability.schedule(m)[1])
    result["ground_decals"]=len(m.get("decal_emitters",[]))
    if pack:
        from wh3_true_preview import load_vfx_scene_from_pack
        from l2_timing import continuity
        keys=[w["vfx_key"] for w in m["host_binding"]["wrappers"]]
        res,es=load_vfx_scene_from_pack(str(pack),keys)
        res.vanilla.close()
        result["stability"]=continuity(es,m)
        issues=result["stability"]["issues"]+res.stability["issues"]
        if issues:raise ValueError('; '.join(issues))
        pf=PFH5Pack(pack)
        paths={k:s['pack_path'] for k,s in m['textures'].items()}
        assets,_=_compile_materials(m,paths,str(ir))
        records=stage(m,str(ir),paths,pf) if any('bridge' in spec for spec in m['materials'].values()) else {}
        from spec_validator import validate_pack
        checked=validate_pack(str(pack),keys,bridge_records=records)
        if not checked.passed:
            checked.print_summary()
            raise ValueError('Pack stability or L1-B validation failed')
        for path,blob in assets.items():
            if not pf.has(path) or pf.read(path)!=blob:
                raise ValueError('Material dependency differs in sandbox: '+path)
        result.update(material_check='MATCH',checked_assets=len(assets))
    return result

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--skill',choices=SKILLS,required=True)
    sub=ap.add_subparsers(dest='mode',required=True)
    ls=sub.add_parser('list')
    ls.add_argument('--route',choices=HOSTS)
    ls.add_argument('--query',default='')
    ls.add_argument('--out',type=Path)
    pick=sub.add_parser('template')
    pick.add_argument('name',choices=[*registry(),*authored.PROGRAMS])
    pick.add_argument('--path',required=True)
    pick.add_argument('--out',type=Path)
    ex=sub.add_parser('example',help='Export a fresh independent authored shader IR')
    ex.add_argument('name',choices=sorted(authored.SUPPORTED.keys() & authored.PROGRAMS.keys()))
    ex.add_argument('--out',required=True,type=Path)
    panel=sub.add_parser('panel')
    panel.add_argument('--samples',type=Path,help='Embed a local lrci_scan --studio directory')
    panel.add_argument('--out',type=Path,required=True)
    ground=sub.add_parser('ground',help='Generate one projected ground emitter for the IR decal_emitters array')
    ground.add_argument('--wrapper',required=True)
    ground.add_argument('--name',required=True)
    ground.add_argument('--texture',required=True)
    ground.add_argument('--size',type=float,required=True)
    ground.add_argument('--life',type=float,required=True)
    ground.add_argument('--start',type=float,default=0.)
    ground.add_argument('--offset',type=float,nargs=3,default=(0,0,0))
    ground.add_argument('--emissive',action='store_true')
    ground.add_argument('--out',type=Path)
    check=sub.add_parser('check')
    check.add_argument('--ir',type=Path,required=True)
    check.add_argument('--sandbox',type=Path)
    check.add_argument('--out',type=Path)
    sub.add_parser('external',help='External shaders and effects (external --help)')
    import sys, subprocess
    if len(sys.argv)>3 and sys.argv[1]=='--skill' and sys.argv[2] in SKILLS and sys.argv[3]=='external':
        raise SystemExit(subprocess.call([sys.executable,'-B',str(Path(__file__).resolve().parent/'external_port/runner.py'),*sys.argv[4:]]))
    a=ap.parse_args()
    if a.mode=='example':
        authored.example(a.name,a.out)
        return
    if a.mode=='panel':
        from bridge_panel import generate
        generate(a.out,None,a.samples)
        return
    if a.mode=='list':
        from lrci_scan import catalog
        caps=catalog()
        rows=[info(k,caps) for k,v in registry().items() if (not a.route or a.route==v['route'])
              and a.query.lower() in k]
        if a.route in (None,'mesh'):
            rows.extend(info(k,caps) for k,(_,label,usage) in authored.PROGRAMS.items()
                        if a.query.lower() in k+' '+label+' '+usage)
        data=dict(skill=a.skill,total=len(registry())+len(authored.PROGRAMS),count=len(rows),shaders=rows)
        if not a.out:
            for r in rows:print(r['shader'],r['route'],r['l2'],r['bake'],r.get('label',''),sep='\t')
            return
    elif a.mode=='ground':
        import vfx_stability
        if not (a.size>0 and a.life>0 and a.start>=0):ap.error('Invalid size or timing')
        data=vfx_stability.ground_decal(a.name,a.wrapper,a.texture,a.start,a.life,a.size,a.offset,a.emissive)
    elif a.mode=='template':
        data=template(a.name,a.path)
    else:
        data=dict(skill=a.skill,**inspect_ir(a.ir,a.sandbox))
    payload=json.dumps(data,indent=2,ensure_ascii=False)
    if a.out:
        with guard_output(a.out).open('x',encoding='utf8') as f:f.write(payload+'\n')
    else:print(payload)
if __name__=='__main__':main()
