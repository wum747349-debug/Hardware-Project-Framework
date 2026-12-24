"""Two-layer connectivity screening. All geometries in millimetres."""
import hashlib
import re
import warnings
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile, BadZipFile

from gerbonara import GerberFile, graphic_primitives as gp
from gerbonara.utils import MM, approximate_arc
from shapely import (LineString, Point, Polygon, box, get_parts,
                     from_wkt, union_all, line_merge)
from shapely.errors import GEOSException

from .core import evidence, number, require, nets


def primitive(p):
    require(p.polarity_dark, "clear polarity requires independent decoding")
    if isinstance(p, gp.Circle):
        return Point(p.x, p.y).buffer(p.r, quad_segs=32)
    if isinstance(p, gp.Rectangle):
        return Polygon(p.to_arc_poly().outline)
    if isinstance(p, gp.ArcPoly):
        require(not any(k and k[0] is not None for k in p.arc_centers), "region with curved edges")
        # Keyhole contours in the JLC export have coincident entry and exit lines.
        return Polygon(p.outline).buffer(0)
    if isinstance(p, gp.Line):
        pts = [(p.x1, p.y1), (p.x2, p.y2)]
    elif isinstance(p, gp.Arc):
        pts = list(approximate_arc(p.cx, p.cy, p.x1, p.y1, p.x2, p.y2,
                                   p.clockwise, max_error=0.001))
    else:
        raise ValueError(f"unsupported shape {type(p).__name__}")
    return LineString(pts).buffer(p.width / 2, quad_segs=32)


def layer(text):
    require("%MOMM*%" in text and "%IPNEG" not in text and "%SR" not in text,
            "requires positive unpanelized metric Gerber")
    with warnings.catch_warnings():
        warnings.simplefilter("error", SyntaxWarning)
        artwork = GerberFile.from_string(text)
        shapes, flashes = [], []
        for obj in artwork.objects:
            shapes_here = [primitive(p) for p in obj.to_primitives(unit=MM)]
            require(shapes_here and all(not s.is_empty for s in shapes_here), "invalid shape")
            shapes.extend(shapes_here)
            if type(obj).__name__ == "Flash":
                flashes.append(union_all(shapes_here))
    require(shapes, "empty copper layer")
    return union_all(shapes), flashes


def drills(text):
    """Only explicit metric JLC through-drill hits and G85 slots."""
    tools, holes, radius = {}, [], None
    rows = [line.strip() for line in text.splitlines() if line.strip() and not line.startswith(";")]
    require("METRIC,LZ,0000.00000" in rows and "G90" in rows and rows[-1] == "M30",
            "unsupported drill units, mode or terminator")
    coord = r"X(-?\d+\.\d+)Y(-?\d+\.\d+)"
    for line in rows:
        if line in ("M48", "METRIC,LZ,0000.00000", "%", "G05", "G90", "M30"):
            continue
        if match := re.fullmatch(r"(T\d+)C(\d+\.\d+)", line):
            tools[match[1]] = number(float(match[2])) / 2
        elif line in tools:
            radius = tools[line]
        elif match := re.fullmatch(coord + "(?:G85" + coord + ")?", line):
            require(radius, "missing drill tool")
            start = float(match[1]), float(match[2])
            end = (float(match[3]), float(match[4])) if match[3] else None
            axis = LineString([start, end]) if end else Point(start)
            holes.append((axis, axis.buffer(radius, quad_segs=32)))
        else:
            raise ValueError(f"unsupported drill record {line[:60]}")
    return holes


def archive(data):
    path = Path(data["archive"])
    require(hashlib.sha256(path.read_bytes()).hexdigest() == data["sha256"], "archive hash mismatch")
    with ZipFile(path) as z:
        def read(suffix):
            files = [i for i in z.infolist() if i.filename.endswith(suffix)]
            require(len(files) == 1 and files[0].file_size < 64000000, f"check layer {suffix}")
            return z.read(files[0]).decode("ascii")
        require(not any(re.search(r"\.(G\d+|G[PIL]\d+|GM\d+)$", n, re.I) for n in z.namelist()),
                "unexpected inner or mechanical layer")
        artwork = {side: layer(read(ext)) for side, ext in (("top", ".GTL"), ("bottom", ".GBL"))}
        return artwork, drills(read("Drill_PTH_Through.DRL")), drills(read("Drill_NPTH_Through.DRL"))


