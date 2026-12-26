"""Validate public routing without assets; optionally check every binding against local WH3."""
import argparse
from collections import Counter
import json
from pathlib import Path

from bridge_index import old
from bridge_private import need
from shader_bridge import registry, local_defaults, resources
from workflow_shaders import HOSTS, template, info


def verify(local=False):
    rows = registry()
    routes = Counter()
    candidates = set()
    for name, row in rows.items():
        default = row["default"]
        need(row["path"].startswith("shaders/") and Path(row["path"]).name == f"{name}.xml.shader", "Shader ID mismatch: " + name)
        need(row["route"] in HOSTS and old(name) == row["legacy"], "Invalid route: " + name)
        need(default["path"] in row["candidates"], "Missing default: " + name)
        for path in row["candidates"]:
            need(path not in candidates and path.endswith(".xml.material"), "Invalid or repeated candidate: " + path)
            candidates.add(path)
        material = template(name, f"vfx/check/{name}.xml.material")
        need(material["shader"] == name and ("bridge" in material) != row["legacy"], "Template mismatch: " + name)
        if not row["legacy"]:
            need(info(name)["bake"] == "sandbox_only", "Publishing scope: " + name)
        if row["route"] in ("particle", "decal"):
            need(default["passes"], "No particle pass: " + name)
        else:
            need(default["example"][3].lower().endswith(".wsmodel"), "No host: " + name)
        routes[row["route"]] += 1
        if local:
            local_defaults(row)
            need(resources().locate(row["path"]), "Missing local shader: " + name)
    dedicated = sum(r["legacy"] for r in rows.values())
    expected = dict(mesh=102, weighted=31, terrain=7, particle=8, decal=2)
    need(len(rows) == 150 and dedicated == 7 and routes == expected and len(candidates) == 957, "Incomplete catalog")
    return dict(total=len(rows), dedicated=dedicated, bridge=len(rows)-dedicated, routes=dict(routes),
                candidates=len(candidates), local=local)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", action="store_true", help="Also resolve local shader declarations and material layouts")
    args = parser.parse_args()
    print(json.dumps(verify(args.local), indent=2))
