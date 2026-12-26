"""Shared author, action, projectile and publish safeguards. Seconds and metres."""
from collections import defaultdict
import math
import re
import numpy as np

DECALS = ('DEFERRED_DECAL', 'DEFERRED_DECAL_EMISSIVE')
CLOCKS = ('hl_ub_breath_r2', 'hl_ub_wake_r2')
WEIGHTED = ('hl_sf9_volume_r2', 'hl_sf9_flux_r2')
OLD_GROUND = ('hl_ub_scorch','hl_ub_scorch_r2','hl_ub_scorch_charge','hl_ub_fault',
              'hl_ub_fault_r2','hl_sf9_bed','hl_sf9_bed_r2')
GROUND_HINT = 'Use decal_emitters: DEFERRED_DECAL for soil and separate DEFERRED_DECAL_EMISSIVE for heat; keep airborne debris separate.'
FRAME = re.compile(r'^(.*?)(?:^|_)f(\d{2,})(_.+)?$')

def max_window(life, rotating=False):
    """Same emitter lifetime ceiling for compilation and action XML readback."""
    # Preserve particle duration, never leave the source on at particle expiry.
    if not math.isfinite(life) or life < .001:
        raise ValueError('One-shot life must be at least 1 ms')
    if rotating and life >= .09:
        return life - min(.15, max(.012, life * .04))
    return min(.075, life - min(.018, life*.22))

def window(life, requested=None):
    limit = max_window(life)
    return min(limit,max(.045, float(requested) if requested is not None else limit))

def ground_decal(name, wrapper, texture, start, life, size, offset=(0,0,0), emissive=False):
    return dict(name=name, wrapper_vfx_key=wrapper, texture_id=texture,
                render_pass=DECALS[int(emissive)], start_time=start, life_time=life,
                offset_xyz=list(offset), radius_curve=[[0,size],[1,size]],
                colour_curve=[[0,1,1,1],[1,1,1,1]],
                alpha_curve=[[0,0],[.06,.33],[.18,1],[.58,1],[.76,.81],[.9,.32],[.97,.05],[1,0]],
                pre_multiplied_alpha=not emissive, keep_ps_lighting=True, colour_multiplier=1.)

def plane(bounds, y=0, scale=(1,1,1)):
    lo,hi=np.asarray(bounds,dtype=float)*np.asarray(scale)
    dx,dy,dz=np.abs(hi-lo)
    return min(dx,dz)>=.5 and max(dx,dz)>=1.5 and dy<=.08 and abs((hi[1]+lo[1])*.5+y)<=.16

def mesh_risk(e, bounds, shader):
    if shader in OLD_GROUND:
        return 'Legacy ground mesh. '+GROUND_HINT
    rot=e.get('initial_rotation_deg',[0,0,0])
    if any(p[1] or p[3] for p in e.get('rotation_deg_curve',[])) or e.get('anim_pack_path') or rot[0] or rot[2]:
        return None
    pc=e.get('position_curve') or [[0,0,0,0]]
    scale=(e.get('scale_curve') or [[0,1,1,1]])[0][1:]
    if plane(bounds,pc[0][2],scale) and not any(e.get('force_xyz',[])) and not e.get('gravity'):
        return 'Broad horizontal sheet within 16 cm of ground. '+GROUND_HINT

