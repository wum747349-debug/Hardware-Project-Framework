from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from checks.example import assemble, save
from checks.evidence import digest
from checks.__main__ import read, run


class Bundle(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "coupon"
        self.data, self.scope, self.basis = assemble(self.root)

    def rows(self):
        return run(self.data, self.scope, self.basis)

    def test_batch(self):
        rows = self.rows()
        self.assertFalse([r for r in rows if r["status"] == "FAIL"])
        for clue in ("identical raw", "session observation", "simulation is not evidence"):
            self.assertTrue(any(clue in r["detail"] and r["status"] == "UNVERIFIED" for r in rows))
        self.data["copper"]["sha256"] = "0"*64
        self.assertIn("archive not bound", str(self.rows()))
        self.basis["sources"][0]["file"] = str(self.root / "missing")
        self.data["safety"][0]["observed"] = [4, 5]
        self.assertTrue({"FAIL", "UNVERIFIED"} <= {r["status"] for r in self.rows()})

    def test_bad_sibling_does_not_hide_frozen_conflicts(self):
        source, = self.basis["sources"]
        self.basis["devices"]["J1"]["part"] = "CONFLICT"

        def failures(rows):
            return sorted((r["object"], r["detail"]) for r in rows if r["status"] == "FAIL")

        expected = failures(self.rows())
        self.assertEqual(6, len(expected))  # upstream, three declarations, two native views
        broken = self.root / "broken.json"
        broken.write_text("{", encoding="utf8")
        for bad in (None, dict(source, file=str(self.root / "missing")),
                    dict(source, sha256="0" * 64), dict(source, file=str(broken), sha256=digest(broken))):
            for sources in ([bad, source], [source, bad]):
                with self.subTest(sources=sources):
                    self.basis["sources"] = sources
                    rows = self.rows()
                    self.assertEqual(expected, failures(rows))
                    self.assertTrue(any(r["status"] == "UNVERIFIED" and r["object"].startswith("source[")
                                        for r in rows))
        self.basis["sources"] = [None, dict(source, sha256="0" * 64)]
        rows = self.rows()
        self.assertFalse(failures(rows))
        self.assertIn("no verified upstream", str(rows))

    def test_unrelated_source_does_not_restore_missing_decision(self):
        src = self.basis["sources"][0]
        self.basis["devices"]["J1"]["part"] = "CONFLICT"
        self.basis["sources"] = [dict(src, sha256="0" * 64), dict(src, format="document")]
        rows = self.rows()
        self.assertFalse(any(r["status"] == "FAIL" for r in rows))
        self.assertIn("no independently frozen devices", str(rows))

    def test_missing_cam_does_not_hide_design_failure(self):
        del self.data["copper"]["archive"]
        self.data["safety"][0]["observed"] = [4, 5]
        rows = self.rows()
        self.assertTrue(any(r["status"] == "UNVERIFIED" and r["section"] == "coverage"
                            and r["object"] == "copper" for r in rows))
        self.assertTrue(any(r["status"] == "FAIL" and r["section"] == "safety" for r in rows))

    def test_common_wrong_pin(self):
        for view in ("pcb", "schematic", "intent"):
            for pin in self.data["pins"][view]:
                if pin["ref"] == "J2" and pin["num"] == "1":
                    pin["n"] = "RET"
        self.assertTrue(any(r["status"] == "FAIL" and "frozen endpoint" in r["detail"]
                            for r in self.rows()))
        del self.data["pins"]["intent"]
        self.assertTrue(any(r["status"] == "UNVERIFIED" and "intent" in r["detail"]
                            for r in self.rows()))

    def freeze_devices(self, specs):
        src = self.basis["sources"][0]
        upstream = read(src["file"])
        if specs is None:
            del upstream["devices"], self.basis["devices"]
        else:
            upstream["devices"] = self.basis["devices"] = specs
        save(Path(src["file"]), upstream)
        src["sha256"] = digest(src["file"])

    def test_common_wrong_device(self):
        specs = self.basis["devices"]
        specs["J1"] = dict(part="OTHER", footprint="OTHER-FOOTPRINT")
        self.freeze_devices(specs)
        rows = self.rows()
        for view in ("declared intent", "declared schematic", "declared pcb", "native schematic", "native pcb"):
            for key in ("part", "footprint"):
                self.assertTrue(any(r["status"] == "FAIL" and r["object"] == "J1"
                                    and r["detail"].startswith(f"{view} {key} ") for r in rows))
        del self.data["pins"]["devices"]
        rows = self.rows()
        self.assertTrue(any(r["status"] == "UNVERIFIED" and "declared" in r["object"] for r in rows))
        self.assertEqual(4, sum(r["status"] == "FAIL" and r["detail"].startswith("native ") for r in rows))

    def test_independent_native_fields(self):
        sch, pcb = map(Path, self.data["pins"]["readback"])
        a, b = read(sch), read(pcb)
        net = json.loads(a["value"]["net"])
        net["components"]["id-J1"]["props"].update({"Manufacturer Part": None, "FootprintName": "BAD"})
        a["value"]["net"] = json.dumps(net)
        b["value"]["parts"][1][1] = "SUBSTITUTE"
        b["value"]["parts"][1][3] = {}
        save(sch, a)
        save(pcb, b)
        rows = [r for r in self.rows() if r["section"] == "engineering"]
        for ref, view, key in (("J1", "schematic", "footprint"), ("J2", "pcb", "part")):
            self.assertTrue(any(r["status"] == "FAIL" and r["object"] == ref
                                and f"native {view} {key}" in r["detail"] for r in rows))
        for obj in ("J1 native schematic part", "J2 native pcb footprint"):
            self.assertTrue(any(r["status"] == "UNVERIFIED" and obj == r["object"] for r in rows))

    def test_partial_and_legacy_devices(self):
        self.freeze_devices(None)
        rows = self.rows()
        self.assertFalse(any(r["status"] == "FAIL" for r in rows))
        self.assertTrue(any(r["status"] == "UNVERIFIED" and "frozen devices" in r["detail"] for r in rows))
        self.freeze_devices({"J1": None, "J2": {"footprint": "REQUIRED"}})
        pins = self.data["pins"]
        pins["devices"]["J2"]["intent"]["part"] = None
        path = Path(pins["readback"][1])
        pcb = read(path)
        pcb["value"]["parts"].insert(0, [])
        save(path, pcb)
        rows = self.rows()
        for ref in ("J1", "J2"):
            self.assertTrue(any(r["status"] == "UNVERIFIED" and ref in r["object"]
                                and "part" in r["object"] for r in rows))
        self.assertTrue(any(r["status"] == "FAIL" and r["object"] == "J2"
                            and "native pcb footprint" in r["detail"] for r in rows))
        self.assertFalse(any(r["status"] == "FAIL" and "part " in r["detail"] for r in rows))

    def test_missing_fields_are_not_mismatches(self):
        pins = self.data["pins"]
        pins["devices"]["J2"]["intent"]["footprint"] = None
        pins["devices"]["J1"]["pcb"] = {}
        rows = self.rows()
        self.assertFalse(any(r["status"] == "FAIL" for r in rows))
        self.assertTrue(any(r["status"] == "UNVERIFIED" and "J2 declared intent footprint" in r["object"]
                            for r in rows))
        pins["devices"]["J2"]["intent"]["part"] = "WRONG"
        self.assertTrue(any(r["status"] == "FAIL" and "declared intent part" in r["detail"]
                            for r in self.rows()))

    def test_approved_rename_uses_current_frozen_refs(self):
        pins = self.data["pins"]
        pins["rename"] = {"X1": "J1"}
        for row in pins["intent"]:
            if row["ref"] == "J1":
                row["ref"] = "X1"
        self.assertFalse(any(r["status"] == "FAIL" or "frozen" in r["object"] for r in self.rows()))
        pins["intent"][0]["n"] = "OTHER"
        self.assertTrue(any(r["status"] == "FAIL" and "frozen endpoint" in r["detail"]
                            for r in self.rows()))
        pins["rename"]["X1"] = "J2"
        self.assertTrue(any(r["status"] == "UNVERIFIED" and "duplicate" in r["detail"] for r in self.rows()))

    def test_rebind(self):
        from checks.bind import bind
        old = deepcopy(self.basis)
        target = dict(self.scope["target"], revision="b"*64)
        new = bind(self.basis, target, self.root / "model.zip")
        self.assertEqual(old, self.basis)
        self.assertEqual(new["routes"], old["routes"])
        self.assertEqual(new["rules"], old["rules"])
        self.assertNotEqual(old["target"], new["target"])
        self.assertRaises(ValueError, bind, self.basis, dict(target, board="other"), self.root / "model.zip")
        self.scope["routes"][0][3] = self.data["routes"][0]["min_width"] = .2
        self.assertIn("differs from approved", str(self.rows()))
        self.basis["routes"][0][3] = .2
        self.assertIn("decision differs from upstream", str(self.rows()))
