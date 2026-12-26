"""Build a synthetic two-joint weighted test rig; contains no game or MOD data."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "baker"))
from pfh5 import guard_output
import numpy as np
from PIL import Image


def generate(folder):
    folder = guard_output(folder)
    folder.mkdir(parents=True, exist_ok=False)
    names = ["base", "tip"]
    times = np.linspace(0, 3, 91)
    positions = np.zeros((len(times), 2, 3), dtype="f")
    positions[:, 1, 1] = 2.2
    positions[:, 1, 0] = 1.4 * np.sin(times * np.pi)
    rotations = np.zeros((len(times), 2, 4), dtype="f")
    rotations[:, :, 3] = 1
    np.savez(folder / "action_motion.npz", times=times, bone_names=names,
             bone_pos=positions, bone_quat=rotations, parents=[-1, 0],
             weapon_indices=[1], foot_indices=[0])
    # Sentinels deliberately cannot be mistaken for a reviewed animation identity.
    common = dict(bind_sha256="synthetic-only", unit_scale=1.0)
    action = dict(common, anim_sha256="synthetic-only", duration_sec=3, slot="SYNTHETIC",
                  anim="synthetic.anim", meta="synthetic.anm.meta",
                  scale_source="procedural metres", bones=[dict(name=n) for n in names])
    (folder / "action_motion.json").write_text(json.dumps(action), encoding="utf8")

    # Cyan mast with a brass tip. Linear skin weights interpolate between base and tip.
    vertices, normals, triangles, uv = [], [], [], []
    for level, radius in [(0, .38), (.14, .38), (.25, .13), (1.95, .13), (2.1, .26), (2.35, .03)]:
        for i in range(12):
            x, z = np.cos(i*np.pi/6), np.sin(i*np.pi/6)
            vertices.append([radius*x, level, radius*z])
            normals.append([x, 0, z])
            uv.append([.5, .75 if level > 2 else .25])
        for i in range(12):
            j = len(vertices) - 12
            if not j:
                break
            a, b = j+i, j+(i+1)%12
            triangles.extend([[a-12, a, b], [a-12, b, b-12]])
    verts = np.asarray(vertices, dtype="f")
    t = np.clip((verts[:, 1] - .2) / 1.8, 0, 1)
    weights = np.zeros((len(t), 4), dtype="f")
    weights[:, 0], weights[:, 1] = 1-t, t
    np.savez(folder / "actor_model.npz", names=names, bind_pos=positions[0], bind_quat=rotations[0],
             p0=verts, n0=np.asarray(normals, dtype="f"), uv0=uv, tri0=triangles,
             ids0=np.tile([0, 1, 0, 0], (len(t), 1)), w0=weights, Cd0=np.ones((len(t), 4)))
    image = Image.new("RGB", (16, 16), "#2c9fad")
    image.paste("#fbbe60", (0, 8, 16, 16))
    image.save(folder / "mast.png")
    model = dict(common, parts=[dict(texture="mast.png", albedo="mast")])
    (folder / "actor_model.json").write_text(json.dumps(model), encoding="utf8")
    print(folder)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    generate(parser.parse_args().out)