def texture_error(arr, spec):
    if spec.get('tileable') or not spec.get('require_zero_border',True):
        return 'Ground decals require non-repeating, transparent edges'
    if arr.ndim!=3 or arr.shape[2]!=4:
        return 'Ground decal requires RGBA'
    a=arr[:,:,3]
    if not np.any(a>.01):
        return 'Invisible decal (empty coverage)'
    n=max(1,min(a.shape)//128)
    if max(a[:n].max(),a[-n:].max(),a[:,:n].max(),a[:,-n:].max())>.004:
        return f'Leave at least {n}px fully transparent on every side before mip generation'

def decal_error(e, tex):
    hot=e['render_pass']==DECALS[1]
    if tex.get('usage')!=('decal_emissive' if hot else 'decal_scorch'):
        return 'Texture usage must match ground pass'
    if bool(tex.get('premultiply_alpha'))!=bool(e.get('pre_multiplied_alpha')):
        return 'Texture and shader premultiplication differ'
    if not hot and not (e.get('keep_ps_lighting') and e.get('pre_multiplied_alpha')):
        return 'Scorch requires lighting and premultiplied alpha'
    if not e.get('radius_curve') or max(p[1] for p in e['radius_curve'])<=0:
        return 'Empty projection size'

def key(name):
    match=FRAME.match(name)
    if match:return match[1]+':'+(match[3] or '')

def schedule(m):
    """Only opted-in opacity tracks and recognized R2 exports. Never smooth atlas clocks."""
    groups=defaultdict(list)
    out=list(m.get('rigid_emitters',[]))
    for i,e in enumerate(out):
        mesh=m['meshes'][e['mesh_id']]
        sh=m['materials'][mesh['material_id']]['shader']
        track=e.get('continuous_layer')
        if sh in CLOCKS:
            if track or e.get('alpha_curve')!=[[0,.01],[1,.99]]:
                raise ValueError(e['name']+': continuous atlas needs one lifespan and alpha [[0,0.01],[1,0.99]] as clock')
            continue
        if sh in ('hl_ub_breath','hl_ub_wake','hl_sf9_volume','hl_sf9_flux') and key(e['name']) and e['life_time']<.13:
            raise ValueError(e['name']+': frame-stepped shader ignores instance fade. Use '+sh+'_r2; collapse identical atlas carriers to one clock.')
        if track and sh not in WEIGHTED and (sh.startswith('hl_') or mesh.get('anim_source')):
            raise ValueError(e['name']+': shader not approved for opacity tracks')
        if not track and sh in WEIGHTED and e['life_time']<.13:
            track=key(e['name'])
        if track:
            groups[e['wrapper_vfx_key'],track,sh].append(i)
    tracks=[]
    for (wrapper,track,sh),indices in groups.items():
        indices.sort(key=lambda i:out[i]['start_time'])
        items=[out[i] for i in indices]
        if len(items)<3:
            if items[0].get('continuous_layer'):raise ValueError(track+': need at least three samples')
            continue
        centers=np.array([e['start_time']+.5*e['life_time'] for e in items])
        dt=float(np.median(np.diff(centers)))
        if not .004<=dt<=.1 or np.max(np.abs(np.diff(centers)-dt))>.00025:
            if items[0].get('continuous_layer'):raise ValueError(track+': irregular or missing sample; split separate bursts')
            continue
        gain=1.155 if sh=='hl_sf9_volume_r2' else 1.
        for i,e,c in zip(indices,items,centers):
            if (e.get('continuous_respawn') or e.get('burst_count',1)!=1 or e.get('anim_pack_path')
                or e.get('initial_speed') or e.get('gravity') or e.get('spin_deg_per_sec') or any(e.get('force_xyz',[]))
                or any(len(e.get(k,[]))>1 for k in ('rotation_deg_curve','scale_curve','position_curve','brightness_curve','colour_curve'))):
                raise ValueError(e['name']+': use static snapshots, not moving carriers, on an opacity track')
            # Keep the authored sample centre. Pre-roll at zero alpha on fast tracks.
            start=max(0.,c-max(.060,1.5*dt))
            end=min(c+1.5*dt,items[-1]['start_time']+items[-1]['life_time'])
            life=end-start
            if life<.044:
                raise ValueError(e['name']+': insufficient pre-roll: start the track later or use one atlas')
            amp=gain*max(a for _,a in (e.get('alpha_curve') or [[0,1]]))
            curve=[[0.,0.]]
            for j in range(1,12):
                u=(c+(j/4-1.5)*dt-start)/life
                if .0002<u<.9998 and c+(j/4-1.5)*dt>=items[0]['start_time']:
                    weight=min(1.,amp*(1-math.cos(j*math.pi/6))/3)
                    density=e.get('continuous_density',1.)
                    if not 0<density<=4 or (density!=1 and sh!='hl_sf9_volume_r2'):
                        raise ValueError(e['name']+': invalid volume coverage exponent')
                    curve.append([float(u),1.-(1.-weight)**density])
            if start<items[0]['start_time'] and curve[-1][0]>0:
                onset=(items[0]['start_time']-start)/life
                if .0002<onset<curve[1][0]-.0002:
                    curve.insert(1,[onset,0.])
            curve.append([1.,0.])
            out[i]=dict(e,start_time=float(start),life_time=float(life),alpha_curve=curve)
        tracks.append(dict(wrapper=wrapper,layer=track,ids=[e['name'] for e in items],step=dt,
                           first=float(centers[0]),last=float(centers[-1])))
    return out,tracks

def fixed_decal_spawn_issue(em):
    """A single timed footprint must not depend on its host travelling a distance."""
    for prop in em.findall("./property[@name='SpawnSpacing']"):
        try:
            if float(prop.get('value',''))==0:
                continue
        except ValueError:
            pass
        return 'Fixed decal has SpawnSpacing; distance-based emission cannot be verified by a stationary preview'

def xml_decal(em,rs,parse):
    if em.find("./property[@name='MaximumParticles'][@value='1']") is not None:
        issue=fixed_decal_spawn_issue(em)
        if issue:return issue
    if {p.get('quality') for p in rs.findall("./property[@name='scene_view_type']") if p.get('value') in DECALS}!={'0','1','2'}:
        return 'Missing decal render tier'
    if len({p.get('value') for p in rs.findall("./property[@name='scene_view_type']")})!=1:
        return 'Divergent decal render tiers'
    if em.find("./property[@name='ParticlesFollowTerrain'][@value='true']") is None:
        return 'Terrain following disabled'
    for k in ('ParticleInitialScale','ParticleInitialAlpha'):
        nodes=em.findall("./property[@name='%s']"%k)
        if not nodes or any(not p.text or not parse(p.text) or any(abs(y-1)>1e-4 for pts in parse(p.text).values() for _,y in pts) for p in nodes):
            return k+': donor variation not reset'
