"""Opt-in local regression. Run from repo root with isolated Rev.A evidence."""
import hashlib
import json
from copy import deepcopy
from pathlib import Path

from checks.__main__ import read, run
from checks.capture import normalize

ROOT = Path(".tools/u05")


def cases():
    qa = read(ROOT / "qa2.json")
    qa["copper"]["archive"] = str(ROOT / "re.zip")
    pins = qa["pins"]
    pins["readback"] = [str(ROOT / f"{n}.json") for n in ("sch4", "pcb2")]
    board = read(pins["readback"][1])["value"]
    pins["devices"] = {
        ref: {view: dict(part=mpn, footprint=fp["name"]) for view in ("intent", "schematic", "pcb")}
        for ref, mpn, _, fp, *_ in board["parts"]}
    yield "all", qa
    vin = dict(pins=pins, routes=qa["routes"][:1], copper=qa["copper"])
    yield "VIN", vin
    t = deepcopy(vin)
    t["routes"][0]["segments"][0]["width"] = .95
    yield "T01", t
    t = deepcopy(vin)
    for row in t["pins"]["devices"]["U1"].values():
        row["footprint"] = "SOT23"
    yield "T02", t
    sch = dict(pins=pins, schematic=qa["schematic"])
    yield "sch", sch
    t = deepcopy(sch)
    del t["schematic"]["nets"]["J4.2"]
    t["schematic"]["wires"].append(["J4.2", "C1.1"])
    yield "T03", t
    t = deepcopy(vin)
    segs = t["routes"][0]["segments"]
    a, b = segs[1]["a"], segs[1]["b"]
    x, y = [*a[:2], 2], [*b[:2], 2]
    segs[1:2] = [dict(a=a, b=x, via=True), dict(a=x, b=y, width=.7), dict(a=y, b=b, via=True)]
    yield "T04", t
    t = deepcopy(vin)
    z = [17.24914, 18.34642, 1]
    t["routes"][0]["segments"][1:2] = [dict(a=a, b=z, width=.7), dict(a=z, b=b, width=.7)]
    yield "T05", t
    yield "T06", vin
    layout = read(ROOT / "placement.json")
    layout["placement"]["baseline"]["keepouts"][3]["limits"] = [44, 34, 46, 36]
    for confirmed in (False, True):
        base = deepcopy(layout)
        base["placement"]["confirmed_envelopes"] = confirmed
        suffix = "+" if confirmed else ""
        yield "layout"+suffix, base
        t = deepcopy(base)
        parts = {r["ref"]: r for r in t["placement"]["current"]["parts"]}
        r = parts["R7"]
        r["y"] = 40 - .12 - r["h"]/2
        yield "T07a"+suffix, t
        r["class"] = "connector"
        yield "T07b"+suffix, t
        for name, i, pos in [("T08", 0, [5, 4]), ("T09", 3, [45, 35])]:
            t = deepcopy(base)
            t["placement"]["current"]["keepouts"][i]["circle"][:2] = pos
            yield name+suffix, t
        t = deepcopy(base)
        parts = t["placement"]["current"]["parts"]
        loc = {r["ref"]: r for r in parts}
        loc["R7"].update(x=loc["J3"]["x"], y=loc["J3"]["y"])
        yield "T10a"+suffix, t
        parts.append({})
        yield "T10b"+suffix, t
    t = deepcopy(sch)
    t["schematic"]["wires"].append(["C1.1", "J4.2"])
    yield "T10c", t
    t["schematic"]["wires"].append([])
    yield "T10d", t
    t = deepcopy(vin)
    del t["routes"][0]["effective_min"]
    yield "T11", t
    yield "T15", sch
    t = deepcopy(sch)
    t["schematic"]["local"].append(["J4.3", "U1.8"])
    yield "T15local", t


def replay():
    for name, data in cases():
        rows = run(data)
        states = {row["status"] for row in rows}
        code = next((i for i, status in enumerate(["FAIL", "UNVERIFIED", "REVIEW"], 1)
                     if status in states), 0)
        yield name, [code, rows]
    raw = read("experiments/P2-R1/evidence/reopen.json")
    for name in ("T12", "T13", "T14"):
        other = deepcopy(raw)
        if name == "T12":
            other["rp"]["outline"][0][1][3] += 10
        elif name == "T13":
            other["rs"]["wires"][0][1][0] += 10
        else:
            for obj, key in (("rp", "tracks"), ("rp", "parts"), ("rs", "wires")):
                other[obj][key].reverse()
        yield name, [int(normalize(raw)["digest"] != normalize(other)["digest"]), []]


def check_results(results):
    from checks.capture import full_digest
    expected = read(ROOT / "qa2.json")["pins"]["target"]["revision"]
    sch, pcb = [read(ROOT / name)["value"] for name in ("sch4.json", "pcb2.json")]
    assert full_digest(read(ROOT / "sch3.json")["value"], read(ROOT / "pcb1.json")["value"]) == expected
    assert full_digest(sch, pcb) == expected
    for key, obj, i in (("outline", pcb, 1), ("w", sch, 2)):
        copy = deepcopy(obj[key])
        obj[key][0][i][0] += 1
        assert full_digest(sch, pcb) != expected
        obj[key] = copy[::-1]
        assert full_digest(sch, pcb) == expected
    pcb["lines"].reverse()
    assert full_digest(sch, pcb) == expected
    for k, text in {"T01": "actual 0.7", "T02": "WSON", "T03": "J4.2",
                    "T04": "missing same-net via", "T05": "crosses ['EN']",
                    "T07a+": "EDGE R7", "T07b+": "EDGE R7", "T08": "H1 changed",
                    "T10b+": "OVERLAP", "T10d": "J4.2"}.items():
        code, rows = results[k]
        assert code == 1 and any(r["status"] == "FAIL" and text in str(r) for r in rows), k
    for k in ("T10b+", "T10d"):
        assert any(r["status"] == "UNVERIFIED" for r in results[k][1])
    for k, code in {"all": 3, "VIN": 3, "sch": 0, "layout": 2, "layout+": 3,
                    "T06": 3, "T09+": 3, "T11": 2, "T12": 1, "T13": 1, "T14": 0,
                    "T15": 0, "T15local": 3}.items():
        assert results[k][0] == code, (k, results[k])


if __name__ == "__main__":
    hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
              for p in ROOT.iterdir() if p.suffix in (".zip", ".json", ".py")}
    results = dict(replay())
    print(json.dumps(dict(files=hashes, results=results), indent=2))
    check_results(results)
