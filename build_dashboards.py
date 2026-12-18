#!/usr/bin/env python3
"""Build local HTML review pages, one per sequence, plus an index with the running cut tally.

Usage: python3 build_dashboards.py          (reads the live .prproj first)
Inputs:  exports/dashboards/data/<n>.json   turns + suggestions, written by hand per sequence
         exports/prproj/baseline durations (2026-11-24 11-39).json
Outputs: exports/dashboards/<title>.html and exports/dashboards/index.html
"""
import glob, html, json, os, re
import read_prproj, speakers, dupes, pass2

OUT = "exports/dashboards"
BASE = "exports/prproj/baseline durations (2026-11-24 11-39).json"
SECTION = re.compile(r"^(\d)\.(\d+)|^s22")


def F(s, h=False):
    s = int(round(abs(s)))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if h or s >= 3600 else f"{s // 60}:{s % 60:02d}"


def order(k):
    m = re.match(r"^(\d)\.(\d+)(?:\.(\d+))?", k)
    return (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)) if m else (2, 15, 5)


CSS = """
:root{--paper:#f4efe4;--ink:#3a3a38;--muted:#77736b;--cut:#b5475a;--don:#5b6fc9;--tom:#8a62a8;--friend:#d18aa8;--host:#3f8f6b;--other:#8a857b;--rule:#a59f93}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);font:18px/1.55 Georgia,"Times New Roman",Times,serif;padding:24px 24px 80px}
.wrap{max-width:1100px;margin:0 auto}
a{color:var(--ink)}
h1{font-size:34px;font-weight:normal;margin:0 0 6px}
h2{font-size:22px;font-weight:normal;margin:0}
p{margin:0 0 6px}
.nav{margin-bottom:14px} .nav a{margin-right:22px}
.small{font-size:15px;color:var(--muted)}
header.top{border-bottom:1px solid var(--rule);padding-bottom:12px;margin-bottom:0}
.strip{position:sticky;top:0;background:var(--paper);border-bottom:1px solid var(--rule);padding:12px 0 6px;z-index:5}
.bar{position:relative;height:34px;display:flex;border:1px solid var(--rule)}
.seg{height:100%;border-right:1px solid var(--rule)} .seg:last-child{border-right:0} .seg.alt{background:#e4dccb} .seg.black{background:#3a3a38}
.over{position:absolute;top:0;bottom:0;background:var(--cut);opacity:.6}
.over.done{background:var(--muted);opacity:.55}
.GONE .x{text-decoration:line-through;color:var(--muted)} .GONE{border-left-color:transparent}
.nums,.ticks{position:relative;height:20px;font-size:14px}
.nums a{position:absolute;color:var(--cut);transform:translateX(-50%)}
.ticks{color:var(--muted)} .ticks i{position:absolute;font-style:normal;transform:translateX(-50%)} .ticks i:first-child{transform:none}
section{margin-top:34px;scroll-margin-top:120px}
section>.hd{border-bottom:1px solid var(--rule);padding-bottom:6px;margin-bottom:12px}
.turn{display:grid;grid-template-columns:50px 104px minmax(0,62ch) minmax(0,230px);gap:12px;padding:3px 0 3px 12px;border-left:5px solid transparent}
.turn.new{margin-top:12px}
.turn .src{color:var(--muted);font-size:13px;padding-top:6px;overflow-wrap:anywhere;text-decoration:none}
.turn .t{color:var(--muted);font-size:15px;padding-top:4px}
.turn .w{font-size:16px;padding-top:3px}
.DON{border-left-color:var(--don)} .TOM{border-left-color:var(--tom)} .FRIEND{border-left-color:var(--friend)} .HOST{border-left-color:var(--host)} .OTH{border-left-color:var(--other)} .UNK{border-left-color:#c9c2b2}
.DON .w{color:var(--don)} .TOM .w{color:var(--tom)} .FRIEND .w{color:#b0607f} .HOST .w{color:var(--host)} .OTH .w,.UNK .w{color:var(--muted)}
.sug .turn .x{text-decoration:line-through;text-decoration-thickness:1px;text-decoration-color:rgba(181,71,90,.45)}
.turn.GONE{border-left-color:transparent} .turn.GONE .x{font-size:15px} .turn.GONE .w{color:var(--muted)}
.jump{font-size:14px;color:var(--muted);padding:2px 0 2px 191px}
.sug{outline:2px solid rgba(181,71,90,.4);outline-offset:6px;margin:22px 6px;scroll-margin-top:130px;background:rgba(181,71,90,.06);box-shadow:0 0 0 6px rgba(181,71,90,.06)}
.sug .say{color:var(--cut);margin-bottom:4px}
.sug .why{max-width:70ch;margin-bottom:8px}
.keep{font-size:15px;color:var(--muted);margin:14px 0 2px 17px;max-width:74ch} .keep b{font-weight:normal;color:var(--ink)} .keep.weak{color:var(--cut)} .keep.weak b{color:var(--cut)}
.rep{font-size:15px;color:var(--cut);margin:2px 0 0}
.note{max-width:74ch;margin-top:22px} .note p{margin:0 0 10px} .note ul{margin:0 0 10px;padding-left:22px} .note li{margin:0 0 4px}
.key{margin-top:8px} .key span{border-left:5px solid;padding-left:6px;margin-right:16px;white-space:nowrap}
table{border-collapse:collapse;width:100%;margin-top:18px}
table.tally{width:auto;margin:10px 0 12px} table.tally td,table.tally th{padding-right:22px}
th,td{padding:5px 10px;text-align:right;border-bottom:1px solid var(--rule);font-weight:normal} th:first-child,td:first-child{text-align:left;padding-left:0}
th{color:var(--muted);font-size:15px} tr.tot td{border-top:2px solid var(--ink);border-bottom:0}
@media (max-width:600px){body{padding:16px 16px 60px}.turn{grid-template-columns:40px 64px minmax(0,1fr);gap:6px}.turn .src{grid-column:3}.jump{padding-left:0}}
"""


