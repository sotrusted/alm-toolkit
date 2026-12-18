"""Is anything in the film really out of sync on the timeline? Reads the project; writes nothing.
For every sound clip lying under picture from the same file, compares the source time of the two.
A split edit of one file (sound from another moment under a cutaway) also shows here, so look before calling it a fault.
  python3 sync_check.py [section prefix]"""
import sys, os, time
import read_prproj, pass2

def main():
    seqs = read_prproj.read(); F = pass2.film(seqs); pre = sys.argv[1] if len(sys.argv) > 1 else ""
    print("project saved", time.strftime("%H:%M:%S %b %d", time.localtime(os.path.getmtime(read_prproj.DEFAULT))))
    f = lambda t: f"{int(t)//60}:{t%60:04.1f}"; pairs = 0; bad = []
    for n, e in F.items():
        if not n.startswith(pre): continue
        cl = [c for c in seqs[n]["clips"] if c["start"] < e["used_s"]]
        V = [c for c in cl if c["track"].startswith("V")]
        for a in (c for c in cl if c["track"].startswith("A")):
            ov = lambda v: min(v["end"], a["end"]) - max(v["start"], a["start"])
            vs = [v for v in V if v.get("path") == a.get("path") and ov(v) > 0.2]
            if not vs: continue
            v = max(vs, key=ov); off = (a["src_in"] - a["start"]) - (v["src_in"] - v["start"]); pairs += 1
            if abs(off) > 0.021: bad.append((n, a["start"], a["track"], v["track"], off, a["path"].split("/")[-1]))
    print(f"sound clips under picture from the same file: {pairs}; sound and picture at different source times: {len(bad)}")
    for n, s, ta, tv, off, p in sorted(bad, key=lambda x: -abs(x[4])):
        print(f"  {n[:36]:36s} {f(s):>8s} {ta}/{tv}  sound {'late' if off < 0 else 'early'} by {abs(off):.2f} s  {p}")

if __name__ == "__main__":
    main()
