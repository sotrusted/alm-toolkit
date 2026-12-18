#!/usr/bin/env python3
"""Speaker labels for the review pages.

  python3 speakers.py dump "2.4"            numbered lines of a sequence, grouped by clip
  python3 speakers.py set "2.4" <<< "1-14 DON\n15 TOM\n..."   write exports/dashboards/speakers/<sequence>.tsv

Labels are stored against the line's time and text, so a re-transcribed line simply loses its label.
"""
import csv, json, os, sys
import read_prproj

TSV = "exports/timeline/pass2 transcript.tsv"
DIR = "exports/dashboards/speakers"


def S(t):
    p = [float(x) for x in t.split(":")]
    return p[0] * 60 + p[1] if len(p) == 2 else p[0] * 3600 + p[1] * 60 + p[2]


def lines(prefix):
    rows = [r for r in csv.DictReader(open(TSV), delimiter="\t", quoting=csv.QUOTE_NONE) if r["in_section"]]
    secs = [s for s in dict.fromkeys(r["section"] for r in rows) if s.startswith(prefix + " ") or s == prefix]
    if not secs:
        sys.exit(f"no section starts with {prefix}")
    return secs[0], [r for r in rows if r["section"] == secs[0]]


def load(section):
    f = f"{DIR}/{section.replace(chr(47), chr(45))}.tsv"
    if not os.path.exists(f):
        return {}
    return {(r[0], r[2]): r[1] for r in (l.rstrip("\n").split("\t") for l in open(f)) if len(r) == 3}


if __name__ == "__main__":
    cmd, prefix = sys.argv[1], sys.argv[2]
    sec, rows = lines(prefix)
    if cmd == "dump":
        base = json.load(open("exports/prproj/pass2 start sequences.json"))
        v1 = read_prproj.speech(base[sec]["clips"])
        last = None
        for n, r in enumerate(rows, 1):
            t = S(r["in_section"]) + 1
            c = max([c for c in v1 if c["start"] <= t] or v1[:1], key=lambda c: c["start"])
            if c["name"] != last:
                last = c["name"]
                print(f"## {last}")
            print(f"{n}|{r['in_section']}|{r['text'].strip()}")
    else:
        who = {}
        for l in sys.stdin.read().split("\n"):
            if not l.strip():
                continue
            rng, w = l.split(None, 1)
            a, _, b = rng.partition("-")
            for i in range(int(a), int(b or a) + 1):
                who[i] = w.strip()
        os.makedirs(DIR, exist_ok=True)
        with open(f"{DIR}/{sec.replace(chr(47), chr(45))}.tsv", "w") as f:
            for n, r in enumerate(rows, 1):
                f.write(f"{r['in_section']}\t{who.get(n, '')}\t{r['text'].strip()}\n")
        print(sec, len(rows), "lines,", sum(1 for n in range(1, len(rows) + 1) if who.get(n)), "labelled")
