"""Port external shader sources first, then build an isolated WH3 effect and read it back."""
import sys,os,shutil,argparse,subprocess,json
from pathlib import Path
B=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(B))
sys.path.insert(2,str(B/'shader_port'))
import baker_config
os.environ.update(WH3_VFX_BAKER=str(B),PYTHONDONTWRITEBYTECODE='1',PYTHONUTF8='1',PYTHONIOENCODING='utf-8')
from inputs import read,save,inspect,capture,mesh,three,local,np
from bridge_private import need
from pfh5 import guard_output
import authored_programs as ap
import shader_bridge as bridge
from programs import name_ok,build_one,register

def invoke(script,*args):
    subprocess.run([sys.executable,'-B',str(B/script),*map(str,args)],check=True,cwd=B)

def scene(source,out,args):
    root=source.parent
    if source.is_dir():
        source=local(source,'effect.json');root=source.parent
    cfg={}
    if source.suffix.lower()=='.json':
        cfg=read(source)
        if 'frames' in cfg and 'programs' in cfg:cfg={'capture':source.name}
        elif 'layers' not in cfg and 'capture' not in cfg:cfg=dict(layers=[three(cfg)])
    elif source.suffix.lower()=='.html':cfg=dict(capture=source.name)
    else:cfg=dict(layers=[dict(source=source.name)])
    extra=cfg.keys()-{'duration','times','capture','references','layers'}
    need(not extra,'Unknown effect fields: '+str(extra))
    need(not ('layers' in cfg and 'capture' in cfg),'Use either capture or layers')
    duration=float(cfg.get('duration',1.2))
    times=args.times or cfg.get('times',[round(duration*u,5) for u in [1/6,.5,5/6]])
    need(.1<=duration<=120 and 1<=len(times)<=12 and all(0<=t<duration for t in times)
         and sorted(set(times))==times,'Times must be increasing seconds inside the effect')
    timed=False
    ref_root=root
    if 'capture' in cfg:
        source=local(root,cfg['capture'])
        if source.suffix.lower()=='.json':
            raw=read(source)
            if raw['timed']:
                times=[a['time'] for a in raw['frames']]
                need(len(times)<=12 and all(0<=t<duration for t in times) and sorted(set(times))==times,'Capture times do not fit effect')
                for j in range(len(times)):
                    name=f'reference_{j}.png'
                    if (source.parent/name).is_file():shutil.copyfile(local(source.parent,name),out/name)
                shutil.copyfile(source,out/'capture.json')
        layers,timed=capture(source,out,times,args.trust_html,args.shader_only)
        root=out
    else:layers=cfg['layers']
    if cfg.get('references'):
        need(len(cfg['references'])==len(times),'One reference PNG per time')
        for i,k in enumerate(cfg['references']):
            from PIL import Image
            f=local(ref_root,k)
            with Image.open(f) as im:need(im.format=='PNG','Expected PNG');im.verify()
            shutil.copyfile(f,out/f'reference_{i}.png')
        timed=True
    need(0<len(layers)<=64,'Expected 1–64 layers')
    return root,layers,duration,times,timed

def manifest(key,root,layers,mats,duration,times,ir):
    m=dict(schema_version='1.0.0',archetype='sky_beam_vortex',
        meta=dict(effect_id=key,prefix='hl',duration_sec=duration,looping=False,source_dcc='Procedural NumPy',
                  source_file='external_port',sync_render_pass_qualities=True,preview_phases_sec=times),
        host_binding=dict(wrappers=[dict(vfx_key=key,terrain_attach='map_zero_y_to_terrain',library_base=key+'_lib',infinite_life=False)]),
        materials=mats,textures={},meshes={},particle_emitters=[],rigid_emitters=[],lights=[])
    prefix='vfx/xp/'+key+'/'
    for j,layer in enumerate(layers):
        mid='m'+str(j);n='mesh'+str(j)
        np.savez(ir/(n+'.npz'),**mesh(layer,root))
        m['meshes'][n]=dict(material_id=mid,source_npz=n+'.npz',rmv2_pack_path=prefix+n+'.rigid_model_v2',
            wsmodel_pack_path=prefix+n+'.wsmodel',uv_v_direction=layer.get('uv_v_direction','up'),
            double_sided=True,donor_profile='cylinder',coverage_is_linear=True)
        start=float(layer.get('start',.001));life=float(layer.get('life',duration-start))
        need(0<=start and life>.01 and start+life<=duration+.0001,'Layer outside timeline: '+mid)
        em=dict(name=key+'_'+mid,wrapper_vfx_key=key,mesh_id=n,terrain_attach='none',
                start_time=start,life_time=life,window_sec=.001,position_curve=[[0,0,0,0]],scale_curve=[[0,1,1,1]],
                alpha_curve=[[0,1],[1,1]],brightness_curve=[[0,1]])
        for k in ('scale_curve','position_curve','rotation_deg_curve'):
            if k in layer:em[k]=layer[k]
        m['rigid_emitters'].append(em)
    save(ir/'manifest.json',m)
    return m

