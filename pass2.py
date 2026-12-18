#!/usr/bin/env python3
"""Pass 2 plumbing. The truth about what is in the film is the master timeline: TEXT EDIT UNCUT -> part masters -> sections,
each section used only over the range its nest clip shows.

  python3 pass2.py snapshot     freeze the project as the start of pass 2: sequences, words and speaker labels, all in the
                                sections' own current timecode. Run once.
  python3 pass2.py list         sections in the film now, with lengths
"""
import csv, json, os, re, sys
import read_prproj

MASTER = "TEXT EDIT UNCUT"
PARKED_GAP = 30.0      # seconds of empty master after which the remaining nests count as parked (Dec 17 2026: old 2.9 to 2.15 and old 2.6 sit after 43:25 of the Part 2 master)
SECTION = re.compile(r"^(\d)\.(\d+)|^s22")
SNAP = "exports/prproj/pass2 start sequences.json"
TSV = "exports/timeline/pass2 transcript.tsv"
OLD_TSV = "exports/timeline/export transcript.tsv"
OLD_BASE = "exports/prproj/baseline sequences (2026-11-24 11-39).json"
SPK = "exports/dashboards/speakers"
OLD_SPK = "exports/dashboards-pass1 (2026-11-26)/speakers"


def F(s):
    s = int(s); return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"


def S(t):
    p = [float(x) for x in t.split(":")]; return p[0] * 3600 + p[1] * 60 + p[2]


def walk(seqs, name=MASTER, win=None):
    """Sections in the film, in order: [(name, [(in, out), ...])]. A section nested twice gets both ranges."""
    by = {v["uid"]: k for k, v in seqs.items() if v.get("uid")}
    out = []
    end = None
    for c in sorted(seqs[name]["clips"], key=lambda c: c["start"]):
        if c["track"][0] != "V" or not c.get("seq_uid") or c["seq_uid"] not in by:
            continue
        if end is not None and c["start"] - end > PARKED_GAP:      # nests left after a gap are parked, not in the film
            break
        end = c["end"] if end is None else max(end, c["end"])
        k = by[c["seq_uid"]]
        a, b = c["src_in"], c["src_out"]
        if SECTION.match(k):
            if out and out[-1][0] == k:
                out[-1][1].append((a, b))
            else:
                out.append((k, [(a, b)]))
        else:
            out += walk(seqs, k)
    return out


def restrict(clips, ranges):
    """Clips cut down to the ranges of the sequence that the master actually shows (sequence time kept)."""
    out = []
    for c in clips:
        for a, b in ranges:
            x, y = max(c["start"], a), min(c["end"], b)
            if y - x > 0.02:
                out.append(dict(c, start=x, end=y, src_in=c["src_in"] + x - c["start"], src_out=c["src_in"] + y - c["start"]))
    return out


def film(seqs):
    """{section: {uid, duration_s (whole sequence), used_s, used, clips (restricted)}} in film order."""
    d = {}
    for k, r in walk(seqs):
        if k in d:
            r = d[k]["used"] + r
        d[k] = {"uid": seqs[k]["uid"], "duration_s": seqs[k]["duration_s"], "used": r, "used_s": round(sum(b - a for a, b in r), 2),
                "clips": restrict(seqs[k]["clips"], r)}
    return d


def snapshot():
    if os.path.exists(SNAP) and "--force" not in sys.argv:
        sys.exit("snapshot exists; pass --force to replace it")
    live = read_prproj.read()
    snap = film(live)
    snap["_master_s"] = live[MASTER]["duration_s"]
    json.dump(snap, open(SNAP, "w"), indent=1)
    rows = [r for r in csv.DictReader(open(OLD_TSV), delimiter="\t", quoting=csv.QUOTE_NONE) if r["in_section"] and r["clip"]]
    by = {}
    for r in rows:
        by.setdefault(r["clip"], []).append(r)
    who = {}
    if os.path.isdir(OLD_SPK):
        for f in os.listdir(OLD_SPK):
            for l in open(f"{OLD_SPK}/{f}"):
                p = l.rstrip("\n").split("\t")
                if len(p) == 3 and p[1]:
                    who[(f[:-4], p[0], p[2])] = p[1]
    os.makedirs(SPK, exist_ok=True)
    out = []
    for k, v in snap.items():
        if k.startswith("_"):
            continue
        num = k.split(" ")[0].split(".")[:2]
        new, seen = [], set()
        for c in read_prproj.speech(v["clips"]):
            for r in by.get(c["path"], []):
                st = S(r["source_time"])
                if not (c["src_in"] - 0.5 <= st < c["src_out"] - 0.5):
                    continue
                key = (round(c["start"]), st, r["text"])
                if key in seen:
                    continue
                seen.add(key)
                same = r["section"].split(" ")[0].split(".")[:2] == num
                new.append((max(c["start"], c["start"] + st - c["src_in"]), not same, r, c))
        # the same source line can come from two old sections (repeated footage): keep the copy from this section
        best = {}
        for t, other, r, c in new:
            kk = (int(t), r["text"])
            if kk not in best or (best[kk][1] and not other):
                best[kk] = (t, other, r, c)
        lab = []
        for t, other, r, c in sorted(best.values(), key=lambda x: x[0]):
            out.append({"master": "", "section": k, "in_section": F(t), "clip": c["path"], "source_time": r["source_time"], "text": r["text"]})
            lab.append((F(t), who.get((r["section"].replace("/", "-"), r["in_section"], r["text"].strip()), ""), r["text"].strip()))
        with open(f"{SPK}/{k.replace('/', '-')}.tsv", "w") as f:
            for l in lab:
                f.write("\t".join(l) + "\n")
        print(f"{k[:40]:40} used {F(v['used_s'])} of {F(v['duration_s'])}  {len(lab)} lines, {sum(1 for l in lab if l[1])} labelled")
    with open(TSV, "w") as f:
        f.write("master\tsection\tin_section\tclip\tsource_time\ttext\n")
        for r in out:
            f.write("\t".join(r[c] for c in ["master", "section", "in_section", "clip", "source_time", "text"]) + "\n")
    print("film now", F(snap["_master_s"]))


if __name__ == "__main__":
    if sys.argv[1] == "snapshot":
        snapshot()
    else:
        d = film(read_prproj.read())
        for k, v in d.items():
            print(f"{k[:44]:44} {F(v['used_s'])}")
        print("total", F(sum(v["used_s"] for v in d.values())))
