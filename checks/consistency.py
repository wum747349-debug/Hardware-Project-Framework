"""Reconcile overlapping claims. No inference from missing sections."""
from collections import Counter

from .core import evidence, identities, nets, require, number, suspect_width


def check(manifest, emit, uncertain=None):
    views = {k: v for k, v in manifest.items()
             if k in ("pins", "schematic", "placement", "rules", "copper", "delivery")
             and isinstance(v, dict)}
    paths = manifest.get("routes", [])
    if isinstance(paths, list):
        views.update({f"routes[{i}]": p for i, p in enumerate(paths) if isinstance(p, dict)})
    if "include_nets" in views.get("copper", {}) and "pins" not in views:
        emit("UNVERIFIED", "copper", "include_nets requires independent pins.pcb")
    if len(views) < 2:
        return
    targets = {k: v.get("target", {}) for k, v in views.items()}
    if "delivery" in views or any("target" in v for v in views.values()):
        identities(targets, emit)
        revisions = set()
        for name, target in targets.items():
            with evidence(emit, name):
                rev = target["revision"]
                require(isinstance(rev, str) and rev.strip(), "missing revision")
                revisions.add(rev)
        if len(revisions) > 1:
            emit("FAIL", "revision", "mixed evidence revisions")
    else:
        emit("UNVERIFIED", "target", "no shared target and revision for joint checks")

    if "readback" in views.get("pins", {}) and "delivery" in views:
        from .__main__ import read
        from .coverage import compare_text
        for role in ("current", "reopened"):
            with evidence(emit, f"pins vs {role} SVG"):
                path = views["delivery"][role]["readback"][0]
                other = views["pins"]["readback"][0]
                if path != other:
                    compare_text(read(other)["value"]["svg"], read(path)["value"]["svg"], emit)
    board = {}
    if "pins" in views:
        with evidence(emit, "PCB endpoints"):
            board = nets(views["pins"]["pcb"])
    labels = {f"{r}.{p}": n for r, p, n in board}
    if board and "placement" in views:
        with evidence(emit, "placement"):
            missing = {r for r, _, _ in board} - {p["ref"] for p in views["placement"]["current"]["parts"]}
            if missing:
                emit("UNVERIFIED", "placement", f"PCB parts missing from placement {sorted(missing)}")
    if board and "copper" in views:
        with evidence(emit, "copper"):
            copper_coverage(board, views["copper"], emit)
        with evidence(emit, "pad positions"):
            compare_positions(views["pins"]["pcb"], views["copper"], emit)
    if board and "schematic" in views:
        with evidence(emit, "schematic"):
            schematic = views["schematic"]
            from .core import check_components
            check_components(schematic["wires"], labels, emit)
            for pair in schematic["local"]:
                with evidence(emit, "local"):
                    for pin in pair:
                        if pin not in labels:
                            emit("FAIL", pin, "local endpoint not in PCB")
            for pin, net in schematic["nets"].items():
                if pin in labels and net != labels[pin]:
                    emit("FAIL", pin, f"visible network {net} differs from PCB {labels[pin]}")
    for i, path in enumerate(paths or []):
        with evidence(emit, f"routes[{i}]"):
            path_checks(path, views, labels, emit, uncertain)


def compare_positions(pcb, copper, emit):
    selected = copper.get("include_nets")
    positioned = [p for p in pcb if selected is None or p["n"] in selected]
    if not any("x" in p or "y" in p for p in positioned):
        return

    def positions(rows):
        return Counter((p["ref"], str(p["num"]), round(p["x"], 6), round(p["y"], 6)) for p in rows)

    expected, actual = positions(positioned), positions(copper["pads"])
    for ref, pin, x, y in expected - actual:
        emit("FAIL", f"{ref}.{pin}", f"missing copper pad at PCB position ({x}, {y})")


