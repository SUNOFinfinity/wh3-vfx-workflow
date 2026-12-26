"""Installed private programs. No game host, alias, vanilla override or IR path search."""
from pathlib import Path
from pfh5 import PFH5Pack
from bridge_private import need,canonical

from baker_config import WH3_AUTHORED_DIR, REPO_ROOT
ROOT=Path(WH3_AUTHORED_DIR).resolve()
LOCAL=REPO_ROOT/'work'/'shader-library'
PREFIX='__wh3_builtin__/'
E7='hl_ub_prism_e7'
E8='hl_ub_prism_e8'
PROGRAMS={
    E8:('vfx/ub/hl_ub_prism_e7/arc.xml.material','主用 · 雷电、体积云、立体碎石、尘雾、火花',
        'U 1.25–1.75 雷带，3.1–3.9 立体碎石，4.1–4.9 单面云盒。云盒 RGB 为局部坐标，实例 alpha 为进度。'),
    E7:('vfx/ub/hl_ub_prism_e7/arc.xml.material','旧版 · 雷电、地面、雾片',
        'U 1.25–1.75 雷带，2–3 地面，>3 交叉雾片。与 E8 的云、碎石编码不同。'),
    'hl_meridian':('vfx/hl_lab/hl_meridian/band.xml.material','流动光环 · 时钟驱动','U 沿环一周，V 横跨带宽，使用场景时间。'),
    'hl_prism_d01':('vfx/hl_lab/hl_prism_d01/band.xml.material','诊断 · 屏幕条纹','每 24 屏幕像素重复；仅用于验证像素程序，不作为成品效果。'),
}

from ub_programs import SUITE
PROGRAMS.update(SUITE)
SUPPORTED=dict(PROGRAMS)
PROGRAMS={k:v for k,v in SUPPORTED.items() if (ROOT/k/'donor.pack').is_file()}

def external_catalog():
    import json,re
    catalog={}
    root=LOCAL/'external'
    for entry in sorted(root.glob('batch-*/*/external.json')):
        name=entry.parent.name
        need(entry.resolve()==entry and re.fullmatch('hl_xp_[a-z][a-z0-9_]{1,38}',name)
             and name not in PROGRAMS and name not in catalog,'Invalid external registry entry: '+str(entry))
        need(json.loads(entry.read_text('utf8'))==dict(version=1,shader=name),'Invalid external program metadata')
        catalog[name]=entry.parent
    return catalog

EXTERNAL=external_catalog()
for _key in EXTERNAL:
    PROGRAMS[_key]=('vfx/external/'+_key+'/sample.xml.material','外部移植 · '+_key,'静态网格 UV0。查看同目录 source.hlsl 和绑定贴图。')

def source(name):
    need(name in PROGRAMS,'Unknown installed program')
    return EXTERNAL.get(name,ROOT/name)/'donor.pack'

def template(name,path):
    return dict(shader=name,bridge='private',shader_bundle=PREFIX+name+'.pack',
                stock_material=PROGRAMS[name][0],pack_path=path,parameters={},texture_slots={})

def builtin(spec):
    return (spec.get('bridge')=='private' and spec['shader'] in PROGRAMS
            and spec.get('shader_bundle')==PREFIX+spec['shader']+'.pack'
            and spec.get('stock_material')==PROGRAMS[spec['shader']][0])

def identify(path,assets):
    """Compare the actual declaration and every DXBC permutation, not just the PS name."""
    for name in PROGRAMS:
        if path!='shaders/'+name+'.xml.shader':continue
        donor=PFH5Pack(source(name))
        keys={canonical(k) for k,*_ in donor.entries if k.lower().endswith(('.xml.shader','.hlsl_compiled'))}
        need(keys==assets.keys() and all(donor.read(k)==assets[k] for k in keys),
             'Installed program mismatch: '+name)
        return name
    return None

def capability(name):
    from shader_bridge import resources
    from lrci_scan import classify
    donor=PFH5Pack(source(name))
    return classify(resources(),donor,'shaders/'+name+'.xml.shader',donor.read(PROGRAMS[name][0]))

