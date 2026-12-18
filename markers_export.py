"""Writes exports/markers/pending.json: the open cuts of every current-time page, in the time of the sequence as last saved,
for the ALM Cut Markers panel in Premiere (exports/premiere-panel/alm-cut-markers) to lay as sequence markers.
Run after build_dashboards.py. Writes nothing to the project.   python3 markers_export.py [--dry]"""
import json, glob, os, sys, hashlib, time
import read_prproj
OUT = "exports/markers/pending.json"
COLOR = {"Mechanical": 6, "Continuity": 3, "Story": 1}          # blue, orange, red; "Harder" cuts purple
F = lambda t: f"{int(t)//60}:{int(t%60):02d}"

def main():
    import edge_check
    from almlib import core
    data = {json.load(open(f))["title"]: json.load(open(f)) for f in glob.glob("exports/dashboards/data/*.json")}
    project = read_prproj.read()
    import pass2
    film = pass2.film(project)
    seqs, tally, held = [], {"HIS": 0, "OK": 0, "NEAR": 0, "NONE": 0}, 0
    # exports/markers/scope.json {"from": "4.12.3"}: markers only from that section on (Tom, Dec 18: "focus on the untouched sequences first, 4.12.3 on")
    scope = json.load(open("exports/markers/scope.json")).get("from") if os.path.exists("exports/markers/scope.json") else None
    num = lambda name: tuple(int(x) for x in name.split(" ")[0].split(".") if x.isdigit())
    for f in sorted(glob.glob("exports/dashboards/now-rows/*.json")):
        r = json.load(open(f)); d = data.get(os.path.basename(f)[:-5])
        if not d or r["sequence"] not in project: continue       # a section with no open cuts is still sent, empty, so the panel clears its old markers there
        db, bounds = edge_check.sound(project[r["sequence"]])     # the section as cut now: edges are checked against its sound
        ms = []
        for k, (a, b) in sorted(r["sugs"].items(), key=lambda x: x[1][0]):
            v = d["sugs"].get(k)
            if not v: continue
            rough = []
            va, a2, _, _ = edge_check.judge(db, a, bounds); vb, b2, _, _ = edge_check.judge(db, b, bounds)
            tally[va] += 1; tally[vb] += 1
            if va in ("NEAR", "HIS"): a = a2          # onto the pause, or exactly onto his own cut
            if vb in ("NEAR", "HIS"): b = b2
            if va == "NONE": rough.append("IN")
            if vb == "NONE": rough.append("OUT")
            if b - a < 0.3: continue
            sec = lambda x: sum(float(p) * 60 ** i for i, p in enumerate(reversed(str(x).split(":"))))
            try: whole = sec(v["to"]) - sec(v["from"])
            except Exception: whole = b - a
            if va == vb == "HIS" and b - a < 0.6 * whole: continue      # he took most of this cut and kept the rest on purpose
            flag = ("ROUGH " + "+".join(rough) + " (no pause there) - ") if rough else ""
            hard = v["title"].startswith("Harder")
            ms.append({"start": round(a, 3), "end": round(b, 3), "name": f'{flag}CUT {k} ({v["level"]}, {round(b - a)} s, to {F(b)}): {v["title"]}'[:140],
                       "comment": v["why"].replace("`", ""), "color": 2 if hard else COLOR.get(v["level"], 5)})
            # a point marker at the out, so Shift+M stops at the end of the cut as well as its start
            ms.append({"start": round(b, 3), "end": round(b, 3), "name": f"end of CUT {k}" + (" (rough)" if "OUT" in rough else ""), "comment": "", "color": ms[-1]["color"]})
        # stretches with nothing on any track, inside the part of the sequence the master uses: black and silence in the film
        used = film.get(r["sequence"], {}).get("used_s") or project[r["sequence"]]["duration_s"]
        t, n = 0.0, 0
        for c in sorted(project[r["sequence"]]["clips"], key=lambda c: c["start"]):
            if c["start"] >= used: break
            if c["start"] - t >= 1.0:
                n += 1
                ms.append({"start": round(t, 3), "end": round(c["start"], 3), "name": f'EMPTY {n} ({round(c["start"] - t)} s, to {F(c["start"])}): nothing on any track', "comment": "No clip on any track here; it plays as black and silence.", "color": 6})
                ms.append({"start": round(c["start"], 3), "end": round(c["start"], 3), "name": f"end of EMPTY {n}", "comment": "", "color": 6})
            t = max(t, c["end"])
        ms.sort(key=lambda m: (m["start"], m["end"] == m["start"]))
        if not core.in_scope(r["sequence"]):      # the live name: the dinner was 4.4 at pass 2 start and is 4.5 now      # before the section he asked to start from: listed empty, so the panel clears its own markers there
            held += len(ms) // 2; ms = []
        seqs.append({"name": r["sequence"], "markers": ms})
    print("edges:", tally, f"| {held} cuts on earlier sections held back (scope from {scope})" if scope else "")
    # Premiere keeps trailing spaces in names ("4.11 10-20 scene "); read_prproj strips them, the panel matches exactly (Dec 18 2026)
    import gzip, re
    raw = {}
    for m in re.finditer(r"<Name>([^<]*)</Name>", gzip.open(read_prproj.DEFAULT, "rt", errors="replace").read()):
        if m.group(1) != m.group(1).strip(): raw.setdefault(m.group(1).strip(), m.group(1))
    for s in seqs: s["name"] = raw.get(s["name"], s["name"])
    body = json.dumps(seqs, ensure_ascii=False, sort_keys=True)
    out = {"batch": time.strftime("%m%d-%H%M", time.localtime(os.path.getmtime(read_prproj.DEFAULT))) + "-" + hashlib.md5(body.encode()).hexdigest()[:6], "project": os.path.basename(read_prproj.DEFAULT), "sequences": seqs}
    for q in seqs: print(f'{q["name"][:50]:50s} {len(q["markers"])} markers')
    if "--dry" not in sys.argv:
        os.makedirs("exports/markers", exist_ok=True); json.dump(out, open(OUT, "w"), ensure_ascii=False, indent=1)
    print("batch", out["batch"], "" if "--dry" not in sys.argv else "(not written)")

if __name__ == "__main__":
    main()
