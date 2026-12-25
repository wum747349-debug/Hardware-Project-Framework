"""Independent checks on explicit design intent and observed evidence, in mm."""
from collections import Counter, defaultdict
from contextlib import contextmanager
from math import dist, isfinite
from pathlib import Path
import re

from .vendor import baseline_diff, placement_check


class Conflict(ValueError):
    """Contradictory evidence is a failure, even if other fields are missing."""


@contextmanager
def evidence(emit, obj):
    """Keep independent checks running when one record cannot be interpreted."""
    try:
        yield
    except Conflict as exc:
        emit("FAIL", obj, str(exc))
    except (ValueError, KeyError, TypeError, OSError, ImportError, IndexError,
            AttributeError, ArithmeticError) as exc:
        emit("UNVERIFIED", obj, f"{type(exc).__name__} {exc}")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def number(value, *, zero=False):
    require(type(value) in (float, int) and isfinite(value)
            and (value >= 0 if zero else value > 0), f"invalid dimension or limit {value!r}")
    return value


def unique(values):
    result = set()
    for item in values:
        require(isinstance(item, str) and item.strip() and item not in result,
                f"missing or duplicate identifier {item!r}")
        result.add(item)
    return result


def nets(rows):
    """Preserve duplicate physical pads on a single logical pin."""
    require(rows, "missing endpoints")
    result = Counter()
    assigned = {}
    for row in rows:
        ref, pin, net = row["ref"], str(row["num"]), row["n"]
        require(isinstance(ref, str) and ref.strip() and pin.strip() and row["num"] is not None
                and isinstance(net, str) and (not net or net.strip()), "invalid ref/pin/net")
        if assigned.setdefault((ref, pin), net) != net:
            raise Conflict(f"conflicting nets for {ref}.{pin}")
        result[ref, pin, net] += 1
    return result


def jlc_nets(text):
    """Strict named-net subset of the JLCEDA text export."""
    net, rows, count = None, [], 0
    for line in map(str.strip, text.splitlines()):
        if not line:
            continue
        if line == "(":
            require(net is None, "nested net")
            net, count = "", 0
        elif line == ")":
            require(net and count, "empty net")
            net = None
        elif net == "":
            net = line
        else:
            pin = re.fullmatch(r"([^-\s]+)-([^-\s]+)", line.split()[0])
            require(net and pin, f"unsupported netlist row {line[:60]}")
            rows.append(dict(ref=pin[1], num=pin[2], n=net))
            count += 1
    require(net is None and rows, "incomplete netlist")
    return rows


def mapped_intent(data):
    """Translate only the original intent. Observations already use current refs."""
    expected = nets(data["intent"])
    aliases = data.get("rename", {})
    require(aliases.keys() <= {r for r, _, _ in expected}, "unknown ref in rename")
    unique(aliases.get(r, r) for r in {r for r, _, _ in expected})
    return Counter({(aliases.get(r, r), pin, n): count
                    for (r, pin, n), count in expected.items()})


def device_value(row, key):
    value = row[key]
    require(isinstance(value, str) and value.strip(), f"unknown {key}")
    return value


def pins(data, emit):
    expected = mapped_intent(data)
    emit("INFO", "scope", f"{sum(expected.values())} pads, "
         f"{len({n for _, _, n in expected if n})} nets, "
         f"{sum(v for (_, _, n), v in expected.items() if not n)} NC")
    for name in ("pcb", "schematic"):
        with evidence(emit, name):
            compare_pins(data, expected, name, emit)
    if "devices" in data:
        if set(data["devices"]) != {r for r, _, _ in expected}:
            emit("UNVERIFIED", "devices", "incomplete device inventory")
        for ref, source in data["devices"].items():
            for field in ("part", "footprint"):
                values = []
                for view in ("intent", "schematic", "pcb"):
                    with evidence(emit, f"{ref}.{field} {view}"):
                        values.append(device_value(source[view], field))
                if len(set(values)) > 1:
                    emit("FAIL", ref, f"{field} mismatch {values}")


