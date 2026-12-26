"""Read only local data. Trusted WebGL rendering is a separate, explicit mode."""
from pathlib import Path
import json,base64,subprocess, re, math, shutil
import numpy as np
from PIL import Image
from bridge_private import need

def read(path):return json.loads(path.read_text('utf-8-sig'))
def save(path,data):path.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False),'utf-8')
def local(root,name):
    need(isinstance(name,str) and not Path(name).drive and not name.startswith(('/','\\')),'Use relative project paths')
    p=(root/name).resolve(strict=True)
    need(p.is_relative_to(root) and p.is_file(),'Asset outside source tree: '+name)
    return p

def inspect(path):
    ext={'.html':'webgl','.frag':'glsl','.glsl':'glsl','.hlsl':'hlsl','.fx':'hlsl','.json':'recipe/three',
         '.vert':'vertex','.obj':'mesh','.npz':'mesh','.pack':'wh3','.png':'texture','.dds':'texture',
         '.hip':'export-required','.hiplc':'export-required','.mp4':'reference-only','.js':'host','.ts':'host'}
    items={}
    for f in (path.rglob('*') if path.is_dir() else [path]):
        if f.is_file() and f.suffix.lower() in ext and f.resolve().is_relative_to(path.parent if path.is_file() else path):
            k=f.relative_to(path).as_posix() if path.is_dir() else f.name
            items[k]=dict(kind=ext[f.suffix.lower()],bytes=f.stat().st_size)
            if f.suffix.lower() in ('.glsl','.frag','.vert','.hlsl','.fx'):
                text=f.read_text('utf-8-sig')
                items[k]['uniforms']=re.findall(r'\buniform\s+(?:\w+\s+){1,2}(\w+)\s*;',text)
    return items

def capture(path,dest,times,trust,shader_only):
    if path.suffix.lower()=='.html':
        need(trust,'Executable HTML requires -TrustHtml after source review. For data-only input use a .frag, .hlsl or JSON export.')
        need(shutil.which('node') and (Path(__file__).resolve().parents[2]/'node_modules/playwright-core/index.js').is_file(),
             'For trusted HTML install Node.js 20+, Edge and run install.ps1 -WithHtmlTools')
        subprocess.run(['node',Path(__file__).with_name('capture.cjs'),path,dest,json.dumps(times)],check=True,timeout=100)
        path=dest/'capture.json'
    doc=read(path);frames=doc['frames']
    need(frames and frames[0]['draws'],'No active draw. Provide a renderAt(seconds) hook or export material data.')
    draw_count=len(frames[0]['draws'])
    need(all(len(z['draws'])==draw_count for z in frames),'Changing draw counts: export separate timed mesh layers')
    need(doc.get('timed') or shader_only,'Untimed HTML: provide window.renderAt(seconds) or select -ShaderOnly for a snapshot')
    layers=[]
    for j in range(draw_count):
        draws=[f['draws'][j] for f in frames];a=draws[0]
        pr=doc['programs'][a['program']]
        need(pr.get('frag') and pr.get('vert'),'Linked source unavailable; export ShaderMaterial JSON')
        for stage in ('frag','vert'):(dest/f'draw{j}.{stage}').write_text(pr[stage],'utf8')
        attrs=a['attrs']
        pos=uv=None
        need(all(all(a[k]==f[k] for k in ('program','texture','blend')) for f in draws),'Changing program or textures; export individual materials')
        if not shader_only:
            need(all(all(a[k]==f[k] for k in ('program','attrs','indices','texture','blend','kind','mode')) for f in draws),
                 'Animated geometry, texture or render state: export separate samples or a VAT adapter')
            need(a['indices'] and a['mode']==4,'Need WebGL2 indexed or sequential TRIANGLES; export vertex buffers as NPZ')
            pos=next((attrs[n] for n in ['position','aPosition','a_position','pos','aPos'] if n in attrs),None)
            uv=next((attrs[n] for n in ['uv','aUV','aUv','texCoord','a_uv'] if n in attrs),None)
            need(pos and uv,'No position/UV buffer. Provide an exported mesh and a standalone fragment.')
            need(not re.search(r'\b(?:gl_VertexID|gl_InstanceID|skinIndex|morphTarget\d+)\b',pr['vert']),'Procedural or skinned VS needs baked geometry')
            vertex=re.sub(r'//[^\n]*|/\*.*?\*/|\s+','',pr['vert'],flags=re.S)
            equations=re.findall(r'gl_Position=([^;]+);',vertex)
            need(len(equations)==1 and re.fullmatch(
                 r'(?:(?:projectionMatrix|modelViewMatrix|viewMatrix|modelMatrix|mvp|uMVP)\*)*vec4\((?:position|aPosition|a_position|pos|aPos)(?:\.xy[z]?)?,(?:0(?:\.0*)?,)?1(?:\.0*)?\)',equations[0]),
                 'Baked positions required for custom vertex transforms; -ShaderOnly still extracts the fragment')
            need(re.search(r'\b(?:vUv|vUV|v_uv|texCoord|vTexCoord|uv)=(?:uv|aUV|aUv|texCoord|a_uv);',vertex),
                 'Bake custom vertex UV transforms into your mesh')
            used,remap=np.unique(np.array(a['indices']),return_inverse=True)
            need(used[0]>=0 and used[-1]<min(len(pos),len(uv)),'Index outside position/UV buffer')
            pos=[pos[i] for i in used];uv=[uv[i] for i in used]
            a['indices']=remap.ravel().tolist()
        clock={}
        for name,v in a['params'].items():
            values=[row['params'][name] for row in draws]
            if all(v==q for q in values):
                if not doc.get('timed') and name in ('time','uTime','u_time','iTime'):clock[name]=[1.,0.]
                continue
            need(len(frames)>=3 and all(type(q) in (float,int) for q in values),'Time-varying vector/matrix needs a custom track: '+name)
            ts=np.array([f['time'] for f in frames],float)
            slope,bias=np.polyfit(ts,values,1)
            need(np.allclose(ts*slope+bias,values,atol=1e-5),'Nonlinear uniform '+name+': bake a dedicated time curve')
            clock[name]=[float(slope),float(bias)]
        textures={}
        for n,row in enumerate(a['texture'].items()):
            name,t=row
            im=Image.frombytes('RGBA',tuple(t['size']),base64.b64decode(t['bytes'],validate=True))
            textures[name]=f'tex{j}_{n}.png';im.save(dest/textures[name])
        modes={(1,771):'premultiplied',(770,771):'straight',(770,1):'additive',(1,1):'additive_premul'}
        blend=tuple(a['blend'] or (1,771))
        need(blend in modes,'Unmapped blend factors '+str(blend))
        layers.append(dict(source=f'draw{j}.frag',mesh=dict(vertices=pos,uvs=uv,indices=a['indices']),
            uniforms=a['params'],clock=clock,alpha=modes[blend],textures=textures))
    return layers,doc.get('timed',False)