def inspect(data, emit):
    try:
        if "archive" in data:
            artwork, plated, bare = archive(data)
        else:
            artwork = {s: (from_wkt(data["layers"][s]), []) for s in ("top", "bottom")}
            plated, bare = (drills(data[t]) for t in ("pth", "npth"))
        check(data, artwork, plated, bare, emit)
    except (BadZipFile, SyntaxError, SyntaxWarning, GEOSException, RuntimeError,
            NotImplementedError, AssertionError) as exc:
        raise ValueError(f"unsupported manufacturing data {exc}") from exc


def check(data, artwork, plated, bare, emit):
    nets(data["pads"])
    holes = union_all([h for _, h in plated + bare])
    pieces = {}
    for side, (shape, _) in artwork.items():
        require(not shape.is_empty and shape.is_valid and shape.geom_type in ("MultiPolygon", "Polygon"),
                f"invalid {side} copper")
        pieces[side] = list(get_parts(shape.difference(holes)))
    emit("INFO", "drill", f"PTH={len(plated)} NPTH={len(bare)} "
         f"slots={sum(a.geom_type == 'LineString' for a, _ in plated)}")
    if "_pcb" in data:
        with evidence(emit, "drill inventory"):
            reconcile_drills(data["_pcb"], plated, bare, emit)
    parent = {}

    def root(key):
        while key in parent:
            key = parent[key]
        return key

    # Only plated walls join layers. Remove drilled areas before testing the copper.
    walls = []
    through = []
    for axis, hole in plated:
        linked = [(side, i) for side, seq in pieces.items() for i, poly in enumerate(seq)
                  if poly.intersection(hole.boundary).length > 1e-6]
        if len({s for s, _ in linked}) < 2:
            emit("REVIEW", str(axis.centroid), "check missing annulus or single-sided plated hole")
        if linked:
            first = root(linked[0])
            for item in linked[1:]:
                if root(item) != first:
                    parent[root(item)] = first
            walls.append((axis, linked[0]))
            if len({s for s, _ in linked}) == 2:
                through.append((axis, linked[0]))

    mapping, owners = defaultdict(set), defaultdict(set)
    for index, pad in enumerate(data["pads"]):
        name = f"{pad['ref']}.{pad['num']}"
        side, pt = pad["layer"], Point(pad["x"], pad["y"])
        require(side in pieces, "unknown pad layer")
        require(isinstance(pad.get("d", False), bool), "unknown pad drill state")
        if pad.get("d"):
            found = [node for axis, node in walls if axis.distance(pt) <= 0.01]
        else:
            found = [(side, j) for j, poly in enumerate(pieces[side]) if poly.covers(pt)]
        if len(found) != 1:
            emit("FAIL", name, "pad has no unique copper or plated hole")
            continue
        island = root(found[0])
        net = pad["n"] or f"<NC:{name}:{index}>"
        mapping[net].add(island)
        owners[island].add(net)
    for island, labels in owners.items():
        if len(labels) > 1:
            emit("FAIL", str(island), f"merged {sorted(labels)}")
    for net, nodes in mapping.items():
        if len(nodes) > 1:
            emit("FAIL", net, f"split across {len(nodes)} islands")
    emit("INFO", "coverage", f"{len(data['pads'])} endpoints, {len(mapping)} groups incl. isolated NC")
    route_copper(data.get("_paths", []), pieces, root, owners, through, emit)
    from .probes import returns
    returns(data.get("returns", []), pieces, root, owners, emit)
    check_exits(data, artwork, pieces, holes, emit)


def pad_flash(flashes, pt):
    matches = [f for f in flashes if f.covers(pt)]
    require(len(matches) == 1, "missing or ambiguous pad flash")
    return matches[0]


