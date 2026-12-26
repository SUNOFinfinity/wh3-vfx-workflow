"""Lossless, single-wrapper native VFX IR. Preserve engine XML, tracks and material payloads.
Never flatten animated emitters into the external fragment shader test plane.
"""
import argparse, json, math, re
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

import baker_config
from pfh5 import PFH5Pack, guard_output, write_standalone_pfh5
from bridge_private import need
import wh3_true_preview as gl
import l2_review as l2

SCHEMA='wh3-native-vfx/1'
KEY=r'[a-z0-9_][a-z0-9_-]{0,126}'
def save(path,data):
    with path.open('x',encoding='utf8') as f:
        json.dump(data,f,ensure_ascii=False,allow_nan=False,indent=2)

def pathkey(name):
    key=name.strip().lower().replace('\\','/')
    need(re.fullmatch(r'[a-z0-9_. -]+(?:/[a-z0-9_. -]+)*',key)
         and not any(k in ('','.','..') for k in key.split('/')),'Unsafe VFX path: '+key)
    return key

def inventory(pack):
    p=PFH5Pack(str(pack))
    rows={}
    for name,*_ in p.entries:
        k=name.lower().replace('\\','/')
        if not re.fullmatch('vfx/'+KEY+r'\.xml',k):continue
        try:root=gl.parse_wh3_vfx_xml(p.read(name))
        except (ET.ParseError,UnicodeError,ValueError):continue
        libs=[]
        for v in root.findall('./vfx_references/vfx'):
            count=sum(e.get('enable','').lower()=='true' for e in v.findall('emitter'))
            if count:libs.append(dict(library=v.get('vfx_ref'),enabled=count))
        if libs:
            key=k[4:-4]
            need(key not in rows,'Duplicate wrapper: '+key)
            rows[key]=dict(libraries=libs,enabled=sum(v['enabled'] for v in libs))
    return rows

def xml_text(data):
    return data.decode('utf16' if data.startswith((b'\xff\xfe',b'\xfe\xff')) else 'utf-8-sig')

