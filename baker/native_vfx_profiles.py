"""Native material templates: only the parameter and slot layouts in audited SM5 profiles.
No generated HLSL, shader manifest changes, or loose game files.
"""
from functools import lru_cache
import math
import xml.etree.ElementTree as ET
from vanilla_index import VanillaIndex,game_packs

MESH="wh_vfx_mesh"
FLOW="fx_animated_uvs_custom"
DISSOLVE="wh3_vfx_rigid_emissive_dissolve"
TEMPLATES={
    MESH:"materials/vfx/wh2_vfx_lightning.xml.material",
    FLOW:"vfx/materials/fx_tze_fire_battle.xml.material",
    DISSOLVE:"vfx/materials/wh3_dlc25_dissolve_pebble.xml.material",
}
SHADERS={"shaders/"+k+".xml.shader":k for k in TEMPLATES}
AUTO="t_xml_emissiveness_mask_1024_only"
PARAMS={
    MESH:("colour_distortion_switch colour_overlay_strength depth_fade_switch glow_strength normal_fade_in_out normal_fade_power pixel_depth_fade scrolling_brightness scrolling_brightness2 scrolling_brightness3 total_alpha_strength vertex_alpha_contrast vertex_colour vfx_mesh_alpha",
          "colour_overlay_pan colour_overlay_tile global_mask_pan global_mask_tiling scrolling_colour_scroll scrolling_colour_scroll2 scrolling_colour_scroll3 scrolling_colour_tiling scrolling_colour_tiling2 scrolling_colour_tiling3",
          "glow_colour","Texture_A_channels Texture_B_Channels Texture_C_Channels"),
    FLOW:("detail_distortion detail_emission emissive particle_vfx_func_depth_fade_scale_strength particle_vfx_func_depth_fade_soft_factor tex_power",
          "alpha_direction_1 alpha_direction_2 alpha_scale_1 alpha_scale_2 detail_direction detail_scale main_tex_direction_1 main_tex_direction_2 main_tex_scale_1 main_tex_scale_2","",""),
    DISSOLVE:("edge_emissive_intensity emissive_a_brightness emissive_b_brightness emissive_intensity manual_dither_wangle threshold_source threshold_value",
              "disintegrate_1_direction disintegrate_1_tiling disintegrate_mask_direction disintegrate_mask_tiling emissive_a_direction emissive_a_tiling emissive_b_direction emissive_b_tiling global_mask_pan global_mask_tiling",
              "diffuse_tint edge_emissive_colour emissive_tint","emissive_a_channels emissive_b_channels")
}
TYPES={k:{n:"float"+suffix for names,suffix in zip(groups,("","2","3","4")) for n in names.split()} for k,groups in PARAMS.items()}
FOG="particle_vfx_func_fog_enable"
TYPES[FLOW][FOG]="bool"
SLOTS={k:tuple("t_xml_"+s for s in names.split()) for k,names in {
    MESH:"Texture_A Texture_B Texture_C colour_overlay distortion_texture global_mask",
    FLOW:"alpha_1 alpha_2 detail_tex emissiveness_mask_1024_only global_opacity main_tex_diffuse_1 main_tex_diffuse_2",
    DISSOLVE:"base_colour disintegrate_1_texture disintegrate_mask_texture dither emissive_a emissive_b emissive_mask global_mask material_map normal"
}.items()}

def canonical(s):
    return s.strip().replace("\\","/").lower()

def check_path(s,ext):
    if not isinstance(s,str) or not canonical(s).endswith(ext) or any(x in ("",".","..") for x in canonical(s).split("/")) or ":" in s:
        raise ValueError("Invalid pack path: "+str(s))

@lru_cache(maxsize=32)
def stock(path):
    check_path(path,".xml.material")
    db=VanillaIndex(game_packs())
    try:
        raw=db.read(path)
        if not raw:raise ValueError("Stock material not found: "+path)
        return raw
    finally:db.close()

def convert(kind,value,from_xml=False):
    if kind=="bool":
        if from_xml and value in ("true","false"):return value=="true"
        if isinstance(value,bool):return value
        raise ValueError("Expected bool")
    width=1 if kind=="float" else int(kind[-1])
    parts=value.split(",") if from_xml else ([value] if width==1 else value)
    if not isinstance(parts,(list,tuple)) or len(parts)!=width:raise ValueError("Expected "+kind)
    if not from_xml and any(type(x) not in (float,int) for x in parts):raise ValueError("Expected numeric "+kind)
    vals=[float(x) for x in parts]
    if not all(math.isfinite(x) and abs(x)<=3.4028234e38 for x in vals):raise ValueError("Non-finite parameter")
    return vals[0] if width==1 else vals