def check_exits(data, artwork, pieces, holes, emit):
    from .probes import thermal
    goals = {name: row for name, row in data.get("_connections", {}).items()
             if isinstance(row, dict) and {"connection", "min_spokes", "min_spoke_width"} & row.keys()}
    pending = set(goals)
    fills = {}
    requests = data.get("exits", [])
    if not isinstance(requests, list):
        emit("UNVERIFIED", "exits", "expected an exit request list")
        requests = []
    for i, request in enumerate(requests):
        with evidence(emit, f"exit[{i}]"):
            name = request["pin"]
            require(isinstance(name, str) and name.strip(), "invalid exit pin")
            pending.discard(name)
            with evidence(emit, name):
                try:
                    pads = [p for p in data["pads"] if f"{p['ref']}.{p['num']}" == name]
                    require(len(pads) == 1, f"missing or ambiguous {name}")
                    pad = pads[0]
                    side, pt = pad["layer"], Point(pad["x"], pad["y"])
                    local = [p for p in pieces[side] if p.covers(pt)]
                    require(len(local) == 1, "exit analysis requires undrilled pad")
                    if name in goals:
                        with evidence(emit, name):
                            require("archive" in data, "manufactured fill required for independent connection check")
                            flash = pad_flash(artwork[side][1], pt)
                            if side not in fills:
                                fill, tracks = fill_layers(data["archive"], side)
                                fills[side] = fill.difference(holes), tracks
                            fill, tracks = fills[side]
                            classify_fill(name, flash, fill, local[0], tracks, goals[name],
                                          request.get("offset"), emit)
                    if "bounds" in request:
                        flash = box(*request["bounds"])
                        require(flash.covers(pt), "bad pad bounds")
                    else:
                        flash = pad_flash(artwork[side][1], pt)
                    offset = number(request["offset"])
                    cut = flash.buffer(offset).boundary.intersection(local[0])
                    spans = sorted(round(g.length, 4) for g in get_parts(line_merge(cut)) if g.length > 1e-6)
                    if "thermal" in request:
                        thermal(name, request["thermal"], spans, emit)
                    emit("REVIEW", name, f"connected copper at +{offset} mm, spans {spans} mm. Check return and heat.")
                except (BadZipFile, SyntaxError, SyntaxWarning, GEOSException, RuntimeError,
                        NotImplementedError, AssertionError) as exc:
                    emit("UNVERIFIED", name, f"unsupported exit data {exc}")
    for name in sorted(pending):
        emit("UNVERIFIED", name, "missing exit request for independent connection requirement")


def reconcile_drills(pcb, plated, bare, emit):
    """One-to-one round drill inventory, including pads and unowned NPTH."""
    from .capture import mm
    from .core import evidence
    expected = []
    for ident, x, y, drill, metal, *_ in pcb["holes"]:
        require(metal is False, "unknown bare hole")
        expected.append((ident, x, y, drill, False))
    for ident, _, x, y, diameter, *_ in pcb["vias"]:
        expected.append((ident, x, y, ["ROUND", diameter], True))
    for ref, part in pcb["pcb"].items():
        for num, _, x, y, _, _, drill, *_ in part[6]:
            if drill:
                expected.append((f"{ref}.{num}", x, y, drill, True))
    remaining = {True: list(plated), False: list(bare)}
    for name, x, y, drill, metal in expected:
        with evidence(emit, name):
            require(drill[0] == "ROUND", "unsupported drill shape")
            point = Point(mm(x), mm(y))
            rows = remaining[metal]
            for i, (axis, hole) in enumerate(rows):
                if (axis.geom_type == "Point" and axis.distance(point) <= .005
                        and abs(hole.bounds[2]-hole.bounds[0]-mm(drill[1])) <= .005):
                    rows.pop(i)
                    break
            else:
                emit("FAIL", name, f"missing matching drill at {point}, plated={metal}")
    for metal, rows in remaining.items():
        for axis, _ in rows:
            emit("FAIL", "drill", f"unmatched drill at {axis}, plated={metal}")