def preview(folder,ir,key,times,private):
    review=folder/'audit'
    invoke('preview_ir.py','--ir',ir,'--out-dir',review,*(['--bridge-only'] if private else ['--keep-sandbox-pack','--fps','auto']))
    pf=review/(key+'_sandbox_preview.pack')
    invoke('wh3_true_preview.py','--pack',pf,'--wrappers',key,'--times',','.join(map(str,times)),
            '--out-sheet',folder/'l2.png','--width',448,'--height',320,'--telemetry-out',folder/'l2.json')
    telemetry=read(folder/'l2.json')
    need(not telemetry['omissions'],'L2 omissions: '+str(telemetry['omissions'][:4]))
    need(not telemetry['stability'].get('issues'),'Stability issues')
    return pf,telemetry

def execute(a,out,result):
    source=a.source.resolve(strict=True)
    result['stage']='inventory'
    save(out/'inventory.json',inspect(source))
    if a.native:
        import native_ir
        return native_ir.ingest(source,out,a,result)
    if a.inspect:result['status']='INVENTORY';return
    if source.suffix.lower()=='.pack' and source.is_file():
        doc=bridge.discover(source,out/'isolated')
        need(doc['accepted'],'No supported private material: see isolated/discovery.json')
        result.update(status='ISOLATED',accepted=list(doc['accepted']),rejected=doc['rejected']);return
    name=name_ok(a.name)
    key='hl_xpfx_'+name
    root,layers,duration,times,timed=scene(source,out,a)
    result.update(stage='shaders',effect=key,programs=[],times=times,geometry=['mesh' if 'mesh' in z and z['mesh'] is not None else 'swatch' for z in layers])
    ir=out/'ir';ir.mkdir()
    parts=out/'shaders';parts.mkdir()
    known=dict(ap.EXTERNAL);mats={}
    for i,spec in enumerate(layers):
        allowed={'fragment','shader','source','id','alpha','textures','uniforms','clock','uv','uv_v_direction','mesh',
                 'matrix','start','life','position_curve','scale_curve','rotation_deg_curve'}
        need(not (spec.keys()-allowed),'Unknown layer fields: '+str(spec.keys()-allowed))
        mat,proof=build_one(spec,i,root,parts,ir,name,known)
        if 'bridge' in mat:mat['sort_override']=min(240,10+i)
        mats['m'+str(i)]=mat;result['programs'].append(proof)
    save(parts/'bindings.json',mats)
    save(out/'shader_pass.json',dict(status='COMPILED',programs=result['programs']))
    if a.shader_only:
        result.update(status='SHADER_ONLY',registered=[]);return
    result['stage']='effect'
    m=manifest(key,root,layers,mats,duration,times,ir)
    result['stage']='L1_L2'
    pf,tel=preview(out,ir,key,times,any('bridge' in mat for mat in mats.values()))
    pending={k:v for k,v in known.items() if k not in ap.EXTERNAL}
    evidence={}
    for j,mat in mats.items():
        if mat.get('bridge')!='private':continue
        row=tel['lrci'][m['meshes'][f'mesh{j[1:]}']['wsmodel_pack_path'].replace('/','\\')]
        need(row['private'] and row['engine']=='DX11_WARP' and row['visible_draws']>0 and
             row['shader']=='shaders/'+mat['shader']+'.xml.shader','No matched L2 draw: '+j)
        evidence[j]=dict(shader=mat['shader'],draws=row['visible_draws'],peak=row['peak'])
    result.update(visible=evidence,registered=[],stage='compare')
    if timed and all((out/f'reference_{i}.png').exists() for i in range(len(times))):
        flat=all('matrix' not in l and ('mesh' not in l or (isinstance(l['mesh'],dict) and len(l['mesh']['vertices'][0])==2)) for l in layers)
        save(out/'projection.json',{'mode':'uv-plane' if flat else 'auto'})
        invoke('external_port/compare.py',pf,key,out,*times)
        result['comparison']='comparison.html'
    else:result['comparison']='NO_TIMED_REFERENCE'
    if a.video:
        result['stage']='video'
        invoke('preview_ir.py','--ir',ir,'--out-dir',out/'review','--fps','60','--keep-sandbox-pack')
        sign=read(out/'review'/(key+'_preview_signoff.json'))
        result['review_status']=sign['l2_preview_status']
        need(not sign['omissions'] and not sign['temporal_sampling']['undersampled'] and sign['l2_preview_status'] in ('PASS','RENDERED_UNCALIBRATED'),'Incomplete full-video evidence')
    if pending and not a.sandbox_only:
        result['stage']='register'
        register(pending)
        result['registered']=sorted(pending)
        result['next_step']='Registration changed the IR. Run preview_ir.py --keep-sandbox-pack --fps 60 in a fresh review directory before requesting an authored candidate.'
        for mat in mats.values():
            if mat['shader'] in pending:
                mat['shader_bundle']=ap.PREFIX+mat['shader']+'.pack'
        save(ir/'manifest.json',m)
        invoke('workflow_shaders.py','--skill','wh3-vfx-shader-port','check','--ir',ir,'--sandbox',pf,'--out',out/'catalog_check.json')
        need(read(out/'catalog_check.json')['material_check']=='MATCH','Installed profile readback failed')
    result.update(status='L2_SAMPLED' if not a.video else 'L2_VIDEO',stage='done',ir='ir',pack=pf.relative_to(out).as_posix())

