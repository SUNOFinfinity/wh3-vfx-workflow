"""Single L2 recipe for sandbox and candidate. No pack writes in this module."""
import json
import subprocess
from pathlib import Path
from baker_config import FFMPEG_PATH, PYTHON_EXE
from environment_presets import NAMES
from PIL import Image, ImageChops

RENDERER = Path(__file__).with_name('wh3_true_preview.py')


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def recipe(manifest, args):
    meta = manifest["meta"]
    duration = float(meta["duration_sec"])
    times = meta.get("preview_phases_sec") or [round(duration*f, 2) for f in (.06,.22,.4,.58,.78,.94)]
    return dict(env=args.env, cam_mode=args.cam_mode, width=args.width, height=args.height,
                slope_deg=args.slope_deg, supersample=args.supersample, fps=getattr(args,"fps",30),
                duration=duration, times=times, diag_time=times[len(times)//2],
                sample_box=any(w.get("terrain_attach") for w in manifest["host_binding"]["wrappers"]),
                framing=meta.get("preview_framing_m") if args.cam_mode=="auto" else None,
                compare_env=list(dict.fromkeys(getattr(args,"compare_env",None) or [])))


def outputs(folder, eid, movie=True):
    root=Path(folder).resolve()
    names=dict(qa_sheet_png="sheet.png", diagnostic_strip_png="diag.png", telemetry_json="telemetry.json")
    if movie:
        names["video_mp4"]="preview.mp4"
    return {k:str(root/f"{eid}_l2_{name}") for k,name in names.items()}


def ground_outputs(folder, eid):
    return {f"ground_{angle}_{ext}": str(Path(folder).resolve()/f"{eid}_ground_{angle}.{ext}")
            for angle in (0, 12) for ext in ("png", "json")}


def render(pack, wrappers, folder, eid, spec, movie=True):
    a=outputs(folder,eid,movie)
    common=[PYTHON_EXE, str(RENDERER), "--pack", str(pack), "--wrappers", ",".join(wrappers),
            "--times", ",".join(map(str,spec["times"]))]
    for key in ("width","height","cam_mode","slope_deg","diag_time","supersample"):
        common.extend(["--"+key.replace("_","-"),str(spec[key])])
    if spec["sample_box"]:
        common.append("--sample-spawn-box")
    if spec["framing"] is not None:
        common.extend(["--framing-m",*map(str,spec["framing"])])
    primary=["--diagnostic-strip",a["diagnostic_strip_png"]]
    if movie:
        primary.extend(["--video",a["video_mp4"],"--video-duration",str(spec["duration"]),
                        "--video-fps",str(spec["fps"])])
    comparisons={}
    omissions=[]
    for env in dict.fromkeys([spec["env"],*spec["compare_env"]]):
        main=env==spec["env"]
        sheet=Path(a["qa_sheet_png"]) if main else Path(folder).resolve()/f"{eid}_l2_{env}.png"
        tel=Path(a["telemetry_json"]) if main else sheet.with_suffix(".json")
        subprocess.run(common+["--env",env,"--out-sheet",str(sheet),"--telemetry-out",str(tel)]
                       +(primary if main else []),check=True)
        omissions.extend(("" if main else env+": ")+msg for msg in read(tel)["omissions"])
        if env in spec["compare_env"]:
            comparisons[env]=str(sheet)
    if read(a["telemetry_json"]).get("stability",{}).get("ground_decals"):
        a.update(ground_outputs(folder,eid))
        # Isolate the projected footprints from the fire and bloom that can hide defects.
        for angle in (0,12):
            ground=common.copy()
            ground[ground.index("--slope-deg")+1]=str(angle)
            sheet=a[f"ground_{angle}_png"]
            tel=a[f"ground_{angle}_json"]
            subprocess.run(ground+["--env",spec["env"],"--ground-only","--out-sheet",str(sheet),
                                   "--telemetry-out",str(tel)],check=True)
            omissions.extend(f"ground {angle}: "+msg for msg in read(tel)["omissions"])
    for path in a.values():
        if not Path(path).is_file():
            raise ValueError(f"Missing L2 output: {path}")
    return a, comparisons, omissions


def load_review(args, manifest, folder):
    """Upgrade a paired --preview-pack automatically; legacy calls stay distinct."""
    eid=manifest["meta"]["effect_id"]
    sidecar=args.review_signoff
    if not sidecar and args.preview_pack:
        auto=Path(args.preview_pack).with_name(eid+"_preview_signoff.json")
        if auto.exists() and "l2_recipe" in read(auto):
            sidecar=auto
    if not sidecar:
        return None
    doc=read(sidecar)
    authored=getattr(args,"authored_candidate",False)
    expected="RENDERED_UNCALIBRATED" if authored else "PASS"
    if authored:
        from authored_programs import require_draws
        if not doc.get("shader_bridge"):
            raise ValueError("Missing authored bridge review")
        require_draws(manifest,doc.get("lrci",{}))
    if (args.skip_l2 or any(doc[k]!="PASS" for k in ("l1_ir_status","l1_pack_status"))
            or doc["l2_preview_status"]!=expected or doc["omissions"]):
        raise ValueError("Strict review requires L1 and L2 PASS without omissions, no --skip-l2")
    if eid!=doc["effect_id"] or doc["archetype"]!=manifest["archetype"]:
        raise ValueError("Effect/IR identity differs from review")
    if not doc.get("l2_recipe") or not doc.get("sandbox_pack"):
        raise ValueError("Re-preview with --keep-sandbox-pack; a complete L2 recipe is required")
    ref=Path(doc["sandbox_pack"]).resolve(strict=True)
    if args.preview_pack and not ref.samefile(args.preview_pack):
        raise ValueError("Review references another sandbox")
    args.preview_pack=str(ref)
    if Path(args.pack).resolve()==ref or (Path(args.pack).exists() and ref.samefile(args.pack)):
        raise ValueError("Cannot publish into the reviewed sandbox")
    s=doc["l2_recipe"]
    timing=doc.get("temporal_sampling")
    if not timing or timing["undersampled"] or timing["selected"]!=s["fps"]:
        raise ValueError("Short rigid layers undersampled or unaudited. Preview with --fps auto or a suitable higher rate.")
    if s["env"] not in NAMES or set(s["compare_env"])-set(NAMES) or s["fps"]<=0:
        raise ValueError("Invalid environment or FPS in review")
    for key,field in (("env","env_preset"),("cam_mode","camera"),("width","width"),("height","height"),
                      ("slope_deg","slope_deg"),("supersample","supersample")):
        if s[key]!=doc[field]:
            raise ValueError("Conflicting review settings: "+key)
    for key in ("width","height","env","cam_mode","slope_deg","supersample","fps","compare_env"):
        setattr(args,key,s[key])
    if recipe(manifest,args)!=s or set(doc["comparison_sheets"])!=set(s["compare_env"]):
        raise ValueError("IR timing, framing or comparisons changed; review again")
    if Path(folder).exists() and any(Path(folder).iterdir()):
        raise ValueError("Use an empty --work-dir for candidate replay, separate from the review")
    for path in [*doc["artifacts"].values(),*doc["comparison_sheets"].values()]:
        Path(path).resolve(strict=True)
    args.render_video=True
    print("[Review] Replaying locked L2 settings:",s)
    return doc


def compare_image(ref, actual):
    with Image.open(ref) as left, Image.open(actual) as right:
        if left.size!=right.size:
            raise ValueError("Image dimensions changed: "+str(ref))
        delta=ImageChops.difference(left.convert("RGB"),right.convert("RGB"))
        if delta.getbbox():
            raise ValueError(f"Pixel mismatch in {ref}, bbox={delta.getbbox()}")
        return list(left.size)


def compare_movie(ref, actual, s):
    # Length and every decoded RGB frame must match. Do not compare MP4 container metadata.
    n=round(s["duration"]*s["fps"])
    size=2*s["width"]*s["height"]*3
    if n<=0 or size<=0:
        raise ValueError("Empty review movie")
    decoders=[]
    try:
        for path in (ref,actual):
            decoders.append(subprocess.Popen([FFMPEG_PATH,"-nostdin","-v","error","-xerror","-i",str(path),
                "-map","0:v:0","-fps_mode","passthrough","-f","rawvideo","-pix_fmt","rgb24","-"],stdout=subprocess.PIPE))
        for i in range(n):
            a,b=(p.stdout.read(size) for p in decoders)
            if len(a)!=size or len(b)!=size or a!=b:
                raise ValueError(f"Movie truncated or differs at frame {i}, t={i/s['fps']:.4f}s")
        for p in decoders:
            if p.stdout.read(1) or p.wait():
                raise ValueError("Unexpected movie length or decoder error")
        return n
    finally:
        for p in decoders:
            if p.poll() is None:
                p.kill()
            p.stdout.close()
            p.wait()


def compare(review, artifacts, comparisons, folder, asset_count):
    eid=review["effect_id"]
    path=Path(folder)/(eid+"_l2_parity.json")
    s=review["l2_recipe"]
    result=dict(effect_id=eid,status="FAIL",scope="sandbox vs staged candidate / L2 only",
                sandbox=review["sandbox_pack"],assets_equal=asset_count,recipe=s,pixel_equal={})
    try:
        ref=review["artifacts"]
        result["timing"]=review["temporal_sampling"]
        result["native_profiles"]=review.get("native_profiles",[])
        result["needs_game_calibration"]=bool(result["native_profiles"] or review.get("shader_bridge") or review.get("schema")=="wh3-native-vfx/1")
        if review.get("shader_bridge"):
            result["authored_candidate_only"]=True
            result["scope"]="L2 parity only; candidate for combined final L3, not release"
        def telemetry(a,b,env):
            x,y=read(a),read(b)
            if not (x.get("native_profiles",[])==y.get("native_profiles",[])==result["native_profiles"]):
                raise ValueError("Native profiles changed: "+env)
            if review.get("shader_bridge"):
                draws=x.get("lrci",{})
                if (not draws or draws!=y.get("lrci") or
                    any(v.get("visible_draws",0)<=0 or not v.get("authored") for v in draws.values()) or
                    (env==s["env"] and draws!=review.get("lrci"))):
                    raise ValueError("Missing or changed authored DX11 output: "+env)
            if x["omissions"] or y["omissions"] or not x["emitter_count"]:
                raise ValueError("Empty or incomplete L2: "+env)
            if x["wrappers"]!=review["wrappers"] or x["env_preset"]!=env or x["test_slope_degrees"]!=s["slope_deg"] or [p["t_sec"] for p in x["phases"]]!=s["times"]:
                raise ValueError("Review telemetry/recipe mismatch: "+env)
            for k in ("wrappers","env_preset","env_params","test_slope_degrees","emitter_count","stability",
                      "uploaded_textures","rmv2_pivots","vat_vertex_fetch","phases","capture"):
                if x[k]!=y[k]:
                    raise ValueError("L2 telemetry changed: "+env+" / "+k)
            return x["emitter_count"]
        result["emitters"]=telemetry(ref["telemetry_json"],artifacts["telemetry_json"],s["env"])
        for k in ("qa_sheet_png","diagnostic_strip_png"):
            result["pixel_equal"][k]=compare_image(ref[k],artifacts[k])
        for angle in (0,12):
            key=f"ground_{angle}_png"
            if key in ref or key in artifacts:
                result["pixel_equal"][key]=compare_image(ref[key],artifacts[key])
                tk=f"ground_{angle}_json"
                x,y=read(ref[tk]),read(artifacts[tk])
                if (y["omissions"] or y["test_slope_degrees"]!=angle or
                        any(x[k]!=y[k] for k in ("phases","stability","wrappers","test_slope_degrees"))):
                    raise ValueError("Ground check changed; review again")
        for env,actual in comparisons.items():
            if env==s["env"]:
                continue
            src=review["comparison_sheets"][env]
            telemetry(Path(src).with_suffix(".json"),Path(actual).with_suffix(".json"),env)
            result["pixel_equal"][env]=compare_image(src,actual)
        result["matched_video_frames"]=compare_movie(ref["video_mp4"],artifacts["video_mp4"],s)
        result["status"]="PASS"
    except Exception as exc:
        result["error"]=str(exc)
        raise
    finally:
        path.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf8")
    print("[Review] PASS: matching telemetry, PNGs and decoded movie ->",path)