def check_static(params):
    # This VS adds two displacement terms multiplied by these switches. The private
    # PS uses neither the wind outputs nor the texture-array index.
    for field in ('vertex_anim','vertex_displacement'):
        need(float(params.get(field,1))==0,'Prism requires static geometry: '+field+' must be zero')


def example(name,out):
    """A short material swatch, not the full action. Layered E8 uses the original frame 189 meshes."""
    import json,shutil
    from pfh5 import guard_output
    need(name in PROGRAMS and name in SUPPORTED,'Samples require an installed original profile')
    dest=guard_output(out)
    dest.mkdir(parents=True,exist_ok=False)
    eid=name+'_sample'
    base='vfx/authored/'+eid+'/'
    layers={E8:['cloud','dust','debris','arc','flare','spark'],E7:['dust','arc','flare','spark']}.get(name,['band'])
    if name in SUITE:
        from ub_programs import export_sample
        return export_sample(name,dest,ROOT,template)
    m=dict(schema_version='1.0.0',archetype='sky_beam_vortex',
        meta=dict(effect_id=eid,prefix='hl',duration_sec=1.25,looping=False,
                  source_dcc='Procedural NumPy',source_file='authored_programs.py',sync_render_pass_qualities=True,
                  preview_phases_sec=[.18,.46,.91,1.08]),
        host_binding=dict(wrappers=[dict(vfx_key=eid,terrain_attach='map_zero_y_to_terrain',
                                         library_base=eid+'_lib',infinite_life=False)]),
        materials={'main':template(name,base+'main.xml.material')},textures={},meshes={},
        particle_emitters=[],rigid_emitters=[],lights=[])
    for key in layers:
        shutil.copyfile(ROOT/'shapes'/(key+'.npz'),dest/(key+'.npz'))
        m['meshes'][key]=dict(material_id='main',source_npz=key+'.npz',rmv2_pack_path=base+key+'.rigid_model_v2',
                            wsmodel_pack_path=base+key+'.wsmodel',uv_v_direction='up',coverage_is_linear=True,
                            double_sided=key in ('arc','band'),donor_profile='cylinder')
        alpha=[[0,0],[.10,1],[.93,1],[1,0]]
        if key=='cloud':alpha=[[0,0],[1,1]]
        if key=='arc':alpha=[[0,0],[.12,.28],[.26,0],[.73,0],[.82,.55],[.86,.08],[.904,1],[1,0]]
        m['rigid_emitters'].append(dict(name=eid+'_'+key,wrapper_vfx_key=eid,mesh_id=key,terrain_attach='none',
              start_time=.02,life_time=1.17,window_sec=.008,position_curve=[[0,0,0,0]],scale_curve=[[0,1,1,1]],
              alpha_curve=alpha,brightness_curve=[[0,1]]))
    (dest/'manifest.json').write_text(json.dumps(m,indent=2),encoding='utf8')
    print(dest/'manifest.json')


def require_draws(manifest,rows):
    """Positive DX output is required for every reviewed authored mesh, not just its material."""
    evidence={canonical(k):v for k,v in rows.items()}
    for key,s in manifest['materials'].items():
        if 'bridge' not in s:continue
        need(builtin(s),'Only installed authored materials can join this candidate')
        models=[canonical(m['wsmodel_pack_path']) for m in manifest['meshes'].values() if m['material_id']==key]
        need(models,'No attached geometry: '+key)
        for ws in models:
            r=evidence.get(ws,{})
            need(r.get('authored')==s['shader'] and r.get('engine')=='DX11_WARP' and
                 r.get('material')==canonical(s['pack_path']) and r.get('visible_draws',0)>0,
                 'No matching installed L2 draw for '+ws)

def candidate_args(args,manifest):
    target=Path(args.pack)
    need(target.name.lower().endswith('.l3_candidate.pack') and not target.exists(),
         'Use a NEW *.l3_candidate.pack in the workspace, never the original MOD')
    need(args.review_signoff and args.preview_pack and not args.skip_l2 and args.baseline_pack
         and not args.replace_from,'Require reviewed signoff, sandbox, read-only baseline and full L2; no replacement')
    bridges=[s for s in manifest['materials'].values() if 'bridge' in s]
    need(bridges and all(builtin(s) for s in bridges),'Only installed private bridges allowed in authored candidate')
