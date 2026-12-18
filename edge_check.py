"""Checks every cut edge of the current-time pages against the SOUND of the section as cut, not against the words.
An edge is good only if it sits in a pause: a run of at least 150 ms well below the speech around it.
The word times on a page can be estimates (a stretch re-written from Astra's account has evenly spread times), and a
sentence-end check on words I wrote myself proves nothing. This reads the render.

    python3 edge_check.py [page title start]        # prints OK / NEAR (with the pause to move to) / NONE per edge
    python3 edge_check.py --json                    # also writes exports/markers/edges.json

HIS   the edge is one of his own cuts
OK    the edge is inside a pause
NEAR  no pause at the edge, but one within 0.7 s: the time to move to is given
NONE  no pause within 0.7 s: continuous speech or a noisy scene (the spread between loud and quiet is printed)
"""
import json, glob, os, sys, subprocess, hashlib
import numpy as np
import read_prproj, watch

STEP = 0.05
F = lambda t: f"{int(t)//60}:{t%60:04.1f}"


# one folder per version of a section: clip.mp4, a.wav. Absolute: watch.render writes a concat list that ffmpeg reads relative to the list.
CACHE = os.path.abspath(os.environ.get("ALM_EDGE_CACHE", os.path.join(os.path.dirname(os.path.abspath(__file__)), "exports/renders/cache/edge")))


def key(seq):
    return hashlib.md5(json.dumps([(c["path"], c["start"], c["end"], c["src_in"]) for c in seq["clips"]], sort_keys=True).encode()).hexdigest()[:12]


def workdir(seq):
    """the folder holding the render of this section as cut now (made by sound())"""
    return f"{CACHE}/{key(seq)}"


def levels(seq, tag):
    d = f"{CACHE}/{tag}"
    os.makedirs(d, exist_ok=True)
    wav = f"{d}/a.wav"
    if not os.path.exists(wav):
        watch.render(seq["clips"], d)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", f"{d}/clip.mp4", "-ac", "1", "-ar", "16000", wav], check=True)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", wav, "-f", "s16le", "-"], capture_output=True).stdout
    x = np.frombuffer(raw, dtype=np.int16).astype(float) / 32768
    n = int(STEP * 16000)
    k = len(x) // n
    return 20 * np.log10(np.sqrt((x[:k * n].reshape(k, n) ** 2).mean(axis=1)) + 1e-6)


def pauses(db, t, reach=0.7):
    """[(start, end)] of real pauses near t (runs of 150 ms or more close to the quietest the scene gets), and the loud/quiet spread"""
    i = int(t / STEP)
    w = db[max(0, i - 120):i + 120]
    if not len(w):
        return [], 0
    loud, quiet = np.percentile(w, 85), np.percentile(w, 5)
    if loud - quiet < 8:                       # a scene with no quiet in it: nothing here can be called a pause
        return [], loud - quiet
    thr = quiet + max(4.0, 0.25 * (loud - quiet))
    a, b = max(0, int((t - reach) / STEP) - 4), min(len(db), int((t + reach) / STEP) + 4)
    runs, start = [], None
    for j in range(a, b + 1):
        low = j < b and db[j] <= thr
        if low and start is None:
            start = j
        if not low and start is not None:
            if j - start >= 3:
                runs.append((start * STEP, j * STEP))
            start = None
    return runs, loud - quiet


def judge(db, t, bounds=()):
    """HIS: on one of his own cuts. OK: inside a pause. NEAR: a pause within 0.7 s (time to move to). NONE: no pause there."""
    near_cut = [x for x in bounds if abs(t - x) <= 0.15]
    if near_cut:
        return "HIS", min(near_cut, key=lambda x: abs(t - x)), 0.0, None
    runs, spread = pauses(db, t)
    for a, b in runs:
        if a - 0.03 <= t <= b + 0.03:
            return "OK", t, spread, (a, b)
    near = [(min(abs(t - a), abs(t - b)), a, b) for a, b in runs if min(abs(t - a), abs(t - b)) <= 0.7]
    if near:
        _, a, b = min(near)
        return "NEAR", round((a + b) / 2, 2), spread, (a, b)
    return "NONE", t, spread, None


_DB = {}


def sound(seq):
    """levels of the section as cut now (cached by its clip list), and the times of his own cuts"""
    k = key(seq)
    if k not in _DB:
        _DB[k] = levels(seq, k)
    bounds = sorted({round(x, 2) for c in seq["clips"] for x in (c["start"], c["end"])})
    return _DB[k], bounds


def main():
    only = [a for a in sys.argv[1:] if not a.startswith("--")]
    seqs = read_prproj.read()
    out = {}
    for f in sorted(glob.glob("exports/dashboards/now-rows/*.json")):
        title = os.path.basename(f)[:-5]
        if only and not title.startswith(only[0]):
            continue
        r = json.load(open(f))
        if not r["sugs"] or r["sequence"] not in seqs:
            continue
        seq = seqs[r["sequence"]]
        db, bounds = sound(seq)
        print(f"\n{title}  ({r['sequence']})")
        res = {}
        for k, (a, b) in sorted(r["sugs"].items(), key=lambda x: x[1][0]):
            row = []
            for name, t in (("in", a), ("out", b)):
                v, to, spread, run = judge(db, t, bounds)
                row.append((name, v, t, to, spread, run))
            res[k] = [{"edge": n, "verdict": v, "at": round(t, 2), "move_to": to, "spread_db": round(float(s), 1)} for n, v, t, to, s, _ in row]
            txt = "   ".join(f"{n} {F(t)} {v}" + (f" -> {F(to)}" if v == "NEAR" else "") + (f" (spread {s:.0f} dB)" if v == "NONE" else "") for n, v, t, to, s, _ in row)
            print(f"  cut {k:>3}  {txt}")
        out[title] = res
    if "--json" in sys.argv:
        os.makedirs("exports/markers", exist_ok=True)
        json.dump(out, open("exports/markers/edges.json", "w"), indent=1)
    n = sum(len(v) * 2 for v in out.values())
    c = lambda k: sum(1 for v in out.values() for e in v.values() for x in e if x["verdict"] == k)
    print(f"\n{n} edges: {c('HIS')} on his own cuts, {c('OK')} in a pause, {c('NEAR')} with a pause within 0.7 s, {c('NONE')} with no pause. Project saved {__import__('time').strftime('%H:%M:%S', __import__('time').localtime(os.path.getmtime(read_prproj.DEFAULT)))}")


if __name__ == "__main__":
    main()
