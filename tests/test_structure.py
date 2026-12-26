import json
import sys
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from project import create, transition
from records import capture, directory, select_trial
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

    def test_reserved_fields_and_prose(self):
        req = self.root / "requirements.md"
        req.write_text("验收要求 DRC Result: PASS\nDRC Result: UNVERIFIED\n测试结果：未测\n"
                       "Test Result: must pass after assembly\n历史依据为旧版 DRC: PASS", "utf8")
        validate(*self.args, first=True)
        for i, claim in enumerate(("DRC Result: PASS", "Test Result: PASS", "ERC Status: Passed",
                      "Manufacturing Result: Completed", "Bring-up Status: Complete",
                      "- **DRC Result:** PASS", "实测结果：已通过")):
            with self.subTest(claim=claim), self.assertRaisesRegex(ValueError, "premature result"):
                create(self.root.parent / str(i), self.meta,
                       "触点", "A", "离线", claim)
        for name in ("README.md", "requirements.md"):
            path = self.root / name
            original = path.read_text("utf8")
            for alias in ("Current Project Stage: Stage 6", "当前阶段：Stage 7", "- 当前项目阶段: Stage 5"):
                path.write_text(original + "\n" + alias, "utf8")
                with self.subTest(name=name, alias=alias), self.assertRaisesRegex(ValueError, "stage owner"):
                    validate(*self.args)
            path.write_text(original, "utf8")

    def test_table_declarations_and_history(self):
        req = self.root / "requirements.md"
        ordinary = "| 验收目标 | DRC Result: PASS |\n| 实测结果 | 未测 |\n"
        req.write_text(ordinary, "utf8")
        validate(*self.args, first=True)
        for claim in ("| DRC Result | PASS |", "| DRC Result: PASS | 备注 |", "**测试结果** | 已通过",
                      "| `Current Stage` | Stage 6 |", "| 当前项目阶段 | Stage 5 | 旧 |"):
            req.write_text(ordinary + claim, "utf8")
            with self.subTest(claim=claim), self.assertRaises(ValueError):
                validate(*self.args)
        req.write_text(ordinary, "utf8")
        transition(*self.args, 2, "initial", True, True, "选型")
        req.write_text("旧版结果\n| DRC Result | PASS |", "utf8")
        transition(*self.args, 1, "rollback", False, True, "复核")
        self.assertEqual((1, "Initialized"), validate(*self.args))

    def test_transition_updates_only_owned_fields(self):
        readme = self.root / "README.md"
        binding = self.root / "FRAMEWORK.md"
        old = readme.read_text("utf8").replace("Current Stage:", "current stage ：")
        old = old.replace("Next: 核对需求基线", "NEXT：   核对需求基线  ")
        note = "示例 Current Stage: Stage 1 和 Next: 核对需求基线"
        readme.write_text(old + "\n" + note, "utf8")
        binding.write_text(binding.read_text("utf8").replace("Initialization Status: ",
                                                            "Initialization Status ：  "), "utf8")
        self.assertEqual("Stage 2", transition(*self.args, 2, "initial", True, True, "选型"))
        text = readme.read_text("utf8")
        self.assertIn("current stage ： Stage 2", text)
        self.assertIn("NEXT：   选型  ", text)
        self.assertIn(note, text)
        self.assertEqual((2, "Initialized"), validate(*self.args))

    def test_stage_four_requires_separate_traceable_inputs(self):
        transition(*self.args, 2, "initial", True, True, "选型")
        (self.root / "docs/module_design").mkdir(parents=True)
        (self.root / "docs/component_selection.md").write_text("器件", "utf8")
        transition(*self.args, 3, "advance", True, True, "画图")
        (self.root / "docs/module_design/power.md").write_text("电源", "utf8")
        (self.root / "hardware").mkdir()
        (self.root / "hardware/preview.txt").write_text("preview", "utf8")
        readme = self.root / "README.md"
        old = readme.read_text("utf8")
        advance = (*self.args, 4, "advance", True, True, "审查")

        def reject(fields):
            readme.write_text(old + "\n" + fields, "utf8")
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                transition(*advance)
            self.assertEqual((3, "Initialized"), validate(*self.args))

        reject("")
        bom = "BOM: hardware/list.tsv"
        source = "Design Source: hardware/model.json"
        reject(source + "\n" + bom)
        (self.root / "hardware/list.tsv").write_text("位号\t封装", "utf8")
        reject(bom)
        reject(source + "\n" + bom)
        reject("Design Source: hardware/list.tsv\n" + bom)
        reject("Design Source: cloud:proj/doc\n" + bom)
        reject("Design Source: hardware/../README.md\n" + bom)
        (self.root / "hardware/model.json").touch()
        reject(source + "\n" + bom)
        (self.root / "hardware/model.json").write_text("{}", "utf8")
        reject(source)
        reject(source + "\nBOM: hardware/gone.csv")
        readme.write_text(old + "\nDesign Source: cloud:proj/doc@r13\n" + bom, "utf8")
        self.assertEqual("Stage 4", transition(*advance))

    def test_portable_evidence_links(self):
        private = self.root / ".tools/trial.json"
        private.parent.mkdir()
        private.write_text("{}", "utf8")
        record = self.root / "references.md"
        for link in ("[本地](.tools/trial.json)", "[本地](%2Etools/trial.json)",
                     "[数据][id]\n[id]: .tools/trial.json", "[失效](missing.json)"):
            record.write_text(link, "utf8")
            with self.subTest(link=link), self.assertRaises(ValueError):
                validate(*self.args)
        record.write_text("私有试布未随附，原始过程 UNVERIFIED。[需求](requirements.md)", "utf8")
        validate(*self.args)
        private.unlink()
        validate(*self.args)

    def test_return_from_six(self):
        transition(*self.args, 2, "initial", True, True, "选型")
        for n, names in enumerate([["docs/component_selection.md"],
                                   ["hardware/source.md", "hardware/BOM.csv", "docs/module_design/input.md"],
                                   ["docs/schematic_review.md"], ["docs/pcb_design_rules.md"]], 3):
            for name in names:
                p = self.root / name
                p.parent.mkdir(exist_ok=True, parents=True)
                p.write_text("原版记录", "utf8")
            if n == 4:
                with (self.root / "README.md").open("a", encoding="utf8") as f:
                    f.write("\nDesign Source: hardware/source.md\nBOM: hardware/BOM.csv\n")
            transition(*self.args, n, "advance", True, True, "推进")
        history = self.root / "docs/pcb_review.md"
        history.write_text("DRC Result: PASS\nA 版交付。变更固定孔后原机械及布线结论失效，待复审。", "utf8")
        binding = (self.root / "FRAMEWORK.md").read_bytes()
        self.assertEqual("Stage 1", transition(*self.args, 1, "rollback", False, True, "核孔位"))
        self.assertEqual("NOT READY", transition(*self.args, 2, "advance", False, True, ""))
        self.assertEqual((1, "Initialized"), validate(*self.args))
        self.assertRaises(ValueError, validate, *self.args, first=True)
        self.assertEqual("Stage 2", transition(*self.args, 2, "advance", True, True, "核选型影响"))
        self.assertEqual(binding, (self.root / "FRAMEWORK.md").read_bytes())
        self.assertIn("失效", history.read_text("utf8"))

    def test_transition_and_trial_observations(self):
        records = directory(self.root)
        transition(*self.args, 2, "initial", True, False, "")
        transition(*self.args, 2, "initial", False, True, "")
        self.assertFalse(records.exists())
        transition(*self.args, 2, "initial", True, True, "选型")
        event, = records.glob("*/event.json")
        detail = json.loads(event.read_bytes())
        self.assertEqual((detail["kind"], detail["stage"], detail["final_structure"]),
                         ("initial", 2, "validated"))
        with self.assertRaises(ValueError):
            transition(*self.args, 3, "advance", True, True, "绘图")
        self.assertEqual(list(records.glob("*/event.json")), [event])
        (self.root / "docs/module_design").mkdir(parents=True)
        (self.root / "docs/component_selection.md").write_text("选型", "utf8")
        transition(*self.args, 3, "advance", True, True, "绘图")
        model = self.root / "hardware/layout.json"
        model.parent.mkdir()
        measure = self.root / ".tools/result.txt"
        model.write_bytes(b"pose A")
        measure.write_bytes(b"blocked")
        paths = [model, measure]
        early = capture(*self.args, paths)
        (self.root / "docs/module_design/input.md").write_text("模块", "utf8")
        (model.parent / "source.json").write_bytes(b"source")
        (model.parent / "bom.csv").write_bytes(b"bom")
        with (self.root / "README.md").open("a", encoding="utf8") as out:
            out.write("\nDesign Source: hardware/source.json\nBOM: hardware/bom.csv\n")
        transition(*self.args, 4, "advance", True, True, "审图")
        self.assertRaises(ValueError, capture, *self.args, paths)
        (self.root / "docs/schematic_review.md").write_text("审查", "utf8")
        transition(*self.args, 5, "advance", True, True, "布局")
        self.assertRaises(ValueError, select_trial, *self.args, early)
        self.assertRaises(ValueError, capture, *self.args, [model, self.root / "README.md"])
        self.assertRaises(ValueError, capture, *self.args, [model, model])
        rules = self.root / "docs/pcb_design_rules.md"
        rules.write_bytes(b"rules")
        first = capture(*self.args, paths)
        model.write_bytes(b"pose B")
        measure.write_bytes(b"new path")
        other = capture(*self.args, paths)
        self.assertEqual((records / first / "0").read_bytes(), b"pose A")
        self.assertEqual((records / first / "1").read_bytes(), b"blocked")
        chosen = select_trial(*self.args, other)
        self.assertEqual(json.loads((records / chosen / "event.json").read_bytes())["trial"], other)
        (records / first / "0").write_bytes(b"late change")
        self.assertRaises(ValueError, select_trial, *self.args, first)
        rules.write_bytes(b"changed")
        self.assertRaises(ValueError, select_trial, *self.args, other)
        self.assertEqual(validate(*self.args), (5, "Initialized"))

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
