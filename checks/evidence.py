"""V3 full-task reconciliation. The reviewer, not a manifest, selects the frozen basis."""
from hashlib import sha256
import json
from math import dist, isclose, isfinite, radians, cos, sin
from pathlib import Path

from .capture import mm
from .core import board_origin, device_value, evidence, mapped_intent, nets, number, require


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def load_basis(path, scope, read, emit):
    if not path:
        emit("UNVERIFIED", "basis", "missing independent --basis")
        return {}
    data = path if isinstance(path, dict) else read(path)
    require(data["version"] == 1 and data["decision"].strip(), "missing decision/version")
    if data["target"] != scope["target"]:
        emit("FAIL", "basis", "decision bound to another target or revision")
        return {}
    sources = data["sources"]
    require(isinstance(sources, list) and sources, "missing upstream records")
    verified = 0
    documented = set()
    for index, row in enumerate(sources):
        with evidence(emit, f"source[{index}]"):
            documented.update(check_source(row, path, data, read, emit))
            verified += 1
    require(verified, "no verified upstream records")
    emit("REVIEW", "basis", f"{data['decision']}: verify source independence and applicability")
    if verified < len(sources):
        emit("UNVERIFIED", "basis", "partial provenance; retain discrepancies, not qualification")
        # An unrelated surviving file must not authenticate the missing decision.
        # Keep comparisons against documented sections, never infer batch identity.
        data = {key: data[key] for key in documented if key in data}
    return data


def check_source(row, path, data, read, emit):
    source = Path(row["file"])
    require(row["location"].strip() and (isinstance(path, dict) or not source.samefile(path))
            and digest(source) == row["sha256"], "unverified upstream location or hash")
    if row.get("format") == "decision-v1":
        upstream = read(source)
        require(isinstance(upstream, dict) and upstream, "invalid decision-v1")
        if "devices" in upstream or "devices" in data:
            with evidence(emit, "upstream devices"):
                expected = upstream.get("devices", {})
                declared = data.get("devices", {})
                for ref in sorted(expected.keys() | declared.keys()):
                    with evidence(emit, f"{ref} decision vs upstream"):
                        compare_device(ref, expected[ref], declared[ref], "decision vs upstream", emit)
        sections = {"rules", "routes", "intent", "mechanical", "conditions", "loads"}
        for key in sorted(sections):
            if key in upstream and data.get(key) != upstream[key]:
                emit("FAIL", key, "decision differs from upstream")
        return upstream.keys() & (sections | {"devices"})
    return set()


def compare_requirements(data, scope, basis, emit):
    require(basis["rules"], "empty rule source")
    for obj, goals in basis["rules"].items():
        with evidence(emit, obj):
            for key, goal in goals.items():
                for name, table in (("scope", scope), ("requirements", data.get("rules", {}))):
                    with evidence(emit, f"{obj} {name} {key}"):
                        actual = table["rules" if name == "scope" else "requirements"][obj][key]
                        if actual != goal:
                            emit("FAIL", obj, f"{name} {key} {actual} differs from approved {goal}")
    for obj in scope["rules"]:
        for key in scope["rules"][obj]:
            if key not in basis["rules"].get(obj, {}):
                emit("UNVERIFIED", obj, f"no independent {key} requirement")


ROUTE_LIMITS = ("min_width", "neck_floor", "allow_neck_mm")


def route_rows(rows, table, emit):
    if not isinstance(rows, list):
        emit("UNVERIFIED", table, "missing or malformed path list")
        return {}
    indexed = {}
    for i, row in enumerate(rows):
        with evidence(emit, f"{table} route[{i}]"):
            if table == "manifest":
                key = row["net"], row["source"]["pin"], row["sink"]["pin"]
                limits = {**row, "neck_floor": row.get("neck_floor", row.get("min_width")),
                          "allow_neck_mm": row.get("allow_neck_mm", 0)}
            else:
                require(isinstance(row, (list, tuple)), "invalid path row")
                key = tuple(row[:3])
                limits = dict(zip(ROUTE_LIMITS, row[3:]))
            require(len(key) == 3 and all(isinstance(v, str) and v.strip() for v in key),
                    "missing or invalid network/source/sink")
            indexed.setdefault(key, []).append(limits)
            if len(indexed[key]) == 2:
                net, source, sink = key
                emit("UNVERIFIED", f"{net} {source}->{sink}", f"duplicate {table} path")
    return indexed


