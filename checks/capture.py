"""Normalize the single-page rs/rp readback subset."""
from collections import Counter
import hashlib
import json
from math import isfinite

from .core import Conflict, device_value, jlc_nets, nets, number, require, unique


def target(view):
    identity = view["identity"]
    board = identity["board"]
    sch, pcb = board["schematic"], board["pcb"]
    page, = sch["page"]
    require(all(item["parentProjectUuid"] == identity["project"] for item in (board, sch, pcb))
            and page["parentSchematicUuid"] == sch["uuid"], "inconsistent parent identity")
    ids = dict(project=identity["project"], board=board["uuid"], schematic=sch["uuid"],
               page=page["uuid"], pcb=pcb["uuid"])
    require(all(isinstance(v, str) and v.strip() for v in ids.values()), "missing document identity")
    return ids


def mm(value):
    require(type(value) in (int, float) and isfinite(value), "invalid mil coordinate")
    return round(value * 0.0254, 8)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def normalize(raw):
    sch, pcb = raw["rs"], raw["rp"]
    ids = target(sch)
    if ids != target(pcb):
        raise Conflict("schematic and PCB come from different targets")
    named = jlc_nets(sch["nets"])
    nets(named)
    unique(p["ref"] for p in sch["s"])
    inventory = Counter((p["ref"], str(pin[0])) for p in sch["s"] for pin in p["pins"])
    require(inventory == Counter((p["ref"], p["num"]) for p in named),
            "netlist does not cover symbol pins; use independent NC records or explicit mapping")
    pads, parts, tracks = [], [], []
    unique(p["ref"] for p in pcb["parts"])
    for part in pcb["parts"]:
        ref = part["ref"]
        x, y, rot = part["pos"]
        require(type(rot) in (int, float) and isfinite(rot), "unknown rotation")
        parts.append(dict(ref=ref, x=mm(x), y=mm(y), rot=rot % 360, footprint=part["fp"]))
        for pin, net, px, py in part["pins"]:
            pads.append(dict(ref=ref, num=pin, n=net, x=mm(px), y=mm(py)))
    nets(pads)
    for net, layer, x, y, u, v, width in pcb["tracks"]:
        require(type(layer) is int and layer in (1, 2) and isinstance(net, str) and net.strip(),
                "unknown track layer or net")
        tracks.append(dict(net=net, a=[mm(x), mm(y), layer], b=[mm(u), mm(v), layer],
                           width=mm(number(width))))
    result = dict(target=ids, schematic=sorted(named, key=canonical), pcb=sorted(pads, key=canonical),
                  outline=sorted(pcb["outline"], key=canonical), wires=sorted(sch["wires"], key=canonical),
                  parts=sorted(parts, key=canonical), tracks=sorted(tracks, key=canonical))
    result["digest"] = hashlib.sha256(canonical(result).encode()).hexdigest()
    ids["revision"] = result["digest"]
    return result



