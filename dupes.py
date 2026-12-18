#!/usr/bin/env python3
"""Find footage used more than once in the assembly, exactly, from the Premiere project (no transcripts).

  python3 dupes.py            prints every repeat, in assembly order
  dupes.find(base, live)  ->  {sequence: [{from, to, other, other_from, other_to, earlier, still}]}
Two uses of the same source file whose source ranges overlap by 2 s or more count as a repeat.
`base` is the sequences as rendered (pages are laid out on it); `live` is the project as last saved,
used to say whether the other copy is still in the cut.
"""
import json, re
import read_prproj

BASEF = "exports/prproj/pass2 start sequences.json"
SECTION = re.compile(r"^(\d)\.(\d+)|^s22")


def order(k):
    m = re.match(r"^(\d)\.(\d+)(?:\.(\d+))?", k)
    return (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0), k) if m else (2, 15, 5, k)


def find(base, live):
    segs = []
    for k in [k for k in base if SECTION.match(k)]:
        for c in read_prproj.speech(base[k]["clips"]):
            if c["path"] and not read_prproj.is_music(c) and c["end"] - c["start"] >= 2:
                segs.append((k, c))
    by = {}
    for i, (k, c) in enumerate(segs):
        by.setdefault(c["path"], []).append(i)
    left = {}
    for k in live:
        for c in live[k]["clips"]:
            if c["path"]:
                left.setdefault((k, c["path"]), []).append((min(c["src_in"], c["src_out"]), max(c["src_in"], c["src_out"])))
    out = {}
    for path, idx in by.items():
        for i in idx:
            k, c = segs[i]
            for j in idx:
                if i == j:
                    continue
                k2, d = segs[j]
                a, b = max(c["src_in"], d["src_in"]), min(c["src_out"], d["src_out"])
                if b - a < 2:
                    continue
                still = sum(max(0, min(b, y) - max(a, x)) for x, y in left.get((k2, path), [])) >= 0.5 * (b - a)
                out.setdefault(k, []).append({
                    "from": c["start"] + a - c["src_in"], "to": c["start"] + b - c["src_in"],
                    "other": k2, "other_from": d["start"] + a - d["src_in"], "other_to": d["start"] + b - d["src_in"],
                    "earlier": j < i, "still": still, "clip": c["name"]})
    for k in out:
        out[k].sort(key=lambda r: (r["from"], r["other_from"]))
    return out


if __name__ == "__main__":
    F = lambda s: f"{int(s) // 60}:{int(s) % 60:02d}"
    base = json.load(open(BASEF))
    d = find(base, read_prproj.read())
    tot = 0
    for k in sorted(d, key=order):
        for r in d[k]:
            if r["earlier"]:
                tot += r["to"] - r["from"]
                print(f'{k[:28]:28} {F(r["from"]):>6}-{F(r["to"]):<6} = {r["other"][:28]:28} {F(r["other_from"]):>6}-{F(r["other_to"]):<6} {"" if r["still"] else "(other copy now cut)"}  {r["clip"][:40]}')
    print(f"repeated footage, counting second and later uses: {int(tot) // 60}:{int(tot) % 60:02d}")
