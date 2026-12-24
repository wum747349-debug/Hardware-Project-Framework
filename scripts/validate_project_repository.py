"""Structural checks only. No inference of approval, design quality or source authenticity."""
from pathlib import Path
import argparse
import re
from urllib.parse import unquote

from snapshot import ROOT, REPO, require, verify

TEMPLATE = ROOT / "templates/hardware_project_template"
REQUIRED = ("AGENTS.md", "FRAMEWORK.md", "README.md", "requirements.md",
            "design_notes.md", "references.md", ".gitignore")
BINDING = {"Framework Repository": REPO, "Project Structure Version": "2",
           "Repository Model": "Standalone Project"}


def field(text, key):
    hits = re.findall(r"(?im)^\s*" + re.escape(key) + r"[ \t]*[:：][ \t]*([^\r\n]*)$", text)
    require(len(hits) == 1 and hits[0].strip(), "missing/duplicate " + key)
    return hits[0].strip()


def links(root, path, text):
    for match in re.finditer(r"\]\(\s*<?([^)>]+)>?\)", text):
        href = unquote(match[1].split("#")[0])
        if not href or href.startswith(("https://", "http://", "mailto:")):
            continue
        file = (path.parent / href).resolve()
        require(file.is_relative_to(root.resolve()) and file.exists(), f"{path}: {href}")


def validate(root, meta, expected=None, first=False):
    root = root.resolve()
    for name in REQUIRED:
        file = root / name
        require(file.is_file() and not file.is_symlink() and file.read_text("utf8").strip(), name)
    require(".tools/" in (root / ".gitignore").read_text("utf8").splitlines(), "isolation")
    readme = (root / "README.md").read_text("utf8")
    project = field(readme, "Project")
    require(not expected or expected == project, "project identity mismatch")
    for name in ("README.md", "AGENTS.md"):
        require((root / name).read_text("utf8").splitlines()[0] == "# " + project, name)
    agent = (root / "AGENTS.md").read_text("utf8")
    for item in ("FRAMEWORK.md", "README.md", "docs/AI_Context_Guide.md"):
        require(item in agent, "missing startup reference " + item)
    for key in ("Hardware Revision", "EDA", "Next"):
        field(readme, key)
    stage = field(readme, "Current Stage")
    require(re.fullmatch("Stage [1-8]", stage), "invalid stage")
    n = int(stage[-1])
    require(not re.search(r"(?im)^\s*(?:当前阶段|Current Stage)\s*[:：]\s*(?!Stage [1-8]\s*$)\S", readme),
            "ambiguous current stage")
    require(not re.search(r"(?im)^\s*当前阶段\s*[:：]", readme), "duplicate stage field")
    binding = (root / "FRAMEWORK.md").read_text("utf8")
    for key, value in dict(BINDING, **{"Framework Release": meta["release"],
                                      "Framework Commit": meta["commit"]}).items():
        require(field(binding, key) == value, key)
    origin = field(binding, "Initialization Framework Release")
    require(re.fullmatch(r"(development|hardware-project-framework)-v\d+\.\d+\.\d+", origin), origin)
    status = field(binding, "Initialization Status")
    require(status == "Initialized" or (n == 1 and status == "Bootstrap Draft"), status)
    draft = status == "Bootstrap Draft"
    if first:
        require(draft, "first inspection requires draft")
    if draft:
        require(origin == meta["release"], "initial binding mismatch")
    for file in root.rglob("*"):
        rel = file.relative_to(root)
        if rel.parts[0] in (".git", ".tools"):
            continue
        if draft and file.is_file():
            require(str(rel) in REQUIRED or str(rel) in ("PROJECT_RULES.md", "block_diagram.md")
                    or rel.parts[:2] == ("references", "datasheets"), f"premature artifact {rel}")
        if file.suffix.lower() != ".md" or not file.is_file():
            continue
        text = file.read_text("utf8")
        require(not re.search(r"\{\{[A-Z_]+\}\}|<PROJECT_[A-Z_]+>|[A-Za-z]:[\\/](?!/)|file:///|"
                              r"(?:^|\s)/(?:Users|home|mnt|tmp)/", text), f"residue {rel}")
        if rel.as_posix() != "README.md":
            require(not re.search(r"(?im)^\s*Current Stage\s*[:：]", text), "second stage owner")
        if draft:
            require(not re.search(r"(?im)^\s*(?:[-*]\s*)?(?:ERC|DRC|实测|制造放行|原理图审查|PCB 审查|Gate 1\.5)"
                                  r"\s*[:：]?\s*(?:已通过|通过|完成|PASS|APPROVED|已放行)\s*$", text),
                    f"premature result {rel}")
        links(root, file, text)
    for milestone, name in [(2, "docs/component_selection.md"), (3, "hardware"),
                            (4, "docs/schematic_review.md"), (5, "docs/pcb_design_rules.md"),
                            (6, "docs/pcb_review.md")]:
        if n > milestone:
            path = root / name
            if name == "hardware":
                require(any(f.is_file() and f.stat().st_size for f in path.rglob("*")), name)
            else:
                require(path.is_file() and path.read_text("utf8").strip(), name)
    if n > 3:
        require(any(f.read_text("utf8").strip() for f in (root / "docs/module_design").glob("*.md")),
                "module records")
    return n, status


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("receipt")
    parser.add_argument("identity")
    parser.add_argument("--first", action="store_true")
    args = parser.parse_args()
    print(validate(args.project, verify(ROOT, args.receipt), args.identity, args.first))
