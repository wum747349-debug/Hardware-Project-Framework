"""Small geometric probes. Use mm on one layer, or drawing units for the sheet."""
from itertools import combinations
from math import dist, isfinite

from .core import evidence, number, require


def overlap(boxes, emit):
    """Visible text/pin bounds in a common frame. Touch is allowed."""
    for (a, x), (b, y) in combinations(boxes.items(), 2):
        with evidence(emit, f"{a}/{b}"):
            require(all(len(r) == 4 and all(map(isfinite, r)) and r[0] < r[2] and r[1] < r[3]
                        for r in (x, y)), "invalid bounding box")
            if all(max(x[i], y[i]) < min(x[i+2], y[i+2]) for i in (0, 1)):
                emit("REVIEW", a, f"possible occlusion by {b} at {y}")


def silk_clearance(name, ink, openings, emit, *, minimum=None, preferred=None):
    """Measure actual strokes against same-side mask openings. Limits come from the project."""
    from collections.abc import Mapping
    from shapely import MultiPolygon, Polygon
    from .preview import geometry_evidence, polygon_union

    incomplete = False

    def usable(items, label):
        if isinstance(items, (Polygon, MultiPolygon)):
            items = [] if items.is_empty else [items]
        require(not isinstance(items, (str, bytes, Mapping)), f"{label} needs polygon geometry")
        valid = []

        def collect(item, key):
            nonlocal incomplete
            if isinstance(item, MultiPolygon) and not item.is_empty:
                if not item.is_valid:
                    emit("UNVERIFIED", key, f"invalid {label} multipolygon")
                    incomplete = True
                for index, part in enumerate(item.geoms):
                    collect(part, f"{key}[{index}]")
                return
            # An invalid outline must not discard other, independently usable outlines.
            with geometry_evidence(emit, key):
                valid.append(polygon_union([item], label))
                return
            incomplete = True

        for index, item in enumerate(items):
            collect(item, f"{name}/{label}[{index}]")
        return polygon_union(valid, label)

    with geometry_evidence(emit, name):
        strokes = usable(ink, "silk")
        require(openings is not None, "missing mask openings")
        windows = usable(openings, "mask")
        if strokes.is_empty or windows.is_empty:
            if not incomplete:
                require(not strokes.is_empty, "missing printed strokes")
                emit("INFO", name, "no declared openings on this side")
            return
        gap = strokes.distance(windows)
        detail = f"silk to opening {gap:.6g} mm"
        if strokes.intersection(windows).area > 0:
            emit("FAIL", name, "silk overlaps a mask opening")
            return
        if minimum is None:
            emit("UNVERIFIED", name, f"{detail}, missing project minimum")
        elif gap + 1e-9 < number(minimum, zero=True):
            emit("FAIL", name, f"{detail} below minimum {minimum}")
            return
        if preferred is not None and gap + 1e-9 < number(preferred, zero=True):
            emit("REVIEW", name, f"{detail} below preference {preferred}")
        elif minimum is not None and not incomplete:
            emit("INFO", name, detail)


def crossings(sch, emit):
    """Interior hits are ambiguous. Electrical joins are checked separately."""
    pins = []
    for ref, part in sch["s"].items():
        with evidence(emit, ref):
            for num, _, x, y, *_ in part[5]:
                pins.append((f"{ref}.{num}", x, y))
    for row in sch["w"]:
        with evidence(emit, "crossing"):
            name, net, coords = row
            for i in range(0, len(coords), 4):
                x, y, u, v = coords[i:i+4]
                for pin, a, b in pins:
                    if ((a-x)*(v-y) == (b-y)*(u-x) and (a-x)*(a-u)+(b-y)*(b-v) < 0):
                        emit("REVIEW", pin, f"wire {name} {net} passes through ({a},{b}), inspect netlist")


def trial(name, points, width, gap, obstacles, ratio, emit):
    """One proposed path, excluding its own pads. No search or proof of routability."""
    from shapely import LineString, box
    line = LineString(points)
    direct = number(dist(points[0], points[-1]))
    radius = number(width)/2
    number(gap, zero=True)
    emit("INFO", name, f"{line.length:.3f} mm ratio {line.length/direct:.3f} width {width}")
    for ref, bounds in obstacles.items():
        clearance = line.distance(box(*bounds)) - radius
        if clearance < gap - 1e-8:
            emit("REVIEW", name, f"blocked by {ref} clearance {clearance:.4f} < {gap}")
    if line.length > number(ratio)*direct:
        emit("REVIEW", name, "detour, compare another pose")


def region(name, layer, points, width, net_min, project_min, regions, emit):
    """Simulation only. A single assigned rectangle overrides the network inside."""
    from shapely import LineString, box
    line = LineString(points)
    if number(width) < number(project_min):
        emit("FAIL", name, f"below project minimum {project_min}")
    hits = [(r, box(*r["bounds"])) for r in regions if r["layer"] == layer]
    hits = [(r, area) for r, area in hits if area.intersects(line)]
    require(number(net_min), "missing network width")
    if len(hits) > 1 or hits and hits[0][1].boundary.intersects(line):
        emit("UNVERIFIED", name, "overlap or boundary, split path and confirm rule")
        return
    source, limit = (hits[0][0]["name"], number(hits[0][0]["min"])) if hits else ("net", net_min)
    emit("INFO", name, f"mock layer {layer} {source} minimum {limit}")
    if width < limit:
        emit("FAIL", name, f"below {source} minimum {limit}")


def returns(requests, pieces, root, owners, emit):
    """Check a named reference corridor against drilled copper on one side."""
    from shapely import LineString
    for row in requests:
        with evidence(emit, "reference"):
            path = LineString(row["points"])
            require(path.is_valid and path.length > 0, "missing corridor")
            start, _ = path.boundary.geoms
            side = row["side"]
            idx, = [i for i, g in enumerate(pieces[side]) if g.covers(start)]
            labels = owners.get(root((side, idx)), set())
            require(len(labels) == 1 and row["net"], "missing reference network")
            if row["net"] not in labels:
                emit("FAIL", row["name"], f"reference start belongs to {sorted(labels)}")
            gap = path.difference(pieces[side][idx])
            if not gap.is_empty:
                emit("REVIEW", row["name"], f"reference interruption {gap.bounds}, inspect alternate return")


def thermal(pin, limits, spans, emit):
    if len(spans) == 1 and spans[0] < number(limits["goal"]):
        emit("REVIEW", pin, f"one narrow exit {spans[0]} mm")
    for key in ("heat", "paste"):
        if not isinstance(limits.get(key), str) or not limits[key].strip():
            emit("UNVERIFIED", pin, f"missing {key} basis")
