#!/usr/bin/env python3
"""Whole sentences from the machine transcript, and cut edges that sit between sentences.

The transcript breaks its lines in arbitrary places, so a cut edge given to the second often lands inside a sentence.
units() rejoins the lines and splits them at sentence ends. place() moves every edge of a page's suggestions and keeps
to the nearest sentence end, so a page can only ever show whole sentences inside or outside a cut.

  python3 sentences.py            every suggestion edge that had to move, worst first by sequence, with the words
  python3 sentences.py 1.4        one sequence, every suggestion, with the words either side of each edge
"""
import glob, json, re, sys

ABBR = {"mr", "mrs", "ms", "dr", "st", "vs", "jr", "sr", "mt", "etc"}
END = re.compile(r'([.?!]+["”’\')]*)\s+(?=["“‘¿¡(]?[A-ZÁÉÍÓÚÑ0-9])')
GLUE = tuple(",.;:?!%")


def sentence_starts(text):
    """character offsets where a sentence starts"""
    out = [0]
    for m in END.finditer(text):
        punct = m.group(1)
        before = re.findall(r"[\w']+", text[max(0, m.start() - 12):m.start()])
        if punct.startswith(".") and before and (before[-1].lower() in ABBR or (len(before[-1]) == 1 and before[-1].isupper() and before[-1] != "I")):
            continue
        out.append(m.end())
    return out


def phrase_rx(phrase):
    toks = re.findall(r"[\w'’$]+", phrase)
    return re.compile(r"(?<![\w'’])" + r"[^\w$]+".join(re.escape(t) for t in toks), re.I)


def units(lines, key, breaks=()):
    """lines = [(t, text, extra)] already filtered and in order; key(n) groups lines that may be joined (same clip
    stretch, same speaker). breaks = [(time, words)]: also start a sentence at these words, nearest that time, for
    places the transcript has no punctuation. Returns ([{start, end, text, n0}], [unit index of each break or None])."""
    groups, n = [], 0
    while n < len(lines):
        m = n
        while m + 1 < len(lines) and key(m + 1) == key(n):
            m += 1
        text, at, ln = "", [], []         # at[i] = time of character i, ln[i] = the line it came from
        for i in range(n, m + 1):
            t, tx = lines[i][0], lines[i][1].strip()
            nxt = lines[i + 1][0] if i + 1 < len(lines) else t + 5
            end = min(nxt, t + max(1.0, len(tx) / 11)) if nxt > t else t + 0.5
            if text and not tx.startswith(GLUE) and not text.endswith(("$", "-")):
                text += " "
                at.append(t)
                ln.append(i)
            at += [t + (end - t) * j / max(1, len(tx)) for j in range(len(tx))]
            ln += [i] * len(tx)
            text += tx
            last_end = end
        groups.append({"text": text, "at": at, "ln": ln, "end": last_end, "n": n, "st": set(sentence_starts(text)), "forced": {}})
        n = m + 1
    for bi, (bt, ph) in enumerate(breaks):
        rx, best = phrase_rx(ph), None
        for g in groups:
            if not g["at"] or g["at"][0] > bt + 25 or g["end"] < bt - 25:
                continue
            for mm in rx.finditer(g["text"]):
                dt = abs(g["at"][mm.start()] - bt)
                if best is None or dt < best[0]:
                    best = (dt, g, mm.start())
        if best:
            best[1]["st"].add(best[2])
            best[1]["forced"].setdefault(best[2], []).append(bi)
    out, where = [], [None] * len(breaks)
    for g in groups:
        text, at, st = g["text"], g["at"], sorted(g["st"])
        for a, b in zip(st, st[1:] + [len(text)]):
            s = text[a:b].strip()
            if not s:
                continue
            if a in g["forced"]:
                s = s[:1].upper() + s[1:]
                for bi in g["forced"][a]:
                    where[bi] = len(out)
            lead = len(text[a:b]) - len(text[a:b].lstrip())
            out.append({"start": at[a + lead], "end": at[b - 1] if b < len(text) else g["end"], "text": s, "n0": g["ln"][a + lead], "n1": g["ln"][b - 1]})
    for i in range(len(out) - 1):         # never let a sentence run past the next one's start
        if out[i + 1]["start"] > out[i]["start"]:
            out[i]["end"] = max(out[i]["start"], min(out[i]["end"], out[i + 1]["start"]))
    return out, where


