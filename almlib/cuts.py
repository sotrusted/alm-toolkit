"""The cuts of a section: write them (times as measured on the section as it stands now), list them, withdraw one, read the join,
and screen the section's words for private values."""
import os, re, json, time, shutil
from . import core

LEVELS = ("Mechanical", "Continuity", "Story")
SMALL = {"on", "and", "the", "of", "in", "at", "to", "a", "with"}


def to_old(t, live, was):
    """a time on the section as it stands now -> the same source moment on the section as it was at pass 2 start (None if not there)"""
    for eps in (0.0, -0.02, 0.02):
        x = t + eps
        for c in live:
            if c["start"] - 0.001 <= x < c["end"]:
                src = c["src_in"] + x - c["start"]
                hits = [o["start"] + src - o["src_in"] for o in was if o["path"] == c["path"] and o["src_in"] - 0.03 <= src < o["src_in"] + o["end"] - o["start"] + 0.03]
                if hits:
                    return min(hits, key=lambda h: abs(h - t)) - eps
    return None


def _clips(name):
    live = core.speech(core.project()[name]["clips"])
    old = core.old_name(name)
    was = core.speech(core.snap()[old]["clips"]) if old else live
    return live, was


def _title(name):
    n, _, rest = name.partition(" ")
    ws = rest.split()
    return n + " " + " ".join(w if (i and w in SMALL) else w[:1].upper() + w[1:] for i, w in enumerate(ws))


def _backup(path):
    os.makedirs(core.BACKUP, exist_ok=True)
    shutil.copy(path, f"{core.BACKUP}/{os.path.basename(path)[:-5]} (before {time.strftime('%b %d %H-%M-%S')}).json")


def write(name, spec, add=False):
    """spec = {"note": "...", "cuts": [{"from": 171.67, "to": "3:05.64", "level": "Continuity", "title": "...", "why": "..."}]}
    Times are on the section as it stands at the last save, placed on the sound. They are stored in pass-2-start time with on_sound."""
    live, was = _clips(name)
    path, d = core.page(name, must=False)
    if path:
        _backup(path)
    else:
        n = name.split(" ")[0]
        path = f"{core.DATA}/{n}.json" if not os.path.exists(f"{core.DATA}/{n}.json") else f"{core.DATA}/{name.replace('/', '-')}.json"
        d = {"sequence": name, "title": _title(name), "keeps": [], "sugs": {}}
    used = [int(k) for src in (d.get("sugs", {}), d.get("declined", {}), _withdrawn(d)) for k in src if str(k).isdigit()]
    nxt = max(used + [0]) + 1 if (add or d.get("declined") or d.get("withdrawn")) else 1
    sugs = dict(d.get("sugs", {})) if add else {}
    total = 0.0
    for c in spec["cuts"]:
        a, b = core.S(c["from"]), core.S(c["to"])
        if c["level"] not in LEVELS:
            raise SystemExit(f'level must be one of {LEVELS}: {c["level"]}')
        if c["title"].startswith("Harder") and c["level"] != "Story":
            raise SystemExit(f'a "Harder:" cut is level Story: {c["title"]}')
        if b - a < 0.3:
            raise SystemExit(f'cut shorter than 0.3 s: {c["title"]}')
        oa, ob = to_old(a, live, was), to_old(b - 0.02, live, was)
        if oa is None or ob is None:
            raise SystemExit(f'{c["title"]}: {core.F(a, 2)} to {core.F(b, 2)} is not on material from the pass 2 start; cannot store it')
        ob += 0.02
        k = str(c.get("id") or nxt)
        nxt = max(nxt, int(k) if k.isdigit() else nxt) + 1
        sugs[k] = {"from": core.F(oa, 2), "to": core.F(ob, 2), "level": c["level"], "title": c["title"], "why": c["why"], "on_sound": True}
        total += b - a
    d.update({"sugs": sugs, "exact_times": True, "current": True})
    d.setdefault("keeps", [])
    if spec.get("note") is not None:
        d["note_now"] = spec["note"]
    json.dump(d, open(path, "w"), ensure_ascii=False, indent=1)
    end = max(c["end"] for c in core.project()[name]["clips"])
    print(f"{name}: {len(spec['cuts'])} cuts written to {path}, {total:.0f} s marked; section {core.F(end)} -> about {core.F(end - total, 0)} with all taken")
    print("next: ./alm build, ./alm join, ./alm edges, ./alm markers  (or ./alm round)")


def _withdrawn(d):
    """the withdrawn cuts as {id: cut}. Files written before the CLI hold a bare list of ids: keep those ids, their text was not kept"""
    w = d.get("withdrawn") or {}
    if isinstance(w, list):
        w = {str(k): {"title": "(withdrawn before Dec 18 2026; text not kept in this file)", "withdrawn_why": ""} for k in w}
    return w