def S(t):
    p = [float(x) for x in str(t).split(":")]
    return p[0] * 60 + p[1] if len(p) == 2 else p[0] * 3600 + p[1] * 60 + p[2]


JUNK = re.compile("pronunciation guide|how to pronounce|thanks? for watching|subscribe|suscr[ií]bete|subt[ií]tulos|amara.org|subtitles by|[\u0400-\u04ff\u0590-\u06ff\u0900-\u0dff\u2e80-\uffef]", re.I)
WORDS = {}
WORDS2 = {}     # the word-by-word transcript from the source sound (words.py), used where it exists
BASEFULL = {}
DUPES = {}


def load_words():
    import csv
    if os.path.exists("exports/timeline/pass2 words.json"):
        WORDS2.update(json.load(open("exports/timeline/pass2 words.json")))
    for r in csv.DictReader(open(pass2.TSV), delimiter="\t", quoting=csv.QUOTE_NONE):
        if r["in_section"]:
            WORDS.setdefault(r["section"], []).append((S(r["in_section"]), r["text"].strip(), r["in_section"]))


_WARP = {}


def warp(sec):
    """Suggestion times were written against the older transcript, whose line times can be seconds off the real words.
    Returns a function from one of those times to the time of the same word in the word-by-word transcript."""
    if sec in _WARP:
        return _WARP[sec]
    import bisect, difflib
    cache, src = "exports/timeline/pass2 warp.json", "exports/timeline/pass2 words.json"
    store = json.load(open(cache)) if os.path.exists(cache) and os.path.getmtime(cache) >= os.path.getmtime(src) else {}
    if sec not in store:
        norm = lambda w: re.sub(r"[^a-z0-9áéíóúñ]", "", w.lower())
        lines = WORDS.get(sec, [])
        old = []
        for n, (t, text, raw) in enumerate(lines):
            ws = text.split()
            nxt = lines[n + 1][0] if n + 1 < len(lines) else t + 4
            for j, w in enumerate(ws):
                old.append((t + max(0.0, min(nxt - t, 6)) * j / max(1, len(ws)), norm(w)))
        new = [(t, norm(w)) for t, e, w in WORDS2.get(sec, [])]
        sm = difflib.SequenceMatcher(None, [w for _, w in old], [w for _, w in new], autojunk=False)
        pairs = [[round(old[m.a + k][0], 2), new[m.b + k][0]] for m in sm.get_matching_blocks() for k in range(m.size) if abs(old[m.a + k][0] - new[m.b + k][0]) < 12]
        store[sec] = {"old": [round(t, 2) for t, _ in old], "pairs": pairs}
        json.dump(store, open(cache, "w"))
    old_t, pairs = store[sec]["old"], store[sec]["pairs"]
    pt = [a for a, _ in pairs]

    def f(T):
        i = bisect.bisect_left(old_t, T - 0.01)          # the first older word at or after T
        if i >= len(old_t) or (i == 0 and old_t[0] - T > 1):   # after the last word, or before the first: nothing to follow
            return T
        j = bisect.bisect_left(pt, old_t[i] - 0.001)     # the first of those that was found in the new transcript
        if j >= len(pairs) or pairs[j][0] - old_t[i] > 4 or abs(pairs[j][1] - T) > 10:
            return T
        return pairs[j][1] if pairs[j][0] - old_t[i] < 0.02 else max(T, pairs[j][1] - (pairs[j][0] - old_t[i]))
    _WARP[sec] = f
    return f


