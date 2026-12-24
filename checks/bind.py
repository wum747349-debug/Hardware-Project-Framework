"""Rebind a reviewed decision to a new batch without deriving limits from observations."""
from copy import deepcopy
from .core import require
from .evidence import digest


def bind(previous, target, archive):
    for key in ("project", "board", "schematic", "page", "pcb"):
        require(target[key] and previous["target"][key] == target[key], "target changed")
    require(target["revision"], "missing revision")
    for row in previous["sources"]:
        require(digest(row["file"]) == row["sha256"], "upstream drift")
    return dict(deepcopy(previous), target=deepcopy(target), archive_sha256=digest(archive))
