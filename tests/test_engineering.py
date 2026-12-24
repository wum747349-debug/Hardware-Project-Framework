from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from checks.__main__ import main, read, run
from checks.core import jlc_nets, union_area
from checks.copper import drills, layer

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "tests/fixtures/board.json"


class EngineeringChecks(unittest.TestCase):
    def setUp(self):
        self.board = read(SAMPLE)
        self.layout = self.board["placement"]
        self.current = self.layout["current"]
        self.copper = self.board["copper"]
        self.route = self.board["routes"][0]

    def check(self, section, status, clue=""):
        rows = run({section: self.board[section]})
        self.assertTrue(any(r["status"] == status and clue in str(r) for r in rows), rows)
        if status == "PASS":
            self.assertFalse(any(r["status"] not in ("INFO", "PASS") for r in rows), rows)

    def test_valid_fixture(self):
        for section in self.board:
            with self.subTest(section=section):
                self.check(section, "PASS")

    def test_cli_codes(self):
        with patch("builtins.print"), patch("sys.argv", ["checks", str(SAMPLE)]):
            for state, code in (("PASS", 0), ("FAIL", 1), ("UNVERIFIED", 2), ("REVIEW", 3)):
                with patch("checks.__main__.run", return_value=[dict(
                        section="test", object="fixture", detail="sample", status=state)]):
                    self.assertEqual(main(), code)

    def test_missing_and_overlapping_evidence(self):
        for data in ({}, {"pcb": {}}, {"pins": None}, {"copper": {}}, {"placement": {}}):
            self.assertIn("UNVERIFIED", [r["status"] for r in run(data)])
        with self.assertRaises(ValueError), TemporaryDirectory() as temp:
            f = Path(temp) / "test.json"
            f.write_text('{"pins":1,"pins":2}')
            read(f)

    def test_jlc_subset_and_missing_nc(self):
        with self.assertRaises(ValueError):
            jlc_nets("(\nnet\nbad row\n)")
        with TemporaryDirectory() as temp:
            f = Path(temp) / "test.net"
            f.write_text("(\nVIN\nJ1-1 passive\n)\n")
            rows = [dict(ref="J1", num="1", n="VIN"), dict(ref="J1", num="2", n="")]
            self.board["pins"] = dict(intent=rows, pcb=rows, jlc_netlist=str(f))
            self.check("pins", "UNVERIFIED", "NC")
            self.board["pins"]["explicit_nc"] = rows[1:]
            self.check("pins", "PASS")

    def test_duplicate_pad_or_wrong_footprint(self):
        d = self.board["pins"]
        d["pcb"].append(d["pcb"][0])
        self.check("pins", "FAIL", "extra")
        d["pcb"].pop()
        d["devices"] = {r: {v: dict(part=r, footprint="F") for v in ("intent", "schematic", "pcb")}
                        for r in ("C1", "J1")}
        d["devices"]["C1"]["pcb"]["footprint"] = "other"
        self.check("pins", "FAIL", "footprint")

    def test_visible_wire_and_true_disconnect(self):
        s = self.board["schematic"]
        s["wires"] = []
        self.check("schematic", "REVIEW", "label")
        s["nets"]["C1.1"] = "OTHER"
        self.check("schematic", "FAIL")
        s["local"] = []
        self.check("schematic", "UNVERIFIED")

    def test_excluded_fault_and_uncertain_estimate(self):
        case = self.board["safety"][0]
        case.update(mode="avoid", observed=[7.079, 7.244], unit="kOhm", window=[6, 8])
        self.check("safety", "FAIL")
        case.update(observed=[3, 5], guaranteed=False)
        self.check("safety", "REVIEW")
        del case["observed"]
        self.check("safety", "UNVERIFIED")

    def test_j3_collision_and_alternative(self):
        self.layout.pop("baseline")
        self.current.update(board=dict(w=78, h=54), near=[], apart=[],
                            parts=[dict(ref="J3", x=9, y=48.5, w=7.754, h=6.154)],
                            keepouts=[dict(name="H1", circle=[4, 50, 1.6])])
        self.layout["required"]["parts"] = ["J3"]
        self.layout["confirmed_envelopes"] = False
        self.check("placement", "REVIEW", "J3")
        self.layout["confirmed_envelopes"] = True
        self.check("placement", "FAIL", "KEEPOUT")
        self.current["parts"][0]["x"] += 3
        self.check("placement", "PASS")

    def test_hole_change_cannot_fix_baseline(self):
        self.current["keepouts"][0]["circle"][1] -= 1
        self.check("placement", "FAIL", "changed")
        self.current["keepouts"] = []
        self.check("placement", "UNVERIFIED", "coverage")
        self.check("placement", "FAIL", "removed")

    def test_unassigned_objects_not_ignored(self):
        self.layout["omitted"] = ["H2"]
        self.check("placement", "UNVERIFIED", "H2")

    def test_rotation_and_near_do_not_override_minimum(self):
        self.current["parts"][0]["rot"] = 90
        self.check("placement", "FAIL", "ROTATED")
        self.check("placement", "FAIL", "CLOSE")

    def test_overlap_and_layer(self):
        c1 = self.current["parts"][1]
        c1["x"] = 3
        self.check("placement", "FAIL", "OVERLAP")
        self.current["apart"] = []
        c1["side"] = "bottom"
        self.check("placement", "FAIL", "baseline")
        # With no independent gap requirement the opposite face is allowed.
        self.layout["baseline"]["apart"] = []
        self.check("placement", "PASS")
        self.assertEqual(union_area([(0, 0, 2, 2), (1, 0, 3, 2)], (0, 0, 2.5, 3)), 5)

    def test_path_width_and_total_neck(self):
        self.route.update(effective_min=0.1, allow_neck_mm=3.5)
        self.check("routes", "REVIEW", "effective")
        for seg in self.route["segments"]:
            seg["width"] = 0.4
        self.check("routes", "FAIL", "narrow segment")
        self.route["segments"][1]["width"] = 0.15
        self.check("routes", "FAIL", "neck floor")

    def test_discontinuous_and_missing_via(self):
        self.route["segments"][0]["b"][0] += 1
        self.check("routes", "FAIL", "discontinuous")
        self.route["segments"][0]["b"][2] = 2
        self.check("routes", "UNVERIFIED", "via")

    def test_delivery_wrong_target_and_lost_content(self):
        self.board["delivery"]["reopened"].update(pcb="foreign", content="old")
        self.check("delivery", "FAIL", "identity")
        self.check("delivery", "FAIL", "content")
        del self.board["delivery"]["editable"]
        self.check("delivery", "UNVERIFIED", "editable")

    def test_permissive_rule_and_real_thermal(self):
        rules = self.board["rules"]
        rules["effective"]["VIN"]["min_width"] = 0.127
        self.check("rules", "REVIEW", "effective")
        rules["observed"]["C1.2"]["connection"] = "thermal"
        self.check("rules", "FAIL", "thermal")
        del rules["observed"]["C1.2"]
        self.check("rules", "UNVERIFIED", "missing observed")

    def test_intentional_thermal_and_weak_spokes(self):
        rules = self.board["rules"]
        for key in ("requirements", "effective", "observed"):
            rules[key]["C1.2"] = dict(connection="thermal", min_spokes=4)
        self.check("rules", "PASS")
        rules["observed"]["C1.2"]["min_spokes"] = 2
        self.check("rules", "FAIL", "min_spokes")

    def test_missing_layer_and_wrong_hash(self):
        del self.copper["layers"]["bottom"]
        self.check("copper", "UNVERIFIED")
        self.copper.update(archive=str(SAMPLE), sha256="wrong")
        self.check("copper", "UNVERIFIED", "hash")

    def test_copper_short_and_nc(self):
        self.copper["pads"][0]["n"] = ""
        self.check("copper", "FAIL", "merged")
        self.copper["pads"][1]["n"] = ""
        self.check("copper", "FAIL", "merged")

    def test_unplated_cannot_join_layers(self):
        c = self.copper
        c["layers"]["bottom"] = c["layers"]["top"]
        c["pads"][1]["layer"] = "bottom"
        self.check("copper", "FAIL", "split")
        drill = c["npth"].replace("16.00000Y6", "5.00000Y7").replace("3.20000", "0.30000")
        c["npth"] = drill
        self.check("copper", "FAIL", "split")
        c["pth"], c["npth"] = drill, c["pth"]
        self.check("copper", "PASS")

    def test_exit_width(self):
        self.copper["exits"] = [dict(pin="J1.1", bounds=[2, 6.7, 3.5, 7.3], offset=0.12)]
        self.check("copper", "REVIEW", "[0.6]")

    def test_slot_and_unsupported_drill(self):
        slot = self.copper["npth"].replace("Y6.00000", "Y6.00000G85X17.00000Y6.00000")
        self.assertAlmostEqual(drills(slot)[0][0].length, 1)
        with self.assertRaises(ValueError):
            drills(slot.replace("G85", "G86"))

    def test_metric_gerber(self):
        text = ("%FSLAX45Y45*%\n%MOMM*%\n%ADD10C,0.500*%\nD10*\n"
                "X100000Y100000D03*\nM02*\n")
        shape, flashes = layer(text)
        self.assertEqual(len(flashes), 1)
        self.assertAlmostEqual(shape.bounds[2], 1.25)
        with self.assertRaises(ValueError):
            layer(text.replace("MOMM", "MOIN"))
