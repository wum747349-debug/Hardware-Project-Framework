"""Synthetic comparison cases. No private files or EDA needed."""
from copy import deepcopy
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from checks.__main__ import read, run
from checks import evidence as ev
from checks.coverage import compare_text
from checks.probes import overlap

ROOT = Path(__file__).parent / "fixtures"


class Evidence(TestCase):
    def setUp(self):
        self.rows = []
        self.data = read(ROOT / "board.json")
        self.scope = read(ROOT / "scope.json")

    def emit(self, *row):
        self.rows.append(row)

    def hit(self, status, clue):
        self.assertTrue(any(state == status and clue in str((obj, msg))
                            for state, obj, msg in self.rows), (clue, self.rows))

    def clean(self):
        self.assertFalse(any(r[0] == "FAIL" for r in self.rows), self.rows)

    def test_claims_are_not_copper(self):
        for mode in ("solid", "thermal"):
            self.data["rules"]["observed"]["C1.2"]["connection"] = mode
            rows = run(self.data, self.scope)
            self.assertTrue(any(r["status"] == "UNVERIFIED" and "declaration only" in r["detail"]
                                for r in rows))
            self.assertFalse(any(r["status"] == "FAIL" and "connection" in r["detail"] for r in rows))
            self.assertTrue(any("independent --basis" in r["detail"] for r in rows))
        self.data["rules"]["requirements"]["bad"] = None
        self.data["copper"]["pads"][0]["n"] = ""
        rows = run(self.data, self.scope)
        self.assertTrue(any(r["status"] == "FAIL" and "merged" in r["detail"] for r in rows))

    def test_separate_sources(self):
        path = ROOT / "scope.json"
        ref = dict(version=1, decision="test", target=deepcopy(self.scope["target"]),
                   sources=[dict(file=str(path), location="test only", sha256=ev.digest(path))])
        self.assertTrue(ev.load_basis(ref, self.scope, read, self.emit))
        ref["target"]["revision"] = "stale"
        self.assertFalse(ev.load_basis(ref, self.scope, read, self.emit))
        self.hit("FAIL", "revision")
        ref["target"] = self.scope["target"]
        ref["sources"][0]["sha256"] = "x"
        self.assertRaises(ValueError, ev.load_basis, ref, self.scope, read, self.emit)

    def test_dual_edit_and_approved_change(self):
        basis = {"rules": deepcopy(self.scope["rules"])}
        self.data["rules"]["requirements"]["VIN"]["min_width"] = .127
        self.scope["rules"]["VIN"]["min_width"] = .127
        ev.compare_requirements(self.data, self.scope, basis, self.emit)
        self.hit("FAIL", "scope min_width")
        self.hit("FAIL", "requirements min_width")
        self.rows.clear()
        basis["rules"]["VIN"]["min_width"] = .127
        ev.compare_requirements(self.data, self.scope, basis, self.emit)
        self.clean()

    def test_frozen_route_limits_and_identity(self):
        basis = {"routes": [["VIN", "J1.1", "C1.1", .5, .3, .4]]}
        ev.route_requirements(self.data, self.scope, basis, self.emit)
        self.assertEqual([], self.rows)
        path = self.data["routes"][0]
        self.scope["routes"][0][3:] = [.2, .15, 20]
        path.update(min_width=.2, neck_floor=.15, allow_neck_mm=20)
        self.data["routes"].insert(0, dict(path, min_width=None))
        ev.route_requirements(self.data, self.scope, basis, self.emit)
        for table in ("scope", "manifest"):
            for field in ev.ROUTE_LIMITS:
                self.hit("FAIL", f"{table} {field}")
        self.hit("UNVERIFIED", "manifest min_width")
        self.hit("UNVERIFIED", "duplicate manifest path")
        self.data["routes"].pop(0)
        self.rows.clear()
        basis["routes"][0][3:] = [.2, .15, 20]
        ev.route_requirements(self.data, self.scope, basis, self.emit)
        self.assertEqual([], self.rows)
        self.scope["routes"][0][1:3] = ["C1.1", "J1.1"]
        path["sink"]["pin"] = "U1.1"
        ev.route_requirements(self.data, self.scope, basis, self.emit)
        for clue in ("missing frozen path in scope", "missing frozen path in manifest",
                     "C1.1->J1.1", "J1.1->U1.1"):
            self.hit("UNVERIFIED", clue)

    def test_thermal_sections(self):
        from checks.copper import classify_fill
        from shapely import box, GeometryCollection
        empty = GeometryCollection()
        pad = box(-1, -1, 1, 1)
        solid = box(-2, -2, 2, 2)
        cross = box(-2, -.1, 2, .1).union(box(-.1, -2, .1, 2))
        for mode, fill in (("solid", solid), ("thermal", cross)):
            goal = dict(connection=mode, min_spokes=4, min_spoke_width=.19)
            classify_fill("C", pad, fill, fill.union(pad), empty, goal, .1, self.emit)
            self.hit("INFO", mode)
            self.clean()
        goal["min_spoke_width"] = .3
        classify_fill("C", pad, cross, cross.union(pad), empty, goal, .1, self.emit)
        self.hit("FAIL", "weak thermal")
        surrounded = cross.union(solid.difference(box(-1.2, -1.2, 1.2, 1.2)))
        for offset in (.1, .2, .3):
            self.rows.clear()
            classify_fill("C", pad, surrounded, surrounded.union(pad), empty, goal, offset, self.emit)
            self.hit("FAIL", "weak thermal")
        from shapely.affinity import rotate
        oblique = rotate(cross, 30).union(solid.difference(box(-1.2, -1.2, 1.2, 1.2)))
        self.rows.clear()
        classify_fill("C", pad, oblique, oblique.union(pad), empty, dict(goal, min_spoke_width=.22), .1, self.emit)
        self.hit("REVIEW", "oblique")
        self.clean()
        classify_fill("C", pad, solid, solid, empty, goal, .1, self.emit)
        self.hit("FAIL", "violates thermal")
        self.rows.clear()
        classify_fill("C", pad, solid, solid, cross, goal, .1, self.emit)
        self.hit("REVIEW", "parallel")
        self.clean()
        classify_fill("C", pad, solid, empty, empty, goal, .1, self.emit)
        self.hit("FAIL", "missing copper")

    def test_exit_errors_and_independent_coverage(self):
        from checks.copper import check
        from shapely import box, GeometryCollection
        from shapely.affinity import translate

        pad = box(-1, -1, 1, 1)
        spokes = box(-2, -.1, 2, .1).union(box(-.1, -2, .1, 2))
        other_pad = translate(pad, xoff=7)
        other_fill = translate(box(-2, -2, 2, 2), xoff=7)
        fill = spokes.union(other_fill)
        artwork = dict(top=(fill.union(pad), [pad, other_pad]), bottom=(box(0, 0, 1, 1), []))
        goals = {"C1.1": dict(connection="thermal", min_spoke_width=.19),
                 "C2.1": dict(connection="solid")}
        pads = [dict(ref=ref, num="1", n=ref, x=x, y=0, layer="top")
                for ref, x in (("C1", 0), ("C2", 7))]
        valid = [dict(pin=pin, offset=.1) for pin in goals]
        copper = dict(archive="mock.zip", pads=pads, _connections=goals, exits=valid)
        with patch("checks.copper.fill_layers", return_value=(fill, GeometryCollection())):
            check(copper, artwork, [], [], self.emit)
            self.hit("INFO", "section thermal")
            self.hit("INFO", "section solid")
            self.assertFalse(any(s in ("FAIL", "UNVERIFIED") for s, *_ in self.rows), self.rows)
            goals["C1.1"]["min_spoke_width"] = .30
            for i, bad in enumerate((dict(pin="MISSING.1"), None, dict(pin=[]))):
                self.rows.clear()
                exits = valid[:i] + [bad] + valid[i:]
                disconnected = dict(pads[0], ref="OPEN", x=30)
                check(dict(copper, exits=exits, pads=pads+[disconnected]), artwork, [], [], self.emit)
                self.hit("FAIL", "OPEN.1")
                self.hit("FAIL", "min_spoke_width measured 0.2, required 0.3")
                self.hit("UNVERIFIED", "MISSING.1" if i == 0 else f"exit[{i}]")
                self.hit("INFO", "section solid")
            self.rows.clear()
            check(dict(copper, exits=valid[1:]), artwork, [], [], self.emit)
            self.hit("UNVERIFIED", "missing exit request for independent connection requirement")
            self.clean()
            self.rows.clear()
            check(dict(copper, exits=[dict(valid[0], offset=None), valid[1]]), artwork, [], [], self.emit)
            self.hit("FAIL", "weak thermal")
            self.hit("UNVERIFIED", "invalid dimension or limit")

    def test_native_limit_survives_bad_claim(self):
        board = dict(lines=[[], ["id", "SW", 1, 2, 3, 4, .12/.0254, 1]])
        ev.native_limits(board, {"SW": {"min_width": .15}}, self.emit)
        self.hit("UNVERIFIED", "SW")
        self.hit("FAIL", "native width")

    def test_same_name_conditions(self):
        case = dict(self.data["safety"][0], version="A", guaranteed=False,
                    conditions={"mode": "PWM", "temperature": [0, 40]})
        expected = {case["name"]: case}
        for key, value in (("unit", "mV"), ("window", [0, 20]), ("guaranteed", True),
                           ("mode", "avoid"), ("version", "B"), ("observed", [3, 3]),
                           ("conditions", {"mode": "PWM"}), ("conditions", {"temperature": [0, 40]})):
            self.rows.clear()
            ev.conditions([dict(case, **{key: value})], expected, self.emit)
            self.hit("FAIL", key)
        self.rows.clear()
        ev.conditions([case], expected, self.emit)
        self.clean()
        ev.conditions([], expected, self.emit)
        self.hit("UNVERIFIED", "demo rail")

    def test_branch_and_return(self):
        common = ["V", "A", "B"]
        budgets = {name: dict(amps=amps, supply=[common, ["V", "B", name]],
                              **{"return": [["G", name+"-", "GND"]]})
                   for name, amps in (("J", .4), ("R", .1))}
        def path(net, a, b, current):
            return dict(net=net, source=dict(pin=a), sink=dict(pin=b), current_a=current, segments=[])
        paths = [path(*common, .5), path("V", "B", "J", .4), path("V", "B", "R", .1),
                 path("G", "J-", "GND", .4), path("G", "R-", "GND", .1)]
        ev.currents(paths, budgets, self.emit)
        self.assertEqual([], self.rows)
        paths[0]["current_a"] = .001
        paths[2]["source"]["pin"] = "J"
        paths[1]["current_a"] = .5
        paths[1]["segments"] = [dict(a=[0, 1], b=[0, 0])]
        paths[2]["segments"] = [dict(a=[0, 0], b=[0, 1])]
        ev.currents(paths[:-1], budgets, self.emit)
        self.hit("FAIL", "A->B")
        self.hit("UNVERIFIED", "J->R")
        self.hit("UNVERIFIED", "R-->GND")
        self.hit("REVIEW", "upper bound")
        self.hit("REVIEW", "repeated copper")

    def test_access_pose_and_holes(self):
        part = dict(ref="SW", x=3, y=3, w=1, h=1, native_rot=90, native_lock=False,
                    side="bottom", locked=True)
        cur = dict(parts=[part], access={"SW": [4, 2]}, keepouts=[dict(name="H", circle=[2, 2, 1])])
        layout = dict(baseline=deepcopy(cur), current=cur)
        board = dict(pcb={"SW": ["id", 3/.0254, 4/.0254, 90, 2, False]}, holes=[])
        intent = dict(parts={"SW": dict(offset=[1, 0], fixed=True, at=[3, 3], access=[4, 2])},
                      holes={"H": dict(limits=[1, 1, 2, 2], radius=1)})
        ev.mechanical(layout, board, intent, self.emit)
        self.hit("REVIEW", "trial hole")
        self.clean()
        self.rows.clear()
        part.update(side="top", native_rot=0, native_lock=True)
        intent["holes"]["H"] = dict(at=[1, 1], diameter=1, radius=1)
        cur["access"].clear()
        ev.mechanical(layout, board, intent, self.emit)
        for key in ("moved after freeze", "side", "native_lock", "native_rot"):
            self.hit("FAIL", key)
        self.hit("UNVERIFIED", "operation area")
        cur["keepouts"].clear()
        ev.mechanical(layout, board, intent, self.emit)
        self.hit("UNVERIFIED", "H")

    def test_malformed_pose_does_not_hide_independent_findings(self):
        part = dict(ref="J2", x=2, y=3, w=1, h=1, rot=90, native_rot=None,
                    native_lock=True, side="bottom", locked=False)
        cur = dict(parts=[{"ref": "R2"}, part])
        layout = dict(baseline=deepcopy(cur), current=cur)
        board = dict(pcb={"J2": ["id", 3/.0254, 3/.0254, 0, 1, False]}, holes=[])
        intent = dict(parts={"J2": dict(offset=[0, 0], fixed=True, at=[3, 3],
                                        zero_deg=0, access=[4, 2])})
        ev.mechanical(layout, board, intent, self.emit)
        for clue in ("baseline differs from fixed decision", "current differs from fixed decision",
                     "centre differs from native pose", "envelope rotation", "side differs", "native_lock differs"):
            self.hit("FAIL", clue)
        for clue in ("native_rot", "operation area", "neighbour"):
            self.hit("UNVERIFIED", clue)

    def test_outline_origin_and_legacy_coordinates(self):
        def native(x, y):
            return dict(pcb={}, outline=[("id", {"polygon": {
                "polygon": ["R", x/.0254, (y+40)/.0254, 50/.0254, 40/.0254, 0, 0]
            }})])

        b = dict(w=50, h=40)
        layout = dict(current=dict(board=b, parts=[]))
        for coords, origin in (({}, [0, 0]), (dict(x=-25, y=-20), [-25, -20]),
                               (dict(origin=[-25, -20]), [-25, -20])):
            self.rows.clear()
            layout["current"]["board"] = dict(b, **coords)
            ev.mechanical(layout, native(*origin), dict(outline=[*origin, 50, 40]), self.emit)
            self.clean()
        layout["current"]["board"]["x"] = 0
        ev.mechanical(layout, native(-25, -20), dict(outline=[-25, -20, 50, 40]), self.emit)
        self.hit("FAIL", "board.origin conflicts with board.x")
        self.rows.clear()
        del layout["current"]["board"]["x"]
        ev.mechanical(layout, native(-25, -20), dict(outline=[0, 0, 50, 40]), self.emit)
        self.hit("FAIL", "board differs from mechanical decision")

    def test_reopen_copy(self):
        a, b = (dict(readback=[p, p]) for p in ("a", "b"))
        with patch("checks.evidence.digest", return_value="same"):
            ev.events(dict(current=a, reopened=b, editable=True), self.emit)
        self.hit("UNVERIFIED", "identical raw")
        self.hit("UNVERIFIED", "editable")

    def test_frame_text_wire_and_occlusion(self):
        frame, wire = '<rect x="1" y="3"/>', '<line x1="3"/>'
        def doc(items):
            return '<svg><text>禁止接地夹</text>'+items+'</svg>'
        before = doc(frame+wire)
        compare_text(before, doc(wire+frame), self.emit)
        self.assertTrue(all(s == "INFO" for s, *_ in self.rows))
        for old, new, status, clue in ((frame, "", "REVIEW", "rect"), ('x="1"', 'x="2"', "REVIEW", "rect"),
                                       (wire, "", "REVIEW", "line"), ("禁止", "允许", "FAIL", "禁止")):
            self.rows.clear()
            compare_text(before, before.replace(old, new), self.emit)
            self.hit(status, clue)
        overlap({"pin 1": [0, 0, 2, 2], "warning": [1, 1, 4, 4]}, self.emit)
        self.hit("REVIEW", "pin 1")