def reopen(name, ids):
    """put cuts back from "declined" or "withdrawn" into the open cuts (the undo of settle and withdraw)"""
    path, d = core.page(name)
    _backup(path)
    w = _withdrawn(d)
    for k in ids:
        src = d.get("declined", {}) if k in d.get("declined", {}) else w
        if k not in src or "from" not in src[k]:
            raise SystemExit(f"{name}: cut {k} is not on file as declined or withdrawn with its times")
        if k in d["sugs"]:
            raise SystemExit(f"{name}: cut {k} is already open")
        c = dict(src.pop(k))
        c.pop("withdrawn_why", None)
        d["sugs"][k] = c
        print("open again:", k, c["title"])
    if "withdrawn" in d:
        d["withdrawn"] = w
    json.dump(d, open(path, "w"), ensure_ascii=False, indent=1)


def withdraw(name, ids, why=""):
    path, d = core.page(name)
    _backup(path)
    w = _withdrawn(d)
    for k in ids:
        if k not in d["sugs"]:
            raise SystemExit(f"{name} has no open cut {k}; open: {sorted(d['sugs'])}")
        w[k] = dict(d["sugs"].pop(k), withdrawn_why=why)
        print("withdrawn:", k, w[k]["title"])
    d["withdrawn"] = w
    json.dump(d, open(path, "w"), ensure_ascii=False, indent=1)


def show(name):
    path, d = core.page(name)
    r = core.nowrows(name) or {"sugs": {}}
    print(f"{name}   {path}   saved {core.saved()}")
    for k, v in sorted(d.get("sugs", {}).items(), key=lambda x: core.S(x[1]["from"])):
        now = r["sugs"].get(k)
        print(f"  open {k:>3}  " + (f"now {core.F(now[0], 2)} to {core.F(now[1], 2)}" if now else "not in the sequence now (taken)") + f"  {v['level']:<10} {v['title']}")
    for tag, x in (("declined", d.get("declined") or {}), ("withdrawn", _withdrawn(d))):
        for k in x:
            print(f"  {tag} {k:>3}  {x[k].get('title', '')}")


def join(name, lead=7.0):
    """for every open cut: the words kept before it, what goes, and the words kept after it, as the viewer would hear them joined.
    Read each one: a question must keep its answer, and every he / she / that after the cut must still point at something."""
    r = core.nowrows(name)
    if not r:
        raise SystemExit("no now-rows for this section: run ./alm build first")
    import edge_check
    ws = core.words_now(name)
    _, d = core.page(name)
    db, bounds = edge_check.sound(core.project()[name])
    print(f"{name}   saved {core.saved()}")
    for k, (a, b) in sorted(r["sugs"].items(), key=lambda x: x[1][0]):
        v = d["sugs"].get(k, {})
        va, a2, _, _ = edge_check.judge(db, a, bounds)          # the same snapping the markers get: onto his own cut, or onto the pause
        vb, b2, _, _ = edge_check.judge(db, b, bounds)
        a, b = (a2 if va in ("NEAR", "HIS") else a), (b2 if vb in ("NEAR", "HIS") else b)
        inside = [w for t, w, _ in ws if a - 0.05 <= t < b - 0.05]
        gone = " ".join(inside) if len(inside) <= 30 else " ".join(inside[:14]) + "  [...]  " + " ".join(inside[-12:])
        print(f"\ncut {k}  {core.F(a, 2)} to {core.F(b, 2)}  ({b - a:.0f} s)  {v.get('level', '')}: {v.get('title', '')}")
        print("   before:", " ".join(w for t, w, _ in ws if a - lead <= t < a - 0.05) or "(start of section)")
        print("   GOES:  ", gone)
        print("   after: ", " ".join(w for t, w, _ in ws if b - 0.05 <= t < b + lead) or "(end of section)")


PRIVATE = [("number", re.compile(r"\b\d[\d\-\.\s]{5,}\d\b|\b\d{3,}\b")),
           ("email", re.compile(r"@|\b(dot com|gmail|yahoo|hotmail)\b", re.I)),
           ("street", re.compile(r"\b\d*\s?[A-Z][a-z]+ (Street|St\.|Avenue|Ave\.?|Road|Rd\.?|Drive|Boulevard|Blvd\.?|Lane|Court|Place)\b")),
           ("titled name", re.compile(r"\b(Mr|Mrs|Ms|Miss|Dr|Officer|Captain|Judge|Detective|Sergeant|Lieutenant)\.? [A-Z][a-z]+")),
           ("birth or plate", re.compile(r"\b(date of birth|born on|license plate|social security|password)\b", re.I))]


def screen(name):
    """lines of the section's stored text that may hold a private value: numbers, emails, streets, titled names. Look at each hit.
    It cannot know surnames: read the section for names too."""
    old = core.old_name(name)
    n = 0
    for l in open(core.LINES).read().split("\n"):
        r = l.split("\t")
        if r[1:2] != [old] or len(r) < 6:
            continue
        hits = [f"{tag}: {m.group(0)}" for tag, rx in PRIVATE for m in rx.finditer(r[5])]
        if hits:
            n += 1
            print(f"  {r[2]}  {' | '.join(hits)}   <- {r[5][:110]}")
    print(f"{name}: {n} line(s) to look at" if n else f"{name}: nothing found by pattern (surnames are not checked)")
