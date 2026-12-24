import csv
import unittest
from pathlib import Path
from copy import deepcopy
from checks.__main__ import read, run
from checks.core import jlc_nets
from checks.capture import normalize
from test_engineering import EngineeringChecks
from test_evidence import EvidenceTests

ROOT = Path.cwd()
R1 = ROOT / 'experiments/P2-R1/evidence'


def p3(archive=None):
    """Frozen read-only adapter. Pin order is documented in P3 REPORT, not pad iteration order."""
    root = Path.cwd() / "experiments" / "P3-LiIon"
    pads = read(root / "pads.json")
    intent = []
    with (root / "intent.tsv").open(encoding="utf-8-sig") as stream:
        for row in list(csv.reader(stream, delimiter="\t"))[1:]:
            names = row[4].split()
            nums = ("A1B12 A4B9 B8 A5 B7 A6 A7 B6 A8 B5 B4A9 B1A12 4 3 2 1".split()
                    if row[0] == "J1" else range(1, len(names)+1))
            for num, net in zip(nums, names, strict=True):
                intent.append(dict(ref=row[0], num=str(num), n="" if net == "-" else net))
    manifest = {"pins": dict(intent=intent, pcb=pads)}
    if archive:
        manifest["copper"] = dict(archive=str(archive), sha256=read(root / "fabrication.json")["sha256"],
                                  pads=[dict(p, layer="top") for p in pads],
                                  exits=[dict(pin=pin, offset=0.12) for pin in ("U1.17", "U8.8")])
    return manifest


class Historical(unittest.TestCase):
    check = EngineeringChecks.check
    expect = EvidenceTests.expect
    clean = EvidenceTests.clean

    def setUp(self):
        self.data = self.board = read(Path(__file__).resolve().parents[2] / 'tests/fixtures/board.json')

    def test_r1_real_incremental_change(self):
        base = ROOT / "experiments/P2-R1/evidence"
        before = read(base / "update.json")
        after = read(base / "reopen.json")
        self.board["pins"] = dict(
            intent=jlc_nets(before["inSheet"]["nets"]), rename={"J2": "J12"},
            schematic=jlc_nets(after["rs"]["nets"]),
            pcb=[dict(ref=part["ref"], num=p[0], n=p[1])
                 for part in after["rp"]["parts"] for p in part["pins"]])
        self.check("pins", "PASS")
        self.board["pins"].pop("rename")
        self.check("pins", "FAIL", "J12")

    def test_p3_pins_shuffled_and_cc_swapped(self):
        self.board = p3()
        pads = self.board["pins"]["pcb"]
        pads.reverse()
        rows = run(self.board)
        self.assertEqual(len(pads), 271)
        self.assertTrue(any(r["object"] == "pcb" and r["status"] == "PASS" for r in rows))
        self.check("pins", "UNVERIFIED", "schematic")
        for pad in pads:
            if pad["ref"] == "J1" and pad["n"] in ("CC1", "CC2"):
                pad["n"] = "CC2" if pad["n"] == "CC1" else "CC1"
        self.check("pins", "FAIL", "J1.A5")

    def test_real_capture_and_order_invariant_digest(self):
        path = R1 / "reopen.json"
        old = read(R1 / "update.json")
        pins = dict(intent=jlc_nets(old["inSheet"]["nets"]), rename={"J2": "J12"}, capture=str(path))
        self.clean({"pins": pins})
        raw = read(path)
        result = normalize(raw)
        self.assertEqual(len(result["pcb"]), 6)
        self.assertAlmostEqual(result["tracks"][0]["width"], 0.3048)
        raw["rp"]["tracks"].reverse()
        raw["rp"]["parts"].reverse()
        raw["rp"]["parts"][0]["pins"].reverse()
        self.assertEqual(result, normalize(raw))
        raw["rp"]["tracks"][0][-1] += 1
        self.assertNotEqual(result["digest"], normalize(raw)["digest"])

    def test_capture_rejects_mixed_target_and_incomplete_netlist(self):
        raw = read(R1 / "reopen.json")
        other = deepcopy(raw)
        other["rp"]["identity"]["board"]["pcb"]["uuid"] = "other"
        with self.assertRaisesRegex(ValueError, "different targets"):
            normalize(other)
        raw["rs"]["nets"] = "(\nLINK_A\nJ1-1 passive\n)"
        with self.assertRaisesRegex(ValueError, "symbol pins"):
            normalize(raw)

    def test_digest_covers_outline_and_wires(self):
        raw = read(R1 / "reopen.json")
        original = normalize(raw)["digest"]
        for view, key, pos in (("rp", "outline", 3), ("rs", "wires", 0)):
            changed = deepcopy(raw)
            changed[view][key][0][1][pos] += 1
            self.assertNotEqual(original, normalize(changed)["digest"])
            raw[view][key].reverse()
            self.assertEqual(original, normalize(raw)["digest"])


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Historical)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise SystemExit(1)
    archive = ROOT / ".tools/P3-LiIon/gerber.zip"
    if archive.exists():
        rows = run(p3(archive))
        assert any(r["status"] == "UNVERIFIED" and r["object"] == "schematic" for r in rows)
        assert not any(r["status"] == "FAIL" for r in rows)
        print("P3 archive", [(r["status"], r["object"]) for r in rows if r["status"] != "INFO"])
    else:
        print("UNVERIFIED P3 archive")