def compare_pins(data, expected, name, emit):
    wanted = expected
    if name == "schematic" and "jlc_netlist" in data:
        require(name not in data, "ambiguous schematic input")
        text = Path(data["jlc_netlist"]).read_text(encoding="utf-8-sig")
        observed = nets(jlc_nets(text) + data.get("explicit_nc", []))
        require(all(row["n"] == "" for row in data.get("explicit_nc", [])), "NC evidence only")
        if any(not net for _, _, net in expected) and "explicit_nc" not in data:
            emit("UNVERIFIED", name, "text netlist omits NC; supply independent NC records")
            wanted = Counter({k: n for k, n in expected.items() if k[2]})
            compared = "named endpoints only"
        else:
            compared = "named and explicit endpoints"
    elif name not in data:
        emit("UNVERIFIED", name, "no independent endpoint list")
        return
    else:
        observed = nets(data[name])
        compared = "endpoint multiset"
    for action, delta in (("missing", wanted - observed), ("extra", observed - wanted)):
        for (ref, pin, net), count in sorted(delta.items()):
            emit("FAIL", f"{name} {ref}.{pin}", f"{action} {net or 'NC'} x{count}")
    if wanted == observed:
        emit("PASS", name, f"{compared} matches intent")


def check_components(wires, labels, emit):
    graph = defaultdict(set)
    for index, edge in enumerate(wires):
        with evidence(emit, f"wire[{index}]"):
            require(isinstance(edge, list) and len(edge) == 2 and
                    all(isinstance(v, str) and v for v in edge), "invalid visible edge")
            a, b = edge
            graph[a].add(b)
            graph[b].add(a)
    seen = set()
    for start in graph:
        if start in seen:
            continue
        stack, pins = [start], {}
        while stack:
            node = stack.pop()
            if node not in seen:
                seen.add(node)
                stack.extend(graph[node] - seen)
                if node in labels:
                    pins[node] = labels[node]
        if len(set(pins.values())) > 1 or (len(pins) > 1 and "" in pins.values()):
            emit("FAIL", ", ".join(sorted(pins)), f"visible component crosses PCB nets {pins}")


def schematic(data, emit):
    # Edges represent physically drawn segments only. Never join by label here.
    graph = defaultdict(set)
    for index, edge in enumerate(data["wires"]):
        with evidence(emit, f"wire[{index}]"):
            a, b = edge
            graph[a].add(b)
            graph[b].add(a)
    require(data["local"], "no local circuit requirements")
    for index, pair in enumerate(data["local"]):
        with evidence(emit, f"local[{index}]"):
            trace(data, graph, pair, emit)


def trace(data, graph, pair, emit):
    a, b = pair
    require(a != b, "identical local endpoints")
    label = f"{a} -> {b}"
    net = data["nets"][a]
    require(net and data["nets"][b], "NC in local circuit")
    stack, seen = [a], set()
    while stack:
        node = stack.pop()
        if node not in seen:
            seen.add(node)
            stack.extend(graph[node] - seen)
    if data["nets"][b] != net or any(data["nets"][v] != net for v in seen if v in data["nets"]):
        emit("FAIL", label, "inconsistent electrical nets")
    elif b not in seen:
        emit("REVIEW", label, f"{net} requires label jump or missing visible segment")
    else:
        emit("PASS", label, f"{net} directly traceable")


def board_origin(board, emit):
    """Use the lower-left origin shared by geometry and native outline checks."""
    origin = board.get("origin", [board.get("x", 0), board.get("y", 0)])
    require(isinstance(origin, list) and len(origin) == 2, "board.origin must be [x, y]")
    require(all(type(v) in (int, float) and isfinite(v) for v in origin), "invalid board.origin")
    if "origin" in board:
        for axis, value in zip(("x", "y"), origin):
            if axis in board:
                legacy = board[axis]
                if type(legacy) not in (int, float) or not isfinite(legacy):
                    emit("UNVERIFIED", "outline", f"invalid board.{axis}")
                elif legacy != value:
                    emit("FAIL", "outline", f"board.origin conflicts with board.{axis}")
    return origin


def geometry(d):
    baseline_diff.validate(d, "placement")
    b = d["board"]
    number(b["w"])
    number(b["h"])
    number(b.get("edge_clearance", 0), zero=True)
    number(b.get("grid", 0.25))
    refs = unique(p["ref"] for p in d["parts"])
    require(refs, "no parts")
    for p in d["parts"]:
        number(p["w"])
        number(p["h"])
        number(p.get("grid", 0.25))
        require(p.get("side", "top") in ("top", "bottom", "both"), "invalid side")
        require(isinstance(p.get("allow_overhang", False), bool), "invalid overhang exception")
        require(not p.get("zone") or p["zone"] in d.get("zones", {}), "unknown placement zone")
    keep = unique(k["name"] for k in d["keepouts"])
    for k in d["keepouts"]:
        require(k.get("side", "both") in ("top", "bottom", "both"), "invalid keepout side")
        require(type(k.get("movable", False)) is bool and (not k.get("movable") or "circle" in k),
                "movable requires a circular keepout")
        if "circle" in k:
            number(k["circle"][2])
        else:
            x, y, u, v = k["rect"]
            require(x < u and y < v, "invalid keepout")
        require(set(k.get("allow", [])) <= refs, "unknown keepout exception")
    for key, limit in (("near", "max"), ("apart", "min")):
        for pair in d.get(key, []):
            require({pair["a"], pair["b"]} <= refs, "missing constrained part")
            number(pair[limit], zero=True)
    return refs, keep


