"""Independent task inventory and Rev.A evidence checks, separate from V1 hashes."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import xml.etree.ElementTree as ET

from .core import evidence, identities, number, require, unique
from .capture import full_digest, mm
from .probes import crossings


def text_items(svg):
    """Flat text/tspan exports. Keep ancestor transforms; ignore generated IDs."""
    require(isinstance(svg, str) and "<!" not in svg, "unsupported SVG declarations")
    try:
        root = ET.fromstring(svg)
    except ET.ParseError as exc:
        raise ValueError("bad SVG") from exc
    require(root.tag.split("}")[-1] == "svg", "not an SVG export")
    items = Counter()

    def attrs(n):
        return tuple(sorted((k, v) for k, v in n.items() if k != "id"))

    def visit(n, context):
        tag = n.tag.split("}")[-1]
        if tag == "text":
            require(all(c.tag.split("}")[-1] == "tspan" and not len(c) for c in n),
                    "unsupported nested text")
            spans = tuple((attrs(c), c.text, c.tail) for c in n)
            items["".join(n.itertext()), context, attrs(n), spans] += 1
        else:
            parents = context + (attrs(n),) if attrs(n) else context
            for child in n:
                visit(child, parents)
    visit(root, ())
    require(items, "no exported text")
    return items


def compare_text(before, after, emit):
    with evidence(emit, "SVG geometry"):
        compare_graphics(before, after, emit)
    a, b = text_items(before), text_items(after)
    def strings(items):
        return Counter(row[0] for row in items.elements())
    for label, delta in (("removed", a-b), ("added", b-a)):
        for row, count in delta.items():
            state = "FAIL" if strings(a)[row[0]] != strings(b)[row[0]] else "REVIEW"
            emit(state, row[0], f"{label} x{count} text/position/style {row[2]}")
    emit("INFO", "SVG", f"text runs {a.total()} -> {b.total()}")


def track_minimum(board, net):
    row, = [n for n in board["nr"] if n["name"] == net and n["type"] == "net"]
    options = board["rules"]["config"]["Physics"]["Track"]
    if row["Track"] == "default":
        rule, = [r for r in options.values() if r["isSetDefault"] is True]
    else:
        rule = options[row["Track"]]
    form = rule["form"]
    require(rule["unit"] == "mm" and form["status"] == 1 and set(form["data"]) == {"1"},
            "unsupported layer/unit or track table")
    return number(form["data"]["1"]["minValue"])


def native_width(data, board, emit):
    """Compare reported net-level settings. Region precedence needs separate evidence."""
    rules = data.get("rules", {})
    targets = set()
    for source in ("requirements", "effective", "observed"):
        with evidence(emit, source):
            for name, limits in rules.get(source, {}).items():
                with evidence(emit, name):
                    if "min_width" in limits:
                        targets.add(name)
    for net in sorted(targets):
        with evidence(emit, net):
            minimum = track_minimum(board, net)
            emit("INFO", net, f"nr/Track minimum {minimum} mm, net scope only")
            with evidence(emit, net):
                if number(rules["effective"][net]["min_width"]) != minimum:
                    emit("FAIL", net, f"{net} native Track minimum {minimum} differs from claim")
            with evidence(emit, net):
                actual = min(mm(number(line[6])) for line in board["lines"] if line[1] == net)
                if abs(actual - number(rules["observed"][net]["min_width"])) > .00001:
                    emit("FAIL", net, f"native straight minimum {actual} differs from observation")
    for route in data.get("routes", []):
        with evidence(emit, "path Track"):
            minimum = track_minimum(board, route["net"])
            if number(route["effective_min"]) != minimum:
                emit("FAIL", route["name"], f"{route['name']} native Track minimum {minimum} differs from claim")


def inventory(data, spec, emit):
    """The caller selects full scope. Missing or unsupported expectations never relax it."""
    for section in ("pins", "placement", "safety", "schematic", "routes", "rules", "copper", "delivery"):
        if not data.get(section):
            emit("UNVERIFIED", section, "missing section " + section)
    pins = data.get("pins", {})
    with evidence(emit, "scope"):
        require(isinstance(spec["basis"], str) and spec["basis"].strip(), "missing independent basis")
    with evidence(emit, "na"):
        require("na" not in spec, "na exclusions require independent review")
    for name, section in data.items():
        if name == "safety":
            continue
        for item in (section if isinstance(section, list) else [section]):
            with evidence(emit, name):
                identities({"scope": spec["target"], name: item["target"]}, emit)
                if spec["target"]["revision"] != item["target"]["revision"]:
                    emit("FAIL", name, "stale task revision")
    with evidence(emit, "placement"):
        require(data["placement"]["baseline"], "no mechanical baseline")
    with evidence(emit, "copper"):
        require("include_nets" not in data["copper"] and data["copper"]["archive"],
                "need full manufacturing archive")
    for key, getter in (
        ("parts", lambda: (p["ref"] for p in data["placement"]["current"]["parts"])),
        ("parts", lambda: pins["devices"].keys()),
        ("keepouts", lambda: (k["name"] for k in data["placement"]["current"]["keepouts"])),
        ("faults", lambda: (f["name"] for f in data["safety"])),
    ):
        with evidence(emit, key):
            expected = spec[key]
            require(isinstance(expected, list) and expected, "missing independent inventory")
            actual = unique(getter())
            for missing in sorted(unique(expected) - actual):
                emit("UNVERIFIED", missing, f"missing {key} entry")
    with evidence(emit, "local"):
        require(spec["local"], "no expected pairs")
        seen = set()
        for pair in data.get("schematic", {}).get("local", []):
            with evidence(emit, "local pair"):
                seen.add(frozenset(pair))
        for a, b in spec["local"]:
            if frozenset((a, b)) not in seen:
                emit("UNVERIFIED", f"{a}-{b}", f"missing local {a} {b}")
    with evidence(emit, "routes"):
        require(spec["routes"], "no expected paths")
        actual = {}
        for r in data.get("routes", []):
            with evidence(emit, "route"):
                key = r["net"], r["source"]["pin"], r["sink"]["pin"]
                require(key not in actual, "duplicate route")
                actual[key] = r
        for net, a, b, width, floor, length in spec["routes"]:
            r = actual.get((net, a, b))
            if not r:
                emit("UNVERIFIED", net, f"missing route {net} {a} {b}")
            elif (r["min_width"], r.get("neck_floor", r["min_width"]),
                  r.get("allow_neck_mm", 0)) != (width, floor, length):
                emit("FAIL", net, f"path limits differ for {a} {b}")
    with evidence(emit, "rules"):
        require(spec["rules"], "no expected rules")
        for obj, limits in spec["rules"].items():
            for key, value in limits.items():
                actual = data.get("rules", {}).get("requirements", {}).get(obj, {}).get(key)
                if actual != value:
                    emit("UNVERIFIED" if actual is None else "FAIL", obj, f"rule {obj} {key} expected {value}")
    from .__main__ import read
    with evidence(emit, "PCB readback"):
        board = read(pins["readback"][1])["value"]
        with evidence(emit, "PCB identity"):
            identities({"scope": spec.get("target", {}), "PCB": board["T"]}, emit)
        native_width(data, board, emit)
    with evidence(emit, "schematic readback"):
        crossings(read(pins["readback"][0])["value"], emit)
    if isinstance(data.get("delivery"), dict) and "simulation" in data["delivery"]:
        emit("UNVERIFIED", "delivery", "simulation is not evidence")
    # No adapter in this version verifies these engineering judgments.
    for topic in ("source independence and fault coverage", "package and assembly",
                  "visual review and ERC", "regional rules and detailed DRC",
                  "return paths, heat and stencil", "private save, reopen and editability"):
        emit("UNVERIFIED", topic, "independent evidence review required outside automated scope")


def delivery(data, emit):
    """Recompute each capture independently. Never certify private/session operations."""
    from .__main__ import read
    if "simulation" in data and not any("readback" in data.get(k, {}) for k in ("current", "reopened")):
        for role in ("current", "reopened"):
            with evidence(emit, role + " readback"):
                item = data["simulation"][role]
                require(item and sha256(json.dumps(item, sort_keys=True).encode()).hexdigest()
                        == data[role]["content"], "unverified simulation readback")
        emit("INFO", "simulation", "synthetic comparison only, no delivery evidence")
        return
    compare_captures(data, read, emit)


def compare_captures(data, read, emit):
    captures = {}
    for role in ("current", "reopened"):
        view = data.get(role, {})
        for index, kind in enumerate(("schematic", "PCB")):
            with evidence(emit, f"{role} {kind} readback"):
                path = Path(view["readback"][index]).resolve()
                raw = read(path)["value"]
                captures[role, kind] = path, raw
                if role == "reopened" and ("current", kind) in captures:
                    if path.samefile(captures["current", kind][0]):
                        emit("UNVERIFIED", kind, "reused capture file")
        if (role, "PCB") in captures:
            pcb = captures[role, "PCB"][1]
            with evidence(emit, role + " identity"):
                identities({"target": data["target"], role: pcb["T"]}, emit)
            with evidence(emit, role + " rats"):
                if pcb["rats"]["total"] != view["airwires"]:
                    emit("FAIL", role, "airwire claim mismatch")
            with evidence(emit, role + " DRC"):
                drc = pcb["drc"]
                if drc["state"] != "passed" or drc["failedItems"] or drc["totalCount"]:
                    emit("REVIEW", role, "inspect detailed DRC result")
        if (role, "schematic") in captures:
            sch = captures[role, "schematic"][1]
            with evidence(emit, role + " net"):
                if json.loads(sch["net"])["projectId"] != data["target"]["project"]:
                    emit("FAIL", role, "schematic project mismatch")
            with evidence(emit, role + " ERC"):
                if sch["erc"]:
                    emit("REVIEW", role, "inspect ERC records")
        if (role, "schematic") in captures and (role, "PCB") in captures:
            with evidence(emit, role + " hash"):
                digest = full_digest(sch, pcb)
                if digest != view["content"] or digest != data["target"]["revision"]:
                    emit("FAIL", role, "readback digest does not match content or revision")
    with evidence(emit, "SVG"):
        compare_text(captures["current", "schematic"][1]["svg"],
                     captures["reopened", "schematic"][1]["svg"], emit)
    with evidence(emit, "native rules"):
        p, q = (captures[k, "PCB"][1] for k in ("current", "reopened"))
        if (sorted(p["nr"], key=lambda n: n["name"]) != sorted(q["nr"], key=lambda n: n["name"])
                or p["rules"] != q["rules"]):
            emit("REVIEW", "rules", "inspect native rule differences")
    emit("REVIEW", "delivery", "verify provenance, rule scope and session evidence independently")


def graphics(svg):
    """Compare supported vector geometry separately from text and frozen V1 digests."""
    require(isinstance(svg, str) and "<!" not in svg, "unsupported SVG declaration")
    try:
        root = ET.fromstring(svg)
    except ET.ParseError as exc:
        raise ValueError("bad SVG") from exc
    items, other = Counter(), set()

    def visit(node, context):
        tag = node.tag.split("}")[-1]
        attrs = tuple(sorted((k, v) for k, v in node.items() if k != "id"))
        if tag in ("rect", "path", "circle", "ellipse", "line", "polyline", "polygon"):
            items[tag, context, attrs] += 1
        elif tag in ("svg", "g"):
            for child in node:
                visit(child, context + (attrs,) if attrs else context)
        elif tag != "text":
            other.add(tag)
    visit(root, ())
    return items, other


def compare_graphics(before, after, emit):
    a, x = graphics(before)
    b, y = graphics(after)
    for label, delta in (("removed", a-b), ("added", b-a)):
        for (tag, parents, attrs), count in delta.items():
            emit("REVIEW", tag, f"{label} x{count} {str(attrs)[:220]} transform {str(parents)[-100:]}")
    if x or y:
        emit("UNVERIFIED", "SVG", f"inspect unsupported {sorted(x | y)} and rendered occlusion")
    emit("INFO", "SVG", f"vector primitives {a.total()} -> {b.total()}")
