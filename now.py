#!/usr/bin/env python3
"""A section's words as it stands in the project NOW, in its current sequence time.

  python3 now.py 1.2            sentences with current times, the clip named where it changes
  python3 now.py 1.2 --clips    also list the section's clips (track, sequence time, source time)

Words come from the pass 2 word transcript (exports/timeline/pass2 words.json, in pass-2-start time): each word is
followed through the clip it sat in then to where that source moment sits now. Words whose footage is gone are
dropped. Speech clips that are in the section now but have no words (footage added since pass 2 start, or silence)
are listed at the end so they can be transcribed.
"""
import json, os, sys
import read_prproj, pass2

WORDS = "exports/timeline/pass2 words.json"
F = lambda s: f"{int(s) // 60}:{s % 60:04.1f}"


def now(prefix, live=None):
    """(name, [(time, word, clip name)], [speech clips with no words], all clips) for the section whose name starts with prefix"""
    snap = json.load(open(pass2.SNAP))
    words = json.load(open(WORDS))
    live = live or pass2.film(read_prproj.read())
    name = next((k for k in live if k.startswith(prefix + " ")), None) or next(k for k in live if k.startswith(prefix))
    uid = live[name].get("uid")                # he renames sections (the dinner went from 4.4 to 4.5): the sequence id does not change
    old_name = next((k for k, v in snap.items() if isinstance(v, dict) and uid and v.get("uid") == uid), None) \
        or (name if name in snap else next((k for k in snap if k.split(" ")[0] == name.split(" ")[0]), None))
    new = read_prproj.speech(live[name]["clips"])
    old = read_prproj.speech(snap[old_name]["clips"]) if old_name else []
    out, seen = [], set()
    for a, b, w in words.get(old_name, []):
        for c in old:
            if not (c["start"] - 0.05 <= a < c["end"]):
                continue
            src = c["src_in"] + a - c["start"]
            for n in new:
                if n["path"] == c["path"] and n["src_in"] - 0.08 <= src < n["src_out"] - 0.02:
                    t = round(n["start"] + src - n["src_in"], 2)
                    if (t, w) not in seen:
                        seen.add((t, w))
                        out.append((t, w, os.path.basename(n["path"])))
    out.sort()
    bare = [n for n in new if n["end"] - n["start"] > 1.0 and not any(n["start"] - 0.1 <= t < n["end"] for t, _, _ in out)]
    return name, out, bare, live[name]["clips"]


def sentences(ws):
    out, cur = [], []
    for t, w, c in ws:
        if cur and (t - cur[-1][0] > 2.5 or c != cur[-1][2]):
            out.append(cur); cur = []
        cur.append((t, w, c))
        if w.rstrip().endswith((".", "?", "!")):
            out.append(cur); cur = []
    if cur:
        out.append(cur)
    return out


if __name__ == "__main__":
    name, ws, bare, clips = now(sys.argv[1])
    end = max((c["end"] for c in clips), default=0)
    print(f"{name}   now ends {F(end)}")
    if "--clips" in sys.argv:
        for c in sorted(clips, key=lambda c: (c["start"], c["track"])):
            print(f'  {c["track"]:<4} {F(c["start"]):>7}-{F(c["end"]):>7}  src {F(c["src_in"]):>8}-{F(c["src_out"]):>8}  {c["path"]}')
        print()
    last = None
    for s in sentences(ws):
        if s[0][2] != last:
            last = s[0][2]
            print(f"        [{last}]")
        print(f"{F(s[0][0]):>7}  " + " ".join(w for _, w, _ in s))
    for n in bare:
        print(f'NO WORDS: {n["track"]} {F(n["start"])}-{F(n["end"])}  src {F(n["src_in"])}-{F(n["src_out"])}  {n["path"]}')
