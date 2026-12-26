"""Isolated diagnostics; stock material references are not evidence for a user's scene."""
import json
import xml.etree.ElementTree as ET
import numpy as np
from PIL import Image
import l2_stock
import wh3_true_preview as gl
from shader_bridge import resources,registry,need,canonical
from lrci_dx import Warp

def probe(n,ren,d,m,f):
    R=registry();s=resources()
    legacy=R[n]['legacy']
    key=('wh3_vfx_custom_basic' if R[n]['route']=='particle' else 'basic') if legacy else n
    em=next(e for e in m['rigid_emitters']+m['particle_emitters'] if e.get('mesh_id',e.get('custom_material_id'))==key)
    res,es=gl.load_vfx_scene_from_pack(str(f),[em['wrapper_vfx_key']])
    try:
        if legacy:
            rec=R[n]['default'];path=rec['path'];e=es[0]
            mat=gl.parse_material_xml(s.read(path))
            if R[n]['route']=='particle':
                e.custom_material=path
                e.fb_cols=e.fb_rows=1
                mesh=l2_stock.quad()
            else:
                e.wsmodel=rec['example'][3]
                model=ET.fromstring(s.read(e.wsmodel))
                mesh=l2_stock.geometry(s.read(model.findtext('geometry')),model,path)
            entry=l2_stock.prepare(ren,res,mesh,mat,path)
            cache={e.wsmodel or e.custom_material:dict(gpu_mesh=mesh['bounds'],mat=mat,lrci=entry)}
        else:cache=gl.preload_wsmodels(ren,res,es)
        if res.omissions or not cache:raise ValueError(str(res.omissions))
        item=next(iter(cache.values()))
        times=[.05,.45,1.,1.7]
        need(len(cache)==len(es)==1,'Expected an isolated emitter')
        binding=next(iter(cache))
        expected=path if legacy else m['materials'][n]['pack_path']
        host=es[0].wsmodel if legacy else m['meshes'].get(n,{}).get('wsmodel_pack_path')
        report=item['lrci']['report']
        need(canonical(binding)==canonical(host or expected) and report['material']==canonical(expected)
                            and canonical(report['shader'])==canonical(R[n]['path']) and not report['private'],'Unexpected material or host')
        report['wrapper']=em['wrapper_vfx_key']
        em=es[0]
        b=item['gpu_mesh']
        ctr=np.array([0,4.,0],'f')
        if em.wsmodel:
            span=max(b['bb_max']-b['bb_min'])
            em.wrapper_scale=6./max(.001,span)
            em.wrapper_pos=ctr-.5*(b['bb_min']+b['bb_max'])*em.wrapper_scale
            cams=[(ctr+np.array(e,'f'),ctr,46.) for e in ([3,4,8],[-4,-2,-8])]
        elif R[n]['route']=='particle':
            em.wrapper_pos=ctr
            em.wrapper_scale=2.2
            cams=[(ctr+np.array(e,'f'),ctr,46.) for e in ([3,4,8],[-4,-2,-8])]
        if n=='vfx_deferred_alpha_panner':
            cams=[(ctr+(c-ctr)*4,ctr,12.) for c,_,_ in cams]
        if R[n]['route']=='decal':
            ctr=np.array([0,0,0],'f')
            cams=[(np.array(e,'f'),ctr,42.) for e in ([0,6,1],[3,5,4])]
        ren.grid_test=report.get('technique')=='DISTORTION_VIEW'
        if ren.grid_test:
            cams=[(ctr+np.array(e,'f'),ctr,46.) for e in ([3,7,6],[-4,8,-5])]
        # One-sided surfaces and ground projectors should also be visible from B.
        if n in ('vfx_water_wave','vfx_deferred_alpha_panner','vfx_mesh_clouds',
                 'wh3_vfx_weighted2_deferred_alpha_flow','wh3_vfx_weighted4_deferred_alpha_flow') or R[n]['route']=='decal':
            eye,center,fov=cams[0]
            cams[1]=(center+(eye-center)*np.array([-.72,1.06,.92],'f')+np.array([-.8,0.,.4],'f'),center,fov)
        if n=='vfx_mesh_clouds':
            # Keep the physical cloud volume larger than its 20 m depth fade.
            em.wrapper_scale=1.
            center=np.array([0.,160.,0.],'f')
            em.wrapper_pos=center-.5*(b['bb_min']+b['bb_max'])
            cams=[(center+np.array(delta,'f'),center,44.) for delta in ([75,140,240],[-90,115,235])]
        report['grid']=ren.grid_test
        report['times']=times
        report['atlas']=[em.fb_cols,em.fb_rows]
        report['test_host']=str(em.wsmodel or em.custom_material)
        report['sample']='stock material / isolated driver' if legacy else 'PFH5 wrapper'
        report['compare']=[]
        frames=[]
        for cam in cams:
            for t in times:
                blank=ren.render_frame(t,*cam,[],res,{})[0].copy()
                im,_=ren.render_frame(t,*cam,es,res,cache)
                diff=np.max(np.abs(im.astype('i2')-blank),axis=-1)
                report['compare'].append([int(diff.max()),int((diff>=3).sum())])
                frames.append(im)
        Image.fromarray(np.vstack([np.hstack(frames[:4]),np.hstack(frames[4:])])).save(d/(n+'.png'))
        need(not res.omissions,'; '.join(sorted(res.omissions)))
        if not legacy:
            spec=m['materials'][n]
            report['adjustments']={k:spec[k] for k in ('texture_slots','parameters') if spec.get(k)}
        return report
    finally:res.vanilla.close()


def exercise_studio(rows,ir,pack,out,names):
    from workflow_shaders import inspect_ir
    inspect_ir(ir,pack)
    manifest=json.loads((ir/'manifest.json').read_text('utf-8-sig'))
    renderer=gl.WH3TrueRenderer(256,144)
    for n in names or rows:
        if rows[n]['status']!='candidate':continue
        try:
            report=probe(n,renderer,out,manifest,pack)
            area=max(p[1] for p in report['compare'])
            status='rendered' if report['visible_draws'] and area>=16 else 'weak_or_empty'
            rows[n].update(status=status,report=report)
            print(n,status,area,flush=True)
        except (KeyError,ValueError,TypeError,RuntimeError,StopIteration,OSError,ET.ParseError) as exc:
            rows[n].update(status='sample_failed',reason=str(exc) or 'No matching stock wrapper')
            print(n,'FAILED',exc,flush=True)
        finally:
            if hasattr(renderer,'lrci'):renderer.lrci.dx=Warp(renderer.w,renderer.h)
        (out/(n+'.json')).write_text(json.dumps(rows[n],ensure_ascii=False,indent=2),'utf8')
