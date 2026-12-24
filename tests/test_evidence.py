"""Regression cases for partial, stale and contradictory engineering evidence."""
from copy import deepcopy
from pathlib import Path
import unittest

from checks.__main__ import read, run
from checks.capture import normalize
from checks.core import jlc_nets


ROOT = Path(__file__).resolve().parents[1]


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.data = read(ROOT / "tests/fixtures/board.json")
        self.layout = self.data["placement"]
        self.cur = self.layout["current"]
        self.path = self.data["routes"][0]
        self.rules = self.data["rules"]
        self.copper = self.data["copper"]

    def expect(self, status, text, data=None):
        rows = run(self.data if data is None else data)
        self.assertTrue(any(r["status"] == status and text in str(r) for r in rows), rows)

    def clean(self, data=None):
        rows = run(self.data if data is None else data)
        self.assertTrue(rows and all(r["status"] in ("PASS", "INFO") for r in rows), rows)

    def test_split_copper_with_omitted_pad(self):
        self.clean()
        self.copper["layers"]["top"] = (
            "MULTIPOLYGON (((2 6.7,4 6.7,4 7.3,2 7.3,2 6.7)),"
            "((6 6.7,8 6.7,8 7.3,6 7.3,6 6.7)),((2 4.7,8 4.7,8 5.3,2 5.3,2 4.7)))")
        self.expect("FAIL", "split")
        self.copper["pads"].pop(1)
        self.expect("FAIL", "copper missing VIN")

    def test_short_with_stale_net_names(self):
        self.copper["layers"]["top"] = "POLYGON ((2 4.7,8 4.7,8 7.3,2 7.3,2 4.7))"
        self.expect("FAIL", "merged")
        for pad in self.copper["pads"]:
            pad["n"] = "VIN"
        self.expect("FAIL", "copper missing GND")

    def test_bounded_net_subset_and_multiplicity(self):
        self.copper["include_nets"] = ["VIN"]
        self.copper["pads"] = self.copper["pads"][:2]
        self.clean()
        self.expect("INFO", "excluded 2")
        self.copper["pads"].append(self.copper["pads"][0])
        self.expect("FAIL", "copper extra")

    def test_unbound_scope_and_missing_revision(self):
        self.copper["include_nets"] = ["VIN"]
        self.expect("UNVERIFIED", "independent pins", {"copper": self.copper})
        del self.copper["target"]["revision"]
        self.expect("UNVERIFIED", "revision")

    def test_position_drift_and_ambiguous_pin(self):
        pins = self.data["pins"]
        pins["pcb"] = deepcopy(self.copper["pads"])
        pins["pcb"][2]["x"] += 0.1
        self.expect("FAIL", "PCB position")
        pins["pcb"].append(dict(ref="J1", num="1", n="GND"))
        self.expect("FAIL", "conflicting nets")

    def test_one_bad_segment_keeps_other_width_failure(self):
        self.path["segments"][0].pop("width")
        self.path["segments"][1]["width"] = 0.2
        routes = {"routes": [self.path]}
        self.expect("UNVERIFIED", "width", routes)
        self.expect("FAIL", "neck floor", routes)

    def test_stale_schematic_and_placement(self):
        self.data["schematic"]["nets"] = {"J1.1": "OTHER", "C1.1": "OTHER"}
        self.layout["target"].update(pcb="foreign", revision="old")
        self.expect("FAIL", "visible network")
        self.expect("FAIL", "identity mismatch")
        self.expect("FAIL", "mixed evidence revisions")

    def test_baseline_survives_missing_or_weaker_limits(self):
        self.cur["parts"][1]["x"] = 5.5
        self.cur.pop("apart")
        self.expect("FAIL", "apart J1/C1")
        self.cur["parts"][1]["x"] = 10
        self.cur["near"][0]["max"] = 10
        self.expect("FAIL", "near J1/C1")

    def test_origin_and_null_side(self):
        self.cur["board"]["origin"] = [1, 0]
        self.expect("FAIL", "OUTLINE origin")
        self.cur["keepouts"][0].update(circle=[7, 6, 1], side=None)
        self.expect("UNVERIFIED", "invalid keepout side")

    def test_free_hole_still_checks_size_and_collision(self):
        self.layout["baseline"]["keepouts"][0]["movable"] = True
        self.cur["keepouts"][0]["circle"][0] = 15
        self.expect("REVIEW", "support")
        self.assertFalse(any(r["status"] == "FAIL" for r in run(self.data)))
        self.cur["keepouts"][0]["circle"] = [7, 6, 1]
        self.expect("FAIL", "KEEPOUT C1")
        self.expect("FAIL", "changed")

    def test_missing_inventory_keeps_known_collision(self):
        del self.layout["required"]
        self.cur["keepouts"][0]["circle"] = [7, 6, 1]
        self.expect("UNVERIFIED", "required")
        self.expect("FAIL", "KEEPOUT C1")

    def test_rule_errors_are_order_independent(self):
        self.rules["observed"]["C1.2"]["connection"] = "thermal"
        self.rules["requirements"]["invalid"] = {}
        for _ in range(2):
            self.expect("UNVERIFIED", "invalid")
            self.expect("FAIL", "thermal")
            self.rules["requirements"] = dict(reversed(list(self.rules["requirements"].items())))

    def test_partial_identity_keeps_wrong_target_and_digest(self):
        delivery = self.data["delivery"]
        del delivery["target"]["page"]
        delivery["reopened"].update(pcb="other", content="old")
        self.expect("UNVERIFIED", "page")
        self.expect("FAIL", "identity mismatch")
        self.expect("FAIL", "reopened content mismatch")

    def test_incomplete_path_and_shifted_endpoint(self):
        self.path["segments"].pop()
        self.expect("FAIL", "sink C1.1")
        self.path["sink"]["at"] = [4, 7, 1]
        self.expect("FAIL", "not at copper pad")
        del self.path["source"]
        self.expect("UNVERIFIED", "source")

    def test_wrong_layer_pin_and_net(self):
        self.path["sink"]["at"][2] = 2
        self.path["source"]["pin"] = "J1.2"
        self.path["segments"][0]["net"] = "GND"
        self.expect("FAIL", "sink C1.1")
        self.expect("FAIL", "not on PCB net")
        self.expect("FAIL", "segment net")

    def test_stricter_effective_rule(self):
        self.path["effective_min"] = 0.8
        self.rules["effective"]["VIN"]["min_width"] = 0.8
        self.expect("FAIL", "below effective", {"routes": [self.path]})
        self.expect("FAIL", "conflicts with effective", {"rules": self.rules})
        self.path["effective_min"] = 0.5
        self.expect("FAIL", "inconsistent effective")

    def test_local_neck_with_allowed_length(self):
        self.path.update(effective_min=0.3, allow_neck_mm=1)
        self.path["segments"][0]["width"] = 0.3
        rows = run({"routes": [self.path]})
        self.assertTrue(any(r["status"] == "REVIEW" for r in rows))
        self.assertFalse(any(r["status"] in ("FAIL", "UNVERIFIED") for r in rows))

    def test_independent_cases_after_bad_input(self):
        self.data["safety"].insert(0, {})
        self.data["safety"][1]["observed"] = [5, 6]
        self.data["routes"].insert(0, {})
        self.path["segments"][0]["width"] = 0.2
        self.expect("FAIL", "violates inside")
        self.expect("FAIL", "neck floor")

    def test_bad_part_and_class_do_not_erase_collision_or_edge(self):
        self.cur["parts"][1].update(x=1.12, **{"class": "connector"})
        self.cur["parts"].append({})
        self.expect("UNVERIFIED", "part[2]")
        self.expect("FAIL", "EDGE C1 0.12")
        self.expect("FAIL", "OVERLAP")

    def test_hidden_endpoint_and_shared_label(self):
        sch = self.data["schematic"]
        sch["wires"].extend([["J1.1", "node"], ["node", "C1.2"]])
        sch["nets"].pop("C1.2", None)
        self.expect("FAIL", "crosses PCB nets")
        sch["wires"].pop()
        self.assertFalse(any("crosses PCB" in r["detail"] for r in run(self.data)))

    def test_drill_and_foreign_copper(self):
        self.path["segments"] = [
            dict(a=[3, 7, 1], b=[3, 5, 1], width=.6),
            dict(a=[3, 5, 1], b=[3, 5, 2], via=True)]
        self.expect("FAIL", "crosses ['GND']")
        self.expect("FAIL", "no same-net plated drill")

    def test_route_uses_measured_width_and_layer(self):
        from checks.consistency import verify_tracks
        board = dict(lines=[["a", "VIN", 0, 0, 100, 0, 20, 1]], vias=[])
        path = dict(net="VIN", segments=[dict(a=[2.54, 0, 1], b=[0, 0, 1], width=.6)])
        issues = []
        verify_tracks([path], board, lambda *args: issues.append(args))
        self.assertIn("actual 0.508", issues[0][2])
        path["segments"][0]["width"] = .508
        verify_tracks([path], board, lambda *args: issues.append(args))
        self.assertEqual(len(issues), 1)
        board["lines"][0][-1] = 2
        verify_tracks([path], board, lambda *args: issues.append(args))
        self.assertIn("no matching", issues[-1][2])

    def test_movable_hole_has_independent_limits(self):
        self.layout["baseline"]["keepouts"][0].update(movable=True, limits=[15, 5, 17, 7])
        self.cur["keepouts"][0]["circle"][0] = 14
        self.expect("FAIL", "outside approved limits")

    def test_native_bad_group_preserves_cross_net(self):
        from checks.capture import visible_edges
        from checks.core import check_components
        sch = {"s": {"J4": [None]*5 + [[["2", "", 105, 245]]],
                     "C1": [None]*5 + [[["1", "", 360, 565]]]},
               "w": [["cross", "VIN", [105, 245, 360, 565]],
                     ["malformed", "VIN", []]]}
        for _ in range(2):
            rows = []
            def emit(*row):
                rows.append(row)
            edges = visible_edges(sch, emit)
            check_components(edges, {"J4.2": "GND", "C1.1": "VIN"}, emit)
            self.assertTrue(any(s == "UNVERIFIED" and "wire group" in k for s, k, _ in rows))
            self.assertTrue(any(s == "FAIL" and "J4.2" in k for s, k, _ in rows))
            sch["w"].reverse()
