"""Generate a stock-host sandbox manifest. One independent wrapper per selection."""
import argparse,json,re
from pathlib import Path
from shader_bridge import registry,sample,guard_output,need

def create(names,effect,overrides):
    need(re.fullmatch('[a-z][a-z0-9_]{2,30}',effect),'Use a short, private prefix')
    m=dict(schema_version="1.0.0",archetype="sky_beam_vortex",
           meta=dict(effect_id=effect,prefix="sb",duration_sec=2.,looping=False,source_dcc="Shader Bridge",
                     source_file="bridge_lab.py",sync_render_pass_qualities=True,preview_phases_sec=[.05,.45,1.,1.7]),
           materials={},meshes={},textures={},host_binding=dict(wrappers=[]),rigid_emitters=[],particle_emitters=[],lights=[])
    need(names and set(overrides)<=set(names),'Select at least one shader; patch keys must match selection')
    for i,n in enumerate(names):
        rec=registry()[n]
        need(not rec['legacy'],'Use existing typed profile for '+n)
        key=f"{effect}_{i:03d}"
        path=f"vfx/sb/{effect}/{n}"
        spec=sample(n,path+'.xml.material')
        custom=overrides.get(n,{})
        need(not set(custom)-{'texture_slots','parameters','sort_override'},'Patch only parameters, texture_slots and sort_override')
        spec.update(custom)
        m['materials'][n]=spec
        m['host_binding']['wrappers'].append(dict(vfx_key=key,library_base=key+'_lib',terrain_attach='map_zero_y_to_terrain',infinite_life=False))
        em=dict(name=key+'_em',wrapper_vfx_key=key,start_time=.03,alpha_curve=[[0,0],[.1,1],[.88,1],[1,0]])
        if rec['route'] in ('particle','decal'):
            view=next(v for v in rec['default']['passes'] if v in ('FULLRES_DEFERRED_ALPHA','DEFERRED_DECAL','DEFERRED_DECAL_EMISSIVE'))
            m['particle_emitters'].append(dict(em,custom_material_id=n,render_pass=view,duration=.02,particle_life=[1.8,1.8],burst_count=1,
                max_particles=1,offset_xyz=[0,0,0],velocity_radial=0,size_curve=[[0,3],[1,3]],colour_curve=[[0,1,1,1],[1,1,1,1]]))
            # Original atlas layouts; isolated preview speeds are not original emitter timing.
            atlas={'wh3_vfx_custom_basic':(16,8,48),'vfx_blood_splash_1':(8,8,36),
                   'wh3_vfx_custom_basic_pre_lit_bloodsplash':(8,8,27),
                   'vfx_particle_fog':(2,1,.25),'vfx_particle_fog_shrouded':(2,2,.25)}.get(n)
            if atlas:m['particle_emitters'][-1].update(flipbook_grid=list(atlas[:2]),flipbook_fps=atlas[2])
        else:
            m['meshes'][n]=dict(stock_wsmodel=rec['default']['example'][3],wsmodel_pack_path=path+'.wsmodel',material_id=n)
            m['rigid_emitters'].append(dict(em,mesh_id=n,life_time=1.8,window_sec=.008,terrain_attach='none',
                # Isolate the flat water surface above terrain; it is not a projected ground decal.
                position_curve=[[0,0,1 if n=='vfx_water_wave' else 0,0]],scale_curve=[[0,1,1,1]],brightness_curve=[[0,1]]))
    return m

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    select=p.add_mutually_exclusive_group(required=True)
    select.add_argument('--all-new',action='store_true')
    select.add_argument('--shader',nargs='+')
    p.add_argument('--effect',required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--patch',type=Path)
    a=p.parse_args()
    names=[n for n,r in registry().items() if not r['legacy']] if a.all_new else list(dict.fromkeys(a.shader))
    ir=create(names,a.effect,json.loads(a.patch.read_text('utf-8-sig')) if a.patch else {})
    dest=guard_output(a.out)
    dest.mkdir(exist_ok=True,parents=True)
    with (dest/'manifest.json').open('x',encoding='utf8') as f:json.dump(ir,f,ensure_ascii=False,indent=2)
    print('Created',len(names),'sandbox wrappers:',dest/'manifest.json')