def placed(d, v1):
    """Sentences, and every suggestion and keep edge moved to sit between sentences.
    A suggestion may pin an edge to words: "from_at" = the first words that are cut, "to_at" = the first words kept
    after the cut. Returns (units, runs, sugs', keeps', tags, moves, [words that were not found])."""
    import sentences
    keeps = sorted(d.get("keeps", []), key=lambda k: S(k["from"]))
    T = warp(d["sequence"]) if d["sequence"] in WORDS2 and not d.get("no_words") and not d.get("exact_times") else (lambda t: t)
    pins = [(k, e, T(S(v[e])), v[e + "_at"]) for k, v in d["sugs"].items() for e in ("from", "to") if v.get(e + "_at")]
    us, runs, where = sentence_units(d, v1, [(t, w) for _, _, t, w in pins])
    fixed = {t: us[where[i]]["start"] for i, (_, _, t, _) in enumerate(pins) if where[i] is not None}
    fixed_idx = {t: where[i] for i, (_, _, t, _) in enumerate(pins) if where[i] is not None}
    missing = [f"#{k} {e}: {w}" for i, (k, e, _, w) in enumerate(pins) if where[i] is None]
    s2, k2, tags, moves = sentences.assign(us, {k: (T(S(v["from"])), T(S(v["to"]))) for k, v in d["sugs"].items()}, [(T(S(k["from"])), T(S(k["to"]))) for k in keeps], fixed, fixed_idx)
    return us, runs, s2, k2, tags, moves, missing


def sentence_units(d, v1, breaks=()):
    """The sequence's transcript as whole sentences: (units, runs, unit index of each break). v1 = the clips at the render."""
    import sentences
    runs, prev = [], None
    for c in v1:
        if runs and runs[-1]["name"] == c["name"]:
            runs[-1]["end"] = c["end"]
            if abs(c["src_in"] - prev["src_out"]) >= 0.5 or c["start"] - prev["end"] >= 0.5:
                runs[-1]["cuts"].append(c["start"])      # a razor cut with nothing removed is not a break in the speech
        else:
            runs.append({"name": c["name"], "start": c["start"], "end": c["end"], "cuts": []})
        prev = c
    lines = WORDS.get(d["sequence"], [])
    spk = speakers.load(d["sequence"])
    if d["sequence"] in WORDS2 and not d.get("no_words"):
        # the word-by-word transcript: sentences run on across speakers' labels, and each takes the label most of it has
        import bisect
        old_t = [x[0] for x in lines]
        def label(t):
            i = bisect.bisect_right(old_t, t + 0.6) - 1
            return spk.get((lines[i][2], lines[i][1]), "") if i >= 0 else ""
        def where(t):
            ri = max([i for i, r in enumerate(runs) if r["start"] <= t + 0.05] or [0])
            return ri, (sum(1 for x in runs[ri]["cuts"] if x <= t + 0.05) if runs else 0)
        # words the older transcript heard nothing near are music or silence that the machine filled in
        near = lambda t: (lambda i: (i < len(old_t) and old_t[i] - t <= 8) or (i > 0 and t - old_t[i - 1] <= 14))(bisect.bisect_left(old_t, t))
        kept = [(t, w, where(t), label(t)) for t, e, w in WORDS2[d["sequence"]] if near(t)]
        us, wh = sentences.units(kept, lambda n: kept[n][2], breaks)
        junk = [i for i, u in enumerate(us) if JUNK.search(u["text"])]
        if junk:
            us = [u for i, u in enumerate(us) if i not in junk]
            wh = [None if x is None or x in junk else x - sum(1 for j in junk if j < x) for x in wh]
        for u in us:
            u["ri"], u["seg"] = kept[u["n0"]][2]
            votes = {}
            for x in kept[u["n0"]:u["n1"] + 1]:
                votes[x[3]] = votes.get(x[3], 0) + len(x[1])
            u["who"] = max(votes, key=votes.get)
        return us, runs, wh
    kept = []
    for n, (t, text, raw) in enumerate(lines):
        if len(text) > 8 and any(x[1] == text and t - x[0] < 25 for x in lines[max(0, n - 6):n]):
            continue  # the same source line filed twice
        if not text.strip(" .") or d.get("no_words") or any(ord(ch) > 0x2000 and not 0x2010 <= ord(ch) <= 0x2027 for ch in text):
            continue  # music-only sequences and wrong-script hallucinations
        nxt = lines[n + 1][0] if n + 1 < len(lines) else t + 3
        m = (t + min(nxt, t + 5)) / 2
        ri = max([i for i, r in enumerate(runs) if r["start"] <= m] or [0])
        seg = sum(1 for x in runs[ri]["cuts"] if x <= m) if runs else 0
        kept.append((t, text, (ri, seg, spk.get((raw, text), ""))))
    us, where = sentences.units(kept, lambda n: kept[n][2], breaks)
    for u in us:
        u["ri"], u["seg"], u["who"] = kept[u["n0"]][2]
    return us, runs, where