def copper_coverage(board, copper, emit):
    expected = board
    if "include_nets" in copper:
        selected = copper["include_nets"]
        require(isinstance(selected, list) and selected and all(selected)
                and set(selected) <= {n for _, _, n in board}, "invalid copper scope")
        expected = Counter({key: n for key, n in board.items() if key[2] in selected})
        emit("INFO", "copper", f"only {sorted(selected)}; excluded {sum((board-expected).values())} pads"
             " including NC if present; shorts to excluded nets not covered")
    actual = nets(copper["pads"])
    for label, delta in (("missing", expected - actual), ("extra", actual - expected)):
        for (ref, pin, net), count in sorted(delta.items()):
            emit("FAIL", f"{ref}.{pin}", f"copper {label} {net or 'NC'} x{count} vs PCB")


def path_checks(path, views, labels, emit, uncertain=None):
    net = path["net"]
    for role in ("source", "sink"):
        with evidence(emit, role):
            pin = path[role]["pin"]
            if labels and labels.get(pin) != net:
                emit("FAIL", pin, f"path {role} not on PCB net {net}")
            for key, field in (("pins", "pcb"), ("copper", "pads")):
                if key not in views:
                    continue
                if key == "copper" and net not in views[key].get("include_nets", [net]):
                    continue
                pads = [p for p in views[key][field] if f"{p['ref']}.{p['num']}" == pin]
                if key == "pins" and not any("x" in p or "y" in p for p in pads):
                    continue
                x, y, layer = path[role]["at"]
                if not any(p["n"] == net and abs(p["x"]-x) <= 1e-6 and abs(p["y"]-y) <= 1e-6
                           and (p.get("d") is True or key == "pins" and "layer" not in p
                                or p["layer"] == {1: "top", 2: "bottom"}[layer]) for p in pads):
                    emit("FAIL", pin, f"{role} not at {key} pad on {net}")
    rules = views.get("rules", {})
    for obj in {net, path["name"]}:
        for source in ("requirements", "effective", "observed"):
            with evidence(emit, obj):
                minimum = rules.get(source, {}).get(obj, {}).get("min_width")
                if minimum is None:
                    continue
                number(minimum, zero=True)
                if source == "effective" and path.get("effective_min") != minimum:
                    emit("FAIL", obj, "inconsistent effective width across routes and rules")
                for seg in path["segments"]:
                    if seg["a"][2] == seg["b"][2] and seg["width"] + 1e-7 < minimum:
                        status = "REVIEW" if suspect_width(seg, minimum, uncertain) else "FAIL"
                        emit(status, obj, f"path width below {source} minimum {minimum}")


def verify_tracks(paths, pcb, emit):
    """Match individual straight primitives, tolerating rounded pad centres."""
    from math import dist
    from .capture import mm
    tracks, vias = [], []
    for index, row in enumerate(pcb["lines"]):
        with evidence(emit, f"line[{index}]"):
            ident, net, x, y, u, v, w, layer = row
            tracks.append((ident, net, layer, (mm(x), mm(y)), (mm(u), mm(v)), mm(number(w))))
    for index, row in enumerate(pcb["vias"]):
        with evidence(emit, f"via[{index}]"):
            _, net, x, y, *_ = row
            vias.append((net, (mm(x), mm(y))))
    for path in paths:
        with evidence(emit, "path"):
            for index, segment in enumerate(path["segments"]):
                obj = f"{path['net']} segment[{index}]"
                with evidence(emit, obj):
                    a, b = segment["a"], segment["b"]
                    if a[2] != b[2]:
                        if {a[2], b[2]} != {1, 2} or not any(
                                n == path["net"] and dist(a[:2], pt) <= .002 for n, pt in vias):
                            emit("FAIL", obj, f"missing same-net via {a} -> {b}")
                        continue
                    found = [(ident, w) for ident, n, layer, x, y, w in tracks
                             if n == path["net"] and layer == a[2] and any(
                                 max(dist(a[:2], u), dist(b[:2], v)) <= .002
                                 for u, v in ((x, y), (y, x)))]
                    if not found:
                        emit("FAIL", obj, f"no matching straight track {a} -> {b}")
                    elif len(found) != 1:
                        emit("UNVERIFIED", obj, "ambiguous track")
                    else:
                        ident, width = found[0]
                        if abs(width - segment["width"]) > .00001:
                            emit("FAIL", obj, f"{ident} at {a} actual {width:g} mm vs {segment['width']}")
