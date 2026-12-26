"""Check whether the review sampling grid catches short one-shot rigid layers."""
import math


def audit(emitters, duration, fps):
    rates=sorted({24,30,60,fps})
    stats={str(r):{"below_90pct":0,"missed":0,"lowest_ratio":1.0,"worst_id":None} for r in rates}
    count=0
    for e in emitters:
        speed=e.wrapper_sim_speed
        if not (e.wsmodel and e.max_particles==1 and not e.wrapper_infinite_life and speed>0
                and 0<e.particle_life_min==e.particle_life_max and e.life_time<e.particle_life_min
                and e.particle_life_min/speed<=.125):
            continue
        start=e.wrapper_delay+e.start_time/speed
        end=start+e.particle_life_min/speed
        if start>=duration or end<=0:
            continue
        def alpha(t):
            return max((p["alpha"] for p in e.simulate_particles(t)), default=0.)
        peak=max(alpha(start+(end-start)*j/32) for j in range(33))
        if peak<1e-5:
            continue
        count+=1
        for r in rates:
            grid=range(max(0,math.floor(start*r)),min(round(duration*r),math.ceil(end*r)+1))
            ratio=min(1.,max((alpha(i/r) for i in grid),default=0.)/peak)
            row=stats[str(r)]
            row["below_90pct"]+=int(ratio<.90)
            row["missed"]+=int(ratio<1.e-5)
            if ratio<row["lowest_ratio"]:
                row.update(lowest_ratio=round(ratio,5),worst_id=e.id)
    return dict(one_shot_rigids=count,grid_fps=stats)


def assess(pack, wrappers, duration, requested, manifest=None):
    from wh3_true_preview import load_vfx_scene_from_pack
    resolver,emitters=load_vfx_scene_from_pack(str(pack),wrappers)
    resolver.vanilla.close()
    fps=24 if requested=="auto" else int(requested)
    if fps<=0:
        raise ValueError("Use --fps auto or a positive frame rate")
    result=audit(emitters,duration,fps)
    result["stability"]=continuity(emitters,manifest)
    for issue in result["stability"]["issues"]:print("[Stability]",issue)
    def score(r):
        row=result["grid_fps"][str(r)]
        return row["missed"],row["below_90pct"],-row["lowest_ratio"]
    preferred=60 if result["stability"]["tracks"] or result["stability"]["ground_decals"] else 24
    recommended=min(map(int,result["grid_fps"]),key=lambda r:(score(r),abs(r-preferred),r))
    selected=recommended if requested=="auto" else fps
    result.update(recommended=recommended,selected=selected,
                  undersampled=bool(result["stability"]["issues"]) or score(selected)>score(recommended) or score(selected)[0]>0)
    print("[Sampling] Short rigid layers:",result["one_shot_rigids"],
          "selected FPS:",selected,"recommended:",recommended,"undersampled:",result["undersampled"])
    return result



