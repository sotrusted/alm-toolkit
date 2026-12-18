"""After every save of his: state, rebuild the pages, what he took and left, edges of the open cuts, markers to the panel.
Then start ./alm wait-save in the background again."""
import os, sys, json, time, subprocess
from . import core, state, taken


def wait_save(poll=20):
    import read_prproj
    m = os.path.getmtime(read_prproj.DEFAULT)
    print(f"armed on the {core.saved()} save", flush=True)
    while os.path.getmtime(read_prproj.DEFAULT) == m:
        time.sleep(poll)
    print(f"project saved again at {core.saved()}")


def markers(dry=False, wait=75):
    """write exports/markers/pending.json and wait for the panel in Premiere to answer in applied.json"""
    r = subprocess.run([sys.executable, "markers_export.py"] + (["--dry"] if dry else []), capture_output=True, text=True)
    lines = [l for l in r.stdout.split("\n") if l.strip()]
    print("\n".join(l for l in lines if not l.rstrip().endswith(" 0 markers")))
    if r.returncode:
        print(r.stderr[-1500:])
        raise SystemExit("markers_export.py failed")
    if dry:
        return
    batch = json.load(open(core.PENDING))["batch"]
    t0 = time.time()
    while time.time() - t0 < wait:
        try:
            a = json.load(open(core.APPLIED))
            if a.get("batch") == batch:
                print("panel:", a.get("result", "")[:260])
                return
        except Exception:
            pass
        time.sleep(3)
    print(f"panel has not answered batch {batch} after {wait} s (Premiere closed, or the ALM Cut Markers panel is not open)")


def in_scope(name):
    return core.in_scope(name)


def edges():
    """NEAR and NONE edges of open cuts in scope; every other edge is on his cut or in a pause"""
    import glob, edge_check
    seqs = core.project()
    n = bad = 0
    for f in sorted(glob.glob(f"{core.NOWROWS}/*.json")):
        r = json.load(open(f))
        if not r["sugs"] or r["sequence"] not in seqs or not in_scope(r["sequence"]):
            continue
        db, bounds = edge_check.sound(seqs[r["sequence"]])
        for k, (a, b) in sorted(r["sugs"].items(), key=lambda x: x[1][0]):
            for nm, t in (("in", a), ("out", b)):
                v, to, spread, _ = edge_check.judge(db, t, bounds)
                n += 1
                if v in ("NEAR", "NONE"):
                    bad += 1
                    print(f"  {r['sequence'][:30]:30s} cut {k} {nm} {core.F(t, 2)} {v}" + (f" -> {core.F(to, 2)}" if v == "NEAR" else f" (spread {spread:.0f} dB)"))
    print(f"edges in scope: {n}, of which {bad} not on a pause or his own cut" + ("  <- fix these with ./alm probe before he reaches them" if bad else ""))


def run(no_markers=False):
    state.report()
    print("\n-- build")
    r = subprocess.run([sys.executable, "build_dashboards.py"], capture_output=True, text=True)
    print((r.stdout.strip().split("\n") or [""])[-1])
    if r.returncode:
        print(r.stderr[-1500:])
        raise SystemExit("build_dashboards.py failed")
    print("\n-- what he took and left (sections in scope)")
    seqs = [n for n in core.project() if n[:1].isdigit() and in_scope(n)]
    taken.report(seqs)
    print("\n-- edges")
    edges()
    if not no_markers:
        print("\n-- markers")
        markers()
    print(f"\nscope: from {core.scope()}.  Now: read the LEFT rows, ./alm settle <sections he has moved past>, and start ./alm wait-save in the background.")
