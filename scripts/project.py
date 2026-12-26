"""Create a new project or record an authorized transition after factual review."""
import argparse
import sys
from pathlib import Path

from records import capture, moved, select_trial

from snapshot import ROOT, require, verify
from validate_project_repository import TEMPLATE, REQUIRED, validate, field, replace_field


def create(root, meta, name, revision, eda, requirements):
    require(all(s.strip() and "\n" not in s for s in (name, revision, eda)), "identity")
    values = dict(PROJECT=name, REV=revision, EDA=eda, INPUT=requirements,
                  COMMIT=meta["commit"], RELEASE=meta["release"])
    root.mkdir(parents=True)
    for name in REQUIRED:
        text = (TEMPLATE / name).read_text("utf8")
        for key, value in values.items():
            text = text.replace("{{" + key + "}}", value)
        (root / name).write_text(requirements if name == "requirements.md" else text, "utf8", newline="\n")
    return validate(root, meta, values["PROJECT"], first=True)


def transition(root, meta, identity, to, action, ready, authorized, next_step):
    n, state = validate(root, meta, identity)
    initial = state == "Bootstrap Draft"
    require(action == ("initial" if initial else "rollback" if to == 1 and n > 1 else "advance"),
            "wrong transition type")
    require(to == n + 1 or (to == 1 and n > 1), "invalid transition")
    if not ready and to != 1:
        return "NOT READY"
    if not authorized:
        return "READY" if ready else "NOT READY"
    require(next_step.strip() and len(next_step.splitlines()) == 1, "next step")
    next_step = next_step.strip()
    files = [root / "README.md", root / "FRAMEWORK.md"]
    old = {p: p.read_bytes() for p in files}
    text = files[0].read_text("utf8")
    text = replace_field(text, "Current Stage", f"Stage {to}")
    text = replace_field(text, "Next", next_step)
    try:
        files[0].write_text(text, "utf8", newline="\n")
        if initial:
            binding = replace_field(files[1].read_text("utf8"), "Initialization Status", "Initialized")
            files[1].write_text(binding, "utf8", newline="\n")
        require(validate(root, meta, identity) == (to, "Initialized"), "final state")
        require(field(files[0].read_text("utf8"), "Next") == next_step, "final next step")
    except Exception:
        for p in files:
            p.write_bytes(old[p])
        raise
    try:
        moved(root, meta, n, to, action, ready)
    except (ValueError, OSError) as error:
        print(f"UNVERIFIED local transition record: {error}", file=sys.stderr)
    return f"Stage {to}"


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("project", type=Path)
    p.add_argument("receipt")
    p.add_argument("identity")
    modes = p.add_subparsers(dest="mode", required=True)
    new = modes.add_parser("create")
    new.add_argument("revision")
    new.add_argument("eda")
    new.add_argument("requirements", type=Path)
    move = modes.add_parser("move")
    move.add_argument("action", choices=["initial", "advance", "rollback"])
    move.add_argument("stage", type=int, choices=range(1, 9))
    move.add_argument("--ready", action="store_true")
    move.add_argument("--authorized", action="store_true")
    move.add_argument("--next", default="")
    modes.add_parser("trial").add_argument("files", nargs="+", type=Path)
    modes.add_parser("select").add_argument("trial_id")
    a = p.parse_args()
    meta = verify(ROOT, a.receipt)
    if a.mode == "trial":
        print(capture(a.project, meta, a.identity, a.files))
    elif a.mode == "select":
        print(select_trial(a.project, meta, a.identity, a.trial_id))
    elif a.mode == "create":
        print(create(a.project, meta, a.identity, a.revision, a.eda, a.requirements.read_text("utf8")))
    else:
        print(transition(a.project, meta, a.identity, a.stage, a.action, a.ready, a.authorized, a.next))
