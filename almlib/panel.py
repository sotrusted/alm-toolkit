"""The Premiere panel's side channel (Dec 18 2026): where he is, and what he sent from the timeline.

The panel writes exports/markers/live.json (open sequence, playhead) and posts notes and verdicts as
exports/inbox/<stamp>.json with page "panel" (the same inbox the review pages use, so serve --wait wakes on them too).
Verdicts: yes (he means to take it), no (leave it: settles that one cut), bad (the cut is wrong: withdraw and rethink).
"""
import glob, json, os, time
from almlib import core

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIVE = ROOT + "/exports/markers/live.json"
INBOX = ROOT + "/exports/inbox"
DONE = INBOX + "/panel-handled.txt"


def live():
    if not os.path.exists(LIVE):
        return None
    d = json.load(open(LIVE))
    d["age_s"] = round(time.time() - os.path.getmtime(LIVE))
    return d


def sent(all_=False, inbox=INBOX):
    done = set(open(inbox + "/panel-handled.txt").read().split()) if os.path.exists(inbox + "/panel-handled.txt") else set()
    out = []
    for f in sorted(glob.glob(inbox + "/2*.json")):
        try:
            d = json.load(open(f))
        except Exception:
            continue
        if d.get("page") == "panel" and (all_ or os.path.basename(f) not in done):
            d["_file"] = f
            out.append(d)
    return out


def mark_handled(items, inbox=INBOX):
    with open(inbox + "/panel-handled.txt", "a") as h:
        for d in items:
            h.write(os.path.basename(d["_file"]) + "\n")


def latest_verdicts(items):
    """last verdict per (sequence, cut): he may press Yes and then No"""
    v = {}
    for d in items:
        if d.get("kind") == "verdict":
            v[(d["sequence"].strip(), str(d["cut"]))] = d
    return v


def apply_no(items, dry=False):
    """a "no" moves that one cut to declined in the page data, as settle does for a whole section"""
    from almlib import taken
    done = []
    for (seq, cut), d in latest_verdicts(items).items():
        if d["verdict"] != "no":
            continue
        p = core.page(core.find(seq))
        data = json.load(open(p))
        if cut in data.get("sugs", {}):
            if not dry:
                data.setdefault("declined", {})[cut] = data["sugs"].pop(cut)
                json.dump(data, open(p, "w"), ensure_ascii=False, indent=1)
            done.append((seq, cut))
    return done


def wait(poll=3):
    """block until he sends something from the panel or opens another sequence"""
    seen = {d["_file"] for d in sent()}
    first = (live() or {}).get("sequence")
    while True:
        new = [d for d in sent() if d["_file"] not in seen]
        now = (live() or {}).get("sequence")
        if new or now != first:
            return new, first, now
        time.sleep(poll)


def show(all_=False, apply=False):
    l = live()
    if l:
        print(f"open: {(l.get('sequence') or '-').strip()} @ {core.F(l.get('playhead') or 0)}  ({l['age_s']} s ago)")
    else:
        print("open: the panel has not reported yet (needs the new panel loaded in Premiere)")
    items = sent(all_)
    for d in items:
        print(f"{d['id']}  {d.get('text', '')}")
    if not items:
        print("nothing new from the panel")
    if apply and items:
        for seq, cut in apply_no(items):
            print(f"declined {seq.strip()} cut {cut} (he pressed No)")
        mark_handled(items)
