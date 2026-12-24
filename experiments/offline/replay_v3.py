"""Opt-in V3 forensic replay. Reads only the local copies listed below."""
from collections import Counter
from copy import deepcopy
from pathlib import Path
from zipfile import ZipFile

from checks.__main__ import read, run
from checks.capture import full_digest, native_pads
from checks.evidence import digest, mechanical, compare_requirements, currents, conditions
from checks.coverage import compare_text

ROOT = Path(".tools/v3")


def verify():
    report = Path("experiments/U6-Buck-RevB/REPORT.md").read_text(encoding="utf8")
    for name in ("first", "reopen", "increment", "increment-re", "B1-frozen", "B2-frozen"):
        path = ROOT / (name + ".zip")
        assert f"`{name}.zip` · `{digest(path)}`" in report, name
    for k, tags, suffix in (("B1", "03", ""), ("B2", "56", "B2")):
        members = [prefix + tag for tag in tags for prefix in ("s", "p", "rs", "rp")]
        members += ["check"+suffix, "scope"+suffix] + (["s7", "p7"] if suffix else [])
        with ZipFile(ROOT / f"{k}-frozen.zip") as z:
            for stem in members + (["intent", "baseline"] if k == "B1" else []):
                assert z.read(stem+".json") == (ROOT / (stem+".json")).read_bytes(), stem


def sample(suffix):
    data, spec = [read(ROOT / (k+suffix+".json")) for k in ("check", "scope")]
    for item in (data["pins"], data["delivery"]["current"], data["delivery"]["reopened"]):
        item["readback"] = [str(ROOT / f.replace(chr(92), "/").split("/")[-1]) for f in item["readback"]]
    data["copper"]["archive"] = str(ROOT / ("increment.zip" if suffix else "first.zip"))
    return data, spec


def reference():
    # Independent interpretation of the historical design. Only the listed subjects are covered.
    intent = read(ROOT / "intent.json")
    holes = {f"H{i+1}": dict(at=pt, radius=3.6, diameter=3.2)
             for i, pt in enumerate(([4, 4], [4, 36], [46, 36], [46, 4]))}
    parts = {"SW1": dict(offset=[0, 0], access=[12, 8], zero_deg=0),
             "J2": dict(offset=[0, 0], zero_deg=90, fixed=True, at=[45.5, 25.25])}
    low = dict(unit="V", window=[3, 17], mode="inside", observed=[3.93, 4.75],
               conditions={"mode": "operating only", "temperature": "unknown"},
               version="U6 stress estimate", guaranteed=False)
    shared = ["VOUT", "L1.2", "C2.2"]
    loads = {
        "external": {"amps": .4, "supply": [shared, ["VOUT", "C2.2", "J2.1"]],
                     "return": [["GND", "J2.2", "C2.1"]]},
        "onboard upper bound incl bias": {"amps": .107, "supply": [shared, ["VOUT", "C2.2", "R8.2"]],
                                         "return": [["GND", "Q1.2", "C2.1"]]},
    }
    return dict(rules=intent["scope"]["rules"], routes=intent["scope"]["routes"],
                mechanical=dict(holes=holes, parts=parts,
                outline=[0, 0, 50, 40]), conditions={"lowVin": low}, loads=loads)


def translated_layout(layout, pcb, intent, dx, dy):
    """Translate the inputs consumed by the mechanical comparison in memory."""
    layout, pcb, intent = (deepcopy(v) for v in (layout, pcb, intent))
    for view in layout["current"], layout["baseline"]:
        view["board"]["origin"] = [dx, dy]
        for part in view["parts"]:
            part["x"] += dx
            part["y"] += dy
        for hole in view["keepouts"]:
            hole["circle"][0] += dx
            hole["circle"][1] += dy
    for record in (*pcb["pcb"].values(), *pcb["holes"], pcb["outline"][0][1]["polygon"]["polygon"]):
        record[1] += dx/.0254
        record[2] += dy/.0254
    intent["outline"][:2] = [dx, dy]
    for item in (*intent["holes"].values(), *intent["parts"].values()):
        if "at" in item:
            item["at"][0] += dx
            item["at"][1] += dy
    return layout, pcb, intent


