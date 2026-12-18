"""Where the film stands at the last save: sections changed since pass 2 start, nests longer than their sequence, empty stretches,
disabled clips, film length. Print the save time with every whole-film result."""
from . import core


def empties(clips, upto):
    out, t = [], 0.0
    for c in sorted(clips, key=lambda c: c["start"]):
        if c["start"] >= upto:
            break
        if c["start"] - t >= 1.0:
            out.append((t, c["start"]))
        t = max(t, c["end"])
    return out


def report(parts=("3.", "4."), every=False):
    seqs, film, sn = core.project(), core.film(), core.snap()
    print(f"project saved {core.saved()}")
    tot = 0.0
    for n, v in film.items():
        if n.startswith("_") or n not in seqs:
            continue
        used = v["used_s"]
        tot += used
        if not every and not n.startswith(tuple(parts)):
            continue
        q = seqs[n]
        o = core.old_name(n)
        was = sn[o]["duration_s"] if o else None
        last = max((c["end"] for c in q["clips"]), default=0.0)
        notes = []
        if used - last > 1.0:
            notes.append(f"NEST RUNS {core.F(used - last)} PAST THE LAST CLIP")
        if last - used > 1.0:
            notes.append(f"nest ends {core.F(last - used)} before the last clip")
        notes += [f"EMPTY {core.F(a)} to {core.F(b)}" for a, b in empties(q["clips"], min(used, last))]
        if q.get("off"):
            notes.append(f"{len(q['off'])} disabled clip(s)")
        same = was is not None and abs(was - q["duration_s"]) < 0.3
        if same and not notes and not every:
            continue
        print(f"{n[:50]:50s} {core.F(q['duration_s']):>8}  " + ("unchanged" if same else f"was {core.F(was) if was else '-':>8}") + ("   " + "; ".join(notes) if notes else ""))
    print(f"film {int(tot) // 3600}:{int(tot) % 3600 // 60:02d}:{int(tot) % 60:02d}   order: " + " ".join(k.split(' ')[0] for k in film if k[:2] in tuple(p[:2] for p in parts)))