def auto(d, v1, gone=()):
    """Build cards and turns from the render transcript when a data file gives only suggestions (with from/to).
    v1 = the clips as they were when the render was made. gone = ranges cut since then.
    The unit is a whole sentence, and every edge of a suggestion or a keep is moved to the nearest sentence end."""
    d = dict(d)
    us, runs, s2, k2, tags, _, missing = placed(d, v1)
    for x in missing:
        print("WORDS NOT FOUND", d["sequence"], x)
    keeps = sorted(d.get("keeps", []), key=lambda k: S(k["from"]))
    # times quoted inside a reason were read off the older transcript: move them to where those words are now
    T = warp(d["sequence"]) if d["sequence"] in WORDS2 and not d.get("no_words") and not d.get("exact_times") else (lambda t: t)
    # a time written as ~0:44 belongs to another sequence: it is left as it is and the mark is removed
    retime = lambda x: re.sub(r"~(?=\d)", "~" if d.get("current") else "", re.sub(r"(?<![\d:.~])(\d{1,2}:\d\d)(?![\d:])", lambda m: F(T(S(m.group(1)))), x))
    # "on_sound": the edges were placed on pauses in the sound (edge_check.py, level print); they are not moved onto word times
    edge = lambda k, v, i: S(v["from" if i == 0 else "to"]) if v.get("on_sound") else s2[k][i]
    d["sugs"] = {k: dict(v, **{"from": f"0:{edge(k, v, 0):.2f}", "to": f"0:{edge(k, v, 1):.2f}", "why": retime(v["why"])}) for k, v in d["sugs"].items()}
    d["keeps"] = [dict(k, **{"from": F(k2[i][0]), "to": F(k2[i][1]), "why": retime(k["why"])}) for i, k in enumerate(keeps)]
    cards, turns, cur = {}, [], None
    for u, (sid, kid) in zip(us, tags):
        m = (u["start"] + u["end"]) / 2
        out = any(x <= m < y for x, y in gone)
        key = (u["ri"], sid, kid, u["seg"], out, u["who"])
        if cur and cur["key"] == key and len(cur["row"][2]) < 420:
            cur["row"][2] += " " + u["text"]
            continue
        k = f"c{u['ri']}"
        cards[k] = os.path.splitext(runs[u["ri"]]["name"])[0] if runs else d["title"]
        row = [f"0:{u['start']:.2f}", u["who"], u["text"], k, sid, out, kid]
        cur = {"key": key, "row": row}
        turns.append(row)
    d["cards"], d["turns"] = cards, turns
    return d


def to_current(d, was, live):
    """Turn a page laid out on the sequence as it was into one laid out on the sequence as it is in the project now:
    every time goes old sequence -> source clip time -> where that source moment sits now. Rows and cuts he has taken drop out.
    was / live = the speech clips then and now. Times in reasons are moved too; in notes only those written @m:ss."""
    def old_src(t):
        for c in was:
            if c["start"] - 0.02 <= t < c["end"]:
                return c["path"], c["src_in"] + t - c["start"]
    def cur(t):
        x = old_src(t)
        if not x:
            return None
        hits = [c["start"] + x[1] - c["src_in"] for c in live if c["path"] == x[0] and c["src_in"] - 0.03 <= x[1] < c["src_in"] + c["end"] - c["start"] - 0.02]
        return min(hits, key=lambda h: abs(h - t)) if hits else None
    end = max(c["end"] for c in was)
    def first(a, b):          # first moment of old [a, b) still in the sequence, in time now
        t = a
        while t < b:
            if cur(t) is not None:
                return cur(t)
            t += 0.1
    def last(a, b):           # end of the last moment of old [a, b) still in the sequence
        t = b - 0.05
        while t >= a:
            if cur(t) is not None:
                return cur(t) + 0.05
            t -= 0.1
    def moved(m):
        t = S(m.group(1))
        c = first(t, min(end, t + 600))
        return F(c) if c is not None else m.group(1)
    why = lambda x: re.sub(r"~(?=\d)", "", re.sub(r"(?<![\d:.~@])(\d{1,2}:\d\d(?:\.\d+)?)(?![\d:])", moved, x))   # ~m:ss is another section's time: left alone
    at = lambda x: re.sub(r"~(?=\d)", "", re.sub(r"@(\d{1,2}:\d\d(?:\.\d+)?)", moved, x))
    d = dict(d)
    sugs, taken = {}, []
    for k, v in d["sugs"].items():
        a, b = S(v["from"]), S(v["to"])
        x, y = first(a, b), last(a, b)
        if x is None or y is None or y - x < max(1.0, 0.25 * (b - a)):      # gone, or only a sliver of it is left
            taken.append(k)
            continue
        sugs[k] = dict(v, **{"from": f"0:{x:.2f}", "to": f"0:{y:.2f}", "why": why(v["why"])})
    keeps = []
    for v in d.get("keeps", []):
        a, b = S(v["from"]), S(v["to"])
        x, y = first(a, b), last(a, b)
        # rows point at keeps by position, so one whose material is gone stays in the list (no row shows it)
        keeps.append(dict(v, **{"from": F(x), "to": F(y), "why": why(v["why"])}) if x is not None and y is not None else v)
    rows = []
    T = d["turns"]
    for i, r in enumerate(T):
        if len(r) > 5 and r[5]:
            continue
        nxt = S(T[i + 1][0]) if i + 1 < len(T) else end
        x = first(S(r[0]), max(nxt, S(r[0]) + 0.2))
        if x is None:
            continue
        sid = r[4] if str(r[4]) in sugs else ""
        rows.append([x, r[1], r[2], None, sid, False] + list(r[6:7]))
    rows.sort(key=lambda r: r[0])
    cards, n, lastname = {}, -1, None
    for r in rows:
        c = max([c for c in live if c["start"] <= r[0] + 0.05] or live[:1], key=lambda c: c["start"])
        if c["name"] != lastname:
            n, lastname = n + 1, c["name"]
            cards[f"c{n}"] = os.path.splitext(c["name"])[0]
        r[3] = f"c{n}"
        r[0] = f"0:{r[0]:.2f}"
    def notes(x):
        return [notes(i) for i in x] if isinstance(x, list) else at(x)
    d["sugs"], d["keeps"], d["turns"], d["cards"], d["taken"] = sugs, keeps, rows, cards, taken
    d["note"] = notes(d.get("note_now", d.get("note", [])))
    return d


