"""Read-only Rev.A replay. Requires local verified copies. No client access."""
import csv
import hashlib
import re
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from shapely import LineString, Point, get_parts, union_all

import replay_buck
from checks.__main__ import read, run
from checks.capture import full_digest
from checks.copper import archive

ROOT = Path(".tools/v2")


def verify_inputs():
    source = Path("experiments/Upgrade-V1/REPORT.md").read_text(encoding="utf-8")
    files = re.findall(r"([0-9a-f]{64})  (\w+\.(?:json|zip))", source)
    assert len(files) == 8
    for digest, name in files:
        assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest() == digest, name


def expectations():
    # Frozen V1 regression subset only. Does not imply all circuit roles are covered.
    local = """J1.1 F1.1
F1.2 Q1.3
Q1.2 C1.1
C1.1 U1.2
R3.2 U1.3
J5.1 U1.3
U1.1 U1.9
U1.4 R2.2
U1.7 L1.1
L1.2 C2.1
C2.1 J2.1
C2.2 J2.2
U1.6 C2.1
R1.1 C2.1
R1.2 U1.5
R2.1 U1.5
U1.8 R4.2
J3.2 Q2.1
J3.1 R7.2
J4.1 R7.1
J3.3 R6.1
R5.2 Q2.3
R8.1 Q2.1
R8.2 Q2.2
J5.3 R9.1"""
    return dict(basis="Rev.A frozen comparison only", local=[s.split() for s in local.splitlines()],
                routes=[["VIN", "Q1.2", "U1.2", .64, .30, 1],
                        ["VOUT", "L1.2", "J2.1", 1, 1, 1],
                        ["SW", "U1.7", "L1.1", .64, .30, 1]],
                rules={"VIN": {"min_width": .3}}, keepouts=["H1", "H2", "H3", "H4"])


def hit(rows, status, clue):
    return [r for r in rows if r["status"] == status and clue in str(r)]


