import unittest

from shapely import LineString, Point, Polygon, box

from checks.preview import copper_for_layer, inspect
from checks.probes import silk_clearance


class PreviewChecks(unittest.TestCase):
    def setUp(self):
        self.trace = LineString([(0, 0), (10, 0)]).buffer(0.5)
        self.pad = box(-1, -1, 1, 1)
        self.plane = box(0, -2, 10, 2)
        self.round_hole = Point(0, 0).buffer(0.25)
        self.slot = LineString([(4, 0), (6, 0)]).buffer(0.25)
        self.holes = [self.round_hole, self.slot]

    def results(self, source, drawn, **kwargs):
        rows = []
        holes = kwargs.pop("holes", self.holes)
        inspect(source, drawn, holes, lambda *row: rows.append(row), **kwargs)
        return rows

    def test_unions_overlapping_copper_and_subtracts_round_hole_and_slot(self):
        shapes = [self.trace, self.pad, self.plane]
        result = copper_for_layer(shapes, self.holes)
        # All drill polygons lie completely inside the undrilled union.
        undrilled = self.trace.union(self.pad).union(self.plane)
        self.assertAlmostEqual(result.area, undrilled.area - sum(h.area for h in self.holes))
        for hole in self.holes:
            self.assertEqual(result.intersection(hole).area, 0)

        source = {"top": shapes, "bottom": [self.trace], "inner": []}
        drawn = {"top": result, "bottom": copper_for_layer([self.trace], self.holes), "inner": []}
        self.assertEqual([row[:2] for row in self.results(source, drawn)],
                         [("PASS", "top"), ("PASS", "bottom"), ("PASS", "inner")])

    def test_detects_raw_trace_and_pad_in_drills_despite_missing_layer(self):
        source = {"top": [self.trace, self.pad], "bottom": [self.plane]}
        # This is the actual shape handed to the painter before the drill cut.
        drawn = {"top": [self.trace, self.pad]}
        rows = self.results(source, drawn)
        self.assertEqual([row[:2] for row in rows], [("FAIL", "top"), ("UNVERIFIED", "bottom")])
        self.assertIn("drill openings", rows[0][2])

    def test_detects_copper_put_on_wrong_layer(self):
        source = {"top": self.pad, "bottom": self.plane}
        drawn = {"top": self.plane, "bottom": self.pad, "unknown": self.trace}
        rows = self.results(source, drawn, holes=[])
        for layer in ("top", "bottom"):
            self.assertTrue(any(status == "FAIL" and name == layer and "missing copper" in detail
                                for status, name, detail in rows), rows)
            self.assertTrue(any(status == "FAIL" and name == layer and "extra copper" in detail
                                for status, name, detail in rows), rows)
        self.assertTrue(any(status == "FAIL" and name == "unknown" and "unexpected layer" in detail
                            for status, name, detail in rows), rows)

    def test_distinguishes_blank_copper_from_missing_evidence(self):
        source = {"top": self.pad, "bottom": self.pad}
        rows = self.results(source, {"top": Polygon()}, holes=[])
        self.assertEqual([row[:2] for row in rows], [("FAIL", "top"), ("UNVERIFIED", "bottom")])
        self.assertIn("missing copper", rows[0][2])

    def test_invalid_layer_does_not_hide_independent_defect(self):
        degenerate = Polygon([(0, 0), (1, 0), (2, 0)])
        for unsupported in (Point(0, 0), degenerate, Polygon([(0, 0, 1), (1, 0, 1), (0, 1, 1)])):
            with self.subTest(geometry=unsupported):
                rows = self.results({"bottom": self.pad, "top": self.pad},
                                    {"bottom": unsupported, "top": self.pad})
                self.assertEqual([row[:2] for row in rows],
                                 [("UNVERIFIED", "bottom"), ("FAIL", "top")])
                self.assertIn("drill openings", rows[1][2])

    def test_missing_drill_evidence_cannot_claim_pass_or_hide_extra_copper(self):
        source = {"top": self.pad, "bottom": self.pad}
        rows = self.results(source, {"top": self.pad, "bottom": self.plane}, holes=None)
        self.assertEqual([row[:2] for row in rows],
                         [("UNVERIFIED", "drills"), ("FAIL", "bottom")])
        self.assertIn("extra copper", rows[1][2])

    def test_silk_uses_project_minimum_and_separate_preference(self):
        def statuses(x, windows=self.pad, **limits):
            rows = []
            silk_clearance("legend", box(x, 0, x + 1, 1), windows,
                           lambda status, *_: rows.append(status), **limits)
            return rows

        self.assertEqual(statuses(1.5, minimum=.5), ["INFO"])
        self.assertEqual(statuses(1.5, minimum=.5, preferred=.6), ["REVIEW"])
        self.assertEqual(statuses(1.5, minimum=.6), ["FAIL"])
        self.assertEqual(statuses(.9), ["FAIL"])
        self.assertEqual(statuses(1.5), ["UNVERIFIED"])
        self.assertEqual(statuses(1.5, None, minimum=.5), ["UNVERIFIED"])
        self.assertEqual(statuses(1.5, [], minimum=.5), ["INFO"])

    def test_silk_preserves_conflicts_with_damaged_geometry(self):
        from shapely import MultiPolygon

        bad = Polygon([(0, 0), (2, 2), (2, 0), (0, 2)])
        ink = box(0, 0, 1, 1)
        for left in (.7, 1.1, 1.25):
            window = box(left, 0, 2, 1)
            expected = ["UNVERIFIED"] + (["FAIL"] if left < 1.25 else [])
            group = MultiPolygon([window, bad])
            for mixed in ([window, bad], [bad, window], group, [group]):
                for strokes, openings in ((ink, mixed), (mixed, ink)):
                    with self.subTest(left=left, strokes=strokes, openings=openings):
                        rows = []
                        silk_clearance("legend", strokes, openings,
                                       lambda status, *_: rows.append(status), minimum=.25)
                        self.assertCountEqual(set(rows), expected)
                        self.assertEqual(rows.count("FAIL"), expected.count("FAIL"))

    def test_silk_invalid_inventory_is_not_an_empty_side(self):
        for ink, windows in ((self.pad, [None]), ([None], self.pad), ([None], []),
                             ([None], [None]), ([], self.pad), (self.pad, {})):
            rows = []
            silk_clearance("legend", ink, windows, lambda *row: rows.append(row), minimum=.25)
            self.assertEqual({r[0] for r in rows}, {"UNVERIFIED"})
            if ink == [None] and windows == [None]:
                self.assertEqual([r[1] for r in rows], ["legend/silk[0]", "legend/mask[0]"])

    def test_area_tolerance_is_explicit(self):
        extra = box(1, -1, 1.0001, 1)
        source = {"top": self.pad}
        drawn = {"top": [self.pad, extra]}
        self.assertEqual(self.results(source, drawn, holes=[])[0][0], "FAIL")
        self.assertEqual(self.results(source, drawn, holes=[], area_tol_mm2=0.001)[0][0], "PASS")


if __name__ == "__main__":
    unittest.main()
