"""Local observations only. No EDA access, approval inference or stage decisions."""
from datetime import datetime, timezone
import json
from uuid import uuid4

from snapshot import digest, require
from validate_project_repository import field, validate


def directory(root):
    dest = root.resolve()
    for part in (".tools", "hpf"):
        dest /= part
        require(not dest.is_symlink() and not dest.is_junction(), "linked evidence directory")
    return dest


def context(root, meta):
    readme = (root / "README.md").read_text("utf8")
    return dict(project=field(readme, "Project"), revision=field(readme, "Hardware Revision"),
                commit=meta["commit"], release=meta["release"],
                baseline={name: digest((root / name).read_bytes())
                          for name in ("FRAMEWORK.md", "requirements.md", "docs/pcb_design_rules.md")
                          if (root / name).is_file()})


def write_event(root, event, files=()):
    dest = directory(root) / uuid4().hex
    dest.mkdir(parents=True)
    for index, data in enumerate(files):
        (dest / str(index)).write_bytes(data)
    event["utc"] = datetime.now(timezone.utc).isoformat()
    (dest / "event.json").write_text(json.dumps(event, ensure_ascii=False, indent=2), "utf8")
    return dest.name


def moved(root, meta, start, end, action, ready):
    write_event(root, dict(context(root, meta), kind=action, start=start, stage=end,
                           ready_input=ready, final_structure="validated",
                           readme=digest((root / "README.md").read_bytes())))


def capture(root, meta, identity, paths):
    """Preserve a candidate and its already generated diagnostics, including failures."""
    root = root.resolve()
    stage, _ = validate(root, meta, identity)
    require(stage in (3, 5), "use Stage 3 for exploration or Stage 5 for placement")
    payload, sources = [], {}
    for path in paths:
        src = (root / path).resolve()
        rel = src.relative_to(root)
        require(rel.parts and rel.parts[0] in ("hardware", ".tools")
                and not src.is_relative_to(directory(root)) and src.is_file(), "invalid trial source")
        data = src.read_bytes()
        require(data and rel.as_posix() not in sources, "empty or duplicate trial input")
        sources[rel.as_posix()] = digest(data)
        payload.append(data)
    require(len(payload) >= 2, "provide candidate and measurements")
    kind = "explore" if stage == 3 else "trial"
    return write_event(root, dict(context(root, meta), kind=kind, stage=stage, files=sources), payload)


def select_trial(root, meta, identity, key):
    """Record the choice before full routing. A match is not an engineering pass."""
    require(validate(root, meta, identity) == (5, "Initialized"), "select at Stage 5")
    require(len(key) == 32 and all(c in "0123456789abcdef" for c in key), "invalid trial ID")
    dest = directory(root) / key
    require(not dest.is_symlink() and not dest.is_junction(), "linked trial")

    def read(name):
        path = dest / name
        require(path.is_file() and not path.is_symlink(), "missing or linked record")
        return path.read_bytes()

    raw = read("event.json")
    trial = json.loads(raw)
    current = context(root, meta)
    require(trial["kind"] == "trial" and trial["stage"] == 5 and
            all(trial[k] == v for k, v in current.items()), "exploration or stale trial")
    require(len(trial["files"]) >= 2, "incomplete trial")
    for index, expected in enumerate(trial["files"].values()):
        require(digest(read(str(index))) == expected, "trial drift")
    return write_event(root, dict(current, kind="select", stage=5, trial=key, record=digest(raw)))
