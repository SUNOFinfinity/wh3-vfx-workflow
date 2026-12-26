"""Readback and native WH3 directional lighting. Never substitute a reference for GPU data."""
from pathlib import Path
import json,os,subprocess
import numpy as np
from PIL import Image,ImageDraw,ImageFont
from baker_config import FFMPEG_PATH

def require(ok,why):
    if not ok:raise ValueError(why)
def raw(w,n):
    a=np.fromfile(w/(n+'.raw'),'<f4').reshape(1000,720,4)
    require(np.isfinite(a).all(),n+' nonfinite')
    return a
def display(a):
    x=np.maximum(a,0)
    x=np.minimum(x,.6)+.4*(1-np.exp(-2.5*np.maximum(x-.6,0)))
    y=np.where(x<=.0031308,12.92*x,1.055*x**(1/2.4)-.055)
    return Image.fromarray(np.uint8(np.clip(y*255+.5,0,255)))
def normals(rt):
    xy=rt[:,:,:2]*2-1
    r2=np.clip((xy*xy).sum(2,keepdims=True),0,1)
    return np.concatenate([xy*2*np.sqrt(1-r2),2*r2-1],axis=2)
EXPOSURE=.26
def coverage(g):
    # o1.w is dielectric specular, not a silhouette. o2.w is cleared to zero.
    return g[2][:,:,3]>0
def native_image(w,prefix,buffers,light):
    linear=raw(w,prefix+light)[:,:,:3]
    mask=coverage(buffers)
    require(mask.any() and np.mean(linear[mask])>1.e-4,'Empty WH3 SLM pass')
    return display(np.where(mask[:,:,None],linear*EXPOSURE,[.076,.093,.135]))
def illuminate(buffers,lamp):
    # Legacy import for archived captures that have no depth. Not used for L2 draws.
    n,a,m,vel=buffers
    n=normals(n)
    l=np.asarray(lamp,'f');l/=np.linalg.norm(l)
    h=l+[0,0,1];h/=np.linalg.norm(h)
    dot=lambda d:np.clip((n*d).sum(2,keepdims=True),0,1)
    nl=dot(l);nh=dot(h);nv=np.clip(n[:,:,2:3],0,1)
    r=np.clip(m[:,:,1:2],.14,1)
    amb=.37+.105*n[:,:,1:2]
    ggx=r**4/(np.pi*(nh**2*(r**4-1)+1)**2)
    f0=.025*(1-m[:,:,0:1])+a[:,:,:3]*m[:,:,0:1]
    spec=f0*ggx*nl/(4*np.maximum(.12,nl*nv))
    rgb=a[:,:,:3]*(amb+nl*1.39)*(1-m[:,:,0:1])+spec+.025*(1-nv)**2*np.array([.4,.52,1.])
    return display(np.where(a[:,:,3:4]>.1,rgb,[.076,.093,.135]))

def plate(path,items,title):
    width,height=items[0][0].size
    out=Image.new('RGB',(width*len(items),height+150),'#1a2030')
    d=ImageDraw.Draw(out)
    def font(px):
        try:return ImageFont.truetype(str(Path(os.environ["WINDIR"])/"Fonts/msyh.ttc"),px)
        except OSError:return ImageFont.load_default()
    d.text((42,21),title,font=font(38),fill='#f7e5c4')
    for i,(im,label) in enumerate(items):
        out.paste(im,(i*width,150))
        d.text((i*width+42,87),label,font=font(31),fill='#d2daeb')
    out.save(path)
