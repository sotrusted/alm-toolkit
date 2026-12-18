#!/usr/bin/env python3
"""Turn the two-hour cut into an exact edit list: every piece with its source file and source times.

  python3 cut_edl.py                    the whole cut  -> exports/renders/two-hour cut.edl.json
  python3 cut_edl.py --scene "Scene"      one scene      -> exports/renders/scene.edl.json
  options: --order NAME (default order), --no-cards, --no-snap

Each pick boundary that is not already one of the editor's cuts is moved into the pause beside the first or last kept
word (cut_audio.snap). Boundaries that sit on his cuts are left exactly where he put them. Durations are whole frames.
The edit list is the single input to cut_render.py (MP4 and report page) and cut_xml.py (Premiere XML).
"""
import json, os, re, subprocess, sys
import cut_model, cut_audio, speakers
from build_dashboards import F

FPS = 30000 / 1001
OUT = "exports/renders"
CARD_MOVE, CARD_SCENE = 3.0, 2.5      # seconds a text card stays up
NEAR = 0.75                           # a pick boundary this close to one of his cuts is treated as his cut
MAXSHIFT = 3.0


def frames(sec):
    return max(3, round(sec * FPS))


def media_duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def build(order="order", scene=None, cards=True, do_snap=True):
    snap = cut_model.snapshot()
    words = cut_model.transcript()
    ps = cut_model.picks(order, scene=scene)
    spk = {}
    # merge picks that run on from each other inside a scene
    merged = []
    for p in ps:
        m = merged[-1] if merged else None
        if m and m["sec"] and m["sec"] == p["sec"] and m["title"] == p["title"] and abs(m["b"] - p["a"]) < 0.6 and not p["card2"]:
            m["b"] = p["b"]
        else:
            merged.append(dict(p))
    nominal = {}
    for p in merged:
        if p["sec"]:
            nominal.setdefault(p["sec"], []).append((p["a"], p["b"]))
    secs = sorted({p["sec"] for p in merged if p["sec"]})
    clips = [(cut_model.find(c["path"]), c["src_in"], c["src_out"]) for s in secs for c in cut_model.speech_clips(snap, s)]
    head, tail, nh, nt = cut_audio.handles(clips) if do_snap else (0.12, 0.15, 0, 0)
    print(f"handles from the editor's own cuts: {head * 1000:.0f} ms before the first sound ({nh} measured), {tail * 1000:.0f} ms after the last ({nt} measured)")

    pieces, stats = [], {"his": 0, "found": 0, "nopause": 0, "moved": 0, "left": 0}
    last_mi, n = None, 0

    def card(text, dur, p):
        if cards and text:
            pieces.append({"kind": "card", "text": text, "frames": frames(dur), "movement": p["movement"], "title": p["title"], "strand": p["strand"]})

    def tally(info):
        h = info.get("how", "")
        k = "his" if h == "his cut" else "left" if "left at" in h else "moved" if "moved to" in h else "nopause" if "no pause" in h else "found"
        stats[k] += 1

    with cut_audio.Words() as W:
        for p in merged:
            if p["mi"] != last_mi:
                card(p["card"], CARD_MOVE, p)
                last_mi = p["mi"]
            if p["first_of_scene"]:
                card(p["scene_card"], CARD_SCENE, p)
            card(p["card2"], CARD_SCENE, p)
            if p["ext"]:
                src = cut_model.find(p["ext"])
                kept = cut_model.ext_lines(p["ext"], p["a"], p["b"], p["who"])
                dur = media_duration(src) if src else 0
                tl = [{"seq_in": p["a"], "seq_out": p["b"], "name": os.path.basename(src or p["ext"]), "a_src": src, "a_in": p["a"], "a_clip": (0.0, dur, 0.0), "v_src": src, "v_in": p["a"]}]
                first = last = {"start": 0.0, "end": dur, "src_in": 0.0, "path": src}
                near_in = near_out = False
            else:
                sp = [c for c in cut_model.speech_clips(snap, p["sec"]) if c["end"] > p["a"] + 0.05 and c["start"] < p["b"] - 0.05]
                if not sp:
                    print("  nothing on the timeline for", p["sec"], F(p["a"]), F(p["b"]))
                    continue
                if p["sec"] not in spk:
                    spk[p["sec"]] = speakers.load(p["sec"])
                kept = cut_model.lines_of(p["sec"], words, spk[p["sec"]], p["a"], p["b"])
                allc = cut_model.speech_clips(snap, p["sec"])
                first = next((c for c in sp if c["start"] <= p["a"] < c["end"]), sp[0])
                last = next((c for c in sp if c["start"] < p["b"] <= c["end"]), sp[-1])
                # a pick boundary beside one of his cuts takes his cut
                st = [c for c in allc if abs(c["start"] - p["a"]) < NEAR]
                en = [c for c in allc if abs(c["end"] - p["b"]) < NEAR]
                near_in, near_out = bool(st), bool(en)
                if st:
                    first = min(st, key=lambda c: abs(c["start"] - p["a"]))
                if en:
                    last = min(en, key=lambda c: abs(c["end"] - p["b"]))
            cin, cout = p["a"], p["b"]
            iin, iout = {"how": "left at the transcript time"}, {"how": "left at the transcript time"}
            src_first = first["path"] if p["ext"] else cut_model.find(first["path"])
            src_last = last["path"] if p["ext"] else cut_model.find(last["path"])
            if near_in:
                cin, iin = first["start"], {"how": "his cut"}
            elif do_snap and kept and src_first:
                lo, hi = first["src_in"], first["src_in"] + first["end"] - first["start"]
                t, iin = cut_audio.snap("in", src_first, lo, hi, first["src_in"] + p["a"] - first["start"], kept[0][2], head, W)
                cin = first["start"] + t - first["src_in"]
            if near_out:
                cout, iout = last["end"], {"how": "his cut"}
            elif do_snap and kept and src_last:
                lo, hi = last["src_in"], last["src_in"] + last["end"] - last["start"]
                t, iout = cut_audio.snap("out", src_last, lo, hi, last["src_in"] + p["b"] - last["start"], kept[-1][2], tail, W)
                cout = last["start"] + t - last["src_in"]
            # never move a cut far, and never into footage another pick uses
            if abs(cin - p["a"]) > MAXSHIFT:
                cin, iin = p["a"], {"how": "left at the transcript time", "why": "the word was found too far away"}
            if abs(cout - p["b"]) > MAXSHIFT:
                cout, iout = p["b"], {"how": "left at the transcript time", "why": "the word was found too far away"}
            if p["sec"]:
                others = [r for r in nominal[p["sec"]] if r != (p["a"], p["b"])]
                cin = max([cin] + [y for x, y in others if y <= p["a"] + 0.01 and y > cin])
                cout = min([cout] + [x for x, y in others if x >= p["b"] - 0.01 and x < cout])
            if cout - cin < 0.3:
                cin, cout = p["a"], p["b"]
            iin["shift"], iout["shift"] = round(cin - p["a"], 3), round(cout - p["b"], 3)
            tally(iin)
            tally(iout)
            tl = tl if p["ext"] else cut_model.timeline(snap, p["sec"], cin, cout)
            if p["ext"]:
                tl[0].update(seq_in=cin, seq_out=cout, a_in=cin, v_in=cin)
            for i, t in enumerate(tl):
                pc = {"kind": "clip", "movement": p["movement"], "title": p["title"], "strand": p["strand"], "sec": p["sec"] or p["ext"],
                      "seq_in": round(t["seq_in"], 3), "seq_out": round(t["seq_out"], 3), "frames": frames(t["seq_out"] - t["seq_in"]),
                      "v_src": t["v_src"], "v_in": round(t["v_in"], 3), "a_src": t["a_src"], "a_in": round(t["a_in"], 3), "name": t["name"],
                      "new_in": i == 0 and iin["how"] != "his cut", "new_out": i == len(tl) - 1 and iout["how"] != "his cut"}
                if i == 0:
                    pc["in"] = iin
                    pc["first_words"] = kept[0][2][:60] if kept else ""
                if i == len(tl) - 1:
                    pc["out"] = iout
                    pc["last_words"] = kept[-1][2][-60:] if kept else ""
                pieces.append(pc)
            n += 1
            if n % 25 == 0:
                cut_audio.save_cache()
                print(f"  {n} of {len(merged)} picks placed", flush=True)
    cut_audio.save_cache()
    clock = 0.0
    for pc in pieces:
        pc["clock"] = round(clock, 3)
        clock += pc["frames"] / FPS
    name = re.sub(r"[^a-z0-9]+", " ", (scene or "two-hour cut").lower()).strip()
    edl = {"name": name, "title": scene or "Two-Hour Cut", "order": order, "fps": [30000, 1001], "duration": round(clock, 3),
           "handles": {"head": head, "tail": tail, "heads_measured": nh, "tails_measured": nt}, "placing": stats, "pieces": pieces}
    os.makedirs(OUT, exist_ok=True)
    path = f"{OUT}/{name}.edl.json"
    json.dump(edl, open(path, "w"), indent=1)
    print(f"{len(pieces)} pieces, {F(clock, 1)}.  boundaries: {stats['his']} on his cuts, {stats['found']} placed in a pause beside the word, {stats['nopause']} with no pause to use, {stats['moved']} moved to the nearest edge of sound, {stats['left']} left at the transcript time")
    print("wrote", path)
    return path


if __name__ == "__main__":
    a = sys.argv[1:]
    opt = lambda k: a[a.index(k) + 1] if k in a else None
    build(order=opt("--order") or "order", scene=opt("--scene"), cards="--no-cards" not in a, do_snap="--no-snap" not in a)
