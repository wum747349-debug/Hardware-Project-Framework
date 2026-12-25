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


def field_match(text, key):
    pattern = r"^[ \t]*" + re.escape(key) + r"[ \t]*[:：][ \t]*([^\r\n]*?)[ \t]*$"
    hits = list(re.finditer(pattern, text, re.I | re.M))
    require(len(hits) == 1 and hits[0][1].strip(), "missing/duplicate " + key)
    return hits[0]


def field(text, key):
    return field_match(text, key)[1]


def replace_field(text, key, value):
    start, end = field_match(text, key).span(1)
    return text[:start] + value + text[end:]


def portable(root, path):
    file = path.resolve()
    require(file.is_relative_to(root) and file.exists(), f"missing or external path {path}")
    require(not any(part.casefold() in (".tools", ".git") for part in file.relative_to(root).parts),
            f"nonportable local evidence {path}")
    return file


def links(root, path, text):
    inline = re.findall(r"\]\(\s*<?([^)>]+)>?\)", text)
    definitions = re.findall(r"(?m)^[ \t]{0,3}\[(?!\^)[^]\n]+\]:[ \t]+(<[^>\n]+>|\S+)", text)
    for link in inline + definitions:
        href = unquote(link.strip("<>").split("#")[0])
        if not href or href.startswith(("https://", "http://", "mailto:")):
            continue
        portable(root, path.parent / href)


def design_inputs(root, readme):
    """Check named, versioned entry points only. Contents need engineering review."""
    def artifact(value):
        parts = value.split("/")
        require(parts[0] == "hardware" and not {"", ".", ".."}.intersection(parts)
                and "\\" not in value and ":" not in value, f"invalid hardware path {value}")
        file = portable(root, root / value)
        require(file.is_file() and file.stat().st_size, f"empty artifact {value}")
        return file

    source = field(readme, "Design Source")
    bom = artifact(field(readme, "BOM"))
    if source.startswith("cloud:"):
        require(re.fullmatch(r"cloud:[^/@\s]+/[^@\s]+@[^/@\s]+", source),
                "cloud source needs project/document@version")
    else:
        require(not artifact(source).samefile(bom), "source and BOM must be distinct")


STAGE_FIELD = re.compile(r"^(?:Current (?:Project )?Stage|当前(?:项目)?阶段)[ \t]*[:：]", re.I)
RESULT = re.compile(
    r"(?:EDA|ERC|DRC|Manufacturing|Bring[- ]?up|Test|实测|测试|制造放行|原理图审查|PCB\s*审查|Gate 1\.5)"
    r"\s*(?:Status|Result|状态|结果)?\s*[:：]?\s*"
    r"(?:已?通过|已?完成|已放行|PASS(?:ED)?|COMPLETED?|APPROVED)[.。]?", re.I)


def declarations(text, readme, draft, rel):
    for line in text.splitlines():
        # Only reserved standalone declarations, not mentions in requirements or prose.
        plain = re.sub(r"^[-*+]\s+", "", line.strip()).replace("**", "").replace("__", "")
        cells = [cell.strip().strip("`").strip() for cell in plain.strip("|").split("|")]
        table = len(cells) >= 2
        if table:
            plain = cells[0]
            if not STAGE_FIELD.match(plain) and not RESULT.fullmatch(plain):
                plain = plain.rstrip(":：") + ": " + cells[1]
        if STAGE_FIELD.match(plain):
            require(not table and readme and re.match(r"^Current Stage[ \t]*[:：]", line.strip(), re.I),
                    f"second stage owner {rel}")
        if draft:
            require(not RESULT.fullmatch(plain), f"premature result {rel}")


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
        if any(part.casefold() in (".git", ".tools") for part in rel.parts):
            continue
        if draft and file.is_file():
            require(str(rel) in REQUIRED or str(rel) in ("PROJECT_RULES.md", "block_diagram.md")
                    or rel.parts[:2] == ("references", "datasheets"), f"premature artifact {rel}")
        if file.suffix.lower() != ".md" or not file.is_file():
            continue
        text = file.read_text("utf8")
        require(not re.search(r"\{\{[A-Z_]+\}\}|<PROJECT_[A-Z_]+>|[A-Za-z]:[\\/](?!/)|file:///|"
                              r"(?:^|\s)/(?:Users|home|mnt|tmp)/", text), f"residue {rel}")
        declarations(text, rel.as_posix() == "README.md", draft, rel)
        links(root, file, text)
    for milestone, name in [(2, "docs/component_selection.md"),
                            (4, "docs/schematic_review.md"), (5, "docs/pcb_design_rules.md"),
                            (6, "docs/pcb_review.md")]:
        if n > milestone:
            path = root / name
            require(path.is_file() and path.read_text("utf8").strip(), name)
    if n > 3:
        design_inputs(root, readme)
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