def main():
    if not __debug__:raise RuntimeError('Validators must remain enabled')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path);parser.add_argument('--out',type=Path)
    parser.add_argument('--name',default='trial')
    for flag in ['check','trust-html','inspect','sandbox-only','shader-only','video']:parser.add_argument('--'+flag,action='store_true')
    parser.add_argument('--times',nargs='+',type=float)
    parser.add_argument('--native',action='store_true',help='Lossless native VFX wrapper import')
    parser.add_argument('--wrapper',help='Explicit wrapper key for --native')
    parser.add_argument('--framing-m',nargs=3,type=float)
    a=parser.parse_args()
    if a.check:
        from compile9 import compile_shader
        compile_shader(b'float4 test():SV_TARGET{return 1.;}', 'test')
        need(bridge.resources().locate('shaders/wh3_vfx_basic_mesh.xml.shader'),'Missing local WH3 shader resources')
        from lower import angle
        angle('precision highp float;void main(){gl_FragColor=vec4(1.);}')
        print(json.dumps(dict(status='OK',installed=str(B),external=sorted(ap.EXTERNAL),stock=len(bridge.registry())),ensure_ascii=False));return
    if not a.source or not a.out:parser.error('--source and --out required')
    if a.wrapper:a.native=True
    if a.native and (not a.source.is_file() or a.source.suffix.lower()!='.pack' or a.shader_only):
        parser.error('Native import requires a PFH5 pack; do not use --shader-only')
    if a.framing_m and not a.native:parser.error('--framing-m is for native import')
    if a.video and (a.inspect or a.shader_only or (not a.native and a.source.is_file() and a.source.suffix.lower()=='.pack')):parser.error('Video requires a complete effect')
    out=guard_output(a.out)
    need(not out.is_relative_to(B),'Choose a new project output outside the toolkit')
    out.mkdir(parents=True,exist_ok=False)
    result=dict(status='BLOCKED',stage='input',release=False)
    try:execute(a,out,result)
    except Exception as exc:
        result['error']=str(exc);result['status']='BLOCKED'
        raise
    finally:save(out/'result.json',result)
    print(json.dumps(result,ensure_ascii=False))
if __name__=='__main__':main()
