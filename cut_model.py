#!/usr/bin/env python3
"""The two-hour cut as data. Everything else (the page, the render, the XML) reads the cut through this module.

Files, all in exports/dashboards/twohour/:
  part*.json   scene library: {"name", "scenes": [{"title", "job", "why", "card", "picks"}]}
  order.json   running order: {"movements": [{"name", "card", "strand", "scenes": [titles]}]}
  meta.json    page text

A pick is [section prefix, from, to, tier, note, {speaker overrides}] in the section's own timecode as it stood in the
pass 2 snapshot (exports/prproj/pass2 start sequences.json), or, for footage outside the film,
{"ext": "<path under transcripts_human/raw, no extension>", "from", "to", "who", "note"}.
Tier A is in the cut; B and C are the reserve.
"""
import csv, glob, json, os, re
import read_prproj, speakers, pass2
from build_dashboards import S

LIB = "exports/dashboards/twohour"
ASSETS = "/Volumes/Extreme SSD/documentary everything new/assets/"
ROOTS = [ASSETS + "videos/raw/2023.10 trip 2/superstructure/", ASSETS + "videos/raw/", ASSETS]
NOWORDS = {"4.1 ": 0, "4.13 ": 15}      # section prefix: no usable words after this second (music, hallucinated lines)
DIGITS = re.compile(r"(\d[\d\-\.\s\(\)]{6,}\d)")
REDACT = [(re.compile(r"\b\d{2,5} (?=Rodman)"), ""), (re.compile(r"March 25, 1976"), "[date of birth]")]
NORM = lambda x: re.sub(r"[^a-z0-9áéíóúñ ]", "", x.lower()).strip()


def find(path):
    """absolute path of a source file named as the project names it"""
    if not path:
        return None
    if path.startswith("/"):
        return path if os.path.exists(path) else None
    for r in ROOTS:
        if os.path.exists(r + path):
            return r + path
    for ext in (".MP4", ".mp4", ".MOV", ".mov", ".MTS", ".MXF"):          # ext picks are given without an extension
        for r in ROOTS:
            if os.path.exists(r + path + ext):
                return r + path + ext
    return None


def snapshot():
    snap = json.load(open(pass2.SNAP))
    return {k: v for k, v in snap.items() if not k.startswith("_")}


def section_key(snap, prefix):
    hits = [k for k in snap if k == prefix or k.startswith(prefix + " ")] or [k for k in snap if k.startswith(prefix)]
    if len(hits) != 1:
        raise SystemExit(f"pick prefix {prefix!r} matches {hits}")
    return hits[0]


def library():
    """({title: scene}, [titles in library order])"""
    lib, order = {}, []
    for f in sorted(glob.glob(f"{LIB}/part*.json")):
        for sc in json.load(open(f))["scenes"]:
            lib[sc["title"]] = sc
            order.append(sc["title"])
    return lib, order


def running_order(name="order"):
    return json.load(open(f"{LIB}/{name}.json"))["movements"]


def transcript():
    words = {}
    for r in csv.DictReader(open(pass2.TSV), delimiter="\t", quoting=csv.QUOTE_NONE):
        if r["in_section"]:
            words.setdefault(r["section"], []).append((S(r["in_section"]), r["text"].strip(), r["in_section"]))
    return words


def clean(x):
    x = DIGITS.sub("[number]", x)
    for rx, rep in REDACT:
        x = rx.sub(rep, x)
    return x


def lines_of(sec, words, spk, a, b):
    """transcript lines that start inside [a, b): [(time, speaker, text)], doubled lines removed"""
    out, seen = [], []
    for pre, after in NOWORDS.items():
        if sec.startswith(pre) and a >= after:
            return []
    for t, text, raw in words.get(sec, []):
        if not (a - 0.5 <= t < b - 0.5):
            continue
        n = NORM(text)
        if len(n) > 5 and any((x[1] == n or (len(n) > 12 and (n in x[1] or x[1] in n) and len(x[1]) > 12)) and t - x[0] < 25 for x in seen[-8:]):
            continue
        seen.append((t, n))
        if not text.strip(" .") or any(ord(ch) > 0x2000 and not 0x2010 <= ord(ch) <= 0x2027 for ch in text):
            continue
        out.append((t, spk.get((raw, text), ""), clean(text)))
    return out


