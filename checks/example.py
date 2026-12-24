"""Generate an artificial two-pad link from separate design, observation and CAM inputs."""
from pathlib import Path
import json
import sys
from zipfile import ZipFile, ZipInfo

from .capture import full_digest, native_pads, mm, visible_edges
from .coverage import track_minimum
from .evidence import digest


def save(file, data):
    file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")
    return str(file)


def design():
    return dict(
        version=1, decision="synthetic contact coupon A, no operating qualification",
        intent=[dict(ref=ref, num=str(i), n=net) for ref in ("J1", "J2")
                for i, net in enumerate(["BUS", "RET"], 1)],
        devices={r: dict(part="MOCK-2", footprint="LAND2") for r in ("J1", "J2")},
        rules={"BUS": dict(min_width=.4), "RET": dict(min_width=.4)},
        routes=[["BUS", "J1.1", "J2.1", .45, .4, .3], ["RET", "J2.2", "J1.2", .45, .4, .3]],
        mechanical=dict(outline=[0, 0, 20, 12], holes={"H": dict(at=[16, 6], radius=2, diameter=3)},
                        parts={r: dict(offset=[0, 0], zero_deg=0, fixed=True, at=[x, 6])
                               for r, x in (("J1", 4), ("J2", 10))}),
        conditions={"bias": dict(unit="V", observed=[2.9, 3.1], mode="inside", window=[2.8, 3.2],
                                 conditions={"mode": "model", "temperature": "25 C"},
                                 version="simulation A", guaranteed=False)},
        loads={"load": {"amps": .2, "supply": [["BUS", "J1.1", "J2.1"]],
                         "return": [["RET", "J2.2", "J1.2"]]}})


def mil(value):
    return round(value / .0254, 4)


def observe():
    target = dict(project="model", board="coupon", schematic="sheet", page="one", pcb="layout")
    sch = dict(s={}, w=[["a", "BUS", [4, 7, 10, 7]], ["b", "RET", [10, 5, 4, 5]]],
               attr=[], erc=[], svg="<svg><text>model</text></svg>")
    track = dict(unit="mm", form=dict(status=1, data={"1": dict(minValue=.4)}))
    pcb = dict(T=target, parts=[], lines=[], pcb={}, vias=[], pours=[], atts=[], str=[],
               holes=[["h", mil(16), mil(6), ["ROUND", mil(3)], False]],
               outline=[["edge", {"polygon": {"polygon": ["R", 0, mil(12), mil(20), mil(12), 0, 0]}}]],
               stack=dict(layers=[]), rules=dict(config=dict(Physics=dict(Track={"a": track}))),
               nr=[], rats=dict(total=0), drc=dict(state="passed", failedItems=[], totalCount=0))
    net = dict(projectId="model", components={})
    for ref, x in [("J1", 4), ("J2", 10)]:
        uid = "id-" + ref
        props = {"Designator": ref, "Unique ID": uid, "Manufacturer Part": "MOCK-2",
                 "Supplier Part": "demo", "Footprint": "land", "FootprintName": "LAND2"}
        net["components"][uid] = dict(props=props, pinInfoMap={
            "a": dict(number="1", net="BUS"), "b": dict(number="2", net="RET")})
        sch["s"][ref] = [ref, x, 6, 0, 1, [["1", "+", x, 7], ["2", "-", x, 5]]]
        pcb["parts"].append([ref, "MOCK-2", "demo", dict(uuid="land", name="LAND2"), uid])
        pcb["pcb"][ref] = [ref, mil(x), mil(6), 0, 1, False,
                           [["1", "BUS", mil(x), mil(7), 1, "ROUND", None],
                            ["2", "RET", mil(x), mil(5), 1, "ROUND", None]]]
    for name, x, y, end in [("BUS", 4, 7, 10), ("RET", 10, 5, 4)]:
        pcb["lines"].append([name, name, mil(x), mil(y), mil(end), mil(y), mil(.5), 1])
        pcb["nr"].append(dict(name=name, type="net", Track="a"))
    sch["net"] = json.dumps(net)
    return sch, pcb


def output(file):
    header = "%FSLAX34Y34*%\n%MOMM*%\n%ADD10C,0.500*%\nD10*\n"
    drill = "M48\nMETRIC,LZ,0000.00000\nT01C3.00000\n%\nG90\n"
    with ZipFile(file, "x") as z:
        z.writestr(ZipInfo("model.GTL"), header + "X40000Y70000D02*\nX100000Y70000D01*\n"
                   "X100000Y50000D02*\nX40000Y50000D01*\nM02*\n")
        z.writestr(ZipInfo("model.GBL"), header + "X180000Y100000D03*\nM02*\n")
        z.writestr(ZipInfo("Drill_PTH_Through.DRL"), drill + "M30\n")
        z.writestr(ZipInfo("Drill_NPTH_Through.DRL"), drill + "T01\nX16.00000Y6.00000\nM30\n")


