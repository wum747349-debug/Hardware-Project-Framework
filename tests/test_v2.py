"""V2 offline counterexamples. Synthetic geometry is not a client capture."""
from pathlib import Path
import unittest

from checks.__main__ import read, run
from checks import probes
from checks.coverage import compare_text, native_width


class Upgrade(unittest.TestCase):
    def setUp(self):
        self.data = read(Path(__file__).parent / "fixtures/board.json")
        self.rows = []

    def emit(self, status, obj, detail):
        self.rows.append((status, obj, detail))

    def hit(self, status, clue, rows=None):
        items = self.rows if rows is None else [(r["status"], r["object"], r["detail"]) for r in rows]
        self.assertTrue(any(s == status and clue in str((o, d)) for s, o, d in items), items)

    def test_t16_scope(self):
        spec = read(Path(__file__).parent / "fixtures/scope.json")
        base = run(self.data, spec)
        self.assertFalse(any(r["status"] == "FAIL" for r in base))
        self.hit("UNVERIFIED", "readback", base)
        for key in ("placement", "routes", "rules", "schematic", "copper"):
            subset = dict(self.data)
            subset.pop(key)
            self.assertFalse(any(r["status"] in ("FAIL", "UNVERIFIED") for r in run(subset)))
            self.hit("UNVERIFIED", "missing section " + key, run(subset, spec))
        self.data["safety"][0]["observed"] = [4, 5]
        spec["na"] = {"safety": "no data"}
        self.hit("FAIL", "demo rail", run(self.data, spec))
        self.hit("UNVERIFIED", "na", run(self.data, spec))

    def test_scope_with_bad_evidence(self):
        spec = read(Path(__file__).parent / "fixtures/scope.json")
        spec["target"].update(project="other", revision="old")
        del spec["basis"], self.data["pins"]
        rows = run(self.data, spec)
        self.hit("FAIL", "identity mismatch", rows)
        self.hit("FAIL", "stale task revision", rows)
        self.hit("UNVERIFIED", "basis", rows)

    def test_t17_t21_objects(self):
        spec = read(Path(__file__).parent / "fixtures/scope.json")
        for clue in ("local J1.1", "route VIN", "rule VIN"):
            self.assertFalse(any(clue in r["detail"] for r in run(self.data, spec)))
        self.data["schematic"]["local"] = [["J1.2", "C1.2"]]
        self.data["routes"][0]["sink"]["pin"] = "J9.9"
        self.data["rules"]["requirements"]["VIN"]["min_width"] = .2
        result = run(self.data, spec)
        self.hit("UNVERIFIED", "local J1.1", result)
        self.hit("UNVERIFIED", "route VIN J1.1 C1.1", result)
        self.hit("FAIL", "rule VIN", result)

    def test_t18_native(self):
        board = {"nr": [{"type": "net", "name": "VIN", "Track": "default"}],
                 "rules": {"config": {"Physics": {"Track": {"one": {
                     "unit": "mm", "isSetDefault": True,
                     "form": {"status": 1, "data": {"1": {"minValue": .5}}}}}}}}}
        board["lines"] = [["id", "VIN", 0, 0, 1, 0, .6/.0254, 1]]
        native_width(self.data, board, self.emit)
        self.assertFalse(any(r[0] != "INFO" for r in self.rows))
        self.data["rules"]["effective"]["VIN"]["min_width"] = .3
        self.data["routes"][0]["effective_min"] = .3
        native_width(self.data, board, self.emit)
        self.hit("FAIL", "VIN native")
        self.hit("FAIL", "VIN J1.1-C1.1 native")
        self.rows.clear()
        self.data["routes"] = []
        self.data["rules"]["requirements"] = None
        native_width(self.data, board, self.emit)
        self.hit("FAIL", "VIN native")
        board["nr"][0]["Track"] = "unknown"
        native_width(self.data, board, self.emit)
        self.hit("UNVERIFIED", "VIN")

    def test_t19_text(self):
        a, b = '<text x="1">No hot plug</text>', '<text x="2">VIN</text>'
        wrap = lambda x: '<svg>' + x + '</svg>'
        compare_text(wrap(a+b), wrap(b+a), self.emit)
        self.assertFalse(any(r[0] == "FAIL" for r in self.rows))
        compare_text(wrap(a+b), wrap(a.replace("No", "Allow")+b), self.emit)
        self.hit("FAIL", "No hot plug")
        self.rows.clear()
        compare_text(wrap(a), wrap('<g transform="translate(1)">'+a+'</g>'), self.emit)
        self.hit("REVIEW", "No hot plug")

    def test_t20_placeholder(self):
        d = self.data["delivery"]
        for value in ("placeholder", "f"*64):
            for key in ("current", "reopened"):
                d[key]["content"] = value
            self.hit("UNVERIFIED", "readback", run({"delivery": d}))

    def test_t22_boxes(self):
        boxes = {"U1.9": [1, 1, 2, 2], "note": [2, 1, 3, 2]}
        probes.overlap(boxes, self.emit)
        self.assertFalse(self.rows)
        boxes["note"][0] = 1.9
        probes.overlap(boxes, self.emit)
        self.hit("REVIEW", "U1.9")
        self.hit("REVIEW", "note")

    def test_t23_pin(self):
        sch = {"s": {"J1": [None]*5 + [[["2", "", 3, 1]]]}, "w": [["w1", "VIN", [0, 0, 4, 0]]]}
        probes.crossings(sch, self.emit)
        self.assertFalse(self.rows)
        sch["s"]["J1"][5][0][3] = 0
        probes.crossings(sch, self.emit)
        self.hit("REVIEW", "J1.2")
        self.data["pins"]["schematic"][2]["n"] = "VIN"
        self.hit("FAIL", "J1", run(self.data))

    def test_t24_label(self):
        s = self.data["schematic"]
        s["nets"].update({"J1.2": "GND", "C1.2": "GND"})
        self.assertFalse(any(r["status"] in ("FAIL", "REVIEW") for r in run(self.data)))
        s["wires"].pop()
        self.hit("REVIEW", "label jump", run(self.data))

    def test_t25_t26_trial(self):
        for name in ("C1.1-U1.2", "C1.2-U1.1"):
            probes.trial(name, [[1, 2], [5, 2]], .3, .15, {"R1": [2, 3, 3, 4]}, 1.4, self.emit)
        self.assertFalse(any(r[0] == "REVIEW" for r in self.rows))
        probes.trial("C1.2-U1.1", [[1, 2], [5, 2]], .3, .15, {"R1": [2, 2.2, 3, 3]}, 1.4, self.emit)
        self.hit("REVIEW", "R1")
        probes.trial("C1.2-U1.1", [[1, 2], [1, 4], [5, 4], [5, 2]], .3, .15,
                     {"R1": [2, 2.2, 3, 3]}, 1.4, self.emit)
        self.hit("REVIEW", "detour")

    def test_t27_t28_copper(self):
        c = self.data["copper"]
        c["returns"] = [{"name": "J1.2-C1.2", "net": "GND", "side": "top", "points": [[3, 5], [7, 5]]}]
        self.assertFalse(any(r["status"] in ("FAIL", "REVIEW", "UNVERIFIED") for r in run(self.data)))
        c["returns"][0]["net"] = "VIN"
        self.hit("FAIL", "reference start", run(self.data))
        c["returns"][0]["net"] = "GND"
        top = c["layers"]["top"]
        # Signal slot cuts the direct return but copper remains connected above it.
        c["layers"]["top"] = top.replace("2 4.7,8 4.7", "2 4.7,4 4.7,4 5.1,6 5.1,6 4.7,8 4.7")
        rows = run(self.data)
        self.hit("REVIEW", "reference interruption", rows)
        self.assertFalse(any(r["status"] == "FAIL" for r in rows))
        c["layers"]["top"] = top
        c["pour"] = "GND"
        c["layers"]["top"] = c["layers"]["top"].replace(
            "8 4.7,8 5.3,2 5.3,2 4.7", "4 4.7,4 5.3,2 5.3,2 4.7)),((6 4.7,8 4.7,8 5.3,6 5.3,6 4.7")
        self.hit("REVIEW", "J1.2-C1.2", run(self.data))
        self.hit("FAIL", "split", run(self.data))
        c["layers"]["top"] = "unsupported"
        self.hit("UNVERIFIED", "manufacturing", run(self.data))

    def test_t29_region(self):
        regions = [{"name": "fan", "layer": 1, "bounds": [0, 0, 3, 3], "min": .2}]
        probes.region("VIN", 2, [[1, 1], [2, 1]], .5, .5, .4, regions, self.emit)
        self.assertFalse(any(r[0] == "FAIL" for r in self.rows))
        probes.region("VIN", 1, [[1, 1], [2, 1]], .45, .5, .4, regions, self.emit)
        self.assertFalse(any(r[0] == "FAIL" for r in self.rows))
        probes.region("VIN", 1, [[1, 1], [2, 1]], .3, .5, .4, regions, self.emit)
        self.hit("INFO", "fan")
        self.hit("FAIL", "project")
        probes.region("VIN", 1, [[1, 1], [4, 1]], .5, .5, .4, regions, self.emit)
        self.hit("UNVERIFIED", "boundary")

    def test_t30_exit(self):
        c = self.data["copper"]
        c["exits"] = [{"pin": "J1.2", "offset": .1, "bounds": [2, 4.7, 3.5, 5.3],
                       "thermal": {"heat": "model A", "paste": "drawing B", "goal": .5}}]
        result = run(self.data)
        self.assertFalse(any(r["status"] in ("FAIL", "UNVERIFIED") for r in result))
        c["exits"][0]["thermal"] = {"goal": .7}
        self.hit("REVIEW", "one narrow", run(self.data))
        self.hit("UNVERIFIED", "paste", run(self.data))