def check(root,shader):
    got=canonical(root.findtext("shader",""))
    if SHADERS.get(got)!=shader:raise ValueError(f"Material shader mismatch: expected {shader}, got {got}")
    textures=root.findall("textures/texture")
    params=root.findall("params/param")
    slots={t.findtext("slot") for t in textures}
    if slots!=set(SLOTS[shader]) or len(slots)!=len(textures):raise ValueError(shader+": unsupported slot layout")
    if {p.findtext("name"):p.findtext("type") for p in params}!=TYPES[shader] or len(params)!=len(TYPES[shader]):
        raise ValueError(shader+": unsupported native parameter layout")
    for t in textures:
        check_path(t.findtext("source",""),".dds")
        if (t.find("slot").get("auto_array")=="1")!=(t.findtext("slot")==AUTO):
            raise ValueError("Incorrect texture array declaration: "+t.findtext("slot"))
    for p in params:
        val=convert(p.findtext("type"),p.findtext("value",""),True)
        if p.findtext("name")=="pixel_depth_fade" and val<=0:raise ValueError("pixel_depth_fade must be positive")
    return shader

def material(name,spec,paths):
    shader=spec['shader']
    extra=set(spec)-{"pack_path","shader","stock_material","texture_slots","parameters","sort_override"}
    if extra: raise ValueError("Unknown native profile fields; use parameters or texture_slots: "+str(sorted(extra)))
    check_path(spec["pack_path"],".xml.material")
    root=ET.fromstring(stock(spec.get("stock_material",TEMPLATES[shader])))
    check(root,shader)
    root.find('name').text=name+".xml"
    if "sort_override" in spec:
        sort=spec['sort_override']
        if type(sort)!=int or not 0<=sort<=255:raise ValueError("sort_override must be 0..255")
        root.find("sort_override").text=str(sort)
    overrides=spec.get("parameters",{})
    slots=spec.get("texture_slots",{})
    unknown=(set(overrides)-TYPES[shader].keys())|(set(slots)-set(SLOTS[shader]))
    if unknown:raise ValueError("Unknown parameter or slot: "+str(sorted(unknown)))
    for p in root.findall("params/param"):
        k=p.findtext("name")
        if k not in overrides:continue
        try: val=convert(TYPES[shader][k],overrides[k])
        except (ValueError,TypeError) as exc:raise ValueError(k+": "+str(exc)) from exc
        p.find("value").text=",".join(format(x,".9g") for x in val) if isinstance(val,list) else str(val).lower()
    for t in root.findall("textures/texture"):
        k=t.findtext("slot")
        if k not in slots:continue
        key=slots[k]
        if key in paths:
            if k==AUTO:raise ValueError("Keep the original auto_array mask; new array entries require a separate format audit")
            src=paths[key]
        else:
            check_path(key,'.dds')
            if k==AUTO and canonical(key)!=canonical(t.findtext('source')):raise ValueError("Keep the native array slot")
            src=key
        t.find("source").text=src.replace("\\","/")
    check(root,shader)
    return ET.tostring(root,encoding="utf-8")

def validate_particle(spec,materials):
    mat=materials.get(spec["custom_material_id"],{})
    if "bridge" in mat:
        import shader_bridge
        shader_bridge.validate_particle(spec,mat)
    else:
        if mat.get("shader")!=FLOW:raise ValueError("custom_material_id requires fx_animated_uvs_custom")
        if spec.get("render_pass")!="FULLRES_DEFERRED_ALPHA":raise ValueError("Native particle profile requires FULLRES_DEFERRED_ALPHA")
    conflicts=set(spec)&{"texture_id","flipbook_grid","flipbook_fps","overlay_colour","pre_multiplied_alpha","emissive","additive_blend_mul","enable_simple_lighting","soft_factor","template_emitter","omit_ps_lighting"}
    if mat.get('bridge')=='vanilla' and spec.get('render_pass')=='FULLRES_DEFERRED_ALPHA' and 'flipbook_grid' in spec:
        import math
        grid=spec['flipbook_grid']; fps=spec.get('flipbook_fps',24)
        if not (isinstance(grid,list) and len(grid)==2 and all(type(i)==int and 1<=i<=256 for i in grid)
                and type(fps) in (int,float) and math.isfinite(fps) and fps>0):
            raise ValueError('Invalid custom particle atlas grid or fps')
        conflicts-=set(('flipbook_grid','flipbook_fps'))
    if conflicts:raise ValueError("Custom shader replaces ps_texture/lighting: "+str(sorted(conflicts)))
    if spec.get("velocity_stretch_mul",0):raise ValueError("Use unstretched vs_translation for this profile")

def bind_particle(q,mat_path):
    m=q.find("modifier[@fragment='ps_texture']")
    if m is None:raise ValueError("Native custom particle requires the audited billboard donor")
    m.clear()
    m.set("fragment","ps_custom_shader")
    ET.SubElement(m,"property",name="material",type="file",path=mat_path.replace("/","\\"))
    for mod in list(q.findall("modifier")):
        if mod.get("fragment") in ("ps_lighting","vs_cell_texture","vs_animated_texture"):q.remove(mod)