def analyse(pack,key):
    need(re.fullmatch(KEY,key),'Invalid effect key')
    res,emitters=gl.load_vfx_scene_from_pack(str(pack),[key])
    p=res.target
    need(len(p.entries)==len(p._lookup),'Duplicate pack paths')
    need(emitters and not res.omissions,'Wrapper could not be resolved: '+str(res.omissions))
    assets={}; stock=set(); graph={}; shaders=Counter()
    def fetch(name,ext,owner=None,local=False):
        k=pathkey(name)
        need(k.endswith(ext) and k.startswith(('animations/','vfx/','variantmeshes/','commontextures/','shaders/','textures/','models/')),'Unmapped resource: '+k)
        if owner:graph.setdefault(owner,set()).add(k)
        if k in assets:return assets[k]
        if p.has(k):
            need(k not in res.vanilla,'Stock override refused: '+k)
            need(k.startswith(('vfx/','animations/','variantmeshes/','textures/','models/')) and not k.endswith('.shader'),
                 'Private shaders require the existing program inspection route: '+k)
            data=p.read(k)
            need(data,'Empty resource: '+k)
            if k.endswith('.dds'):need(data.startswith(b'DDS '),'Invalid DDS '+k)
            if k.endswith('.rigid_model_v2'):need(data.startswith(b'RMV2'),'Invalid RMV2 '+k)
            assets[k]=data
            return data
        need(not local and k in res.vanilla,'Missing resource: '+k)
        stock.add(k)
        return res.vanilla.read(k)

    wrapper='vfx/'+key+'.xml'
    root=gl.parse_wh3_vfx_xml(fetch(wrapper,'.xml',local=True))
    enabled=[]; libs=[]
    for ref in root.findall('./vfx_references/vfx'):
        ids=[e.get('name') for e in ref.findall('emitter') if e.get('enable','').lower()=='true']
        if not ids:continue
        name=ref.get('vfx_ref','').lower()
        need(re.fullmatch(KEY,name),'Expected a local library key: '+name)
        lid='vfx/'+name+'.xml'
        raw=fetch(lid,'.xml',wrapper,True)
        doc=gl.parse_wh3_vfx_xml(raw)
        need(not doc.findall('./vfx_references/vfx'),'Nested libraries need an adapter')
        for tag in ('emitter','behaviour_chain','effect_render_stack'):
            counts=Counter(z.get('id') for z in doc.findall('./vfx/'+tag+'s/'+tag))
            need(all(counts[x]==1 for x in ids),'Missing or duplicate '+tag+' in '+lid)
        libs.append(dict(id=name,enabled=ids))
        enabled.extend(ids)
        # Include Q1/Q2 and dormant dependencies inside a preserved library, not other wrappers.
        for node in doc.iter():
            for val in [*node.attrib.values(),node.text or '']:
                val=val.strip()
                if not val.lower().endswith(('.anim','.wsmodel','.xml.material','.dds','.rigid_model_v2')):continue
                fetch(val,Path(val).suffix.lower(),lid)
    need(Counter(enabled)==Counter(e.id for e in emitters) and len(set(enabled))==len(enabled),
         'Ambiguous or missing enabled layer')
    for k in list(assets):
        if not k.endswith('.wsmodel'):continue
        model=ET.fromstring(xml_text(assets[k]))
        mats=model.findall('./materials/material')
        need(mats and model.findtext('geometry'),'Incomplete WSModel: '+k)
        fetch(model.findtext('geometry'),'.rigid_model_v2',k)
        for mat in mats:fetch(mat.text,'.xml.material',k)
    for k in list(assets):
        if not k.endswith('.xml.material'):continue
        mat=ET.fromstring(xml_text(assets[k]))
        shader=pathkey(mat.findtext('shader') or '')
        fetch(shader,'.xml.shader',k)
        shaders[shader]+=1
        for tex in mat.findall('./textures/texture/source'):
            if tex.text:fetch(tex.text,'.dds',k)
    layers=[];last=0.
    for e in emitters:
        need(not e.wrapper_infinite_life and e.wrapper_sim_speed>0 and 0<e.max_particles<=4096,
             'Expected finite non-looping layers: '+e.id)
        for v in [e.wsmodel,e.anim_path,e.diffuse_dds,e.normal_dds,e.vf_dds,e.custom_material]:
            if v:need(pathkey(v) in assets or pathkey(v) in stock,'Unresolved dependency: '+str(v))
        start=e.wrapper_delay+e.start_time/e.wrapper_sim_speed
        end=start+(e.life_time+e.particle_life_max)/e.wrapper_sim_speed
        need(0<=start<end<=120,'Unsupported timeline: '+e.id)
        last=max(last,end)
        layers.append(dict(id=e.id,kind=e.etype,render_pass=e.render_pass or 'rigid',start=round(start,7),
                window=e.life_time,max_life=e.particle_life_max,model=e.wsmodel,track=e.anim_path,
                diffuse=e.diffuse_dds,normal=e.normal_dds))
    # Independent of the filename: derive the complete time domain, with a cleanup tail.
    duration=math.ceil((last+.25)*60)/60
    m=dict(schema=SCHEMA,meta=dict(effect_id=key,duration_sec=duration),host_binding=dict(wrappers=[dict(vfx_key=key)]),
           libraries=libs,layers=layers,shaders=dict(shaders),stock=sorted(stock),
           dependencies={k:sorted(v) for k,v in graph.items()},resources={k:len(v) for k,v in assets.items()})
    return m,assets,res,emitters

def check_bytes(pack,assets,exact):
    p=PFH5Pack(str(pack))
    if exact:need(len(p.entries)==len(assets),'Unexpected or missing assets')
    for k,v in assets.items():
        need(p.has(k) and p.read(k)==v,'Resource mismatch: '+k)

def load(ir):
    ir=Path(ir)
    stored=l2.read(ir/'manifest.json')
    need(stored.get('schema')==SCHEMA,'A native IR is required')
    file=ir/'resources.pack'
    actual,data,res,em=analyse(file,stored['meta']['effect_id'])
    need(actual==stored and len(res.target.entries)==len(data),'Native IR differs from resource graph; re-import')
    return actual,data,res,em

def package(m,data):
    from db_compiler import build_particle_effects_table
    ids=list(dict.fromkeys(k['id'] for k in m['libraries']))
    table='db/particle_effects_tables/native_'+m['meta']['effect_id']
    return {**data,table:build_particle_effects_table(ids)}

def inspect_ir(ir,sandbox):
    m,data,res,_=load(ir)
    res.vanilla.close()
    if sandbox:check_bytes(sandbox,package(m,data),True)
    return dict(schema=SCHEMA,effect_id=m['meta']['effect_id'],shaders=m['shaders'],layers=len(m['layers']),
                checked_assets=len(data),material_check='MATCH' if sandbox else 'NO_SANDBOX',
                sandbox_only=['native_candidate_only'],bake='native_candidate_only',release=False)


