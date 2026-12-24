"""python -m checks manifest.json"""
import argparse
import json
import sys
from pathlib import Path

from . import core, consistency


def safety(data, emit):
    """Evaluate declared intervals in a common unit, never infer fault completeness."""
    core.require(data, "no fault cases")
    with core.evidence(emit, "fault cases"):
        core.unique(case["name"] for case in data)
    for index, case in enumerate(data):
        with core.evidence(emit, f"case[{index}]"):
            fault(case, emit)


def fault(case, emit):
    name = case["name"]
    if not case.get("basis") or not case.get("unit") or case.get("observed") is None:
        emit("UNVERIFIED", name, "missing source, unit or bound")
        return
    lo, hi = case["observed"]
    a, b = case["window"]
    for v in (lo, hi, a, b):
        core.require(type(v) in (float, int) and core.isfinite(v), "non-numeric interval")
    core.require(lo <= hi and a <= b, "reversed bounds")
    core.require(case["mode"] in ("avoid", "inside"), "unknown comparison")
    ok = (hi < a or lo > b) if case["mode"] == "avoid" else (a <= lo and hi <= b)
    if not ok:
        emit("FAIL", name, f"{lo}..{hi} {case['unit']} violates {case['mode']} {a}..{b}")
    elif case.get("guaranteed") is not True:
        emit("REVIEW", name, "estimate only, verify assumptions")


def copper(data, emit):
    from .copper import inspect
    inspect(data, emit)


CHECKS = {"safety": safety, "pins": core.pins, "schematic": core.schematic,
          "placement": core.placement, "routes": core.routes,
          "rules": core.rules, "copper": copper, "delivery": core.delivery}


def run(manifest, scope=None, basis=None):
    rows = []
    def emit(status, obj, message):
        rows.append(dict(status=status, section=section, object=obj, detail=message))
    section = "input"
    if not isinstance(manifest, dict) or not manifest:
        emit("UNVERIFIED", "input", "expected nonempty object")
        return rows
    manifest = manifest.copy()
    uncertain = {}
    if scope is not None:
        from .evidence import load_basis, audit, engineering_view
        section = "engineering"
        frozen = {}
        with core.evidence(emit, "basis"):
            frozen = load_basis(basis, scope, read, emit)
        audit(manifest, scope, frozen, read, emit)
        with core.evidence(emit, "declarations"):
            manifest = engineering_view(manifest, frozen, read, emit, uncertain)
    pins = manifest.get("pins")
    if isinstance(pins, dict) and "capture" in pins:
        section = "pins"
        with core.evidence(emit, "capture"):
            from .capture import normalize
            core.require(not {"pcb", "schematic", "jlc_netlist", "target"} & pins.keys(),
                         "ambiguous capture and manual input")
            snapshot = normalize(read(pins["capture"]))
            manifest["pins"] = dict(pins, **{k: snapshot[k] for k in ("target", "pcb", "schematic")})
            emit("INFO", "capture", f"partial readback SHA-256 {snapshot['digest']}")
    if isinstance(manifest.get("copper"), dict) and "routes" in manifest:
        manifest["copper"] = dict(manifest["copper"], _paths=manifest["routes"])
    if isinstance(pins, dict) and "readback" in pins:
        section = "readback"
        from .capture import reconcile, visible_edges
        with core.evidence(emit, "native pair"):
            core.require("capture" not in pins, "use only one readback format")
            sch_file, pcb_file = pins["readback"]
            pcb = read(pcb_file)["value"]
            paths = manifest.get("routes", [])
            if isinstance(manifest.get("copper"), dict):
                manifest["copper"] = dict(manifest["copper"], _pcb=pcb)
            elif paths:
                emit("UNVERIFIED", "routes", "no manufactured copper or drill evidence")
            with core.evidence(emit, "tracks"):
                consistency.verify_tracks(paths, pcb, emit)
            sch = read(sch_file)["value"]
            with core.evidence(emit, "binding"):
                reconcile(pins, sch, pcb, emit)
            if "schematic" in manifest:
                view = manifest["schematic"]
                edges = visible_edges(sch, emit)
                labels = {}
                for ref, part in pcb["pcb"].items():
                    with core.evidence(emit, ref):
                        for pin in part[6]:
                            with core.evidence(emit, f"{ref} pad"):
                                labels[f"{ref}.{pin[0]}"] = pin[1]
                core.check_components(edges, labels, emit)
                core.schematic(dict(view, wires=edges), emit)
    elif "routes" in manifest or isinstance(pins, dict) and "devices" in pins:
        section = "readback"
        copper_data = manifest.get("copper")
        needs_readback = (isinstance(copper_data, dict) and "archive" in copper_data
                          or isinstance(pins, dict) and "devices" in pins)
        status = "UNVERIFIED" if needs_readback else "INFO"
        emit(status, "scope", "declarations only, no native line or part binding verification")
    for section, data in manifest.items():
        pos = len(rows)
        if section not in CHECKS:
            emit("UNVERIFIED", section, "unknown section")
            continue
        with core.evidence(emit, section):
            if section == "routes":
                core.routes(data, emit, uncertain)
            else:
                CHECKS[section](data, emit)
        if all(r["status"] in ("INFO", "PASS") for r in rows[pos:]):
            emit("PASS", section, "declared checks only")
    section = "consistency"
    with core.evidence(emit, section):
        consistency.check(manifest, emit, uncertain)
    if scope is not None:
        section = "coverage"
        with core.evidence(emit, "full task"):
            from .coverage import inventory
            inventory(manifest, scope, emit)
    return rows