def route_requirements(data, scope, basis, emit):
    approved = route_rows(basis.get("routes"), "basis", emit)
    if not approved:
        emit("UNVERIFIED", "routes", "no independent path requirements")
    for table, rows in (("scope", scope.get("routes")), ("manifest", data.get("routes"))):
        declared = route_rows(rows, table, emit)
        for net, source, sink in sorted(declared.keys() | approved.keys()):
            key = net, source, sink
            name = f"{net} {source}->{sink}"
            if key not in declared:
                emit("UNVERIFIED", name, f"missing frozen path in {table}")
            elif key not in approved:
                emit("UNVERIFIED", name, f"{table} path has no independent requirement")
            elif len(approved[key]) == 1:
                for limits in declared[key]:
                    for field in ROUTE_LIMITS:
                        with evidence(emit, f"{name} {table} {field}"):
                            zero = field == "allow_neck_mm"
                            goal = number(approved[key][0][field], zero=zero)
                            value = number(limits[field], zero=zero)
                            if value != goal:
                                emit("FAIL", name, f"{table} {field} {value} differs from approved {goal}")


def native_limits(board, rules, emit):
    """Compare upstream width against the native tracks even if both declarations disappeared."""
    from .coverage import track_minimum
    for obj, limits in rules.items():
        with evidence(emit, obj):
            if "min_width" in limits:
                goal = number(limits["min_width"])
                with evidence(emit, obj):
                    if track_minimum(board, obj) < goal:
                        emit("REVIEW", obj, f"native net minimum below approved {goal}, check scope")
                found = False
                for line in board["lines"]:
                    with evidence(emit, obj):
                        if line[1] == obj:
                            found = True
                            width = mm(number(line[6]))
                            if width < goal:
                                state = "REVIEW" if goal-width <= .00000127 else "FAIL"
                                emit(state, obj, f"{line[0]} native width {width} below approved {goal}")
                require(found, "missing native straight lines")
            if "connection" in limits:
                ref, pin = obj.rsplit(".", 1)
                pad, = [p for p in board["pcb"][ref][6] if p[0] == pin]
                emit("UNVERIFIED", obj, f"native heatWelding {pad[9]!r}, resolved mode not proven")


def named(rows, key, name, emit):
    """Visit every matching row. A corrupt sibling cannot hide valid evidence."""
    if not isinstance(rows, list):
        emit("UNVERIFIED", name, f"missing or malformed list for {key}")
        return []
    items = [r for r in rows if isinstance(r, dict) and r.get(key) == name]
    if len(items) != 1:
        emit("UNVERIFIED", name, f"expected one {key}, got {len(items)}")
    return items


def conditions(cases, expected, emit):
    for obj in {r["name"] for r in cases if isinstance(r, dict) and isinstance(r.get("name"), str)} - expected.keys():
        emit("UNVERIFIED", str(obj), "condition not in independent budget")
    require(expected, "empty condition budget")
    for name, spec in expected.items():
        for row in named(cases, "name", name, emit):
            for key in ("unit", "mode", "window", "conditions", "version", "observed", "guaranteed"):
                with evidence(emit, f"{name} {key}"):
                    require(key in spec and key in row, f"missing {key} or independent bound")
                    if key == "conditions":
                        require(spec[key] and isinstance(spec[key], dict), "missing operating conditions")
                    if key == "guaranteed":
                        require(type(spec[key]) is bool and type(row[key]) is bool, "invalid guarantee")
                    if row[key] != spec[key]:
                        emit("FAIL", name, f"{key} conflicts with budget {spec[key]}")
            emit("REVIEW", name, "check guarantee conditions against source, including mode and temperature")


