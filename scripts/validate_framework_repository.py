"""Single maintenance entry. Private replays are intentionally excluded."""
from pathlib import Path
import os
import re
import subprocess
import sys

from snapshot import ROOT, PATHS, require
from validate_project_repository import links, TEMPLATE, REQUIRED


def contract():
    for path in PATHS:
        require((ROOT / path).exists(), path)
    require({p.relative_to(TEMPLATE).as_posix() for p in TEMPLATE.rglob("*") if p.is_file()} == set(REQUIRED), "template files")
    skills = ROOT / ".agents/skills"
    routing = (ROOT / "docs/AI_Context_Guide.md").read_text("utf8")
    entries = set(re.findall(r"\.agents/skills/([\w-]+)/SKILL\.md", routing))
    require(entries and entries == {p.name for p in skills.iterdir() if p.is_dir()}, "skill routing")
    for name in entries:
        text = (skills / name / "SKILL.md").read_text("utf8")
        require(text.startswith("---\n") and "\nname: " + name + "\n" in text
                and re.search(r"(?m)^description: \S", text), name)
    files = subprocess.check_output(["git", "ls-files", "-z", "--cached", "--others",
                                     "--exclude-standard", "--", "*.md"]).decode().split("\0")
    for name in files:
        if not name or name.startswith(("projects/", "docs/Repository_Architecture_", "examples/reference_project_v1/")):
            continue
        p = ROOT / name
        if p.exists():
            links(ROOT, p, p.read_text("utf8"))
    for path in PATHS:
        p = ROOT / path
        for doc in (p.rglob("*.md") if p.is_dir() else [p]):
            if doc.suffix != ".md":
                continue
            text = doc.read_text("utf8")
            require(not re.search(r"experiments/|tests/|plans/|--p3\b|replay_\w+\.py", text), doc)
    ci = (ROOT / ".github/workflows/repository-framework-check.yml").read_text("utf8")
    require("python scripts/validate_framework_repository.py" in ci, "CI entry")
    print("Framework structure and live links checked", flush=True)


if __name__ == "__main__":
    os.chdir(ROOT)
    os.environ.update(PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    contract()
    for command in ([sys.executable, "examples/reference_project_v1/scripts/validate_project_repository.py"],
                    [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
                    ["node", "tests/read_placement.cjs"], ["node", "tests/render.cjs"]):
        subprocess.run(command, check=True)