def read(path):
    def pairs(items):
        core.unique(key for key, _ in items)
        return dict(items)
    return json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=pairs)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("file", nargs="?", help="JSON manifest, paths relative to working directory")
    ap.add_argument("--normalize", metavar="FILE", help="print normalized rs/rp readback JSON")
    ap.add_argument("--full", metavar="SCOPE", help="independent task inventory JSON")
    ap.add_argument("--basis", help="separately frozen decision and source records for --full")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    if args.basis and not args.full:
        ap.error("--basis requires --full")
    if args.full is not None and (not args.file or args.normalize):
        ap.error("--full requires a manifest")
    if args.normalize:
        if args.file:
            ap.error("--normalize takes only a readback file")
        from .capture import normalize
        try:
            print(json.dumps(normalize(read(args.normalize)), ensure_ascii=False, indent=2))
        except core.Conflict as exc:
            print(f"FAIL capture: {exc}", file=sys.stderr)
            return 1
        except (ValueError, TypeError, OSError, IndexError, KeyError, AttributeError, ArithmeticError) as exc:
            print(f"UNVERIFIED capture: {exc}", file=sys.stderr)
            return 2
        return 0
    if not args.file:
        ap.error("supply a manifest")
    try:
        manifest = read(args.file)
        if args.full is None:
            rows = run(manifest)
        else:
            try:
                scope = read(args.full)
                core.require(isinstance(scope, dict), "invalid scope")
            except (ValueError, OSError) as exc:
                rows = run(manifest, {})
                rows.append(dict(status="UNVERIFIED", section="coverage", object="scope", detail=str(exc)))
            else:
                rows = run(manifest, scope, args.basis)
    except (ValueError, OSError, IndexError, KeyError) as exc:
        rows = [dict(status="UNVERIFIED", section="input", object="file", detail=str(exc))]
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    else:
        for row in rows:
            print("{status:10} {section:12} {object}  {detail}".format(**row))
    states = {r["status"] for r in rows}
    return 1 if "FAIL" in states else 2 if "UNVERIFIED" in states else 3 if "REVIEW" in states else 0


if __name__ == "__main__":
    sys.exit(main())