def ext_lines(path, a, b, who):
    out = []
    for l in open(f"transcripts_human/raw/{path}.txt"):
        m = re.match(r"\[(\d+(?::\d+)+)\]\s*(.*)", l)
        if m and a - 0.5 <= S(m.group(1)) < b - 0.5 and m.group(2).strip():
            out.append((S(m.group(1)), who, m.group(2).strip()))
    return out


def tier_of(pk):
    if isinstance(pk, dict):
        return pk.get("tier", "A")
    return pk[3] if len(pk) > 3 and pk[3] in ("A", "B", "C") else "A"


def picks(order="order", tiers="A", scene=None):
    """The cut in running order: one dict per pick that is in the cut.
    {mi, movement, card, strand, title, scene_card, card2, sec (snapshot key or None), ext (path or None), a, b, note, names, who}"""
    snap = snapshot()
    lib, _ = library()
    out = []
    for mi, mv in enumerate(running_order(order)):
        for title in mv["scenes"]:
            if scene and title != scene:
                continue
            sc = lib[title]
            first = True
            for pk in sc["picks"]:
                if tier_of(pk) not in tiers:
                    continue
                d = {"mi": mi, "movement": mv["name"], "card": mv.get("card", ""), "strand": mv["strand"], "title": title,
                     "scene_card": sc.get("card", "") if first else "", "card2": None, "first_of_scene": first}
                first = False
                if isinstance(pk, dict):
                    d.update(sec=None, ext=pk["ext"], a=S(pk["from"]), b=S(pk["to"]), note=pk.get("note", ""), names={}, who=pk.get("who", ""))
                else:
                    c2 = sc.get("card2")
                    d.update(sec=section_key(snap, pk[0]), ext=None, a=S(pk[1]), b=S(pk[2]), note=pk[4] if len(pk) > 4 else "",
                             names=pk[5] if len(pk) > 5 and isinstance(pk[5], dict) else {}, who="",
                             card2=c2["text"] if c2 and pk[1] == c2["before"] else None)
                out.append(d)
    return out


_SEGS = {}


def timeline(snap, sec, a, b):
    """What is on screen and whose sound it is between a and b of a section, as pieces that each come from one
    picture source and one sound source: [{seq_in, seq_out, v_src, v_in, a_src, a_in, name}]. Source times are seconds
    from the start of the file. v_src or a_src is None where the file cannot be found."""
    if sec not in _SEGS:
        _SEGS[sec] = (read_prproj.speech(snap[sec]["clips"]), read_prproj.picture(snap[sec]["clips"]))
    sp, pic = _SEGS[sec]
    cuts = sorted({a, b} | {c[e] for c in sp + pic for e in ("start", "end") if a < c[e] < b})
    out = []
    for x, y in zip(cuts, cuts[1:]):
        if y - x < 0.03:
            continue
        m = (x + y) / 2
        s = next((c for c in sp if c["start"] <= m < c["end"]), None)
        p = next((c for c in pic if c["start"] <= m < c["end"]), None)
        if s is None and p is None:
            continue
        s = s or p
        p = p or s
        out.append({"seq_in": x, "seq_out": y, "name": s["name"],
                    "a_src": find(s["path"]), "a_in": s["src_in"] + x - s["start"], "a_clip": (s["start"], s["end"], s["src_in"]),
                    "v_src": find(p["path"]), "v_in": p["src_in"] + x - p["start"]})
    return out


def speech_clips(snap, sec):
    if sec not in _SEGS:
        _SEGS[sec] = (read_prproj.speech(snap[sec]["clips"]), read_prproj.picture(snap[sec]["clips"]))
    return _SEGS[sec][0]