def currents(paths, budget, emit):
    """One simultaneous load case. Each branch lists its ordered supply and return legs."""
    expected, seen, visited = {}, {}, set()
    require(budget, "no independent load budget")
    for load, branch in budget.items():
        for role in ("supply", "return"):
            with evidence(emit, f"{load} {role}"):
                current = number(branch["amps"])
                require(branch[role], "missing branch legs")
                used = set()
                for net, a, b in branch[role]:
                    key = net, a, b
                    require(key not in used and (net, b, a) not in used, "repeat in load budget")
                    used.add(key)
                    expected[key] = expected.get(key, 0) + current
    for path in paths:
        with evidence(emit, "current path"):
            key = net, a, b = path["net"], path["source"]["pin"], path["sink"]["pin"]
            name = f"{net} {a}->{b}"
            if key not in expected and "current_a" not in path:
                continue
            if key not in expected:
                emit("UNVERIFIED", name, "source/sink absent from independent current budget")
            else:
                if key in visited:
                    emit("UNVERIFIED", name, "duplicate current leg")
                visited.add(key)
                target = expected[key]
                with evidence(emit, name):
                    value = number(path["current_a"], zero=True)
                    if not isclose(value, target, rel_tol=1e-9):
                        if value > target:
                            emit("REVIEW", name, f"check upper bound {value} A vs sum {target:g} A")
                        else:
                            emit("FAIL", name, f"declared {value} A vs branch sum {target:g} A")
            for seg in path["segments"]:
                u, v = tuple(seg["a"]), tuple(seg["b"])
                edge = net, tuple(sorted((u, v)))
                if edge in seen:
                    emit("REVIEW", name, f"repeated copper with {seen[edge]} at {u}, split common leg")
                seen[edge] = name
    for (net, a, b), value in expected.items():
        if (net, a, b) in visited:
            continue
        emit("UNVERIFIED", f"{net} {a}->{b}", f"missing budget path {value:g} A, check plane split")


def same_angle(a, b):
    require(all(type(v) in (int, float) and isfinite(v) for v in (a, b)), "invalid angle")
    return isclose((a-b+180) % 360, 180, abs_tol=.001)