def recipe(m,times,framing):
    length=m['meta']['duration_sec']
    times=times or sorted(set(round((length-.22)*t,4) for t in [.07,.32,.62,.81,.91,.987]))
    need(1<=len(times)<=12 and times==sorted(set(times)) and all(0<=t<length for t in times),'Invalid sample times')
    if framing is not None:
        need(len(framing)==3 and all(math.isfinite(a) for a in framing) and framing[0]<framing[1] and framing[2]>0,'Invalid framing')
    return dict(width=640,height=360,fps=60,duration=length,times=times,diag_time=times[len(times)//2],
                env='daylight',cam_mode='auto',framing=framing,sample_box=False,compare_env=[],slope_deg=0.,supersample=1)

def coverage(em,res,spec):
    hits={}
    frames=round(spec['duration']*spec['fps'])
    for e in em:
        start=(e.wrapper_delay+e.start_time/e.wrapper_sim_speed)*spec['fps']
        end=start+(e.life_time+e.particle_life_max)/e.wrapper_sim_speed*spec['fps']
        seen=[]
        for j in range(max(0,math.floor(start)),min(frames,math.ceil(end)+2)):
            if any(z['alpha']>0 for z in e.simulate_particles(j/spec['fps'],res)):seen.append(j)
        need(seen,'Layer absent at full FPS: '+e.id)
        need(not e.simulate_particles((frames-1)/spec['fps'],res),'Cleanup incomplete: '+e.id)
        hits[e.id]=[seen[0],seen[-1],len(seen)]
    need(not res.omissions,'Simulation omissions: '+str(res.omissions))
    return dict(selected=spec['fps'],frames=frames,undersampled=False,active_frames=hits)

def preview(ir,out,times=None,framing=None,video=True):
    out=guard_output(out)
    out.mkdir(parents=True,exist_ok=False)
    m,data,res,em=load(ir)
    key=m['meta']['effect_id']
    spec=recipe(m,times,framing)
    timing=coverage(em,res,spec)
    res.vanilla.close()
    pf=out/(key+'_sandbox_preview.pack')
    data=package(m,data)
    write_standalone_pfh5(str(pf),data)
    check_bytes(pf,data,True)
    artifacts,_,omissions=l2.render(pf,[key],out,key,spec,movie=video)
    tel=l2.read(artifacts['telemetry_json'])
    need(not omissions and not tel['stability'].get('issues') and tel['emitter_count']==len(em)
         and tel['wrappers']==[key],'L2 omissions/mismatch: '+str(omissions))
    need(any(z['tactical']['hdr_luma_max']>0 for z in tel['phases']),'Empty L2 render')
    record=dict(schema=SCHEMA,effect_id=key,wrappers=[key],l1_ir_status='PASS',l1_pack_status='PASS',
         l2_preview_status='RENDERED_UNCALIBRATED' if video else 'SAMPLED',release=False,
         scope='native VFX assets only; host and human approval separate',
         sandbox_pack=pf.name,artifacts={k:Path(v).name for k,v in artifacts.items()},
         temporal_sampling=timing,l2_recipe=spec,native_profiles=tel.get('native_profiles',[]),registration=[x['id'] for x in m['libraries']],
         omissions=omissions,layers=len(em),resources=len(data),stability=tel['stability'])
    save(out/(key+('_preview_signoff.json' if video else '_samples.json')),record)
    return record

def ingest(source,out,args,result):
    choices=inventory(source)
    save(out/'wrappers.json',choices)
    result['wrappers']=choices
    if args.inspect:
        result.update(status='INVENTORY')
        return
    need(choices,'No native wrapper with enabled emitters found')
    key=args.wrapper
    if not key:
        need(len(choices)==1,'Multiple wrappers; choose -Wrapper from wrappers.json')
        key=next(iter(choices))
    need(key in choices,'Wrapper not found; see wrappers.json')
    result.update(stage='native_graph',effect=key)
    m,data,res,_=analyse(source,key)
    res.vanilla.close()
    ir=out/'ir';ir.mkdir()
    save(ir/'manifest.json',m)
    write_standalone_pfh5(str(ir/'resources.pack'),data)
    result.update(stage='native_preview',ir='ir',layers=len(m['layers']),resources=len(data))
    doc=preview(ir,out/'review',args.times,args.framing_m,args.video)
    result.update(stage='done',status=doc['l2_preview_status'],pack='review/'+doc['sandbox_pack'])
    if args.video:result['signoff']='review/'+key+'_preview_signoff.json'

def review_inputs(ir,signoff,sandbox):
    m,raw,res,em=load(ir)
    key=m['meta']['effect_id']
    data=package(m,raw)
    signoff=Path(signoff).resolve(strict=True)
    sb=Path(sandbox).resolve(strict=True)
    doc=l2.read(signoff)
    need(doc.get('schema')==SCHEMA and doc.get('effect_id')==key and doc.get('wrappers')==[key]
         and doc.get('layers')==len(em) and doc.get('resources')==len(data)
         and doc.get('registration')==[x['id'] for x in m['libraries']],
         'Review scope mismatch; use the full native effect, not a probe')
    need(doc.get('l1_ir_status')==doc.get('l1_pack_status')=='PASS'
         and doc.get('l2_preview_status')=='RENDERED_UNCALIBRATED'
         and doc.get('omissions')==[] and doc.get('release') is False,'Incomplete native preview')
    need(doc['sandbox_pack']==key+'_sandbox_preview.pack' and (signoff.parent/doc['sandbox_pack']).samefile(sb),
         'Review refers to a different sandbox')
    check_bytes(sb,data,True)
    spec=doc['l2_recipe']
    need(recipe(m,spec['times'],spec['framing'])==spec,'Unrecognized L2 recipe')
    need(doc['temporal_sampling']==coverage(em,res,spec),'Timing or coverage differs from review')
    res.vanilla.close()
    artifacts=l2.outputs(signoff.parent,key)
    if doc['stability'].get('ground_decals'):
        artifacts.update(l2.ground_outputs(signoff.parent,key))
    need(doc['artifacts']=={k:Path(v).name for k,v in artifacts.items()}
         and all(Path(v).is_file() for v in artifacts.values()),'Missing or mismatched L2 outputs')
    tel=l2.read(artifacts['telemetry_json'])
    need(tel['wrappers']==[key] and tel['emitter_count']==len(em) and not tel['omissions']
         and tel['stability']==doc['stability'] and not tel['stability']['issues'],'Wrong L2 telemetry')
    doc.update(artifacts=artifacts,sandbox_pack=str(sb))
    return m,data,doc

def bake(args):
    from vfx_publish import identity,staged_bake
    dest=guard_output(args.pack)
    base=Path(args.baseline_pack).resolve(strict=True)
    need(dest.name.lower().endswith('.l3_candidate.pack') and not dest.exists() and base!=dest,
         'Use a new *.l3_candidate.pack, not a release or existing pack')
    seed=identity(base)
    work=guard_output(args.work_dir)
    need(not work.exists(),'Use a new work directory')
    m,data,doc=review_inputs(args.ir,args.review_signoff,args.preview_pack)
    key=m['meta']['effect_id']
    work.mkdir(parents=True)
    dest.parent.mkdir(parents=True,exist_ok=True)
    with staged_bake(dest,base,data,expected=None,seed_expected=seed) as (candidate,_):
        check_bytes(candidate,data,False)
        actual,_,res,_=analyse(candidate,key)
        res.vanilla.close()
        need(actual==m,'Baseline overrides native resources')
        files,compare,omissions=l2.render(candidate,[key],work,key,doc['l2_recipe'],movie=True)
        need(not omissions,'Candidate L2 omissions: '+str(omissions))
        l2.compare(doc,files,compare,work,len(data))
    print('Native asset candidate only; attach the host separately. No release approval:',dest)

def command(mode):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--ir',type=Path,required=True)
    if mode=='preview':
        parser.add_argument('--native',action='store_true',required=True)
        parser.add_argument('--out-dir',type=Path,required=True)
        parser.add_argument('--times',type=float,nargs='+')
        parser.add_argument('--framing-m',type=float,nargs=3)
        a=parser.parse_args()
        preview(a.ir,a.out_dir,a.times,a.framing_m)
        return
    parser.add_argument('--native-candidate',action='store_true',required=True)
    for flag in ('--pack','--baseline-pack','--review-signoff','--preview-pack','--work-dir'):
        parser.add_argument(flag,type=Path,required=True)
    bake(parser.parse_args())