def review(out,spec,result,video):
    w=out/'audit';dest=out/'review';dest.mkdir()
    shots={};measure={};ui={}
    for scene in range(5):
        for label in ('stock','new'):
            name=f'{scene}_{label}_'
            col=raw(w,name+'u0')
            require((col[:,:,3]>0).sum()>2000,'UI empty '+name)
            ui[scene,label]=display(col[:,:,:3])
            if scene==1:continue
            g=[raw(w,name+'g'+str(i)) for i in range(4)]
            mask=coverage(g)
            require(mask.sum()>2000 and np.array_equal(mask,col[:,:,3]>0),'Coverage mismatch '+name)
            if label=='stock':
                ref=g;continue
            require(np.array_equal(coverage(ref),mask),'Stock coverage mismatch')
            spec_field=g[1][:,:,3][mask]
            require(np.allclose(spec_field,(spec['specular'] if spec.get('use_surface_f0') else .5),atol=.00001),'G-buffer specular mismatch')
            delta=float(abs(ref[0]-g[0]).max());mv=float(abs(ref[3][:,:,:2]-g[3][:,:,:2]).max())
            require(mv<.0001 and delta<.001,'Normal or motion output drift')
            nz=normals(ref[0])[:,:,2]
            lum=lambda a:a[:,:,:3]@np.array([.2126,.7152,.0722])
            y0=lum(ref[1]);y1=lum(g[1])
            row=dict(pixels=int(mask.sum()),normal_max_delta=delta,motion_max_delta=mv)
            for k,region in [('face',nz>.9),('edge',(nz>.1)&(nz<.3))]:
                z=mask&region&(y0>.0001)
                if z.any():
                    row[k]=dict(n=int(z.sum()),relative_luma=float(np.median(y1[z]/y0[z])),
                          base=float(np.median(y1[z])),roughness=float(np.median(g[2][:,:,1][z])))
            measure[scene]=row
            row['f0']=float(.08*np.median(spec_field))
            for tag in (['key','side','map','battle','oblique','sunlit'] if scene==0 else ['key']):
                shots[scene,tag]=[native_image(w,f'{scene}_{v}_g',buff,tag) for v,buff in [('stock',ref),('new',g)]]
    limits=spec.get('absorption_test')
    if limits:
        for key in (0,4):
            sample=measure[key]
            require(sample['face']['n']>=500 and sample['edge']['n']>=500,'Too few grazing or frontal pixels')
            require(sample['face']['relative_luma']>=limits['front_min'] and
                    sample['edge']['relative_luma']<=limits['edge_max'],'View absorption regression')
        result['absorption_test']=dict(status='PASS',limits=limits,scenes=[0,4])
    result.update(gbuffer=measure,passes=['ps_main_gbuffer','ps_main_ui'],indexed_draws=result['parts']*(18+(2*result['frames'] if video else 0)))
    for title,scene,tag,key in [('正面',0,'key','front'),('侧光',0,'side','side'),('战场天气预设',0,'map','map'),('光照测试 · 侧日光',0,'battle','battle'),('光照测试 · 高位日光',0,'oblique','oblique'),('光照测试 · 斜射光',0,'sunlit','sunlit'),('局部',2,'key','detail'),
                                ('转身视角',4,'key','orbit'),('半程姿态',3,'key','mid')]:
        plate(dest/(key+'.png'),list(zip(shots[scene,tag],['原版角色材质','自定义材质'])),title+'   /   L2 · WH3 原生 SLM')
    if (out/'source.png').exists():
        src=Image.open(out/'source.png').convert('RGB')
        require(src.size==(720,1000),'Expected a 720 x 1000 source still')
        plate(dest/'reference.png',[(src,'Blender 原材质 · 棚灯'),(shots[0,'key'][1],'L2 · WH3 原生 SLM'),(ui[0,'new'],'角色 UI · 自定义光照')],'同一姿态    /    光照不同，仅作外观参考')
    plate(dest/'ui.png',[(ui[0,'stock'],'原版 UI'),(ui[0,'new'],'自定义 UI'),(ui[1,'new'],'自定义 UI · 侧光')],'角色 UI   /   D3D11 直接输出')
    plate(dest/'compare.png',[(shots[0,'key'][0],'原版'),(shots[0,'key'][1],'自定义'),(shots[0,'side'][1],'自定义 · 侧光')],'同一蒙皮网格   /   L2 · WH3 原生 SLM')
    if video:
        cmd=[str(FFMPEG_PATH),'-v','error','-f','rawvideo','-pix_fmt','rgb24','-s','720x1000','-r',str(spec['fps']),'-i',str(w/'ui.rgb'),'-c:v','libx264','-crf','16','-pix_fmt','yuv420p','-movflags','+faststart',str(dest/'motion.mp4')]
        rgb=np.memmap(w/'ui.rgb',dtype='u1',mode='r',shape=(result['frames'],1000,720,3))
        # Check the complete sequence for missing draws, not just the thumbnails.
        counts=[int((np.max(abs(a.astype('i2')-a[0,0].astype('i2')),axis=2)>5).sum()) for a in rgb]
        require(min(counts)>2000,'Blank animation frame')
        subprocess.run(cmd,check=True)
        check=subprocess.run([str(FFMPEG_PATH),'-v','error','-i',str(dest/'motion.mp4'),'-vf','scale=72:100','-pix_fmt','gray','-f','rawvideo','-'],check=True,stdout=subprocess.PIPE)
        require(len(check.stdout)==result['frames']*7200,'Encoded frame count')
        result['ui_movie']=dict(frames=len(counts),fps=spec['fps'],min_non_background=min(counts))
        # Native lighting sequence: use the same exposure as stills, never UI shading.
        target=dest/'native.mp4'
        cmd[cmd.index(str(w/'ui.rgb'))]='-'
        cmd[-1]=str(target)
        with (w/'slm.rgba').open('rb') as src,subprocess.Popen(cmd,stdin=subprocess.PIPE) as enc:
            for _ in range(result['frames']):
                rgb=np.fromfile(src,'<f4',720*1000*4).reshape(1000,720,4)[:,:,:3]
                mask=np.fromfile(src,'u1',720*1000).reshape(1000,720)>0
                require(np.isfinite(rgb).all() and mask.sum()>2000 and rgb[mask].mean()>.001,'Blank SLM frame')
                enc.stdin.write(display(np.where(mask[:,:,None],rgb*EXPOSURE,[.076,.093,.135])).tobytes())
            require(not src.read(1),'native sequence length')
            enc.stdin.close()
            require(enc.wait()==0,'native encode')
        check=subprocess.run([str(FFMPEG_PATH),'-v','error','-i',str(target),'-vf','scale=72:100','-pix_fmt','gray','-f','rawvideo','-'],check=True,stdout=subprocess.PIPE)
        require(len(check.stdout)==result['frames']*7200,'SLM frame count')
        result['native_frames']=result['frames']
    (out/'readback.json').write_text(json.dumps(result,indent=2))
