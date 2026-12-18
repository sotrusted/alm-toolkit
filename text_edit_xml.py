#!/usr/bin/env python3
"""Turn a short clip list (a text edit) into a Premiere sequence XML.

  python3 text_edit_xml.py "exports/renders/bridge girlfriend.list.json"
      -> "exports/renders/bridge girlfriend.edl.json" and ".xml" beside it

The list names each clip by source, rough in and out times and the first and last words wanted.
Each clip's sound is transcribed word by word around those times and the cut is placed just before
the first word and just after the last one, so no clip starts or ends inside a word.
Clips are laid end to end on one track in list order. A new "group" starts a sequence marker
(its "note" is the marker comment). "kind" colours the clip: pick (no colour), opt, alt, dup.
An entry with "card": seconds leaves a gap of that length with a marker. "in" / "out" set an edge by hand. "v_a" starts the picture at a different source time from the sound. "mute": true lays the picture with no sound clip at all.
Nothing is imported anywhere and the Premiere project is not touched.
"""
import json, os, re, sys
import cut_audio, cut_edl, cut_model, cut_xml, words

LABEL = {"pick": None, "opt": "Mango", "alt": "Rose", "dup": "Cerulean",
         "his": None, "new": "Mango", "late": "Rose", "ask": "Cerulean", "add": "Mango", "old17": "Cerulean"}      # second set: an edit of Tom's own version, new clips coloured
PAD_IN, PAD_OUT, REACH = 0.12, 0.22, 6.0
N = lambda w: re.sub(r"[^a-z0-9]", "", w.lower().replace("'", "").replace("’", ""))


def S(t):
    p = [float(x) for x in str(t).split(":")]
    return p[-1] + (p[-2] * 60 if len(p) > 1 else 0) + (p[-3] * 3600 if len(p) > 2 else 0)


def F(s):
    return f"{int(s) // 60}:{s % 60:05.2f}"


def spots(ws, phrase):
    """every place the phrase occurs in the words: [(index of its first word, index of its last word)]"""
    want = [x for x in (N(w) for w in phrase.split()) if x]
    have = [N(w[2]) for w in ws]
    return [(i, i + len(want) - 1) for i in range(len(have) - len(want) + 1) if have[i:i + len(want)] == want] if want else []


def fit(port, path, c):
    """(in, out, the words kept, a remark if a phrase was not found) in source seconds"""
    a, b = S(c["a"]), S(c["b"])
    if not c.get("first") and not c.get("last"):
        return a, b, "", ""
    ws = words.stretch_words(port, path, max(0, a - REACH), b + REACH, lambda *_: "en")
    remark = []
    hit = min(spots(ws, c.get("first", "")), key=lambda h: abs(ws[h[0]][0] - a), default=None)
    i0 = hit[0] if hit else None
    ends = [h for h in spots(ws, c.get("last", "")) if i0 is None or h[1] >= i0]
    hit = min(ends, key=lambda h: abs(ws[h[1]][1] - b), default=None)
    i1 = hit[1] + int(c.get("tail", 0)) if hit else None           # "tail": words to keep after the last phrase (a name the machine spells its own way)
    if i0 is None:
        remark.append("FIRST WORDS NOT FOUND")
    if i1 is None:
        remark.append("LAST WORDS NOT FOUND")
    i1 = min(i1, len(ws) - 1) if i1 is not None else None
    t0 = a if i0 is None else max(ws[i0][0] - PAD_IN, ws[i0 - 1][1] if i0 else 0)
    nxt = ws[i1 + 1][0] if i1 is not None and i1 + 1 < len(ws) else None
    t1 = b if i1 is None else ws[i1][1] + PAD_OUT if nxt is None else min(ws[i1][1] + PAD_OUT, max(nxt, ws[i1][1]) + 0.03)     # never into the next word
    if "in" in c:                                   # exact times given by hand, for words the machine hears differently from one pass to the next
        t0, remark, i0 = S(c["in"]), [r for r in remark if not r.startswith("FIRST")], None
    if "out" in c:
        t1, remark, i1 = S(c["out"]), [r for r in remark if not r.startswith("LAST")], None
    lo = i0 if i0 is not None else next((i for i, w in enumerate(ws) if w[0] >= t0 - 0.05), len(ws))
    hi = i1 if i1 is not None else max([i for i, w in enumerate(ws) if w[0] < t1 - 0.05], default=-1)
    kept = " ".join(w[2] for w in ws[lo:hi + 1])
    return round(t0, 3), round(t1, 3), kept, "; ".join(remark)


def main(list_path):
    spec = json.load(open(list_path))
    src = {k: v if v.startswith("/") and os.path.exists(v) else cut_model.find(v) for k, v in spec["sources"].items()}      # a full path is used as it is
    for k, p in src.items():
        if not p:
            raise SystemExit(f"source not found on the drive: {k} = {spec['sources'][k]}")
    port = words.PORTS[0]
    started = words.server(port)
    pieces, clock, note = [], 0.0, {}
    try:
        for c in spec["clips"]:
            note.setdefault(c["group"], c.get("note", ""))
            if "card" in c:
                pieces.append({"kind": "card", "text": c.get("note", ""), "frames": cut_edl.frames(c["card"]), "title": c["group"], "movement": note[c["group"]]})
                print(f"\n## {c['group']}\n   gap of {c['card']} s")
                clock += c["card"]
                continue
            path = src[c["src"]]
            t0, t1, kept, remark = fit(port, path, c)
            if not pieces or pieces[-1]["title"] != c["group"]:
                print(f"\n## {c['group']}")
            print(f"   {F(clock)}  {c['kind']:<4} {c['src']:<6} {F(t0)}-{F(t1)}  ({t1 - t0:.1f}s)  {remark}\n        {kept}")
            pieces.append({"kind": "clip", "title": c["group"], "movement": note[c["group"]], "frames": cut_edl.frames(t1 - t0), "label": LABEL.get(c.get("kind", "pick")),
                           "v_src": path, "v_in": S(c["v_a"]) if "v_a" in c else t0, "a_src": None if c.get("mute") else (src[c["a_src"]] if "a_src" in c else path), "a_in": S(c["a_a"]) if "a_a" in c else t0, "name": os.path.basename(path), "pick": c.get("kind", "pick")})
            clock += t1 - t0
    finally:
        if started:
            started.terminate()
    out = list_path.replace(".list.json", ".edl.json")
    json.dump({"title": spec["title"], "pieces": pieces}, open(out, "w"), indent=1)
    by = {}
    for p in pieces:
        by[p.get("pick", "card")] = by.get(p.get("pick", "card"), 0) + p["frames"] / cut_edl.FPS
    print(f"\n{len(pieces)} pieces, {F(clock)} in all; by kind: " + ", ".join(f"{k} {F(v)}" for k, v in by.items()))
    cut_xml.write(out)


if __name__ == "__main__":
    main(sys.argv[1])