def replay():
    verify_inputs()
    spec = expectations()
    with Path("experiments/Buck-Load-Step/intent.tsv").open(encoding="utf-8-sig") as stream:
        bom = {ref: (code, mpn, nets.split()) for ref, code, mpn, nets in list(csv.reader(stream, delimiter="\t"))[1:]}
    spec["parts"] = sorted(bom)
    replay_buck.ROOT = ROOT
    data = next(replay_buck.cases())[1]
    sch, pcb = [read(ROOT/n)["value"] for n in ("sch4.json", "pcb2.json")]
    base = [read(ROOT/n)["value"] for n in ("sch3.json", "pcb1.json")]
    spec["target"] = dict(base[1]["T"], revision=full_digest(*base))
    pins = data["pins"]
    pins["intent"] = [dict(ref=ref, num=str(i), n=n) for ref, (_, _, nets) in bom.items()
                      for i, n in enumerate(nets, 1)]
    for board in (base[1], pcb):
        for ref, mpn, code, *_ in board["parts"]:
            assert (code, mpn) == bom[ref][:2], ref
    for pair in (["sch3.json", "pcb1.json"], ["sch4.json", "pcb2.json"]):
        check = dict(pins, readback=[str(ROOT/n) for n in pair])
        rows = run(dict(pins=check, schematic=data["schematic"]))
        assert all(r["status"] in ("INFO", "PASS") for r in rows), rows
    # Only claims supported by the recorded structure are supplied here.
    d = data["delivery"] = {"target": spec["target"]}
    for role, i, j in (("current", 3, 1), ("reopened", 4, 2)):
        d[role] = dict(pcb["T"], content=spec["target"]["revision"], airwires=0,
                       readback=[str(ROOT/f"sch{i}.json"), str(ROOT/f"pcb{j}.json")])
    rows = run(data, spec)
    assert not hit(rows, "FAIL", ""), hit(rows, "FAIL", "")
    assert not hit(rows, "UNVERIFIED", "missing local") and not hit(rows, "UNVERIFIED", "missing route")
    assert len(hit(rows, "INFO", "nr/Track")) == 8 and hit(rows, "INFO", "155 -> 155")
    assert hit(rows, "INFO", "PTH=22 NPTH=4")
    print("Baseline omissions", sorted(set(r["object"] for r in hit(rows, "UNVERIFIED", ""))))
    for key, clue in (("local", "missing local"), ("route", "missing route")):
        x = deepcopy(data)
        if key == "local":
            del x["schematic"]["local"][1:]
        else:
            del x["routes"][1:]
        missing = hit(run(x, spec), "UNVERIFIED", clue)
        print(key, [r["detail"] for r in missing])
        assert len(missing) == (24 if key == "local" else 2)
    x = deepcopy(data)
    x["rules"]["effective"]["VIN"]["min_width"] = x["routes"][0]["effective_min"] = .30
    for broken in (False, True):
        if broken:
            x["pins"]["readback"][0] = str(ROOT/"missing.json")
        rows = run(x, spec)
        assert len(hit(rows, "FAIL", "native Track minimum 0.127")) == 2
    x["rules"]["requirements"] = None
    x["rules"]["effective"]["FUSED"]["min_width"] = .30
    rows = run(x, spec)
    assert hit(rows, "FAIL", "VIN trunk native") and hit(rows, "FAIL", "FUSED native")
    # A local role absent from the old list, evaluated separately from the frozen 25.
    x = deepcopy(data["schematic"])
    x["local"] = [["C1.2", "U1.1"]]
    assert hit(run(dict(pins=pins, schematic=x)), "REVIEW", "label jump")
    changed = deepcopy(sch)
    changed["svg"] = sch["svg"].replace("No hot plug", "Allow hot plug")
    assert full_digest(changed, pcb) == spec["target"]["revision"]
    def altered(path):
        return {"value": changed} if Path(path).name == "sch4.json" else read(path)
    with patch("checks.__main__.read", side_effect=altered):
        for missing in (False, True):
            delivery = deepcopy(d)
            if missing:
                delivery["reopened"]["readback"][1] = str(ROOT/"missing.json")
            assert hit(run({"delivery": delivery}), "FAIL", "No hot plug")
    x = deepcopy(pins)
    x["readback"][0] = str(ROOT/"sch3.json")
    with patch("checks.__main__.read", side_effect=altered):
        rows = run(dict(pins=x, delivery=d))
        assert any(r["section"] == "consistency" for r in hit(rows, "FAIL", "No hot plug"))
    print("Rev.A T17-19/21 and incomplete sources verified")
    placement(pcb)
    copper(data["copper"])


