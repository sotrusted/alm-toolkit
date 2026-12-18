"""Which marked cuts he took and which he left, from the source seconds of each cut still in his sequence.
Tom, Dec 18 2026: "when i dont cut somethgn u recommend cutting, u shopuld updte on that". Read the LEFT rows after every save;
settle a section once he has moved past it, so what he left is not marked or raised again."""
import glob, json
from . import core


def left(old, new, a, b, step=0.25):
    """fraction of old sequence time [a, b) whose source moments are still in the new clips"""
    n = k = 0
    t = a
    while t < b:
        n += 1
        c = next((c for c in old if c["start"] <= t < c["end"]), None)
        if c:
            st = c["src_in"] + (t - c["start"])
            if any(x["path"] == c["path"] and x["src_in"] - 0.05 <= st < x["src_in"] + (x["end"] - x["start"]) + 0.05 for x in new):
                k += 1
        t += step
    return k / max(n, 1)


def verdict(f, changed):
    return "TOOK" if f < 0.25 else "PART" if f < 0.75 else ("LEFT" if changed else "untouched")


def tally(prefixes=()):
    seqs, sn = core.project(), core.snap()
    words = json.load(open(core.WORDS))
    rows = []
    for p in sorted(glob.glob(f"{core.DATA}/*.json")):
        d = json.load(open(p))
        o = d.get("sequence")
        n = core.live_name(o) if o else None                     # a page keeps the section's name from pass 2 start
        if not n or not d.get("sugs") or d.get("turns") or o not in sn:
            continue
        if (prefixes and not any(n == x or n.split(" ")[0] == x or n.startswith(x) for x in prefixes)):
            continue
        old, new = core.speech(sn[o]["clips"]), core.speech(seqs[n]["clips"])
        changed = abs(sn[o]["duration_s"] - seqs[n]["duration_s"]) > 0.5
        for k, v in d["sugs"].items():
            try:
                a, b = core.S(v["from"]), core.S(v["to"])
            except Exception:
                continue
            f = left(old, new, a, b)
            txt = " ".join(w[2] for w in words.get(o, []) if a - 0.2 <= w[0] < b - 0.2)
            rows.append(dict(path=p, seq=n, id=k, a=a, b=b, level=v.get("level"), title=v.get("title", ""), left=f, tag=verdict(f, changed), text=txt))
    return rows


def report(prefixes=(), every=False):
    rows = tally(prefixes)
    for r in rows:
        if every or r["tag"] != "untouched":
            print(f'{r["tag"]:9s} {r["seq"][:24]:24s} {r["id"]:>3s} {r["b"] - r["a"]:5.0f}s {str(r["level"])[:10]:10s} left {r["left"]:4.0%} | {r["title"]} || {r["text"][:120]}')
    n = lambda t: sum(1 for r in rows if r["tag"] == t)
    print(f"{n('TOOK')} taken, {n('PART')} partly, {n('LEFT')} left, {n('untouched')} in sections not changed since pass 2 start.   Project saved {core.saved()}")
    return rows


def settle(prefixes):
    """move every cut he did not take in these sections from "sugs" to "declined" (kept on file, never marked or raised again)"""
    if not prefixes:
        raise SystemExit("name the sections to settle")
    by = {}
    for r in tally(prefixes):
        if r["left"] >= 0.25:
            by.setdefault(r["path"], []).append(r["id"])
    for p, ids in by.items():
        d = json.load(open(p))
        for k in ids:
            d.setdefault("declined", {})[k] = d["sugs"].pop(k)
        json.dump(d, open(p, "w"), ensure_ascii=False, indent=1)
        print("settled", core.live_name(d["sequence"]), "declined:", ids)
    if not by:
        print("nothing to settle")
