"""Inventory LRCI by contract, optionally exercise a bridge_lab pack one wrapper at a time."""
import argparse,json
from pathlib import Path
import xml.etree.ElementTree as ET
from shader_bridge import registry,resources,guard_output,need,canonical,PFH5Pack
import wh3_true_preview as gl
import lrci

def classify(stock,target,path,raw):
    try:
        program=lrci.resolve(stock,target,path)
        mat=gl.parse_material_xml(raw)
        need(canonical(mat['shader'])==path,'Template shader mismatch')
        lrci.bind(program,mat)
        return dict(status='candidate',program=program[0])
    except (ValueError,KeyError,TypeError,ET.ParseError,OSError) as e:
        return dict(status='blocked',reason=str(e))

def catalog():
    import l2_stock as ext
    stock=resources()
    rows={}
    for n,row in registry().items():
        try:
            path=canonical(row['path'])
            pg=ext.program(n)
            mat=gl.parse_material_xml(stock.read(row['default']['path']))
            need(canonical(mat['shader'])==path,'Template shader mismatch')
            notes=[]
            stride=0
            for i,(slot,dim) in pg['slots'].items():
                if slot=='xml_auto_array_parameters':
                    stride=pg['sizes'][i]
                    ext.material_buffer(pg,mat,stride,notes)
            if pg['kind']==ext.PFX:ext.program(n,'ALPHA_FULLRES_MBOIT_STEP1')
            rows[n]=dict(status='candidate',program=dict(shader=path,entry=pg['entry'],technique=pg['kind'],
                         parameter_bytes=stride,source=pg['key'],route=row['route'],dedicated=row['legacy'],
                         defaults=notes,calibrated=False))
        except (ValueError,KeyError,TypeError,ET.ParseError,OSError,RuntimeError) as e:
            rows[n]=dict(status='blocked',reason=str(e))
    return rows

def exercise(rows,ir,pack,out):
    from PIL import Image,ImageDraw
    manifest=json.loads((ir/'manifest.json').read_text('utf-8-sig'))
    times=manifest['meta']['preview_phases_sec']
    renderer=gl.WH3TrueRenderer(384,216)
    for em in manifest['rigid_emitters']+manifest.get('particle_emitters',[]):
        model=manifest['meshes'][em['mesh_id']] if 'mesh_id' in em else dict(material_id=em['custom_material_id'])
        spec=manifest['materials'][model['material_id']]
        name=spec['shader']
        if rows.get(name,{}).get('status')!='candidate':continue
        wrapper=em['wrapper_vfx_key']
        res,emitters=gl.load_vfx_scene_from_pack(str(pack),[wrapper])
        try:
            cache=gl.preload_wsmodels(renderer,res,emitters)
            need(len(emitters)==1 and len(cache)==1 and not res.omissions,
                 '; '.join(sorted(res.omissions)) or 'Expected one isolated wrapper')
            ws,entry=next(iter(cache.items()))
            report=entry['lrci']['report']
            need(canonical(ws)==canonical(model.get('wsmodel_pack_path',spec['pack_path'])) and
                report['material']==canonical(spec['pack_path']) and
                report['shader']==rows[name]['program']['shader'],'Unexpected binding')
            cams=gl.compute_camera_pair('auto',emitters,cache,times)
            sheet=Image.new('RGB',(384*len(times),432))
            for j,cam in enumerate(cams):
                for i,t in enumerate(times):
                    pixels,_=renderer.render_frame(t,*cam,emitters,res,cache)
                    sheet.paste(Image.fromarray(pixels),(384*i,216*j))
            need(not res.omissions and report['visible_draws']>0,
                 '; '.join(sorted(res.omissions)) or 'No positive HDR output at sampled times')
            ImageDraw.Draw(sheet).text((8,6),name,fill='white')
            sheet.save(out/(name+'.png'))
            rows[name].update(status='rendered',wrapper=wrapper,report=report)
            print(name,report['visible_draws'],'/',report['draws'],report['peak'])
        except (KeyError,ValueError,RuntimeError) as e:
            print(name,'BLOCKED:',e)
            rows[name].update(status='sample_failed',reason=str(e))
        finally:
            res.vanilla.close()

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--ir',type=Path)
    parser.add_argument('--pack',type=Path)
    parser.add_argument('--studio',action='store_true',help='Isolated stock fixtures including dedicated profiles; requires full bridge_lab sandbox')
    parser.add_argument('--only',nargs='+',choices=registry(),help='Select studio samples')
    args=parser.parse_args()
    if args.studio and not args.pack:parser.error('--studio requires --ir and --pack')
    if args.only and not args.studio:parser.error('--only requires --studio')
    if bool(args.ir)!=bool(args.pack):parser.error('Use --ir and --pack together')
    out=guard_output(args.out)
    out.mkdir(exist_ok=False,parents=True)
    rows=catalog()
    if args.studio:
        from l2_studio import exercise_studio
        exercise_studio(rows,args.ir,args.pack,out,args.only)
    elif args.pack:exercise(rows,args.ir,args.pack,out)
    # Keep stock sample counts separate. Multi-emitter authored IR is checked in
    # preview_ir, not exercise(), which requires a single isolated stock emitter.
    import authored_programs as ap
    installed={name:ap.capability(name) for name in ap.PROGRAMS}
    from collections import Counter
    counts=Counter(r['status'] for r in rows.values())
    print(counts)
    (out/'coverage.json').write_text(json.dumps(dict(counts=counts,rows=rows,authored=installed),indent=2,ensure_ascii=False),'utf8')
