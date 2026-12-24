from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from checks.example import assemble
from checks.__main__ import run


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
