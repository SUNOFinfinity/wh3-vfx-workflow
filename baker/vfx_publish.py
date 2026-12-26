"""Stage on the destination volume; serialize the final compare-and-replace for pack writers."""
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import json
import shutil
import struct
import uuid

from pfh5 import PFH5Pack, guard_output, norm_pack_path
from battle_entity_check import inspect_entities


def identity(path):
    try:
        s = Path(path).stat()
    except FileNotFoundError:
        return None
    return (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)


def unchanged(path, expected):
    if identity(path) != expected:
        raise RuntimeError(f"Pack changed during preparation: {path}; rebuild against the current version")


@contextmanager
def publish_lock(target):
    lock = Path(str(target) + ".publishing")
    try:
        stream = lock.open("xb")
    except FileExistsError as e:
        raise RuntimeError(f"Another publish owns {lock}; do not replace the target") from e
    try:
        with stream:
            stream.write(f"pid={os.getpid()}\n".encode())
        yield
    finally:
        lock.unlink()


def backup_once(src, dst):
    # Publish the recovery name only after the copy has completed. link() never replaces an existing file.
    dst = guard_output(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dst.parent) as directory:
        saved = Path(directory) / "backup"
        shutil.copyfile(src, saved)
        if os.name == "nt":
            saved.rename(dst)  # Windows rename refuses an existing destination.
        else:
            os.link(saved, dst)


def publish(candidate, target, original, backup):
    target = guard_output(target)
    with publish_lock(target):
        unchanged(target, original)
        if original is not None:
            backup_once(target, backup)
            unchanged(target, original)
        os.replace(candidate, target)


def managed_project(target):
    """Only opt-in projects claim their exact mapped release pack, never preview/staging files."""
    target = Path(target).resolve()
    if target.suffix.lower() != ".pack":
        return None
    for directory in {target.stem, target.stem.removeprefix("hl_")}:
        mapping = target.parent / directory / "pack_map.json"
        if not mapping.is_file(): continue
        spec = json.loads(mapping.read_text("utf-8-sig"))
        if spec.get("vfx_source_catalog") and (mapping.parent / spec["pack_path"]).resolve() == target:
            return mapping.parent
    return None


def check_release_target(target):
    project = managed_project(target)
    if project:
        raise ValueError(f"Use a fresh candidate with the current MOD as --baseline-pack. "
                         f"Register the reviewed effect and publish through {project / 'tools' / 'build_pack.py'}; see its README.")


def recovery_name(target):
    target = Path(target)
    return target.parent / "backups" / (target.stem + ".pre_publish_" + uuid.uuid4().hex + ".pack")


def read_keys(blob):
    """WH3 particle_effects_tables: optional GUID, optional version, flags, count, UTF-8 keys."""
    i = 0
    if blob.startswith(b"\xfd\xfe\xfc\xff"):
        i = 6 + 2 * struct.unpack_from("<H", blob, 4)[0]
    if blob[i:i+4] == b"\xfc\xfd\xfe\xff":
        i += 8
    count = struct.unpack_from("<I", blob, i+1)[0]
    i += 5
    keys = []
    for _ in range(count):
        n = struct.unpack_from("<H", blob, i)[0]
        i += 2
        keys.append(blob[i:i+n].decode("utf8").casefold())
        i += n
    if i != len(blob) or len(keys) != len(set(keys)):
        raise ValueError("Invalid or duplicate particle_effects registration")
    return keys


def check_registrations(items):
    owners = {}
    for name, data in items:
        for key in read_keys(data):
            if key in owners:
                raise ValueError(f"Particle key {key} registered by both {owners[key]} and {name}")
            owners[key] = name


@contextmanager
def staged_bake(target, baseline, assets, replace_from=None, *, expected=None, seed_expected=None):
    """Existing target is the merge input. An older immutable baseline is never replayed over it."""
    target, baseline = guard_output(target), Path(baseline).resolve()
    check_release_target(target)
    if target == baseline or (target.exists() and baseline.exists() and target.samefile(baseline)):
        raise ValueError("Baseline and output must be different files")
    original = identity(target)
    unchanged(target, expected)
    seed = target if original is not None else baseline
    if original is None:
        unchanged(seed, seed_expected)
    base = PFH5Pack(seed)
    prior = PFH5Pack(replace_from) if replace_from else None
    norm = lambda n: norm_pack_path(n).lower()
    if prior and (not prior.entries or any(not norm(n).startswith(
            ("vfx\\", "animations\\", "db\\particle_effects_tables\\")) for n,*_ in prior.entries)
            or not any(norm(n).startswith("db\\particle_effects_tables\\") for n,*_ in prior.entries)):
        raise ValueError("Use the previous effect-only sandbox, not a full MOD, for replacement")
    changes = {norm(k):v for k,v in assets.items()}
    if len(changes) != len(assets) or len(base._lookup) != len(base.entries):
        raise ValueError("Case-insensitive path collision")
    for k, data in changes.items():
        if base.has(k):
            old = base.read(k)
            if data != old and not (prior and prior.has(k) and prior.read(k) == old):
                raise ValueError(f"Existing resource differs: {k}; choose a new name or authorize its old sandbox")
    dbprefix = "db\\particle_effects_tables\\"
    check_registrations([(n, base.read(n)) for n,*_ in base.entries if norm(n).startswith(dbprefix) and norm(n) not in changes] +
                        [(n,v) for n,v in changes.items() if n.startswith(dbprefix)])
    if original is not None and not baseline.exists():
        guard_output(baseline)
        with publish_lock(target):
            unchanged(target, original)
            # Exclusive create for the first-use recovery baseline.
            backup_once(target, baseline)
            unchanged(target, original)
    with TemporaryDirectory(prefix=".vfx-stage-", dir=target.parent) as stage:
        candidate = Path(stage) / target.name
        stats = base.write_updated(str(candidate), assets)
        rb = PFH5Pack(candidate)
        if set(rb._lookup) != set(base._lookup) | set(changes):
            raise ValueError("Candidate inventory differs from the current pack plus this bake")
        for k in base._lookup.keys() - changes.keys():
            if rb.read_raw(k) != base.read_raw(k):
                raise ValueError(f"Unrelated entry changed: {k}")
        yield candidate, stats
        # Check the actual final candidate, including native routes without a VFX L1-B pass.
        inspect_entities(PFH5Pack(candidate)).require()
        if original is None:
            unchanged(seed, seed_expected)
        publish(candidate, target, original, recovery_name(target))
