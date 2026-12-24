"""Explicitly opt in to read-only local history. Never copy evidence into this repository."""
from pathlib import Path
import os
import subprocess
import sys

base = Path(__file__).resolve().parent
repo = base.parents[1]
source = Path(sys.argv[1]).resolve()
if subprocess.check_output(["git", "-C", source, "rev-parse", "HEAD"]).decode().strip() != "0a0c1b5929f323745743a526fd437316ec4b138b":
    raise SystemExit("wrong evidence repository")
if subprocess.call(["git", "-C", source, "diff", "--quiet", "HEAD", "--", "experiments"]):
    raise SystemExit("tracked evidence changed")
env = dict(os.environ, PYTHONPATH=os.pathsep.join(map(str, (repo, repo/"tests", base))),
           PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
failed = False
for script in ("historical", "replay_buck", "replay_v2", "replay_v3"):
    print(script, flush=True)
    result = subprocess.run([sys.executable, "-P", "-B", base/(script+".py")], cwd=source,
                            env=env, capture_output=True, encoding="utf8")
    if result.returncode:
        failed = True
        print("UNVERIFIED" if "FileNotFoundError" in result.stderr else "ERROR",
              result.stderr[-800:])
    else:
        print("assertions completed", result.stderr[-500:])
        if script != "replay_buck":
            print(result.stdout[-700:])
sys.exit(int(failed))