def page(d, seqs, base, tally_html):
    e = html.escape
    seq = seqs[d["sequence"]]
    L = seq["duration_s"]
    v1 = read_prproj.speech(seq["clips"])
    gone, now = [], L
    if "turns" not in d:
        # words come from the render, so lay the page out on the sequence as it was then and mark what has been cut since
        import prproj_diff
        was = BASEFULL[d["sequence"]]
        gone = [(a, b) for a, b, _, _ in prproj_diff.pieces(was["clips"], seq["clips"])]
        v1 = read_prproj.speech(was["clips"])
        L = was["duration_s"]
    pct = lambda s: f"{s / L * 100:.3f}%"
    if "turns" not in d:
        d = auto(d, v1, gone)
        if d.get("current"):
            # times as the sequence stands in the project now, not as it was when the page was written
            d = to_current(d, v1, read_prproj.speech(seq["clips"]))
            v1, gone = read_prproj.speech(seq["clips"]), []
            nest, L = seq["duration_s"], max([c["end"] for c in v1] or [seq["duration_s"]])   # the master's nest can be longer or shorter than the sequence
            stamp = __import__("time").strftime("%H:%M on %b %d", __import__("time").localtime(os.path.getmtime(read_prproj.DEFAULT)))
            head = f"All times on this page are your sequence as saved at {stamp}." if stamp else "All times on this page are your sequence as last saved."
            if d["taken"]:
                head += " Cuts no longer listed because that material is out: " + ", ".join(d["taken"]) + "."
            open_s = sum(S(v["to"]) - S(v["from"]) for v in d["sugs"].values())
            head += f" The sequence runs {F(L)}; the cuts listed come to {F(open_s)}, which would leave about {F(L - open_s)}."
            if abs(nest - L) > 1.0:
                head += f" In the master this nest runs {F(nest)}: {F(abs(nest - L))} " + ("past the sequence's last clip, so the film has that much empty picture after it until the nest is trimmed." if nest > L else "short of the sequence's end, so the end of the sequence is not in the film.")
            d["note"] = [head] + list(d["note"])
            os.makedirs(f"{OUT}/now-rows", exist_ok=True)       # for validate_now.py
            json.dump({"sequence": seq.get("name") or d["sequence"], "rows": [[S(r[0]), r[1], r[2]] for r in d["turns"]], "sugs": {k: [S(v["from"]), S(v["to"])] for k, v in d["sugs"].items()}}, open(f'{OUT}/now-rows/{d["title"]}.json', "w"), ensure_ascii=False)
    turns = [dict(i=i, t=S(r[0]), who=r[1], text=r[2], k=r[3], sug=str(r[4]) if len(r) > 4 else "", gone=len(r) > 5 and r[5], keep=r[6] if len(r) > 6 else None) for i, r in enumerate(d["turns"])]

    def span(sid):
        if "from" in d["sugs"][sid]:
            return S(d["sugs"][sid]["from"]), S(d["sugs"][sid]["to"])
        ts = [t for t in turns if t["sug"] == sid]
        nx = turns[ts[-1]["i"] + 1]["t"] if ts[-1]["i"] + 1 < len(turns) else L
        return ts[0]["t"], nx

    bar, pos, alt, last = [], 0.0, False, None
    for c in v1:
        if c["start"] - pos > 0.5:
            bar.append(f'<span class="seg black" style="width:{pct(c["start"] - pos)}" title="black, {F(pos)} to {F(c["start"])}"></span>')
        if c["name"] != last:
            alt, last = not alt, c["name"]
        bar.append(f'<span class="seg{" alt" if alt else ""}" style="width:{pct(c["end"] - c["start"])}" title="{e(c["name"])}, {F(c["start"])} to {F(c["end"])}"></span>')
        pos = c["end"]
    for a, b in gone:
        bar.append(f'<span class="over done" style="left:{pct(a)};width:{pct(b - a)}"></span>')
    nums, total = [], 0.0
    for sid in d["sugs"]:
        a, b = span(sid)
        total += b - a
        bar.append(f'<span class="over" style="left:{pct(a)};width:{pct(b - a)}"></span>')
        nums.append(f'<a href="#s{sid}" style="left:{pct((a + b) / 2)}">{sid}</a>')
    step = 30 if L < 300 else 60 if L < 900 else 120 if L < 1800 else 300
    ticks = "".join(f'<i style="left:{pct(m)}">{F(m)}</i>' for m in range(0, int(L) + 1, step))

    def jump(prev, t):
        if prev is None:
            return ""
        for n, c in enumerate(v1[1:], 1):
            b4 = v1[n - 1]
            if prev["t"] + 0.5 < c["start"] <= t["t"] + 1.5 and b4["name"] == c["name"]:
                skip = c["src_in"] - b4["src_out"]
                if abs(skip) >= 1:
                    return f'<div class="jump">The source {"skips ahead" if skip > 0 else "jumps back"} {F(skip)} here.</div>'
        return ""

    names = {"?": "Don or Tom", "??": "Don or Tom", "DON": "Don", "TOM": "Tom", "FRIEND": "Friend", "HOST": "Host", "": ""}
    names.update(d.get("names", {}))
    said = lambda w: names.get(w, w.title() if w.isupper() else w)

    def src(x):
        c = next((c for c in v1 if c["start"] - 0.5 <= x < c["end"]), None)
        return f'{os.path.splitext(c["name"])[0]} {F(c["src_in"] + max(0, x - c["start"]))}' if c else ""

    def turn(t, prev):
        w = t["who"]
        cls = w if w in ("DON", "TOM", "FRIEND", "HOST") else "UNK" if w in ("?", "??", "") else "OTH"
        new = prev is None or prev["who"] != w
        return f'<div class="turn {cls}{" GONE" if t["gone"] else ""}{" new" if new else ""}"><span class="t">{F(t["t"])}</span><span class="w">{e(said(w)) if new else ""}</span><div class="x">{e(t["text"])}</div><span class="src">{e(src(t["t"]))}</span></div>'

    keeps = sorted(d.get("keeps", []), key=lambda k: S(k["from"]))
    shown_keep = [None]
    reps = DUPES.get(d["sequence"], [])
    short = lambda n: "earlier in this sequence" if n == d["sequence"] else n.split(" ")[0]

    def repline(a, b):
        out = []
        for r in reps:
            x, y = max(a, r["from"]), min(b, r["to"])
            if y - x < 2:
                continue
            where = (("earlier here" if r["earlier"] else "later here") if r["other"] == d["sequence"] else r["other"].split(" ")[0])
            sh = x - r["from"]
            out.append(f'<p class="rep">Repeat. {F(x)} to {F(y)} is the same footage as {e(where)} at {F(r["other_from"] + sh)} to {F(r["other_from"] + sh + y - x)}.{"" if r["still"] else " That copy is already cut."}</p>')
        return "".join(out)

    cards = []
    for k, title in d["cards"].items():
        ts = [t for t in turns if t["k"] == k]
        a = ts[0]["t"]
        b = turns[ts[-1]["i"] + 1]["t"] if ts[-1]["i"] + 1 < len(turns) else L
        paths = []
        for c in v1:
            p = os.path.splitext(c["path"])[0] or c["name"]
            if c["end"] > a + 0.5 and c["start"] < b - 0.5 and p not in paths:
                paths.append(p)
        body, prev, open_sug = [], None, ""
        for t in ts:
            j = jump(prev, t)
            due = []
            if t["keep"] is None:
                while keeps and not t["sug"] and t["t"] >= S(keeps[0]["from"]) - 1:
                    kp = keeps.pop(0)
                    if t["t"] < S(kp["to"]):
                        due.append(kp)
            elif t["keep"] >= 0 and t["keep"] != shown_keep[0]:
                shown_keep[0] = t["keep"]
                due.append(d["keeps"][t["keep"]])
            for kp in due:
                if open_sug:
                    body.append("</div>")
                    open_sug = ""
                weak = kp.get("verdict") == "weak"
                ka, kb = S(kp["from"]), S(kp["to"])
                dup = next((r for r in reps if r["earlier"] and r["still"] and min(kb, r["to"]) - max(ka, r["from"]) >= 0.5 * (kb - ka)), None)
                if dup:
                    weak = True
                    kp = dict(kp, why=f'This is the same footage as {short(dup["other"])} at {F(dup["other_from"])} to {F(dup["other_to"])}. ' + kp["why"])
                body.append(f'<p class="keep{" weak" if weak else ""}"><b>{"Kept, but the reason is weak" if weak else "Kept"}, {e(kp["from"])} to {e(kp["to"])}. {e(kp["job"])}.</b> {e(kp["why"])}</p>')
            if t["sug"] != open_sug:
                if open_sug:
                    body.append("</div>")
                body.append(j)
                j = ""
                if t["sug"]:
                    s = d["sugs"][t["sug"]]
                    sa, sb = span(t["sug"])
                    body.append(f'<div class="sug" id="s{t["sug"]}"><p class="say">{t["sug"]}. {e(s["title"])}. {e(s["level"])}, {F(sa)} to {F(sb)}, {int(round(sb - sa))} seconds.</p><p class="why">{e(s["why"])}</p>')
                open_sug = t["sug"]
            body.append(j + turn(t, prev))
            prev = t
        if open_sug:
            body.append("</div>")
        cards.append(f'<section><div class="hd"><h2>{e(title)}</h2><p class="small">{F(a)} to {F(b)}, {int(round(b - a))} seconds. {"<br>".join(e(p) for p in paths)}</p>{repline(a, b)}</div>{"".join(body)}</section>')

    b0 = base.get(d["sequence"], L)
    now = seq["duration_s"]
    here = {t["who"] for t in turns}
    key = "".join(f'<span style="border-color:var(--{c})">{n}</span>' for c, n, w in (("don", "Don", "DON"), ("tom", "Tom", "TOM"), ("host", "Host", "HOST"), ("friend", "Friend", "FRIEND")) if w in here)
    if here - {"DON", "TOM", "HOST", "FRIEND", "?", "??", ""}:
        key += '<span style="border-color:var(--other)">Someone else</span>'
    if here & {"?", "??"}:
        key += '<span style="border-color:#c9c2b2">Don or Tom, not told apart</span>'
    note = ""
    if d.get("note"):
        note = '<section class="note">' + "".join("<ul>" + "".join(f"<li>{e(i)}</li>" for i in x) + "</ul>" if isinstance(x, list) else f"<p>{e(x)}</p>" for x in d["note"]) + "</section>"
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(d["title"])}</title><style>{CSS}</style></head><body><div class="wrap">
<p class="nav">{d.get("nav", "")}</p>
<header class="top"><h1>{e(d["title"])}</h1>
{tally_html}</header>
<div class="strip"><div class="bar">{"".join(bar)}</div><div class="nums">{"".join(nums)}</div><div class="ticks">{ticks}</div></div>
<p class="small key">{key}</p>
{note}
{"".join(cards)}
<section><p class="small">Times are inside the sequence. Clips and lengths are read from the Premiere project as last saved. The words come from a machine transcript of the source sound.</p></section>
</div></body></html>"""


def main():
    live = read_prproj.read()
    load_words()
    global BASEFULL, DUPES
    snap = json.load(open(pass2.SNAP))
    snap = {k: v for k, v in snap.items() if not k.startswith("_")}
    uncut = json.load(open("exports/prproj/uncut film.json"))
    os.makedirs("exports/prproj", exist_ok=True)
    json.dump(live, open("exports/prproj/sequences.json", "w"), indent=1)
    film = pass2.film(live)
    byuid = {v["uid"]: k for k, v in film.items()}
    # every section as it stood at the start of pass 2, matched to the live project by id so renames do not matter
    seqs = {}
    for k, v in snap.items():
        n = byuid.get(v["uid"])
        seqs[k] = {"duration_s": film[n]["used_s"], "clips": film[n]["clips"], "name": n} if n else {"duration_s": 0.0, "clips": [], "name": None}
    BASEFULL = snap
    base = {k: v["used_s"] for k, v in snap.items()}
    DUPES = dupes.find(snap, seqs)
    added = [k for k in film if film[k]["uid"] not in {v["uid"] for v in snap.values()}]
    pages = {}
    for f in glob.glob(f"{OUT}/data/*.json"):
        d = json.load(open(f))
        if d["sequence"] in snap:
            pages[d["sequence"]] = d
    rows, tu, tb, tn = [], sum(uncut.values()), 0.0, 0.0
    for k in snap:
        b, n = base[k], seqs[k]["duration_s"]
        tb += b
        tn += n
        diff = b - n
        cell = f'<td>−{F(diff)}</td>' if diff > 0.5 else f'<td>+{F(diff)}</td>' if diff < -0.5 else "<td></td>"
        name = html.escape(seqs[k]["name"] or k)
        if k in pages:
            name = f'<a href="{html.escape(pages[k]["title"])}.html">{name}</a>'
        u = uncut.get(k)
        rows.append(f'<tr><td>{name}</td><td>{F(u) if u else ""}</td><td>{F(b)}</td><td>{F(n) if seqs[k]["name"] else "out of the film"}</td>{cell}</tr>')
    for k in added:
        tn += film[k]["used_s"]
        rows.append(f'<tr><td>{html.escape(k)}</td><td></td><td></td><td>{F(film[k]["used_s"])}</td><td>new</td></tr>')
    pc = lambda a, b: f"{(a - b) / a * 100:.0f}%" if a else ""
    tally = (f'<table class="tally"><tr><th></th><th>Length</th><th>Cut</th><th></th></tr>'
             f'<tr><td>Uncut</td><td>{F(tu, 1)}</td><td></td><td></td></tr>'
             f'<tr><td>After pass 1</td><td>{F(tb, 1)}</td><td>{F(tu - tb, 1)}</td><td>{pc(tu, tb)}</td></tr>'
             f'<tr class="tot"><td>Now, in pass 2</td><td>{F(tn, 1)}</td><td>{F(tb - tn, 1)}</td><td>{pc(tb, tn)}</td></tr></table>')
    names = list(snap)
    ordered = [k for k in snap if k in pages]
    for i, k in enumerate(ordered):
        d = pages[k]
        link = lambda j, word: f'<a href="{html.escape(pages[ordered[j]]["title"])}.html">{word}, {html.escape(pages[ordered[j]]["title"])}</a>'
        d["nav"] = '<a href="index.html">All sequences</a>' + (link(i - 1, "Previous") if i else "") + (link(i + 1, "Next") if i + 1 < len(ordered) else "")
        open(f'{OUT}/{d["title"]}.html', "w").write(page(d, seqs, base, tally))
    rows.append(f'<tr class="tot"><td>All sequences</td><td>{F(tu, 1)}</td><td>{F(tb, 1)}</td><td>{F(tn, 1)}</td><td>−{F(tb - tn, 1)}</td></tr>')
    two = '<p><a href="Two-Hour Cut.html">Two-hour cut, an exercise</a>' + ('<a href="Cut Report - Two-Hour Cut.html" style="margin-left:22px">Rendered, with every cut playable</a>' if os.path.exists(f"{OUT}/Cut Report - Two-Hour Cut.html") else "") + "</p>" if os.path.exists(f"{OUT}/Two-Hour Cut.html") else ""
    two = ('<p><a href="Outline - after 2.4.html">Outline: what follows 2.4 (Dec 13)</a><a href="2.6 Jersey - proposed order.html" style="margin-left:22px">2.6 Jersey, proposed order</a><a href="2.6 Jersey - picks.html" style="margin-left:22px">2.6 Jersey with Host</a><a href="Outline - part 2 after 2.7.html" style="margin-left:22px">Part 2 after 2.7</a><a href="Part 2 after 2.7 - crescendo.html" style="margin-left:22px">Part 2 after 2.7, your cut with the crescendo</a><a href="Part 2 after 2.7 - bench.html" style="margin-left:22px">Part 2 after 2.7, weave bench</a></p>' if os.path.exists(f"{OUT}/Outline - after 2.4.html") else "") + two
    open(f"{OUT}/index.html", "w").write(f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Text Edit Uncut, pass 2</title><style>{CSS}</style></head><body><div class="wrap">
<header class="top"><h1>Text Edit Uncut, pass 2</h1>{tally}<p class="small">Lengths are what the master timeline shows of each sequence, read from the Premiere project as last saved. Pass 2 starts from the project as saved on Nov 26 2026. <a href="../dashboards-pass1 (2026-11-26)/index.html">The pass 1 pages are here.</a></p>{two}</header>
<table><tr><th>Sequence</th><th>Uncut</th><th>After pass 1</th><th>Now</th><th>Change</th></tr>{"".join(rows)}</table>
<section><div class="hd"><h2>Footage used more than once</h2><p class="small">Read from the project, not from the words. Each row is a second or later use. {F(sum(r["to"] - r["from"] for k in DUPES for r in DUPES[k] if r["earlier"]), 1)} in all.</p></div>
<table><tr><th>Where</th><th>Time</th><th>Same footage as</th><th>Time</th><th></th></tr>{"".join(f'<tr><td>{html.escape(k.split(" ")[0])}, {html.escape(r["clip"][:44])}</td><td>{F(r["from"])} to {F(r["to"])}</td><td>{html.escape(r["other"].split(" ")[0])}</td><td>{F(r["other_from"])} to {F(r["other_to"])}</td><td>{"" if r["still"] else "that copy is cut"}</td></tr>' for k in sorted(DUPES, key=order) for r in DUPES[k] if r["earlier"])}</table></section></div></body></html>""")
    print(f"{len(pages)} page(s), {len(names)} sequences, film {F(tn, 1)}, cut in pass 2 {F(tb - tn, 1)}")


if __name__ == "__main__":
    main()