def continuity(emitters,manifest=None):
    """Read emitted curves, not author estimates. Probe time grids at four phase offsets."""
    import numpy as np
    import vfx_stability as stable
    from collections import defaultdict
    by_id=defaultdict(list)
    inferred=defaultdict(list)
    errors=[]
    decals=0
    narrow=[]
    for e in emitters:
        wk=getattr(e,'wrapper_key','')
        by_id[wk,e.id].append(e)
        if e.render_pass in stable.DECALS and not e.custom_material:
            decals+=1
            if e.decal_spawn_issue:errors.append(e.id+': '+e.decal_spawn_issue)
            if not e.follows_terrain:errors.append(e.id+': unprojected decal')
            for field in (e.init_scale_curves,e.init_alpha_curves):
                if any(abs(y-1)>.0001 for arr in field.values() for _,y in arr):
                    errors.append(e.id+': inherited donor scale/alpha')
        if e.max_particles!=1 or e.wrapper_infinite_life or e.wrapper_sim_speed<=0:continue
        speed=e.wrapper_sim_speed
        if e.wsmodel or e.render_pass in (*stable.DECALS,'DEFERRED_DYNAMIC_LIGHT'):
            if e.life_time/speed<1/30 and e.particle_life_min/speed>=.044:
                narrow.append(e.id)
        name=stable.key(e.id)
        if e.wsmodel and name and e.particle_life_max<.16:
            inferred[wk,name].append(e)
    if narrow:errors.append(f'{len(narrow)} sub-30Hz spawn windows, first: '+narrow[0])
    tracks=[]
    if manifest is not None:
        for row in stable.schedule(manifest)[1]:
            matches=[by_id[row['wrapper'],n] for n in row['ids']]
            if any(len(v)!=1 for v in matches):
                errors.append(row['layer']+': missing or duplicate samples')
                continue
            tracks.append((row['layer'],[v[0] for v in matches],row['first'],row['last'],row['step']))
    else:
        # Legacy, directly opened packs have no manifest. Check regular numbered runs.
        for (_,name),es in inferred.items():
            if len(es)<5:continue
            def peak(e):
                keys=e.alpha_curves.get("alpha_min") or [(0,1),(1,1)]
                val=max(v for _,v in keys)
                pts=[t for t,v in keys if v==val]
                return e.start_time+e.particle_life_min*(pts[0]+pts[-1])*.5
            es.sort(key=peak)
            ends=np.array([peak(e) for e in es])
            step=float(np.median(np.diff(ends)))
            if not .004<=step<=.10 or max(abs(np.diff(ends)-step))>.0006:continue
            tracks.append((name,es,ends[0],ends[-1],step))
    rates=(30,60,120,144)
    results=[]
    for name,es,first,last,step in tracks:
        ref=es[0]
        if last-first<1.99*step:continue
        low,high=first+.75*step,last-.75*step
        grids=[np.arange(low,high,ref.wrapper_sim_speed/(4*r)) for r in rates]
        times=np.unique(np.concatenate([*grids,np.arange(low,high,step/12)]))
        total=np.zeros_like(times)
        transmission=np.ones_like(times)
        for e in es:
            u=(times-e.start_time)/e.particle_life_min
            idx=(u>=0)&(u<1)
            keys=e.alpha_curves.get('alpha_min') or [(0.,1.)]
            a=np.clip(np.interp(u[idx],*zip(*keys))*float(e.tint[3]),0,1)
            total[idx]+=a
            transmission[idx]*=1.-a
        coverage=1.-transmission
        blank=int(np.sum(total<.001))
        # Deep valleys relative to neighbouring peaks; ignore a deliberate slow envelope.
        n=max(1,int(round((high-low)/step*8)))
        x=np.linspace(low,high,n+1)
        def worst(arr):
            v=np.interp(x,times,arr)
            if len(v)<9:return 0.
            peak=np.minimum(v[8:],v[:-8])
            return float(np.max(np.where(peak>.1,1-v[4:-4]/np.maximum(.001,peak),0)))
        dip=max(worst(total),worst(coverage))
        results.append(dict(layer=name,frames=len(es),samples=len(times),empty=blank,
                            alpha_dip=round(dip,4),min_over=round(float(coverage.min()),4)))
        if blank or dip>.16:
            errors.append(f'{name}: {blank} blank samples, weight/over dip {dip:.1%}; use continuous_layer or single atlas')
    return dict(grids=list(rates),phases=4,tracks=results,ground_decals=decals,
                narrow_windows=len(narrow),issues=errors)



class FlashMeter:
    '''Flag rapid bright-dark-bright reversals, not a single designed impact.'''
    def __init__(self):
        self.old=None
        self.prev=None
        self.frames=[]

    def add(self,image,index):
        import numpy as np
        rgb=image[::4,::4,:3].astype('f')
        now=rgb[:,:,0]*.213+rgb[:,:,1]*.715+rgb[:,:,2]*.072
        if self.old is not None:
            jump=self.prev-self.old
            back=self.prev-now
            mask=(jump*back>0)&(np.minimum(np.abs(jump),np.abs(back))>44)
            if mask.mean()>.055:self.frames.append(index-1)
        self.old,self.prev=self.prev,now

    def repeated(self,fps):
        return any(b-a<=.32*fps for a,b in zip(self.frames,self.frames[3:]))