def three(doc):
    material=doc.get('material',doc)
    need('fragmentShader' in material,'Expected layers or Three.js ShaderMaterial JSON')
    params={k:v.get('value') if isinstance(v,dict) else v for k,v in material.get('uniforms',{}).items()}
    layout=dict(fragment=material['fragmentShader'],uniforms=params,alpha=doc.get('alpha','straight'),textures=doc.get('textures',{}))
    if 'geometry' in doc:
        data=doc['geometry'].get('data',doc['geometry'])
        def arr(key,n):
            a=data['attributes'][key]
            need(a['itemSize']==n,'Invalid '+key+' attribute')
            return np.asarray(a['array']).reshape(-1,n).tolist()
        pos=arr('position',3)
        layout['mesh']=dict(vertices=pos,uvs=arr('uv',2),indices=data.get('index',{}).get('array',list(range(len(pos)))))
    return layout

def obj(file):
    xyz=[];tex=[];rows=[];index=[];cache={}
    for line in file.read_text('utf-8-sig').splitlines():
        args=line.partition('#')[0].split()
        if not args:continue
        if args[0]=='v':xyz.append([float(q) for q in args[1:4]])
        if args[0]=='vt':tex.append([float(q) for q in args[1:3]])
        if args[0]=='f':
            need(len(args)==4,'Triangulate the OBJ before export')
            for corner in args[1:]:
                v,t=map(int,corner.split('/')[:2]);need(v and t,'OBJ needs UV indices')
                pair=(v-1 if v>0 else len(xyz)+v,t-1 if t>0 else len(tex)+t)
                if pair not in cache:
                    cache[pair]=len(rows);rows.append((xyz[pair[0]],tex[pair[1]]))
                index.append(cache[pair])
    return dict(vertices=[x for x,_ in rows],uvs=[y for _,y in rows],indices=index)

def mesh(spec,root):
    geo=spec.get('mesh')
    if geo is None:
        geo=dict(vertices=[[-1,-1],[1,-1],[1,1],[-1,1]],uvs=[[0,0],[1,0],[1,1],[0,1]],indices=[0,1,2,0,2,3])
    if isinstance(geo,str):
        f=local(root,geo)
        if f.suffix.lower()=='.obj':geo=obj(f)
        else:
            need(f.suffix.lower()=='.npz','Export triangles as OBJ or NPZ')
            with np.load(f,allow_pickle=False) as z:geo={k:z[k] for k in ('vertices','indices','uvs','normals') if k in z}
    v=np.asarray(geo['vertices'],dtype='f');uv=np.asarray(geo['uvs'],dtype='f')
    idx=np.asarray(geo['indices'])
    need(idx.dtype.kind in 'iu' and idx.size>0 and idx.size%3==0 and idx.min()>=0 and idx.max()<len(v),'Invalid triangle indices')
    idx=idx.reshape(-1,3)
    need(v.ndim==2 and 0<len(v)<=65535 and v.shape[1] in (2,3) and uv.shape==(len(v),2),'Static meshes require position + UV0 and <=65535 vertices')
    if v.shape[1]==2:v=np.c_[v[:,0]*3,3.25+v[:,1]*3,np.zeros(len(v))]
    if 'matrix' in spec:
        mat=np.asarray(spec['matrix'],float)
        need(mat.shape==(4,4) and np.allclose(mat[-1],[0,0,0,1]),'Use an affine 4×4 transform')
        v=v@mat[:3,:3].T+mat[:3,3]
    tri=v[idx]
    cross=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0])
    norm=np.zeros_like(v)
    for i in range(3):np.add.at(norm,idx[:,i],cross)
    mag=np.linalg.norm(norm,axis=1)
    need(np.all(mag>1e-10) and np.isfinite(v).all() and np.isfinite(uv).all(),'Degenerate, opposing or unreferenced vertices; clean source topology')
    return dict(vertices=v.astype('f'),normals=(norm/mag[:,None]).astype('f'),indices=idx.astype('u4'),uvs=uv)