def copper(c):
    gerbers = []
    for name in ("v1", "re"):
        path = ROOT/(name+".zip")
        art, ph, nh = archive(dict(archive=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
        assert (len(ph), len(nh)) == (22, 4)
        holes = union_all([h for _, h in ph+nh])
        gerbers.append({k: v[0].difference(holes) for k, v in art.items()})
    for layer in ("top", "bottom"):
        print(layer, "drilled XOR mm2", gerbers[0][layer].symmetric_difference(gerbers[1][layer]).area)
    plane = max(get_parts(gerbers[1]["bottom"]), key=lambda g: g.area)
    for points, interrupted in (
        ([(21.05, 22.65), (25.91, 19.1)], False),
        ([(25.91, 19.1), (36.85, 29.2)], False),
        ([(25.91, 19.1), (45.4, 22.5)], True),
        ([(25.91, 19.1), (43.8, 22.5), (45.4, 22.5)], False),
    ):
        ends = [Point(points[0]), Point(points[-1])]
        terminal_holes = [h for a, h in ph if min(a.distance(pt) for pt in ends) < .01]
        assert len(terminal_holes) == 2
        gap = LineString(points).difference(plane).difference(union_all(terminal_holes))
        print("reference probe", points, gap.length)
        assert (gap.length > 1e-6) == interrupted
    for name, count in (("C1.2", 3), ("Q2.2", 1), ("C2.2", 3)):
        pad, = [r for r in c["pads"] if r["ref"]+"."+r["num"] == name]
        top, = [g for g in get_parts(gerbers[1]["top"]) if g.covers(Point(pad["x"], pad["y"]))]
        links = [(round(a.x, 2), round(a.y, 2)) for a, h in ph
                 if all(g.intersection(h.boundary).length > 1e-6 for g in (top, plane))]
        print(name, top.area, links)
        assert len(links) == count


def positions(pcb):
    from checks.capture import mm
    for ref, part in pcb["pcb"].items():
        for num, net, x, y, angle, shape, *_ in part[6]:
            w, h = map(mm, shape[1:3])
            if angle % 180:
                w, h = h, w
            yield f"{ref}.{num}", (mm(x), mm(y)), (w/2, h/2), net


def placement(pcb):
    from checks.probes import trial
    from checks.capture import mm
    for dy in (0, .55, 1.2):
        layout = read(ROOT/"placement.json")
        data = layout["placement"]
        data["baseline"]["keepouts"][3]["limits"] = [44, 34, 46, 36]
        next(t for t in data["current"]["parts"] if t["ref"] == "R6")["y"] += dy
        results = run(layout)
        assert not hit(results, "FAIL", "") and not hit(results, "REVIEW", "OVERLAP")
        print("R6", dy, [(r["status"], r["detail"]) for r in results
                         if not r["detail"].startswith(("GRID", "15 part"))])
        pads, obs = {}, {}
        for pin, (x, y), (a, b), net in positions(pcb):
            if pin.startswith("R6."):
                y += dy
            pads[pin] = (x, y)
            obs[pin] = (x-a, y-b, x+a, y+b)
        for h in data["current"]["keepouts"]:
            x, y, r = h["circle"]
            obs[h["name"]] = (x-r, y-r, x+r, y+r)
        for i, row in enumerate(pcb["vias"]):
            x, y, d = map(mm, (row[2], row[3], row[5]))
            obs[f"via{i}"] = (x-d/2, y-d/2, x+d/2, y+d/2)
        paths = []
        def check(a, b, middle, width, skip=()):
            pts = [pads[a], *middle, pads[b]]
            paths.append((a, LineString(pts), width))
            trial(a+"-"+b, [pads[a], *middle, pads[b]], width, .15,
                  {k: v for k, v in obs.items() if k not in (a, b, *skip)}, 1.4, print)
        check("J3.2", "Q2.1", [(30, 33.15), (32.2, 30.95), (36.45, 30.95), (38.75, 28.65)], .25)
        pads["branch"] = (38.75, 28.65)
        check("R8.1", "branch", [], .25, ("Q2.1",))
        check("J3.3", "R6.1", [(33, 34.54)], .25)
        pads["VOUT.tap"] = (28.6, 25.25)
        check("R6.2", "VOUT.tap", [(33, 29.65)] if dy else [], .25, ("L1.2",))
        distances = []
        for _, net, x, y, u, v, w, _ in pcb["lines"]:
            if net in ("GATE", "MAN"):
                continue
            line = LineString([(mm(x), mm(y)), (mm(u), mm(v))])
            if net == "VOUT" and max(y, v) > 1150:
                continue
            for a, path, width in paths:
                if a == "R6.2" and net == "VOUT":
                    continue
                distances.append((path.distance(line) - (mm(w)+width)/2, net, a))
        print("retained tracks", min(distances))
        for i, (a, path, width) in enumerate(paths):
            for b, other, w in paths[:i]:
                if {a, b} != {"J3.2", "R8.1"}:
                    distances.append((path.distance(other) - (w+width)/2, a, b))
        print("including trials", min(distances))
        assert (min(distances)[0] >= .15) == (dy == .55)
        # Preserve both observed width transitions. run(data, spec) checks the full VIN trunk.
        pads["VIN.neck"] = (20.39, 21.25)
        pads["PGND.neck"] = (21.05, 22.15)
        check("C1.1", "VIN.neck", [], .64, ("U1.2",))
        check("VIN.neck", "U1.2", [], .30, ("C1.1",))
        assert LineString([pads["VIN.neck"], pads["U1.2"]]).length <= 1
        check("C1.2", "PGND.neck", [(20.45, 23.25), (21.05, 22.65)], .65,
              ("via0", "via2", "U1.1"))
        check("PGND.neck", "U1.1", [], .30, ("via0",))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Use Python with assertions enabled")
    replay()
