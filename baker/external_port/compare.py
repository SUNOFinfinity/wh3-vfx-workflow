"""Replay actual pack at supplied reference times. No comparison pixels enter the shader."""
from pathlib import Path
import sys,json
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import wh3_true_preview as gl
from PIL import Image
import numpy as np
from bridge_private import need

def main():
    pack,key,folder,*times=sys.argv[1:]
    root=Path(folder)
    times=list(map(float,times))
    res,em=gl.load_vfx_scene_from_pack(pack,[key])
    with Image.open(root/'reference_0.png') as im:
        w,h=im.size
    scale=min(1,1280/max(w,h))
    w,h=int(w*scale),int(h*scale)
    need(min(w,h)>=64,'Reference must be at least 64 pixels per axis after resampling')
    r=gl.WH3TrueRenderer(w,h)
    cache=gl.preload_wsmodels(r,res,em)
    meta=json.loads((root/'projection.json').read_text())
    cam=gl.compute_camera_pair('auto',em,cache,times)[0]
    if meta['mode']=='uv-plane':
        r.capture_projection=np.array([[1/3,0,0,0],[0,1/3,0,-3.25/3],[0,0,-.01,0],[0,0,0,1]],dtype='f')
        cam=(np.array([0.,3.25,100.],dtype='f'),np.array([0.,3.25,0.],dtype='f'),45.)
    frames=[]
    for j,t in enumerate(times):
        rgb,stats=r.render_frame(t,*cam,em,res,cache)
        need(not res.omissions,str(res.omissions)[:400])
        Image.fromarray(rgb).save(root/f'frame_{j}.png')
        frames.append(dict(t=t,peak=stats['hdr_luma_max'],bloom=stats['bloom_active_pct']))
    page=Path(__file__).with_name('comparison.html').read_text('utf8')
    info=dict(key=key,mode=meta['mode'],frames=frames)
    (root/'comparison.html').write_text(page.replace('__DATA__',json.dumps(info)),'utf8')
if __name__=='__main__':main()
