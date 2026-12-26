"""Bind the installed game's SLM pixel pass, not a replacement BRDF. Audit-only inputs."""
import json, math
import numpy as np
from xml.etree import ElementTree as ET
from bridge_private import parse, need
from lrci_dx import disassemble

def prepare(stock, work):
    paths=set()
    for p in stock.paths:
        if p.lower().endswith(('shaders.pack','shaders_bl.pack')):
            paths.update(k for k, in stock.db.execute(
                "select key from entries where pack=? and key like ?",(p,'fxc%fx_directionallight_hlsl%compiled')))
    matches=[]
    for path in sorted(paths):
        hdr,blocks=parse(stock.read(path))
        if hdr['entry']=='ps40_slm_highdef' and 'ENABLE_SHADOWS' in dict(hdr['defines']):
            matches.append((path,blocks[0]))
    need(len(matches)==1,'Expected one WH3 high-detail directional light PS')
    key,bc=matches[0]
    asm=disassemble(bc)
    for name,slot in [('t_specular_array','t0'),('gbuffer_channel_1_texture','t7'),
                      ('gbuffer_channel_2_texture','t8'),('gbuffer_channel_3_texture','t9'),
                      ('gbuffer_channel_4_texture','t10'),('t_shadow','t13'),
                      ('camera','cb1'),('lighting_VS_PS','cb3')]:
        need(any(name in line and line.split()[-2:]==[slot,'1'] for line in asm.splitlines()),name)
    need('0.080000' in asm and 'ps_5_0' in asm,'WH3 SLM layout changed')
    (work/'slm.dxbc').write_bytes(bc)
    cube='commontextures/game_hdr_cubemap.dds'
    (work/'sky.dds').write_bytes(stock.read(cube))
    env='weather/battle/wh_thorek_01.environment'
    light=ET.fromstring(stock.read(env)).find('lighting')
    def color(name):
        return np.array([float(light.find(name).get(k)) for k in 'rgb'])
    sun=color('sun_colour')*float(light.get('sun_colour_scale'))
    amb=float(light.get('ambient_scale'))
    az,alt=[math.radians(float(light.get('sun_direction_'+a))) for a in ('azimuth','elevation')]
    config=np.zeros((30,4),dtype='<f4')
    config[0,1:]=[-math.sin(az)*math.cos(alt),-math.sin(alt),-math.cos(az)*math.cos(alt)]
    config[1,:3]=sun
    for j,label in enumerate(('right','left','top','bottom','front','back')):
        config[2+j,:3]=color('ambient_cube_'+label)*amb
    config.tofile(work/'weather.bin')
    report=dict(mode='D3D11_NATIVE_SLM',shader=key,entry='ps40_slm_highdef',env=env,cube=cube,
                sun=sun.tolist(),sun_direction=config[0,1:].tolist(),real_time_shadows=False,
                post='fixed exposure, soft shoulder, sRGB',battle_verified=False)
    # Do not modify the weather, reference lights or display exposure.
    field=np.zeros_like(config)
    field[0,1:]=[-.75661314,-.64278764,-.11983575]
    field[1,:3]=[39000,37050,35490]
    field[2:8,:3]=[[2.329767,2.33,2.5164],[.9504,.8964,.8532],
                    [12.,11.94,12.48],[4.,3.76,3.56],[1.26896,1.12,1.021216],
                    [1.545025,1.407749,1.131053]]
    field.tofile(work/'battle.bin')
    report['battle']=dict(profile='studio_daylight',sun=field[1,:3].tolist(),
        sun_direction=field[0,1:].tolist(),ambient=field[2:8,:3].tolist(),
        exposure=.26,match='fixed studio light; not in-game verification')
    field[0,1:]=[-.37096095,-.92718387,.052135162]
    field[1,:3]=[101400,96330,92274]
    field[2:8,:3]=[[1.2727,1.3,1.3988],[1.75,1.32,1.34],[15.,13.8,12.3],
                    [4.,3.92,3.84],[.7797,.575,.423775],[1.36,1.35,1.23]]
    field.tofile(work/'oblique.bin')
    report['oblique']=dict(profile='studio_high_sun',sun=field[1,:3].tolist(),
        sun_direction=field[0,1:].tolist(),ambient=field[2:8,:3].tolist(),
        exposure=.26,match='fixed studio light; not in-game verification')
    field[0,1:]=[-0.20273338, -0.7547096, -0.6239492]
    field[1,:3]=[30780.0, 28420.201, 26163.0]
    field[2:8,:3]=[[4.65, 4.62, 5.45],
                    [1.25, 0.95, 0.81],
                    [6.0, 5.9, 6.2],
                    [6.9, 6.75, 6.67],
                    [0.268, 0.223, 0.197],
                    [2.7, 2.53, 2.32]]
    field.tofile(work/'sunlit.bin')
    report['sunlit']=dict(profile='studio_sunlit',sun=field[1,:3].tolist(),
        sun_direction=field[0,1:].tolist(),ambient=field[2:8,:3].tolist(),
        exposure=.26,match='fixed studio light; not in-game verification')
    (work/'lighting.json').write_text(json.dumps(report,indent=2))
    return report
