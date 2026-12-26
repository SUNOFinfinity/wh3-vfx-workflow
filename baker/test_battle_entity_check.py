"""Run in the baker: python -m unittest test_battle_entity_check (local WH3 + RPFM)."""
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from battle_entity_check import ENTITY, LINK, inspect_entities
from baker_config import WH3_DATA_DIR
from host_checks import check_hosts
from pfh5 import PFH5Pack, write_standalone_pfh5
from spec_validator import validate_pack
from vfx_publish import identity, staged_bake


def change(blob, old, new):
    def s(text):
        return struct.pack("<H",len(text)) + text.encode("ascii")
    if s(old) not in blob:
        raise AssertionError(f"Missing WH3 fixture: {old}")
    return blob.replace(s(old),s(new))


class BattleLoad(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = PFH5Pack(Path(WH3_DATA_DIR)/"db.pack")
        cls.unit = db.read(f"db/{ENTITY}/data__")
        cls.link = db.read(f"db/{LINK}/data__")
        cls.path = f"db/{ENTITY}/unit"

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.target = self.home/"unit.pack"

    def write(self, assets):
        write_standalone_pfh5(self.target, assets)
        return PFH5Pack(self.target)

    def test_effect_only_no_db_tools(self):
        with patch("battle_entity_check._read", side_effect=AssertionError):
            inspect_entities(self.write({"vfx/only.xml": b"unused"})).require()

    def test_no_csc_and_second_fragment(self):
        for blank in ("","  "):
            with self.subTest(value=blank):
                self.write({self.path:self.unit,f"db/{ENTITY}/extra":change(self.unit,"hovering_effects",blank)})
                with self.assertRaisesRegex(ValueError,"ENTITY_EFFECTS_EMPTY.*extra.*entity_effects"):
                    check_hosts({"host_binding":{"wrappers":[]}},self.target)
                report = validate_pack(self.target, ["test"])
                self.assertEqual({e["code"] for e in report.errors},{"ENTITY_EFFECTS_EMPTY"})

    def test_vanilla_optional_slots_and_custom_key(self):
        inspect_entities(self.write({self.path:self.unit})).require()
        key = "custom_hover"
        extra = change(self.unit,"hovering_effects",key)
        result = inspect_entities(self.write({self.path:extra}))
        self.assertEqual(result.issues[0][0],"ENTITY_EFFECTS_MISSING")
        link = change(self.link,"hovering_effects",key)
        inspect_entities(self.write({self.path:extra, f"db/{LINK}/extra":link})).require()
        broken = change(link,"wh3_dlc23_entity_magic_hit","missing_magic_hit")
        result = inspect_entities(self.write({self.path:extra, f"db/{LINK}/extra":broken}))
        self.assertIn("missing_magic_hit",result.issues[0][2])

    def test_decode_failure_is_not_pass(self):
        result = inspect_entities(self.write({self.path:b"invalid database table"}))
        self.assertEqual(result.issues[0][0],"ENTITY_EFFECTS_UNVERIFIED")

    def test_candidate_cannot_replace_previous_release(self):
        self.write({"vfx/existing.xml":b"previous"})
        original = self.target.read_bytes()
        seed = self.home/"backup.pack"
        assets = {self.path:change(self.unit,"hovering_effects","")}
        with self.assertRaisesRegex(ValueError,"ENTITY_EFFECTS_EMPTY"):
            with staged_bake(self.target,seed,assets,expected=identity(self.target)):
                pass
        self.assertEqual(self.target.read_bytes(),original)
        self.assertEqual(seed.read_bytes(),original)
        with staged_bake(self.target,seed,{self.path:self.unit},expected=identity(self.target)):
            pass
        self.assertEqual(PFH5Pack(self.target).read(self.path),self.unit)


if __name__ == "__main__":
    unittest.main()