def assemble(root):
    root.mkdir(parents=True)
    source = root / "upstream.json"
    save(source, design())
    frozen = json.loads(source.read_text("utf8"))
    captures = {}
    for role in ("current", "reopened"):
        captures[role] = [save(root / f"{role}-{name}.json", dict(value=data))
                          for name, data in zip(("sch", "pcb"), observe())]
    archive = root / "model.zip"
    output(archive)
    sch, pcb = (json.loads(Path(f).read_text("utf8"))["value"] for f in captures["current"])
    revision = full_digest(sch, pcb)
    target = dict(pcb["T"], revision=revision)
    decision = dict(frozen, target=target, archive_sha256=digest(archive),
                    sources=[dict(file=str(source), location="coupon A", format="decision-v1", sha256=digest(source))])
    scope = dict(basis=frozen["decision"], target=target, parts=list(frozen["devices"]),
                 keepouts=list(frozen["mechanical"]["holes"]), faults=list(frozen["conditions"]),
                 local=[r[1:3] for r in frozen["routes"]], routes=frozen["routes"], rules=frozen["rules"])
    pads = native_pads(pcb)
    named, devices = [], {}
    for uid, component in json.loads(sch["net"])["components"].items():
        props = component["props"]
        ref = props["Designator"]
        named.extend(dict(ref=ref, num=p["number"], n=p["net"]) for p in component["pinInfoMap"].values())
        row, = [item for item in pcb["parts"] if item[4] == uid]
        devices[ref] = dict(intent=frozen["devices"][ref],
                            schematic=dict(part=props["Manufacturer Part"], footprint=props["FootprintName"]),
                            pcb=dict(part=row[1], footprint=row[3]["name"]))
    paths, effective, measured = [], {}, {}
    for net, start, end, goal, floor, length in frozen["routes"]:
        line, = [row for row in pcb["lines"] if row[1] == net]
        a, b = ([mm(line[i]), mm(line[i+1]), line[7]] for i in (2, 4))
        width = mm(line[6])
        minimum = track_minimum(pcb, net)
        effective[net] = dict(min_width=minimum)
        measured[net] = dict(min_width=width)
        paths.append(dict(target=target, name=net, net=net, source=dict(pin=start, at=a),
                          sink=dict(pin=end, at=b), min_width=goal, neck_floor=floor, current_a=.2,
                          effective_min=minimum, allow_neck_mm=length,
                          sheet_mohm=.6, budget_mv=5, segments=[dict(id=line[0], a=a, b=b, width=width)]))
    def layout(points):
        return dict(board=dict(w=20, h=12, grid=.25, edge_clearance=.5), keepouts=[dict(name="H", circle=[16, 6, 2])],
                    parts=[dict(ref=r, x=x, y=y, w=2, h=4, locked=True, side="top", native_rot=0,
                                native_lock=False, **{"class": "connector"}) for r, (x, y) in points.items()])
    baseline = layout({r: v["at"] for r, v in frozen["mechanical"]["parts"].items()})
    current = layout({r: [mm(p[1]), mm(p[2])] for r, p in pcb["pcb"].items()})
    delivery = dict(target=target, simulation={"kind": "offline"}, private=True, same_board_update=True,
                    saved=True, personal_reopen=True, editable=True, erc=True, drc=True)
    for role, files in captures.items():
        delivery[role] = dict(pcb["T"], content=revision, readback=files, airwires=0)
    def reject(*row):
        raise ValueError(row)
    data = dict(
        safety=[dict(frozen["conditions"]["bias"], name="bias", basis="simulation only")],
        pins=dict(target=target, intent=frozen["intent"], schematic=named, pcb=pads, devices=devices,
                  readback=captures["current"]),
        schematic=dict(target=target, local=scope["local"], wires=visible_edges(sch, reject),
                       nets={p["ref"]+"."+p["num"]: p["n"] for p in named}),
        placement=dict(target=target, tol_mm=.000003, baseline=baseline, current=current,
                       required=dict(parts=scope["parts"], keepouts=["H"]), confirmed_envelopes=True),
        routes=paths, copper=dict(target=target, archive=str(archive), sha256=digest(archive), pads=pads),
        rules=dict(target=target, requirements=frozen["rules"], effective=effective, observed=measured),
        delivery=delivery)
    for name, value in [("manifest", data), ("scope", scope), ("decision", decision)]:
        save(root / (name + ".json"), value)
    return tuple(json.loads((root / (name + ".json")).read_text("utf8"))
                 for name in ("manifest", "scope", "decision"))


if __name__ == "__main__":
    assemble(Path(sys.argv[1]))
