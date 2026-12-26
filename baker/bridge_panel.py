"""Generate the local authoring panel. Its JSON downloads are inputs, not publish operations."""
from pathlib import Path
import argparse,json
from bridge_lab import create
from bridge_index import layout
from shader_bridge import local_defaults,resolve,registry,guard_output,resources,canonical,PFH5Pack
from lrci_scan import catalog,classify
from workflow_shaders import info,template
def generate(out,private,samples=None):
    root=Path(__file__).resolve().parent
    rows={}
    caps=catalog()
    fixtures=json.loads((root/'l2_preview_inputs.json').read_text('utf8'))
    for idx,(name,row) in enumerate(registry().items()):
        if row['legacy']:
            s=template(name,'vfx/sb/dedicated/'+name+'.xml.material')
            rows[name]=dict(route=row['route'],count=len(row['candidates']),use=row['wrappers'],params={},slots={},
                path=s.get('stock_material',row['path']),missing=[],typed=info(name),spec=s,lrci=caps[name])
            continue
        ir=create([name],f'sb_{idx:03d}_'+name[:22],{})
        rows[name]=dict(route=row['route'],count=len(row['candidates']),use=row['wrappers'],ir=ir,fixture=fixtures.get(name),lrci=caps[name],**local_defaults(row))
    import authored_programs as ap
    for name,(material,label,usage) in ap.PROGRAMS.items():
        spec=template(name,'vfx/authored/'+name+'/main.xml.material')
        _,x,assets=resolve(spec)
        params,slots=layout(x)
        # These PS do not consume the generic vertex-anim donor's glow/fade parameters.
        rows[name]=dict(route='private',count=1,use=0,params={},slots={k:v for k,v in slots.items() if name in ap.SUITE or name in ap.EXTERNAL or k=='t_xml_Texture_A'},
            path=material,missing=[],lrci=ap.capability(name),label=label,usage=usage,
            example=[spec['shader_bundle'],str(sum(k.endswith('.hlsl_compiled') for k in assets)),x.findtext('shader'),name],spec=spec)
    if private:
        m=json.loads((private/'manifest.json').read_text('utf-8-sig'))
        for key,spec in m['materials'].items():
            if spec.get('bridge')!='private':continue
            _,x,assets=resolve(spec,private)
            p,t=layout(x)
            if ap.builtin(spec):continue
            donor=PFH5Pack(private/spec['shader_bundle'])
            cap=classify(resources(),donor,canonical(x.findtext('shader')),donor.read(spec['stock_material']))
            rows[spec['shader']]=dict(route='private',count=1,use=0,params=p,slots=t,missing=[],path=spec['stock_material'],
                lrci=cap,
                example=[spec['shader_bundle'],str(sum(k.endswith('.hlsl_compiled') for k in assets)),x.findtext('shader'),key],spec=spec)
    if samples:
        import base64
        index=json.loads((samples/'coverage.json').read_text('utf8'))['rows']
        for name in registry():
            rec=index.get(name)
            if not rec or rec['status']!='rendered':continue
            report=rec['report']
            if canonical(report['shader'])!=canonical(registry()[name]['path']) or report['private']:
                raise ValueError('Wrong sample: '+name)
            if (report.get('adjustments') or {})!=(rows[name].get('fixture') or {}):
                raise ValueError('Different demonstration settings: '+name)
            image=(samples/(name+'.png')).read_bytes()
            if not image.startswith(b'\x89PNG\r\n\x1a\n') or int.from_bytes(image[16:20],'big')!=1024 or int.from_bytes(image[20:24],'big')!=288:
                raise ValueError('Invalid preview sheet: '+name)
            rows[name]['sample']=dict(png=base64.b64encode(image).decode('ascii'),report=report)
    html=(root/'bridge_panel.html').read_text('utf-8-sig')
    payload=json.dumps(rows,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')
    output=guard_output(out)
    with output.open('x',encoding='utf8') as f:f.write(html.replace('/*PROFILES*/{}',payload))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--private-ir',type=Path)
    p.add_argument('--samples',type=Path)
    a=p.parse_args();generate(a.out,a.private_ir,a.samples)
