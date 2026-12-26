"""WH3 battle-load invariant: every entity needs a resolvable effects junction.

Read the actual PFH5, not a possibly stale source export. Pure VFX packs have
no such rows and do not require RPFM or the game DB for this check.
"""
import csv
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path, PureWindowsPath
import struct
import subprocess
from tempfile import TemporaryDirectory

import baker_config as cfg
from pfh5 import PFH5Pack, write_standalone_pfh5

ENTITY = "battle_entities_tables"
LINK = "battle_entity_effects_junctions_tables"
DUST = "battle_entity_effects_tables"
FX = "particle_effects_tables"
DUST_COLUMNS = {"impact_dust", "melee_dust", "run_dust", "walk_dust", "footsteps"}


@dataclass
class Check:
    entities: int = 0
    issues: list = field(default_factory=list)

    def require(self):
        if self.issues:
            raise ValueError("\n".join(f"[{code}] {where}: {msg}" for code, where, msg in self.issues))


def _shards(pack, tables):
    for name, *_ in pack.entries:
        parts = name.replace("\\", "/").lower().split("/")
        if len(parts) >= 3 and parts[0] == "db" and parts[1] in tables:
            yield parts[1], name, pack.read(name)


def _providers(pack):
    """Only declared dependencies, not every mod that happens to be installed."""
    directory = Path(pack.path).resolve().parent
    if directory.name.startswith(".vfx-stage-"):
        directory = directory.parent
    data = Path(cfg.WH3_DATA_DIR)
    for raw in pack.pf_index_bytes.split(b"\0"):
        if not raw:
            continue
        name = raw.decode("utf8")
        if PureWindowsPath(name).name != name or not name.lower().endswith(".pack") or ":" in name:
            continue
        for parent in (directory, data):
            path = parent / name
            if path.is_file() and path.resolve() != Path(pack.path).resolve():
                yield PFH5Pack(path)
                break
    yield PFH5Pack(data / "db.pack")


def _count(raw):
    # Standard WH3 GUID / version markers, followed by one flag and the row count.
    i = 6 + 2 * struct.unpack_from("<H", raw, 4)[0] if raw.startswith(b"\xfd\xfe\xfc\xff") else 0
    if raw[i:i+4] == b"\xfc\xfd\xfe\xff":
        i += 8
    return struct.unpack_from("<I", raw, i+1)[0]


@lru_cache(maxsize=2)
def _decode(cli, schema, schema_stamp, blobs):
    """One schema-aware RPFM export. Cache exact DB bytes only within this process."""
    result = []
    with TemporaryDirectory(prefix="wh3-entity-") as tmp:
        path = Path(tmp) / "entities.pack"
        # No untrusted virtual filenames on the filesystem or command line.
        files = {f"db/{table}/e{i}": blob for i, (table, blob) in enumerate(blobs)}
        write_standalone_pfh5(str(path), files)
        p = subprocess.run([cli, "-g", "warhammer_3", "pack", "extract", "-p", str(path),
                            "-t", str(schema), "-F", "db;"+tmp], capture_output=True)
        if p.returncode:
            raise ValueError("RPFM export failed: "+(p.stderr or p.stdout).decode(errors="replace")[-450:])
        for name, raw in files.items():
            table = name.split("/")[1]
            tsv = Path(tmp) / (name+".tsv")
            if not tsv.is_file():
                raise ValueError(f"RPFM did not decode {table}. Check RPFM_SCHEMA for WH3.")
            with tsv.open(encoding="utf-8-sig", newline="") as f:
                reader = csv.DictReader(f, delimiter="\t")
                fields = reader.fieldnames or []
                header = next(reader, {})
                if not fields or not header.get(fields[0], "").startswith("#"+table+";"):
                    raise ValueError(f"Invalid table header: {table}")
                required = {"name"} if table == DUST else {"key"}
                if table == ENTITY:
                    required.add("entity_effects")
                if not required.issubset(fields):
                    raise ValueError(f"{table} missing {required.difference(fields)}; check RPFM_SCHEMA")
                rows = list(reader)
                if len(rows) != _count(raw) or any(None in row or None in row.values() for row in rows):
                    raise ValueError(f"Incomplete RPFM readback for {table}")
                result.append(rows)
    return result


def _read(shards):
    cli = cfg.RPFM_CLI
    schema = Path(cfg.RPFM_SCHEMA)
    return _decode(cli, schema, schema.stat().st_mtime_ns, tuple((t,b) for t,_,b in shards))


def inspect_entities(pack, *, preflight=False):
    result = Check()
    try:
        entries = list(_shards(pack, {ENTITY}))
        if not entries:
            return result
        refs = []
        for (_,name,_), rows in zip(entries, _read(entries), strict=True):
            for row in rows:
                result.entities += 1
                value = row["entity_effects"]
                where = f"{name} [{row['key']}].entity_effects"
                if not value.strip():
                    result.issues.append(("ENTITY_EFFECTS_EMPTY", where,
                        "Required even for flying units. Restore the matching vanilla entity's junction in the source DB."))
                else:
                    refs.append((where, value))
        if not refs:
            return result

        # Local overrides win. Optional dust/footstep columns really are empty for hovering_effects.
        sources = list(_shards(pack, {LINK, DUST, FX}))
        for provider in _providers(pack):
            sources.extend(_shards(provider, {LINK, DUST, FX}))
        junctions, dust, particles = {}, set(), set()
        for (table,_,_), rows in zip(sources, _read(sources), strict=True):
            for row in rows:
                if table == LINK:
                    junctions.setdefault(row["key"], row)
                elif table == DUST:
                    dust.add(row["name"])
                else:
                    particles.add(row["key"])
        for where, key in refs:
            if key not in junctions:
                result.issues.append(("ENTITY_EFFECTS_MISSING", where,
                    f"{key!r} not found in {LINK}.key (pack, declared dependencies, db.pack)"))
                continue
            for col, value in junctions[key].items():
                if col == "key" or not value:
                    continue
                is_dust = col in DUST_COLUMNS
                # A bake can itself register a particle. Require it on the compiled candidate.
                if preflight and not is_dust:
                    continue
                if value not in (dust if is_dust else particles):
                    target = DUST+".name" if is_dust else FX+".key"
                    result.issues.append(("ENTITY_EFFECT_LINK_MISSING", where,
                        f"{LINK}[{key}].{col} -> {value!r} not found in {target}"))
    except (OSError, ValueError, struct.error, csv.Error, EOFError, RuntimeError) as exc:
        result.issues.append(("ENTITY_EFFECTS_UNVERIFIED", str(pack.path),
            f"Cannot verify {ENTITY}.entity_effects: {exc}. Check RPFM_CLI, RPFM_SCHEMA and WH3_DATA_DIR."))
    return result
