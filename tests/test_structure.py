import sys
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from project import create, transition
from snapshot import REPO, verify
from validate_project_repository import validate, REQUIRED


class Structure(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = root = Path(tmp.name) / "项目"
        self.meta = dict(repository=REPO, release="development-v2.0.0", commit="a" * 40)
        self.args = root, self.meta, "触点"
        create(*self.args, "R0", "私有云", (ROOT / "examples/requirements_zh.md").read_text("utf8"))

    def test_initial_state_and_final_rollback(self):
        self.assertEqual(set(REQUIRED), {p.name for p in self.root.iterdir()})
        for ready, expected in [(True, "READY"), (False, "NOT READY")]:
            self.assertEqual(expected, transition(*self.args, 2, "initial", ready, False, ""))
        self.assertEqual("NOT READY", transition(*self.args, 2, "initial", False, True, ""))
        self.assertEqual((1, "Bootstrap Draft"), validate(*self.args, first=True))
        transition(*self.args, 2, "initial", True, True, "器件")
        self.assertRaises(ValueError, transition, *self.args, 3, "advance", True, True, "电路")
        self.assertEqual((2, "Initialized"), validate(*self.args))

    def test_negative(self):
        for name, change in [
            ("README.md", "\nCurrent Stage: Stage 6"), ("requirements.md", "\nDRC: PASS"),
            ("references.md", "\n[外部](../x)"), ("design_notes.md", "\n{{PROJECT}}"),
            ("AGENTS.md", "\nCurrent Stage: Stage 2"), ("README.md", "\nD:\\other\\data"),
            ("docs/pcb_review.md", "旧记录"), ("hardware/bom.csv", "part")]:
            p = self.root / name
            p.parent.mkdir(exist_ok=True)
            saved = p.read_bytes() if p.exists() else None
            with p.open("a", encoding="utf8") as f:
                f.write(change)
            with self.subTest(name=name), self.assertRaises(ValueError):
                validate(*self.args)
            if saved is None:
                p.unlink()
            else:
                p.write_bytes(saved)
        self.assertRaises(ValueError, validate, self.root, dict(self.meta, commit="b" * 40))
        self.assertRaises(ValueError, validate, self.root, dict(self.meta, release="development-v2.1.0"))
        self.assertRaises(ValueError, validate, self.root, self.meta, "另一项目")

    def test_return_from_six(self):
        transition(*self.args, 2, "initial", True, True, "选型")
        for n, names in enumerate([["docs/component_selection.md"],
                                   ["hardware/source.md", "hardware/BOM.csv", "docs/module_design/input.md"],
                                   ["docs/schematic_review.md"], ["docs/pcb_design_rules.md"]], 3):
            for name in names:
                p = self.root / name
                p.parent.mkdir(exist_ok=True, parents=True)
                p.write_text("原版记录", "utf8")
            transition(*self.args, n, "advance", True, True, "推进")
        history = self.root / "docs/pcb_review.md"
        history.write_text("A 版交付。变更固定孔后原机械及布线结论失效，待复审。", "utf8")
        binding = (self.root / "FRAMEWORK.md").read_bytes()
        self.assertEqual("Stage 1", transition(*self.args, 1, "rollback", False, True, "核孔位"))
        self.assertEqual("NOT READY", transition(*self.args, 2, "advance", False, True, ""))
        self.assertEqual((1, "Initialized"), validate(*self.args))
        self.assertRaises(ValueError, validate, *self.args, first=True)
        self.assertEqual("Stage 2", transition(*self.args, 2, "advance", True, True, "核选型影响"))
        self.assertEqual(binding, (self.root / "FRAMEWORK.md").read_bytes())
        self.assertIn("失效", history.read_text("utf8"))

    def test_local_isolation(self):
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        for p in (self.root, ROOT):
            probe = p / ".tools/isolation-demo/private.zip"
            probe.parent.mkdir(parents=True, exist_ok=True)
            with probe.open("xb") as f:
                f.write(b"synthetic")
            self.addCleanup(probe.unlink)
            subprocess.run(["git", "-C", str(p), "check-ignore", "-q", str(probe)], check=True)
            self.assertFalse(subprocess.check_output(["git", "-C", str(p), "ls-files", ".tools"]))
        validate(*self.args)