def full_content(sch, pcb):
    """Paired value export contract. Keep geometry order inside each primitive."""
    from copy import deepcopy
    result = deepcopy(pcb)
    for key in ("rats", "drc"):
        result.pop(key, None)
    for key in ("parts", "lines", "vias", "holes", "outline", "str", "atts", "pours"):
        result[key].sort(key=lambda row: str(row[0]))
    result["nr"].sort(key=lambda row: row["name"])
    result.update(s=sch["s"], w=sorted(sch["w"]),
                  attr=sorted([v[1:] for v in sch["attr"]], key=str),
                  net=json.loads(sch["net"]))
    for part in result["pcb"].values():
        require(abs(part[3] - round(part[3])) < .0001, "non-integral orientation")
        part[3] = round(part[3]) % 360
    for layer in result["stack"]["layers"]:
        layer["thickness"] = round(layer["thickness"], 3)
        for field in ("lossTangent", "permittivity"):
            layer[field] = layer.get(field) or 0
    result["stack"].pop("totalThickness", None)
    result["rules"]["config"]["Physics"].pop("Differential Pair", None)

    def tidy(obj):
        if type(obj) in (float, int):
            return round(float(obj), 4)
        if isinstance(obj, dict):
            return {k: tidy(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [tidy(v) for v in obj]
        return obj

    return tidy(result)


def full_digest(sch, pcb):
    content = full_content(sch, pcb)
    encoded = json.dumps(content, sort_keys=True, separators=(",", ":"),
                         ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(encoded.encode()).hexdigest()


def reconcile(pins, sch, pcb, emit):
    """Independently compare the two native readbacks with declared evidence."""
    from .core import evidence
    for field in ("project", "board", "schematic", "page", "pcb"):
        with evidence(emit, field):
            if pins["target"][field] != pcb["T"][field]:
                emit("FAIL", field, "readback target mismatch")
    with evidence(emit, "content"):
        if pins["target"]["revision"] != full_digest(sch, pcb):
            emit("FAIL", "revision", "full readback digest mismatch")
    net = json.loads(sch["net"])
    if net["projectId"] != pcb["T"]["project"]:
        emit("FAIL", "project", "schematic and PCB project mismatch")
    named, pads = [], []
    for ref, part in pcb["pcb"].items():
        for num, name, x, y, *_ in part[6]:
            pads.append(dict(ref=ref, num=num, n=name, x=mm(x), y=mm(y)))
    for component in net["components"].values():
        ref = component["props"]["Designator"]
        with evidence(emit, ref):
            symbol = Counter(str(pin[0]) for pin in sch["s"][ref][5])
            exported = Counter(str(pin["number"]) for pin in component["pinInfoMap"].values())
            if symbol != exported:
                emit("FAIL", ref, "symbol pin inventory differs from netlist")
        for pin in component["pinInfoMap"].values():
            named.append(dict(ref=ref, num=pin["number"], n=pin["net"]))
    unique(row[0] for row in pcb["parts"])
    refs = {row[0] for row in pcb["parts"]}
    if refs != set(pcb["pcb"]) or refs != set(sch["s"]) or len(refs) != len(net["components"]):
        emit("FAIL", "parts", "readback inventory mismatch")
    for ref, mpn, supplier, fp, uid, *_ in pcb["parts"]:
        fp = fp if isinstance(fp, dict) else {}
        for field, value in (("Designator", ref), ("Unique ID", uid), ("Manufacturer Part", mpn),
                             ("Supplier Part", supplier), ("Footprint", fp.get("uuid")),
                             ("FootprintName", fp.get("name"))):
            with evidence(emit, f"{ref} {field}"):
                props = net["components"][uid]["props"]
                require(all(isinstance(v, str) and v.strip() for v in (value, props[field])),
                        f"empty or invalid {field}")
                if props[field] != value:
                    emit("FAIL", ref, f"{field} differs from PCB binding {value}")
        if "devices" in pins:
            native = dict(part=mpn, footprint=fp.get("name"))
            for view in ("intent", "pcb", "schematic"):
                for key in native:
                    with evidence(emit, f"{ref} {view} {key}"):
                        claim = pins["devices"][ref][view]
                        if device_value(claim, key) != device_value(native, key):
                            emit("FAIL", ref, f"{view} {key} differs from actual {native[key]}")
    for view, actual in (("pcb", pads), ("schematic", named)):
        with evidence(emit, view):
            expected, observed = nets(pins[view]), nets(actual)
            for ref, num, name in (expected-observed) + (observed-expected):
                emit("FAIL", f"{ref}.{num}", f"{view} differs from readback on {name}")
    with evidence(emit, "positions"):
        from .consistency import compare_positions
        compare_positions(pads, {"pads": pins["pcb"]}, emit)
    return pads


def visible_edges(sch, emit):
    """Flat groups of independent four-coordinate segments. No implicit label joins."""
    from .core import evidence
    locations = {}
    for ref, part in sch["s"].items():
        with evidence(emit, ref):
            for pin in part[5]:
                with evidence(emit, f"{ref} symbol pin"):
                    num, _, x, y, *_ = pin
                    require((x, y) not in locations, "coincident symbol pins")
                    locations[x, y] = f"{ref}.{num}"
    wires = []
    for index, row in enumerate(sch["w"]):
        with evidence(emit, f"wire group[{index}]"):
            ident, _, coords = row
            require(isinstance(ident, str) and ident and isinstance(coords, list) and coords,
                    "unsupported visible wire")
            for i in range(0, len(coords), 4):
                with evidence(emit, f"{ident} edge[{i//4}]"):
                    values = coords[i:i+4]
                    require(len(values) == 4 and all(type(v) in (int, float) and isfinite(v)
                                                     for v in values), "invalid wire endpoints")
                    edge = []
                    for j in (0, 2):
                        xy = tuple(values[j:j+2])
                        edge.append(locations.get(xy, f"{ident}@{xy}"))
                    wires.append(edge)
    return wires

def native_pads(board):
    """Native rs/rp subset. Preserve drill status and leave unsupported geometry to review."""
    rows = []
    for ref, part in board["pcb"].items():
        for num, net, x, y, layer, shape, drill, *_ in part[6]:
            require(layer in (1, 2, 12) and (layer == 12) == bool(drill), "unknown pad layer or hole")
            rows.append(dict(ref=ref, num=num, n=net, x=mm(x), y=mm(y),
                             layer="bottom" if layer == 2 else "top", d=bool(drill)))
    return rows