def place(t, us):
    """(time between sentences nearest to t, how far it moved). A time in a gap between sentences does not move."""
    u = next((u for u in us if u["start"] < t < u["end"]), None)
    if u is None:
        return t, 0.0
    a, b = u["start"], u["end"]
    x = a if t - a <= b - t else b
    return x, abs(x - t)


def assign(us, sugs, keeps, fixed=None, fixed_idx=None):
    """Move every edge to a sentence end and file each sentence under its suggestion or keep.
    sugs = {id: (from, to)}, keeps = [(from, to)], fixed = {authored time: exact time} and fixed_idx = {authored time:
    sentence number} for edges pinned to words. Sentences are filed by their order, not their times, because two
    sentences either side of a cut can carry the same time. Returns (sugs', keeps', [(sid, kid)] per unit, moves)."""
    edges = sorted({x for a, b in list(sugs.values()) + list(keeps) for x in (a, b)})
    new = {x: ((fixed[x], 0.0) if fixed and x in fixed else place(x, us)) for x in edges}
    at = {x: (fixed_idx[x] if fixed_idx and x in fixed_idx else next((i for i, u in enumerate(us) if u["start"] + 0.01 >= new[x][0]), len(us))) for x in edges}
    s2 = {k: (new[a][0], new[b][0]) for k, (a, b) in sugs.items()}
    k2 = [(new[a][0], new[b][0]) for a, b in keeps]
    tags = []
    for i in range(len(us)):
        sid = next((k for k, (a, b) in sugs.items() if at[a] <= i < at[b]), "")
        kid = next((j for j, (a, b) in enumerate(keeps) if at[a] <= i < at[b]), -1) if not sid else -1
        tags.append((sid, kid))
    moves = {k: (new[a][1], new[b][1]) for k, (a, b) in sugs.items()}
    return s2, k2, tags, moves


def report(only=None):
    import build_dashboards as B, speakers, pass2
    B.load_words()
    snap = json.load(open(pass2.SNAP))
    tot = moved = far = 0
    for f in sorted(glob.glob(f"{B.OUT}/data/*.json"), key=lambda x: B.order(x.split("/")[-1])):
        d = json.load(open(f))
        if d["sequence"] not in snap or (only and not d["sequence"].startswith(only)):
            continue
        import read_prproj
        v1 = read_prproj.speech(snap[d["sequence"]]["clips"])
        us, _, s2, _, tags, moves, missing = B.placed(d, v1)
        for x in missing:
            print("\n!! WORDS NOT FOUND", d["sequence"].split(" ")[0], x)
        for k, v in d["sugs"].items():
            tot += 1
            da, db = moves[k]
            idx = [i for i, tg in enumerate(tags) if tg[0] == k]
            before = us[idx[0] - 1]["text"] if idx and idx[0] > 0 else ""
            after = us[idx[-1] + 1]["text"] if idx and idx[-1] + 1 < len(us) else ""
            ends = lambda x: not x or x.rstrip('"”’\')')[-1:] in ".?!"
            starts = lambda x: not x or not x.lstrip('"“¿¡(')[:1].islower()
            rough = bool(idx) and not (ends(before) and starts(us[idx[0]]["text"]) and ends(us[idx[-1]]["text"]) and starts(after))
            if not only and max(da, db) < 0.05 and not rough and idx:
                continue
            moved += 1
            far += max(da, db) > 1.5
            print(f'\n## {d["sequence"].split(" ")[0]} #{k}  {v["from"]}-{v["to"]} -> {B.F(s2[k][0])}-{B.F(s2[k][1])}  moved {da:.1f}/{db:.1f}s  [{v["level"]}] {v["title"]}')
            print("   why:", v["why"])
            print("   before:", before[-200:])
            print("   CUT:", " | ".join(us[i]["text"] for i in idx)[:900] if idx else "(no words)")
            print("   after:", after[:200])
    print(f"\n{tot} suggestions, {moved} listed (an edge moved, or the words either side do not read as sentence ends), {far} moved more than 1.5 s")


if __name__ == "__main__":
    report(sys.argv[1] if len(sys.argv) > 1 else None)
