#!/usr/bin/env python3
"""Footage used twice in the film AS THE MASTERS USE IT NOW (dupes.py works from the pass 2 start and cannot see
sequences made since, such as the 1.7 with a guest).   python3 dupes_live.py [section prefix]
Two speech clips from the same file whose source ranges overlap by 2 s or more.
Nests parked after a gap in a master are left out by pass2.walk."""
import os, sys, collections
import read_prproj, pass2
F = pass2.film(read_prproj.read()); T = lambda t: f"{int(t)//60}:{int(t)%60:02d}"; order = list(F); only = sys.argv[1] if len(sys.argv) > 1 else ""
by = collections.defaultdict(list)
for k, v in F.items():
    for c in read_prproj.speech(v["clips"]): by[c["path"].lower()].append((k, c["start"], c["src_in"], c["src_in"] + c["end"] - c["start"]))
out = []
for p, L in by.items():
    L.sort(key=lambda s: (order.index(s[0]), s[1]))
    for i in range(len(L)):
        for j in range(i + 1, len(L)):
            a, b = L[i], L[j]; lo, hi = max(a[2], b[2]), min(a[3], b[3])
            if hi - lo >= 2 and not (a[0] == b[0] and abs(a[1] - b[1]) < 0.01): out.append((order.index(b[0]), b[1] + lo - b[2], b[0], a[0], a[1] + lo - a[2], hi - lo, os.path.basename(p)))
for _, bt, bk, ak, at, d, name in sorted(out):
    if only and not (bk.startswith(only) or ak.startswith(only)): continue
    print(f"{bk[:34]:34} {T(bt)}-{T(bt+d)}  = {ak[:34]:34} {T(at)}-{T(at+d)}  {name[:44]}")
print("repeated seconds in all:", round(sum(o[5] for o in out)))