def mechanical(layout, board, spec, emit):
    """Top-view mm. Keep native lock separate from user-fixed envelope centre."""
    current = layout.get("current") or {}
    with evidence(emit, "outline"):
        b = current["board"]
        extents = [*board_origin(b, emit), number(b["w"]), number(b["h"])]
        with evidence(emit, "outline native"):
            (_, outline), = board["outline"]
            tag, x, y, w, h, r, angle = outline["polygon"]["polygon"]
            require(tag == "R" and r == angle == 0, "unsupported outline")
            if any(abs(mm(a)-v) > .005 for a, v in zip((x, y-h, w, h), extents)):
                emit("FAIL", "outline", "board differs from native rectangle")
        with evidence(emit, "outline decision"):
            x, y, w, h = spec["outline"]
            require(all(type(v) in (int, float) and isfinite(v) for v in (x, y, w, h)),
                    "invalid frozen outline")
            if extents != [x, y, w, h]:
                emit("FAIL", "outline", "board differs from mechanical decision")
    for name, hole in spec.get("holes", {}).items():
        for row in named(current.get("keepouts"), "name", name, emit):
            with evidence(emit, name):
                x, y, radius = row["circle"]
                if radius < hole["radius"]:
                    emit("FAIL", name, "tool clearance reduced")
                if "limits" in hole:
                    l, b, r, t = hole["limits"]
                    emit("REVIEW" if l <= x <= r and b <= y <= t else "FAIL", name, "trial hole limits")
                elif dist([x, y], hole["at"]) > .005:
                    emit("FAIL", name, "moved after freeze")
                if "limits" not in hole and not any(
                        dist((x, y), (mm(a), mm(b))) <= .005 and kind == "ROUND"
                        and abs(mm(d)-hole["diameter"]) <= .005 and metal is False
                        for _, a, b, (kind, d), metal in board["holes"]):
                    emit("FAIL", name, "no matching native NPTH, check drill inventory")
    parts = spec.get("parts", {})
    for ref, intent in parts.items():
        with evidence(emit, ref):
            if "fixed" in intent:
                fixed = intent["fixed"]
                require(type(fixed) is bool, "invalid fixed decision")
                for view in ("baseline", "current"):
                    with evidence(emit, f"{ref} {view}"):
                        for item in named((layout.get(view) or {}).get("parts"), "ref", ref, emit):
                            if item.get("locked") is not fixed:
                                emit("FAIL", ref, f"{view} differs from fixed decision")
                            with evidence(emit, f"{ref} {view} centre"):
                                if fixed and dist(intent["at"], (item["x"], item["y"])) > .005:
                                    emit("FAIL", ref, f"{view} moved from approved position")
        with evidence(emit, f"{ref} operation area"):
            if "access" in intent and current.get("access", {}).get(ref) != intent["access"]:
                emit("UNVERIFIED", ref, "missing or changed operation area")

    omitted = {k: [] for k in ("side", "native_lock", "native_rot", "zero_deg")}
    for ref in parts.keys() - board["pcb"].keys():
        emit("UNVERIFIED", ref, "approved part missing from native capture")
    for ref, part in board["pcb"].items():
        intent = parts.get(ref, {})
        for row in named(current.get("parts"), "ref", ref, emit):
            actual = None
            with evidence(emit, f"{ref} centre"):
                dx, dy = intent.get("offset", [0, 0])
                if dx or dy:
                    if {1: "top", 2: "bottom"}[part[4]] == "bottom":
                        dx = -dx
                    c, s = cos(radians(part[3])), sin(radians(part[3]))
                    dx, dy = c*dx-s*dy, s*dx+c*dy
                actual = mm(part[1])+dx, mm(part[2])+dy
                if dist(actual, (row["x"], row["y"])) > .005:
                    emit("FAIL" if "offset" in intent else "REVIEW", ref, "centre differs from native pose")
            for key, index in (("side", 4), ("native_lock", 5), ("native_rot", 3)):
                if key not in row:
                    omitted[key].append(ref)
                    continue
                with evidence(emit, f"{ref} {key}"):
                    value, native = row[key], part[index]
                    if key == "side":
                        require(value in ("top", "bottom"), "invalid side")
                        agrees = value == {1: "top", 2: "bottom"}[native]
                    elif key == "native_lock":
                        require(type(value) is bool and type(native) is bool, "invalid native lock")
                        agrees = value is native
                    else:
                        agrees = same_angle(value, native)
                    if not agrees:
                        emit("FAIL", ref, f"{key} differs from native pose")
            if "zero_deg" not in intent:
                omitted["zero_deg"].append(ref)
            else:
                with evidence(emit, f"{ref} envelope rotation"):
                    angle = row.get("rot", 0) + intent["zero_deg"]
                    if not same_angle(angle, part[3]):
                        emit("FAIL", ref, "envelope rotation differs from native pose")
            if actual is not None and "access" in intent:
                with evidence(emit, f"{ref} access projection"):
                    w, h = intent["access"]
                    for p in current["parts"]:
                        with evidence(emit, f"{ref} neighbour"):
                            if p["ref"] == ref:
                                continue
                            pw, ph = p["w"], p["h"]
                            if p.get("rot", 0) % 180 == 90:
                                pw, ph = ph, pw
                            if abs(actual[0]-p["x"])*2 < w+pw and abs(actual[1]-p["y"])*2 < h+ph:
                                emit("REVIEW", ref, f"access projection overlaps {p['ref']}, check heights")
    for key, refs in omitted.items():
        if refs:
            emit("UNVERIFIED", key, f"missing native comparison for {', '.join(refs)}")
    for key in ("holes", "parts"):
        if not spec.get(key):
            emit("UNVERIFIED", key, "missing mechanical basis")


def events(delivery, emit):
    for name in ("private", "personal_reopen", "editable", "saved", "same_board_update"):
        emit("UNVERIFIED", name, "requires independent session observation")
    for i, kind in enumerate(("schematic", "PCB")):
        with evidence(emit, kind):
            a, b = [delivery[role]["readback"][i] for role in ("current", "reopened")]
            if digest(a) == digest(b):
                emit("UNVERIFIED", kind, "identical raw captures cannot establish separate batches")


def compare_device(ref, spec, row, view, emit):
    for key in ("part", "footprint"):
        with evidence(emit, f"{ref} {view} {key}"):
            goal = device_value(spec, key)
            actual = device_value(row, key)
            if actual != goal:
                emit("FAIL", ref, f"{view} {key} {actual!r} differs from frozen {goal!r}")


def native_devices(pins, index, read, emit):
    """Read each side independently, even when its peer or a sibling row is missing."""
    raw = read(pins["readback"][index])["value"]
    rows = json.loads(raw["net"])["components"].values() if index == 0 else raw["parts"]
    for i, row in enumerate(rows):
        with evidence(emit, f"readback[{index}] device[{i}]"):
            if index == 0:
                props = row["props"]
                ref = props["Designator"]
                part, footprint = props.get("Manufacturer Part"), props.get("FootprintName")
            else:
                require(isinstance(row, list) and row, "invalid PCB component")
                ref = row[0]
                part = row[1] if len(row) > 1 else None
                footprint = row[3].get("name") if len(row) > 3 and isinstance(row[3], dict) else None
            require(isinstance(ref, str) and ref.strip(), "invalid device ref")
            yield ref, dict(part=part, footprint=footprint)