def route_copper(paths, pieces, root, owners, walls, emit):
    from .core import evidence
    for path in paths:
        with evidence(emit, "copper path"):
            for i, seg in enumerate(path["segments"]):
                obj = f"{path['net']} segment[{i}]"
                with evidence(emit, obj):
                    a, b = seg["a"], seg["b"]
                    if a[2] != b[2]:
                        if not any(axis.distance(Point(a[:2])) <= .005 and
                                   path["net"] in owners[root(node)] for axis, node in walls):
                            emit("FAIL", obj, f"no same-net plated drill {a} -> {b}")
                        continue
                    side = {1: "top", 2: "bottom"}[a[2]]
                    line = LineString([a[:2], b[:2]])
                    for j, poly in enumerate(pieces[side]):
                        hit = line.intersection(poly)
                        if hit.is_empty:
                            continue
                        labels = owners[root((side, j))]
                        if labels and path["net"] not in labels:
                            emit("FAIL", obj, f"{side} crosses {sorted(labels)} at {hit.representative_point()}")


def resolve_widths(paths, archive_path, board, emit, uncertain, rules):
    """JLC adapter, 4 decimal mil readback rounded to 6 decimal mm. No global epsilon."""
    from math import dist
    from .core import evidence
    from .capture import mm
    candidates = []
    for path in paths:
        with evidence(emit, "width boundary"):
            for seg in path["segments"]:
                if seg["a"][2] != seg["b"][2]:
                    continue
                limits = [path.get(key) for key in ("min_width", "neck_floor", "effective_min")]
                for table in rules.values() if isinstance(rules, dict) else ():
                    if isinstance(table, dict):
                        for obj in (path.get("net"), path.get("name")):
                            if isinstance(table.get(obj), dict):
                                limits.append(table[obj].get("min_width"))
                near = [v for v in limits if type(v) in (float, int) and abs(v-seg["width"]) <= .00000178]
                if not near:
                    continue
                with evidence(emit, path["name"]):
                    line, = [v for v in board["lines"] if v[0] == seg["id"] and v[1] == path["net"]]
                    require(line[7] == seg["a"][2] and abs(mm(line[6])-seg["width"]) <= .00000051,
                            "width not backed by native segment")
                    require(abs(line[6]-round(line[6], 4)) < 1e-8, "unknown source precision")
                    upper = mm(line[6]) + .00000127
                    if any(seg["width"] < v <= upper for v in near):
                        uncertain[id(seg)] = upper
                        emit("REVIEW", path["name"], f"native rounding boundary at {seg['a']}, check aperture")
                    candidates.append((path, seg))
    if not candidates or archive_path is None:
        return
    lines = {}
    with ZipFile(archive_path) as z:
        for path, seg in candidates:
            with evidence(emit, path["name"]):
                side = {1: ".GTL", 2: ".GBL"}[seg["a"][2]]
                if side not in lines:
                    entry, = [e for e in z.infolist() if e.filename.endswith(side)]
                    require(entry.file_size < 64000000, "layer too large")
                    raw = z.read(entry).decode("ascii")
                    require("%MOMM*%" in raw and "%SR" not in raw and "%IPNEG" not in raw, "layer format")
                    lines[side] = [p for o in GerberFile.from_string(raw).objects
                                   for p in o.to_primitives(unit=MM) if isinstance(p, gp.Line) and p.polarity_dark]
                matches = [p.width for p in lines[side] if any(
                    max(dist(seg["a"][:2], a), dist(seg["b"][:2], b)) <= .002
                    for a, b in (((p.x1, p.y1), (p.x2, p.y2)), ((p.x2, p.y2), (p.x1, p.y1))))]
                if len(matches) != 1 or abs(matches[0]-seg["width"]) > .00000178:
                    emit("REVIEW", path["name"], f"ambiguous aperture at {seg['a']}")
                else:
                    uncertain.pop(id(seg), None)
                    emit("INFO", path["name"], f"boundary {seg['width']} resolved by Gerber {matches[0]}")
                    seg["width"] = matches[0]


