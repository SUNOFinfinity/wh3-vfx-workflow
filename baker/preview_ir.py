"""Stage-1 Sandbox L1+L2 Preview Runner for WH3 Route-A VFX IR (v1.0).

Decouples VFX authoring & visual sign-off from target MOD .pack baking:
  - NEVER touches or modifies any production/target MOD .pack!
  - Runs L1-A (spec_validator --ir)
  - Compiles IR through the exact production binary compilers (DDS/RMV2/Material/VFX-XML)
    into a tiny lightweight standalone sandbox PFH5 pack (<10MB)
  - Runs L1-B (spec_validator --pack) to prove RMV2 pivot==(0,0,0), BC7 zero-leak border,
    3-tier quality sync, and 100% asset closure
  - Runs L2 (wh3_true_preview.py) directly from that compiled binary pack and MANDATORILY
    produces:
      * <effect_id>_l2_preview.mp4  (L1+L2 verified WH3-shader + Bloom/Tonemap video!)
      * <effect_id>_l2_sheet.png    (Tactical + Ground Close-Up 6-phase sheet)
      * <effect_id>_l2_diag.png     (Step1 Shader+Blend vs Step2A Bloom vs Step2B Reinhard)
      * <effect_id>_l2_telemetry.json & <effect_id>_preview_signoff.json

Once the user inspects the L1+L2 video and approves it, hand the exact same IR directory
to Stage-2 (`bake_from_ir.py` / `wh3-vfx-bake-pack`) to bake into the target MOD .pack.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from environment_presets import NAMES as ENV_NAMES
from baker_config import PYTHON_EXE

from bake_from_ir import (
    _compile_emitters_and_wrappers,
    _compile_materials,
    _compile_meshes,
    _compile_textures,
)
from db_compiler import build_particle_effects_table, registration_keys
from pfh5 import write_standalone_pfh5
from spec_validator import validate_ir, validate_pack


def main():
    if '--native' in sys.argv[1:]:
        from native_ir import command
        return command('preview')
    ap = argparse.ArgumentParser(description="Stage-1 WH3 Route-A IR -> L1+L2 Verified Preview Video (Zero MOD Pack Modification)")
    ap.add_argument("--ir", required=True, help="IR directory containing manifest.json")
    ap.add_argument("--out-dir", help="Output directory for L1 reports, L2 images, and L2 MP4 video")
    ap.add_argument("--env", default="daylight", choices=ENV_NAMES, help="WH3 environment preset")
    ap.add_argument("--cam-mode", default="auto", choices=["auto", "beam", "ground", "close"], help="Camera framing preset")
    ap.add_argument("--supersample", type=int, choices=[1, 2], default=1, help="Internal SSAA factor (2 = TAA-like anti-aliasing)")
    ap.add_argument("--fps", default="auto", help="Preview FPS or auto (prefer 60 for projected ground / continuous tracks)")
    ap.add_argument("--width", type=int, default=640, help="Per-view width (video outputs 2*width side-by-side)")
    ap.add_argument("--height", type=int, default=360, help="Per-view height")
    ap.add_argument("--compare-env", choices=ENV_NAMES, nargs="+", help="Render additional sheets from the same sandbox, pose, camera and slope")
    ap.add_argument("--host-pack",help="Read-only host CSC baseline, used only if host_csc is declared")
    ap.add_argument("--keep-sandbox-pack", action="store_true", help="Keep lightweight _sandbox_preview.pack on disk")
    ap.add_argument("--l3-sandbox", action="store_true", help="Export dedicated standalone L3 sandbox pack + Terry/AssetEditor launch guide (zero MOD pack modification)")
    ap.add_argument("--l3-test-wrapper", help="Optional vanilla/test wrapper vfx_key alias to inject ONLY inside the standalone L3 sandbox pack (e.g. wh2_dlc12_abilities_burning_alignment)")
    ap.add_argument("--export-loose", action="store_true", help="With --l3-sandbox, also export loose compiled vfx/ and db/ files for direct Assembly Kit / Terry loading")
    ap.add_argument("--l3-only", action="store_true", help="Build & L1-verify the standalone L3 sandbox pack only (skip re-rendering L2 MP4 video)")
    ap.add_argument("--slope-deg",type=float, default=0.)
    ap.add_argument("--bridge-only", action="store_true", help="Bridge IR only: retain isolated PFH5 and audit it without generating an empty preview or L3 bundle")
    args = ap.parse_args()
    skip_video=args.l3_only or args.bridge_only
    if args.bridge_only:
        if args.l3_only or args.l3_sandbox or args.l3_test_wrapper or args.export_loose or args.compare_env:
            ap.error("--bridge-only is a separate binary-only audit, not L2/L3")
        args.keep_sandbox_pack=True
    if not -35<=args.slope_deg<=35:ap.error("--slope-deg range: -35..35")

    # 1. Gate L1-A: IR Preflight Validation
    print("[Stage-1 / L1-A] Running preflight spec validation on IR...")
    ir_rep = validate_ir(args.ir)
    ir_rep.print_summary()
    if not ir_rep.passed:
        print("[ABORT] IR failed L1-A validation. Fix errors above before rendering L2 preview.")
        sys.exit(1)

    with open(os.path.join(args.ir, "manifest.json"), "r", encoding="utf-8") as f:
        manifest = json.load(f)

    from host_checks import check_hosts
    host_evidence=check_hosts(manifest,args.host_pack)
    eff_id = manifest["meta"]["effect_id"]
    out_dir = args.out_dir or os.path.join(os.path.dirname(os.path.abspath(args.ir)), f"preview_{eff_id}")
    from pfh5 import guard_output
    guard_output(out_dir)
    staging_dir = os.path.join(out_dir, "_staging")
    os.makedirs(staging_dir, exist_ok=True)

    ir_rep_path = os.path.join(out_dir, f"{eff_id}_l1_ir_report.json")
    with open(ir_rep_path, "w", encoding="utf-8") as f:
        json.dump(ir_rep.to_dict(), f, indent=2, ensure_ascii=False)

    # 2. Exact Production Binary Compilation into Lightweight Standalone Sandbox Pack
    print("[Stage-1 / Sandbox Compile] Compiling DDS/RMV2/Material/VFX-XML into standalone sandbox pack...")
    pack_assets, tex_vpaths = _compile_textures(args.ir, manifest, staging_dir)
    import shader_bridge
    from workflow_shaders import bindings
    material_routes=bindings(manifest)
    bridge_profiles=shader_bridge.describe(manifest)
    if args.bridge_only and not bridge_profiles:ap.error("--bridge-only requires bridge materials")
    mat_assets, mat_vpaths = _compile_materials(manifest, tex_vpaths,args.ir)
    if bridge_profiles:
        shader_bridge.check_paths(pack_assets,mat_assets)
    pack_assets.update(mat_assets)
    mesh_assets, mesh_wsmodels = _compile_meshes(args.ir, manifest, mat_vpaths)
    pack_assets.update(mesh_assets)
    vfx_assets, lib_keys, wrapper_keys = _compile_emitters_and_wrappers(manifest, tex_vpaths, mesh_wsmodels,args.ir)
    pack_assets.update(vfx_assets)
    db_slice = f"db\\particle_effects_tables\\{manifest['meta']['prefix']}_{eff_id}"
    pack_assets[db_slice] = build_particle_effects_table(registration_keys(manifest,lib_keys))

    # Optional L3 test-wrapper alias (injected ONLY into the isolated standalone sandbox pack!)
    l3_alias_key = (args.l3_test_wrapper or "").strip()
    if l3_alias_key and wrapper_keys:
        primary_wpath = f"vfx\\{wrapper_keys[0]}.xml"
        if primary_wpath in pack_assets:
            pack_assets[f"vfx\\{l3_alias_key}.xml"] = pack_assets[primary_wpath]
            if l3_alias_key not in wrapper_keys:
                wrapper_keys = list(wrapper_keys) + [l3_alias_key]

    sandbox_pack = os.path.join(out_dir, f"{eff_id}_sandbox_preview.pack")
    pfh_stats = write_standalone_pfh5(sandbox_pack, pack_assets)
    print(f"[Stage-1 / Sandbox PFH5] Built lightweight sandbox pack ({pfh_stats['pack_bytes'] / 1024:.1f} KB, {pfh_stats['total_entries']} entries)")

    # 3. Gate L1-B: Binary Pack Readback Audit
    print("[Stage-1 / L1-B] Auditing compiled sandbox pack binaries (RMV2 pivot=0, BC7 zero-border, XML closure)...")
    bridge_records={}
    if bridge_profiles:
        from pfh5 import PFH5Pack
        bridge_records=shader_bridge.stage(manifest,args.ir,tex_vpaths,PFH5Pack(sandbox_pack))
    pk_rep = validate_pack(sandbox_pack, wrapper_keys, check_dds_borders=True, bridge_records=bridge_records)
    pk_rep.print_summary()
    pk_rep_path = os.path.join(out_dir, f"{eff_id}_l1_pack_report.json")
    with open(pk_rep_path, "w", encoding="utf-8") as f:
        json.dump(pk_rep.to_dict(), f, indent=2, ensure_ascii=False)
    if not pk_rep.passed:
        print("[ABORT] Compiled sandbox pack failed L1-B binary validation!")
        sys.exit(1)

    # 3b. Optional Dedicated L3 Standalone Sandbox Bundle (Zero Modification to Production MOD .pack!)
    l3_artifacts = {}
    if args.l3_sandbox or args.l3_only:
        import shutil
        l3_dir = os.path.join(out_dir, "l3_sandbox")
        os.makedirs(l3_dir, exist_ok=True)
        l3_pack = os.path.join(l3_dir, f"{eff_id}_l3_sandbox.pack")
        shutil.copy2(sandbox_pack, l3_pack)
        l3_artifacts["l3_sandbox_pack"] = os.path.abspath(l3_pack)

        if args.export_loose:
            loose_root = os.path.join(l3_dir, "loose")
            for rel_p, blob in pack_assets.items():
                dst = os.path.join(loose_root, rel_p.replace("/", os.sep).replace("\\", os.sep))
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                with open(dst, "wb") as lf:
                    lf.write(blob)
            l3_artifacts["l3_loose_dir"] = os.path.abspath(loose_root)

        guide_path = os.path.join(l3_dir, f"{eff_id}_l3_launch_guide.txt")
        w_list = "\n".join(f"  - vfx\\{wk}.xml" for wk in wrapper_keys)
        guide_txt = (
            f"=== WH3 L3 Standalone Sandbox Verification Guide ({eff_id}) ===\n"
            f"Sandbox Pack ({pfh_stats['pack_bytes'] / 1024:.1f} KB, {pfh_stats['total_entries']} entries):\n"
            f"  {os.path.abspath(l3_pack)}\n\n"
            f"Wrappers inside sandbox pack:\n{w_list}\n\n"
            f"Option A (Recommended - AssetEditor.CN -> Terry Real Engine Preview):\n"
            f"  1. Open your installed AssetEditor\n"
            f"  2. Open the sandbox pack above (zero impact on your main MOD .pack!)\n"
            f"  3. Open vfx\\{wrapper_keys[0]}.xml and launch Terry Preview\n\n"
            f"Option B (Standalone Custom Battle Test):\n"
            f"  - Temporarily load ONLY this small sandbox .pack in your Mod Manager"
            + (f" (overrides test wrapper: {l3_alias_key})" if l3_alias_key else "")
            + ", test in Custom Battle, then uncheck/delete when done.\n"
            + (f"\nOption C (Loose Files for Assembly Kit working_data):\n  {os.path.abspath(l3_artifacts['l3_loose_dir'])}\n" if "l3_loose_dir" in l3_artifacts else "")
            + "\nSafety: Production MOD .pack untouched; game data/ untouched; no auto-launch.\n"
        )
        with open(guide_path, "w", encoding="utf-8") as gf:
            gf.write(guide_txt)
        l3_artifacts["l3_launch_guide_txt"] = os.path.abspath(guide_path)
        print(f"[Stage-1 / L3 Sandbox] Ready -> {l3_pack} ({pfh_stats['pack_bytes'] / 1024:.1f} KB)")

    # 4. Gate L2: Pack-driven WH3 GPU Preview + MANDATORY MP4 Video
    import l2_review
    sampling=None
    if not skip_video:
        import l2_timing
        sampling=l2_timing.assess(sandbox_pack, wrapper_keys, float(manifest["meta"]["duration_sec"]), args.fps, manifest)
        args.fps=sampling["selected"]
    capture = l2_review.recipe(manifest, args)
    comparisons, omissions, rendered = {}, [], {}
    if not skip_video:
        print("[Stage-1 / L2] Rendering from sandbox pack...")
        rendered, comparisons, omissions = l2_review.render(sandbox_pack, wrapper_keys, out_dir, eff_id, capture)

        omissions.extend(sampling["stability"]["issues"])
    if not args.keep_sandbox_pack and os.path.isfile(sandbox_pack):
        try:
            os.remove(sandbox_pack)
        except OSError:
            pass

    artifacts = {
        "l1_ir_report_json": os.path.abspath(ir_rep_path),
        "l1_pack_report_json": os.path.abspath(pk_rep_path),
    }
    telemetry = {} if skip_video else l2_review.read(rendered["telemetry_json"])
    if bridge_profiles and not skip_video:
        evidence=[telemetry.get("lrci",{})]
        for env,path in comparisons.items():
            if env!=args.env:
                evidence.append(l2_review.read(os.path.splitext(path)[0]+".json").get("lrci",{}))
        for mid,row in bridge_profiles.items():
            spec=manifest["materials"][mid]
            expected={shader_bridge.canonical(m["wsmodel_pack_path"]) for m in manifest["meshes"].values()
                      if m["material_id"]==mid}
            if any(e.get('custom_material_id')==mid for e in manifest.get('particle_emitters',[])):
                expected.add(shader_bridge.canonical(spec['pack_path']))
            def matched(scene):
                return {shader_bridge.canonical(ws) for ws,item in scene.items()
                        if item["material"]==shader_bridge.canonical(spec["pack_path"])
                        and item["shader"].rsplit("/",1)[-1]==row["shader"]+".xml.shader"
                        and item["private"]==(row["bridge"]=="private") and item["visible_draws"]>0}
            if expected and all(expected<=matched(scene) for scene in evidence):
                row["l2"]="RENDERED_UNCALIBRATED"
            else:
                row["l2"]="UNRESOLVED"
                if not any(row["shader"]+".xml.shader" in msg for msg in omissions):
                    omissions.append(f"No complete L2 evidence: {mid} ({row['shader']})")
    for mid,row in bridge_profiles.items():
        material_routes[mid]["l2"]=row["l2"]
    artifacts.update(rendered)
    artifacts.update(l3_artifacts)
    staged_only=bool(bridge_profiles or telemetry.get('lrci'))
    for row in material_routes.values():
        if row['shader']=='wh3_rigid_baked_fluid_simulation':
            staged_only=True
            reports=[e for e in telemetry.get('lrci',{}).values()
                     if e['material']==shader_bridge.canonical(row['material']) and e['visible_draws']]
            row['l2']='RENDERED_UNCALIBRATED' if reports else 'NOT_SEEN'
    profiles = telemetry.get("native_profiles", [])
    if profiles:
        print("[L2] Native shader variants require in-engine calibration:", ", ".join(profiles))
    signoff = {
        "native_profiles": profiles,
        "material_routes":material_routes,
        "shader_bridge": bridge_profiles,
        "lrci":telemetry.get("lrci",{}),
        "needs_game_calibration": None if args.l3_only else bool(profiles or staged_only),
        "effect_id": eff_id,
        "l2_recipe": None if skip_video else capture,
        "temporal_sampling": sampling,
        "sandbox_pack": os.path.abspath(sandbox_pack) if args.keep_sandbox_pack else None,
        "ir_dir": os.path.abspath(args.ir),
        "verified_host_scenes":host_evidence,
        "archetype": manifest["archetype"],
        "wrappers": wrapper_keys,
        "env_preset": args.env, "comparison_sheets":comparisons, "slope_deg":args.slope_deg,
        "camera":args.cam_mode,"width":args.width,"height":args.height,"supersample":args.supersample,
        "l1_ir_status": "PASS",
        "l1_pack_status": "PASS",
        "l2_preview_status": "SKIPPED_BRIDGE_ONLY" if args.bridge_only else "SKIPPED_L3_ONLY" if args.l3_only else ("PARTIAL" if omissions else "RENDERED_UNCALIBRATED" if staged_only else "PASS"),
        "omissions":omissions,
        "l3_sandbox_ready": bool(l3_artifacts),
        "artifacts": artifacts,
        "target_mod_pack_modified": False,
        "next_step": ("Sandbox only. Review per-material L2 evidence, resolve omissions and calibrate in engine." if staged_only else ("Not eligible for strict replay; fix omissions or preview again with --keep-sandbox-pack."
                      if omissions or args.l3_only or not args.keep_sandbox_pack or sampling["undersampled"] else
                      "Review all outputs. Only after approval, bake with --review-signoff and a separate empty work directory.")),
    }
    if bridge_profiles:
        import authored_programs as ap
        if (signoff["l2_preview_status"]=="RENDERED_UNCALIBRATED" and signoff["sandbox_pack"]
                and not sampling["undersampled"] and not l3_alias_key
                and all(ap.builtin(manifest["materials"][mid]) for mid in bridge_profiles)):
            signoff["next_step"]=("Inspect L2 footage; iterate offline. After approval, replay with "
                "--authored-candidate into a NEW *.l3_candidate.pack for a single combined final L3. Not release.")
    if profiles and not bridge_profiles:
        signoff["next_step"] = "Review these native routes in engine before production use. " + signoff["next_step"]
    signoff_path = os.path.join(out_dir, f"{eff_id}_preview_signoff.json")
    with open(signoff_path, "w", encoding="utf-8") as f:
        json.dump(signoff, f, indent=2, ensure_ascii=False)

    if bridge_profiles:
        print(f"[Bridge] {len(bridge_profiles)} sandbox-only materials. No release or L2 signoff.")
    print("\n=== STAGE-1 PREVIEW COMPLETE (ZERO MOD PACK MODIFIED) ===")
    if not skip_video:
        print(f"  L2 Preview Video : {rendered['video_mp4']}")
        print(f"  L2 QA Sheet      : {rendered['qa_sheet_png']}")
        print(f"  L2 Diag Strip    : {rendered['diagnostic_strip_png']}")
    if "l3_sandbox_pack" in l3_artifacts:
        print(f"  L3 Sandbox Pack  : {l3_artifacts['l3_sandbox_pack']}")
        print(f"  L3 Launch Guide  : {l3_artifacts['l3_launch_guide_txt']}")
    if "l3_loose_dir" in l3_artifacts:
        print(f"  L3 Loose Dir     : {l3_artifacts['l3_loose_dir']}")
    print(f"  Signoff Summary  : {signoff_path}")


if __name__ == "__main__":
    main()