def placement(data, emit):
    cur = data["current"]
    board = cur["board"]
    cur = dict(cur, board=dict(board, origin=board_origin(board, emit)))
    # Keep usable records even when a capture includes a malformed extra object.
    usable = []
    for index, part in enumerate(cur["parts"]):
        with evidence(emit, f"part[{index}]"):
            geometry(dict(board=cur["board"], parts=[part], keepouts=[], zones=cur.get("zones", {})))
            usable.append(part)
    cur = dict(cur, parts=usable)
    refs, keep = geometry(cur)
    for group in ("omitted", "unassignedPads"):
        if data.get(group):
            emit("UNVERIFIED", group, f"unresolved capture entries {data[group]}")
    # Never inherit a board-independent spacing target as a hard manufacturing rule.
    require(not cur.get("spacing"), "use explicit apart pairs for mandatory gaps")
    opts = dict(cur, spacing=dict.fromkeys(placement_check.SPACING, 0))
    approved = {}
    if "baseline" in data:
        with evidence(emit, "baseline exemptions"):
            for part in data["baseline"]["parts"]:
                with evidence(emit, "baseline part"):
                    approved[part["ref"]] = part
    opts["parts"] = []
    for part in usable:
        base = approved.get(part["ref"], {})
        opts["parts"].append({**part, "class": base.get("class", ""),
                              "allow_overhang": base.get("allow_overhang", False)})
    errors, warnings, _, _, rects, bounds = placement_check.check(opts)
    for key, actual in (("parts", refs), ("keepouts", keep)):
        with evidence(emit, key):
            listed = unique(data["required"][key])
            if actual != listed:
                emit("UNVERIFIED", key, f"coverage missing={sorted(listed-actual)} extra={sorted(actual-listed)}")
    exact = (data.get("confirmed_envelopes") is True
             and all((p.get("rot_actual") or p.get("rot") or 0) % 90 == 0 for p in cur["parts"]))
    if not exact:
        emit("UNVERIFIED", "geometry", "confirm outline, connector body, holes and tool envelopes")
    for msg in errors:
        emit("FAIL" if exact else "REVIEW", "geometry", msg)
    for msg in warnings:
        emit("REVIEW", "placement", msg)
    if "baseline" in data:
        with evidence(emit, "baseline"):
            compare_layout(data, cur, emit)
    for side in ("top", "bottom"):
        areas = [r for p in cur["parts"] if p.get("side", "top") in (side, "both")
                 for r in [rects[p["ref"]]]]
        emit("INFO", side, f"projected envelope union {union_area(areas, bounds):.2f} mm2")


def compare_layout(data, cur, emit):
    base = data["baseline"]
    board = base["board"]
    base = dict(base, board=dict(board, origin=board_origin(board, emit)))
    geometry(base)
    tol = number(data.get("tol_mm", 0), zero=True)
    # Only the approved baseline may grant freedom to move a hole centre.
    holes = {k["name"]: k for k in base["keepouts"] if k.get("movable")}
    adjusted = []
    for k in cur["keepouts"]:
        original = holes.get(k["name"])
        if original and "circle" in k:
            if "limits" in original:
                x, y, u, v = original["limits"]
                a, b = k["circle"][:2]
                if not (x <= a <= u and y <= b <= v):
                    emit("FAIL", k["name"], f"outside approved limits {original['limits']}")
            centre = original["circle"][:2]
            if dist(centre, k["circle"][:2]) > tol:
                emit("REVIEW", k["name"], "free hole moved; verify support and tool access")
            k = dict(k, circle=[*centre, k["circle"][2]])
        adjusted.append(k)

    changed, info = baseline_diff.compare(
        base, dict(cur, keepouts=adjusted),
        tol_mm=tol, tol_deg=number(data.get("tol_deg", 0), zero=True))
    for msg in changed:
        emit("FAIL", "baseline", msg)
    for msg in info:
        emit("INFO", "baseline", msg)
    parts = {p["ref"]: p for p in cur["parts"]}
    for p in base["parts"]:
        ref = p["ref"]
        if p.get("zone") and ref in parts:
            box = placement_check.rect(parts[ref])
            x, y, u, v = base["zones"][p["zone"]]
            if box[0] < x or box[1] < y or box[2] > u or box[3] > v:
                emit("FAIL", ref, f"outside baseline zone {p['zone']}")
        if ref in parts and parts[ref].get("allow_overhang") and not p.get("allow_overhang"):
            emit("FAIL", ref, "new overhang exception")
    if cur["board"].get("edge_clearance", 0) < base["board"].get("edge_clearance", 0):
        emit("FAIL", "baseline", "edge clearance relaxed")
    for group, limit in (("near", "max"), ("apart", "min")):
        for rule in base.get(group, []):
            a, b = rule["a"], rule["b"]
            if a not in parts or b not in parts:
                emit("FAIL", "baseline", f"missing constrained part {a}/{b}")
                continue
            gap = placement_check.gap(placement_check.rect(parts[a]), placement_check.rect(parts[b]))
            violation = gap < rule[limit] - 1e-6 if group == "apart" else gap > rule[limit] + 1e-6
            if violation:
                emit("FAIL", "baseline", f"{group} {a}/{b} gap {gap:g} mm violates {limit} {rule[limit]}")