def frozen_devices(pins, basis, read, emit):
    specs = basis.get("devices")
    require(isinstance(specs, dict) and specs, "no independently frozen devices")
    with evidence(emit, "device coverage"):
        refs = {ref for ref, _, _ in nets(basis["intent"])}
        for ref in sorted(refs - specs.keys()):
            emit("UNVERIFIED", ref, "no independently frozen device")
    for ref, spec in specs.items():
        for view in ("intent", "schematic", "pcb"):
            with evidence(emit, f"{ref} declared {view}"):
                row = pins["devices"][ref][view]
                compare_device(ref, spec, row, "declared " + view, emit)
    for index, view in enumerate(("native schematic", "native pcb")):
        seen = set()
        with evidence(emit, view):
            for ref, row in native_devices(pins, index, read, emit):
                if ref in seen:
                    emit("UNVERIFIED", ref, f"duplicate {view} device")
                seen.add(ref)
                if ref in specs:
                    compare_device(ref, specs[ref], row, view, emit)
            for ref in sorted(specs.keys() - seen):
                emit("UNVERIFIED", ref, f"missing {view} device")


def audit(data, scope, basis, read, emit):
    if "intent" in basis:
        for view in ("intent", "schematic", "pcb"):
            with evidence(emit, "frozen " + view):
                pins = data["pins"]
                observed = mapped_intent(pins) if view == "intent" else nets(pins[view])
                if observed != nets(basis["intent"]):
                    emit("FAIL", view, "differs from frozen endpoint inventory")
    else:
        emit("UNVERIFIED", "intent", "no independently frozen physical endpoints")
    for obj, fn in (
        ("devices", lambda: frozen_devices(data["pins"], basis, read, emit)),
        ("rules", lambda: compare_requirements(data, scope, basis, emit)),
        ("routes", lambda: route_requirements(data, scope, basis, emit)),
        ("native limits", lambda: native_limits(read(data["pins"]["readback"][1])["value"],
                                                basis["rules"], emit)),
        ("conditions", lambda: conditions(data["safety"], basis["conditions"], emit)),
        ("currents", lambda: currents(data["routes"], basis["loads"], emit)),
        ("mechanical", lambda: mechanical(data["placement"], read(data["pins"]["readback"][1])["value"],
                                          basis.get("mechanical", {}), emit)),
        ("events", lambda: events(data["delivery"], emit)),
    ):
        with evidence(emit, obj):
            fn()


def engineering_view(manifest, basis, read, emit, uncertain):
    """Never reinterpret a connection claim as an observation, even on invalid input."""
    from copy import deepcopy
    data = deepcopy(manifest)
    rules = data.get("rules", {})
    if isinstance(rules, dict):
        for kind in ("effective", "observed"):
            with evidence(emit, kind):
                for pin, row in rules.get(kind, {}).items():
                    if isinstance(row, dict):
                        for key in ("connection", "min_spokes", "min_spoke_width"):
                            if key in row:
                                emit("UNVERIFIED", pin, f"{kind} {key}={row.pop(key)} declaration only")
    for row in data["safety"] if isinstance(data.get("safety"), list) else []:
        if isinstance(row, dict):
            row["guaranteed"] = False
    archive = None
    copper = data.get("copper")
    if isinstance(copper, dict):
        copper.pop("_connections", None)
        copper.pop("_pcb", None)
        with evidence(emit, "manufacturing batch"):
            require(digest(copper["archive"]) == basis["archive_sha256"] == copper["sha256"],
                    "archive not bound to approved batch")
            copper["_connections"] = basis.get("rules", {})
            archive = copper["archive"]
    if data.get("routes") and isinstance(data.get("pins"), dict) and "readback" in data["pins"]:
        with evidence(emit, "aperture"):
            board = read(data["pins"]["readback"][1])["value"]
            from .copper import resolve_widths
            from zipfile import BadZipFile
            try:
                resolve_widths(data["routes"], archive, board, emit, uncertain, rules)
            except (BadZipFile, SyntaxError, RuntimeError, NotImplementedError, AssertionError) as exc:
                emit("UNVERIFIED", "aperture", str(exc))
    return data