def check(suffix):
    basis = reference()
    data, spec = sample(suffix)
    s, p = [read(path)["value"] for path in data["pins"]["readback"]]
    revision = full_digest(s, p)
    assert revision == spec["target"]["revision"]
    assert revision in Path("experiments/U6-Buck-RevB/REPORT.md").read_text(encoding="utf8")
    assert sorted(native_pads(p), key=str_key) == sorted(data["copper"]["pads"], key=str_key)
    intent = ROOT / "intent.json"
    basis.update(version=1, target=spec["target"], decision="U6 historical replay only",
                 archive_sha256=digest(data["copper"]["archive"]),
                 sources=[dict(file=str(intent), location="scope.rules, scope.routes, mechanical",
                               sha256=digest(intent))])
    # Supply a separately held in-memory decision. No edits to frozen inputs.
    rows = run(data, spec, basis)
    print(suffix or "B1", Counter(r["status"] for r in rows))
    print("hard failures", [(r["object"], r["detail"]) for r in rows if r["status"] == "FAIL"][:12])
    for clue in ("access projection overlaps R5", "access projection overlaps R6", "missing budget path",
                 "repeated copper", "lowVin", "declaration only", "personal_reopen"):
        assert any(clue in str(r) for r in rows), clue
    assert not any(r["status"] == "FAIL" for r in rows), "unexpected hard failure"
    if suffix:
        for name in ("VOUT R8.2->TP1.1", "DRAIN R8.1->TP2.1"):
            for table in ("scope", "manifest"):
                assert any(r["status"] == "UNVERIFIED" and r["object"] == name
                           and f"{table} path has no independent requirement" == r["detail"]
                           for r in rows), (name, table)
        variant, changed = deepcopy(data), deepcopy(spec)
        sw = next(r for r in variant["routes"] if r["source"]["pin"] == "U1.7")
        sw.update(min_width=.15, neck_floor=.15, allow_neck_mm=30)
        next(r for r in changed["routes"] if r[:3] == ["SW", "U1.7", "L1.1"])[3:] = [.15, .15, 30]
        failures = [r["detail"] for r in run(variant, changed, basis)
                    if r["status"] == "FAIL" and r["object"] == "SW U1.7->L1.1"]
        for table in ("scope", "manifest"):
            for field in ("min_width", "neck_floor", "allow_neck_mm"):
                assert any(f"{table} {field}" in r for r in failures), (table, field, failures)
        assert any("resolved by Gerber 0.55" in r["detail"] for r in rows)
        no_basis = run(data, spec)
        assert any("native rounding boundary" in r["detail"] for r in no_basis)
        assert not any(r["status"] == "FAIL" and "narrow segment" in r["detail"] for r in no_basis)
    for pin in ("C1.1", "U1.9"):
        assert any(r["object"] == pin and r["status"] == "UNVERIFIED" for r in rows)
    if not suffix:
        mixed = deepcopy(data)
        rail = next(r for r in mixed["safety"] if r["name"] == "lowVin")
        rail["guaranteed"] = True
        mixed["safety"].append({"name": "lowVin"})
        leg = next(r for r in mixed["routes"] if r["source"]["pin"] == "L1.2")
        leg["current_a"] = .001
        mixed["routes"].insert(0, dict(leg, current_a=None))
        for view in ("baseline", "current"):
            layout = mixed["placement"][view]
            sw = next(row for row in layout["parts"] if row["ref"] == "SW1")
            sw.update(x=sw["x"]+.2, rot=90, native_rot=0)
            layout["keepouts"][0]["circle"][0] += 1
            layout["parts"].append({})
            layout["keepouts"].append({})
        errors = [str(r) for r in run(mixed, spec, basis) if r["status"] == "FAIL"]
        for clue in ("guaranteed", "branch sum", "centre differs", "moved after freeze", "envelope rotation"):
            assert any(clue in r for r in errors), (clue, errors)
        del mixed["placement"]["current"]["keepouts"]
        errors = [str(r) for r in run(mixed, spec, basis) if r["status"] == "FAIL"]
        assert all(any(c in r for r in errors) for c in ("centre differs", "envelope rotation"))
    else:
        variant = deepcopy(data)
        path = next(r for r in variant["routes"] if r["source"]["pin"] == "C1.2")
        path.update(neck_floor=.55, effective_min=.55)
        failures = [r["detail"] for r in run(variant, spec)
                    if r["status"] == "FAIL" and r["object"] == path["name"]]
        assert any("0.25 below neck floor" in m for m in failures), failures
        assert not any("0.549999" in m for m in failures), failures
    # Keep the B2 quirk local to its own segment. A real extended neck must still fail.
    from checks.core import routes
    vin = deepcopy(next(r for r in data["routes"] if r["source"]["pin"] == "C1.2"))
    vin["segments"][0]["width"] = .54
    results = []
    def emit(*row):
        results.append(row)
    def hit(state, text):
        assert any(st == state and text in str((obj, msg)) for st, obj, msg in results), (state, text)
        results.clear()
    routes([vin], emit)
    hit("FAIL", "narrow segment")
    for key, views in (("H1", ["current"]), ("H1", ["current", "baseline"]),
                       ("SW1", ["current", "baseline"]), ("J2", ["current", "baseline"])):
        place = deepcopy(data["placement"])
        for view in views:
            if key == "H1":
                place[view]["keepouts"][0]["circle"][0] += 1
            else:
                part = next(v for v in place[view]["parts"] if v["ref"] == key)
                if key == "J2":
                    part["locked"] = False
                else:
                    part["x"] += .2
        mechanical(place, p, basis["mechanical"], emit)
        hit("FAIL", key)
    if suffix:
        place = deepcopy(data["placement"])
        for view in ("current", "baseline"):
            j2 = next(row for row in place[view]["parts"] if row["ref"] == "J2")
            j2["locked"] = False
        next(row for row in place["current"]["parts"] if row["ref"] == "J2")["native_rot"] = None
        mechanical(place, p, basis["mechanical"], emit)
        j2_failures = [detail for state, obj, detail in results if state == "FAIL" and obj == "J2"]
        assert sorted(j2_failures) == ["baseline differs from fixed decision",
                                       "current differs from fixed decision"], j2_failures
        hit("UNVERIFIED", "J2 native_rot")
        place, pcb, intent = translated_layout(data["placement"], p, basis["mechanical"], -25, -20)
        mechanical(place, pcb, intent, emit)
        assert not any(state == "FAIL" or obj.startswith("outline") for state, obj, _ in results), results
        results.clear()
        intent["outline"][:2] = [0, 0]
        mechanical(place, pcb, intent, emit)
        hit("FAIL", "board differs from mechanical decision")
    spec["rules"]["SW"]["min_width"] = data["rules"]["requirements"]["SW"]["min_width"] = .127
    compare_requirements(data, spec, basis, emit)
    hit("FAIL", "SW")
    case = next(r for r in data["safety"] if r["name"] == "lowVin")
    conditions([dict(case, guaranteed=True)], basis["conditions"], emit)
    hit("FAIL", "guaranteed")
    paths = deepcopy(data["routes"])
    next(r for r in paths if r["source"]["pin"] == "L1.2")["current_a"] = .001
    currents(paths, basis["loads"], emit)
    hit("FAIL", "L1.2")
    compare_text(s["svg"], s["svg"].replace("</svg>", '<rect x="1" width="9"/></svg>'), emit)
    hit("REVIEW", "rect")
    print("mechanical, source, current, condition and vector deltas verified")


def str_key(p):
    return p["ref"], p["num"], p["x"], p["y"]


if __name__ == "__main__":
    verify()
    for suffix in ("", "B2"):
        check(suffix)