def union_area(rects, bounds):
    """Area of clipped axis-aligned envelope union, without double counting."""
    x0, y0, x1, y1 = bounds
    xs = sorted({x0, x1} | {x for r in rects for x in (r[0], r[2]) if x0 < x < x1})
    area = 0
    for left, right in zip(xs, xs[1:]):
        cursor = y0
        for low, high in sorted((y, min(v, y1)) for x, y, u, v in rects if x < right and u > left):
            area += (right-left) * max(0, high-max(low, cursor))
            cursor = max(cursor, high)
    return area


def point(p):
    require(isinstance(p, list) and len(p) == 3 and type(p[2]) is int and p[2] > 0
            and all(type(v) in (int, float) and isfinite(v) for v in p[:2]), "use [x,y,layer]")


def suspect_width(segment, limit, uncertain):
    """A source-specific upper endpoint, supplied only by the native adapter."""
    return bool(uncertain) and uncertain.get(id(segment), -1) >= limit


def routes(data, emit, uncertain=None):
    """Check declared ordered centreline paths, not shortest paths across a plane."""
    require(data, "no source/load paths")
    for index, path in enumerate(data):
        with evidence(emit, f"path[{index}]"):
            route(path, emit, uncertain)


def route(path, emit, uncertain=None):
    name = path["name"]
    target = number(path["min_width"])
    floor = number(path.get("neck_floor", target))
    require(floor <= target, "neck floor above target")
    effective = path.get("effective_min")
    if effective is None:
        emit("UNVERIFIED", name, "effective rule not read")
    elif number(path["effective_min"]) < target:
        emit("REVIEW", name, "effective width rule permits a narrower trunk")
    segments = path["segments"]
    require(segments, "empty path")
    length = squares = narrow = longest = vias = 0
    last = None
    complete = True
    for index, seg in enumerate(segments):
        valid = False
        with evidence(emit, f"{name} segment[{index}]"):
            if "net" in seg and seg["net"] != path.get("net"):
                emit("FAIL", name, "segment net differs from path")
            a, b = seg["a"], seg["b"]
            point(a)
            point(b)
            if last is not None and a != last:
                emit("FAIL", name, f"discontinuous path {last} -> {a}")
            if a[2] != b[2]:
                require(a[:2] == b[:2] and seg.get("via") is True, "layer change without via evidence")
                vias += 1
            else:
                width = number(seg["width"])
                if (effective is not None and width + 1e-7 < effective
                        and not suspect_width(seg, effective, uncertain)):
                    emit("FAIL", name, f"{a} width {width} below effective minimum {effective}")
                if width < floor and not suspect_width(seg, floor, uncertain):
                    emit("FAIL", name, f"{a} width {width} below neck floor {floor}")
                run = number(dist(a[:2], b[:2]))
                length += run
                squares += run / width
                narrow = narrow + run if width < target and not suspect_width(seg, target, uncertain) else 0
                longest = max(longest, narrow)
            valid = True
        if not valid:
            complete = False
            narrow = 0
        last = b if valid else None
    with evidence(emit, name):
        require(isinstance(path["net"], str) and path["net"].strip(), "missing path net")
        require(path["source"]["pin"] != path["sink"]["pin"], "identical source and sink")
    for role, index, key in (("source", 0, "a"), ("sink", -1, "b")):
        with evidence(emit, f"{name} {role}"):
            actual = segments[index][key]
            endpoint = path[role]
            require(isinstance(endpoint["pin"], str) and endpoint["pin"].strip(), "missing pin")
            point(endpoint["at"])
            if actual != endpoint["at"]:
                emit("FAIL", name, f"{role} {endpoint['pin']} expected {endpoint['at']}, got {actual}")
    if longest > number(path.get("allow_neck_mm", 0), zero=True) + 1e-7:
        emit("FAIL", name, "narrow segment exceeds approved allowance")
    if not complete:
        return
    number(length)
    direct = dist(segments[0]["a"][:2], last[:2])
    emit("INFO", name, f"length={length:.3f} direct={direct:.3f} mm, "
         f"squares={squares:.2f} vias={vias} longest neck={longest:.3f} mm")
    if "detour" in path and length > number(path["detour"]) * direct:
        emit("REVIEW", name, "compare rerouting or placement")
    if "current_a" in path:
        mv = squares * number(path["sheet_mohm"]) * number(path["current_a"])
        emit("INFO", name, f"trace-only estimate {mv:.3f} mV, excludes vias and return")
        if mv > number(path["budget_mv"]):
            emit("REVIEW", name, "trace estimate exceeds budget")


