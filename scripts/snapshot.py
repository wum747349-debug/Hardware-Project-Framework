"""Export runtime blobs from an independently selected Git commit, without history."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
REPO = "wum747349-debug/Hardware-Project-Framework"
PATHS = [
    "PROJECT_RULES.md", "docs/AI_Context_Guide.md", "docs/08_Project_Workflow.md",
    "docs/Project_Structure_Standard.md", "docs/Project_Initialization_Guide.md",
    ".agents/skills", "checklists", "checks", "references/toolchain.md",
    "templates", "scripts/project.py", "scripts/records.py", "scripts/snapshot.py", "scripts/validate_project_repository.py",
]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def git(*args):
    return subprocess.check_output(["git", "-C", ROOT, *args])


def digest(data):
    return hashlib.sha256(data).hexdigest()


def inventory(root):
    files = {}
    for p in root.rglob("*"):
        require(not p.is_symlink() and not getattr(p, "is_junction", lambda: False)(), p)
        if p.is_file() and p != root / "manifest.json":
            files[p.relative_to(root).as_posix()] = digest(p.read_bytes())
    return files


def verify(root, receipt):
    raw = (root / "manifest.json").read_bytes()
    require(digest(raw) == receipt, "untrusted manifest")
    meta = json.loads(raw)
    require(meta["repository"] == REPO and meta["files"] == inventory(root), "snapshot drift")
    require(re.fullmatch("[0-9a-f]{40}", meta["commit"]), "invalid commit")
    return meta


def export(dest, commit, release):
    require(re.fullmatch("[0-9a-f]{40}", commit), "pin a full commit")
    origin = git("remote", "get-url", "origin").decode().strip().removesuffix(".git")
    require(origin in ("https://github.com/" + REPO, "git@github.com:" + REPO,
                       "ssh://git@github.com/" + REPO), "unexpected origin")
    require(git("rev-parse", "HEAD").decode().strip() == commit, "checkout the approved SHA")
    if release.startswith("hardware-project-framework-"):
        require(re.fullmatch(r"hardware-project-framework-v\d+\.\d+\.\d+", release), release)
        require(git("rev-parse", "refs/tags/" + release + "^{commit}").decode().strip() == commit,
                "wrong tag")
    else:
        require(re.fullmatch(r"development-v\d+\.\d+\.\d+", release), "development identity")
    tree = git("ls-tree", "-r", "-z", commit, "--", *PATHS)
    dest.mkdir(parents=True)
    files = {}
    entries = []
    for record in tree.split(b"\0"):
        if not record:
            continue
        info, name = record.decode().split("\t", 1)
        mode, kind, oid = info.split()
        require(mode in ("100644", "100755") and kind == "blob", name)
        entries.append((name, oid))
    batch = subprocess.run(["git", "-C", ROOT, "cat-file", "--batch"],
                           input="".join(oid + "\n" for _, oid in entries).encode(),
                           stdout=subprocess.PIPE, check=True).stdout
    offset = 0
    for name, oid in entries:
        header = batch.index(b"\n", offset)
        key, kind, length = batch[offset:header].decode().split()
        require(key == oid and kind == "blob", name)
        data = batch[header + 1:header + 1 + int(length)]
        offset = header + 2 + int(length)
        path = dest / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        files[name] = digest(data)
    require(all(any(n == path or n.startswith(path + "/") for n in files) for path in PATHS),
            "missing runtime path")
    manifest = json.dumps(dict(repository=REPO, release=release, commit=commit, files=files),
                          indent=2, sort_keys=True).encode()
    (dest / "manifest.json").write_bytes(manifest)
    verify(dest, digest(manifest))
    return digest(manifest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("destination", type=Path)
    parser.add_argument("commit")
    parser.add_argument("release")
    args = parser.parse_args()
    print(export(args.destination, args.commit, args.release))