def classify_fill(name, pad, fill, actual, traces, goal, offset, emit):
    """Simple positive, isolated pad in a known pour. Do not infer native mode from exits."""
    # The caller validates the illustrative offset separately. These sections are at the pad edge.
    require(fill.is_valid and pad.is_valid and fill.intersects(pad), "missing rebuilt fill")
    if not actual.covers(pad.representative_point()):
        emit("FAIL", name, "missing copper on pad")
        return
    # Inspect adjacent, independent sections at the pad edge. Only axis-aligned,
    # constant rectangular webs can justify a width verdict in this adapter.
    scale = min(pad.bounds[2]-pad.bounds[0], pad.bounds[3]-pad.bounds[1])
    spans = []
    modes = []
    previous = None
    for delta in (scale / 100, scale / 50):
        outer = pad.buffer(delta)
        ring = outer.boundary
        if (traces.intersects(ring) or
                actual.intersection(ring).symmetric_difference(fill.intersection(ring)).length > 1e-6):
            emit("REVIEW", name, "parallel track or cut differs from fill, check connection")
            return
        if fill.covers(outer):
            modes.append("solid")
            continue
        cuts = [p for p in get_parts(line_merge(ring.intersection(fill))) if p.length > 1e-6]
        if not cuts:
            emit("UNVERIFIED", name, "no observable spokes, verify isolation separately")
            return
        if (not pad.equals(pad.envelope) or len(cuts) < 2 or any(
                min(p.bounds[2]-p.bounds[0], p.bounds[3]-p.bounds[1]) > 1e-8 for p in cuts)):
            emit("REVIEW", name, "ambiguous or curved thermal section")
            return
        # Oblique webs can have equal projections at different tangential positions.
        def section(p):
            x, y, u, v = p.bounds
            if abs(x-u) < 1e-8:
                return "L" if x < pad.centroid.x else "R", round(y, 8), round(v, 8)
            return "B" if y < pad.centroid.y else "T", round(x, 8), round(u, 8)

        positions = sorted(section(p) for p in cuts)
        if previous is not None and positions != previous:
            emit("REVIEW", name, "oblique or varying spokes, verify perpendicular width")
            return
        previous = positions
        widths = sorted(round(p.length, 8) for p in cuts)
        if spans and widths != spans:
            emit("REVIEW", name, "nonuniform spokes, verify section")
            return
        spans = widths
        modes.append("thermal")
    if len(set(modes)) != 1:
        emit("REVIEW", name, "inconsistent pad-edge sections")
        return
    mode = modes[0]
    emit("INFO", name, f"section {mode}, spans {spans}")
    if "connection" in goal:
        with evidence(emit, name):
            required = goal["connection"]
            require(required in ("solid", "thermal"), "invalid connection requirement")
            if mode != required:
                emit("FAIL", name, f"section {mode} violates {required}")
    for field in ("min_spokes", "min_spoke_width"):
        if field not in goal:
            continue
        with evidence(emit, name):
            minimum = number(goal[field], zero=True)
            if mode != "thermal":
                emit("UNVERIFIED", name, f"no thermal section to measure {field}")
                continue
            measured = len(spans) if field == "min_spokes" else min(spans)
            if measured < minimum:
                emit("FAIL", name, f"weak thermal section: {field} measured {measured:g}, required {minimum:g}")


def fill_layers(path, side):
    """Parse explicit positive regions and separate tracks, never merge pad flashes into fill."""
    suffix = {"top": ".GTL", "bottom": ".GBL"}[side]
    with ZipFile(path) as z:
        entry, = [e for e in z.infolist() if e.filename.endswith(suffix)]
        gerber = GerberFile.from_string(z.read(entry).decode("ascii"))
    groups = {"Region": [], "Line": [], "Arc": []}
    for obj in gerber.objects:
        key = type(obj).__name__
        if key in groups:
            groups[key].extend(primitive(p) for p in obj.to_primitives(unit=MM))
    return union_all(groups["Region"]), union_all(groups["Line"] + groups["Arc"])