def rules(data, emit):
    """Match named requirements to effective rule readback and observed copper."""
    require(data["requirements"], "no network or pad requirements")
    allowed = {"min_width", "min_clearance", "min_mask_web", "min_spoke_width",
               "min_spokes", "min_via_drill", "min_via_outer", "connection"}
    for obj, limits in data["requirements"].items():
        if not isinstance(limits, dict) or not limits:
            emit("UNVERIFIED", obj, "invalid or empty constraint")
            continue
        for key, goal in limits.items():
            with evidence(emit, f"{obj} {key}"):
                require(key in allowed, "unknown constraint")
                compare_rule(data, obj, key, goal, emit)


def compare_rule(data, obj, key, goal, emit):
    connection = key == "connection"
    if connection:
        require(goal in ("solid", "thermal"), "unknown connection requirement")
    else:
        number(goal)

    def violates(value, limit):
        return value != limit if connection else value + 1e-7 < limit

    effective = None
    for source in ("effective", "observed"):
        with evidence(emit, f"{obj} {source} {key}"):
            value = data.get(source, {}).get(obj, {}).get(key)
            if value is None:
                emit("UNVERIFIED", obj, f"missing {source} {key}")
                continue
            if connection:
                require(value in ("solid", "thermal", "isolated"), "unknown pad connection")
            else:
                number(value, zero=True)
            if violates(value, goal):
                state = "FAIL" if source == "observed" else "REVIEW"
                emit(state, obj, f"{source} {key}={value}, required {goal}")
            if source == "effective":
                effective = value
            elif effective is not None and effective != goal and violates(value, effective):
                emit("FAIL", obj, f"observed {key}={value} conflicts with effective {effective}")


IDENTITY = ("project", "board", "schematic", "page", "pcb")


def identities(views, emit):
    for key in IDENTITY:
        values = {}
        for name, view in views.items():
            with evidence(emit, f"{name}.{key}"):
                value = view[key]
                require(isinstance(value, str) and value.strip(), f"unknown {key}")
                values[name] = value
        if len(set(values.values())) > 1:
            emit("FAIL", key, f"target identity mismatch across {', '.join(values)}, stop writes")


def delivery(data, emit):
    """Check evidence for one target. This never opens the client or repeats a write."""
    identities({k: data.get(k, {}) for k in ("target", "current", "reopened")}, emit)
    for k in ("private", "same_board_update", "erc", "drc", "saved", "personal_reopen", "editable"):
        if data.get(k) is False:
            emit("FAIL", k, "negative evidence")
        elif data.get(k) is not True:
            emit("UNVERIFIED", k, "missing evidence")
    digests = set()
    for k in ("current", "reopened"):
        with evidence(emit, k):
            require(type(data[k]["airwires"]) is int, "missing airwire count")
            if data[k]["airwires"] != 0:
                emit("FAIL", k, "unrouted connections")
        with evidence(emit, k):
            digest = data[k]["content"]
            require(isinstance(digest, str) and digest.strip(), "missing normalized content digest")
            digests.add(digest)
    if len(digests) > 1:
        emit("FAIL", "persistence", "reopened content mismatch")
    from .coverage import delivery as verify_delivery
    verify_delivery(data, emit)
