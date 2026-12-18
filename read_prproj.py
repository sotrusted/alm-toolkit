#!/usr/bin/env python3
"""Read a Premiere .prproj directly (gzipped XML) and list every sequence's clips.

Usage: python3 read_prproj.py ["path/to/project.prproj"]
Writes exports/prproj/sequences.json  {name: {duration_s, clips:[{track,kind,start,end,name,path,src_in,src_out}]}}
Times are seconds. Sequence-internal times, i.e. what the sequence's own timecode shows.
Disabled clips (Premiere: Enable unticked, IsMuted in the file) are left out of "clips" and listed under "off".
"""
import gzip, json, os, sys
import xml.etree.ElementTree as ET

TICKS = 254016000000
DEFAULT = os.environ.get("ALM_PRPROJ", "project.prproj")
ROOT_MARK = "/documentary everything new/assets/"


def load(path):
    with gzip.open(path, "rb") as f:
        root = ET.parse(f).getroot()
    byid = {e.get("ObjectID"): e for e in root if e.get("ObjectID")}
    byuid = {e.get("ObjectUID"): e for e in root if e.get("ObjectUID")}
    return root, byid, byuid


def read(path=DEFAULT):
    root, byid, byuid = load(path)

    def ref(x):
        if x is None:
            return None
        return byid.get(x.get("ObjectRef")) if x.get("ObjectRef") else byuid.get(x.get("ObjectURef"))

    def sec(e, tag):
        v = e.findtext(tag) if e is not None else None
        return int(v) / TICKS if v not in (None, "") else 0.0

    def short(p):
        if not p:
            return ""
        i = p.find(ROOT_MARK)
        p = p[i + len(ROOT_MARK):] if i >= 0 else p
        for pre in ("videos/raw/2023.10 trip 2/superstructure/", "videos/raw/"):
            if p.startswith(pre):
                return p[len(pre):]
        return p

    out = {}
    for seq in root:
        if seq.tag != "Sequence":
            continue
        name = (seq.findtext("Name") or "").strip()
        clips, off, dur = [], [], 0.0
        tgs = seq.find("TrackGroups")
        if tgs is None:
            continue
        for tg in tgs:
            grp = ref(tg.find("Second"))
            if grp is None or grp.tag not in ("VideoTrackGroup", "AudioTrackGroup"):
                continue
            kind = "V" if grp.tag.startswith("Video") else "A"
            for n, tr in enumerate(grp.iter("Track")):
                track = ref(tr)
                if track is None:
                    continue
                for ti in track.iter("TrackItem"):
                    it = ref(ti) if (ti.get("ObjectRef") or ti.get("ObjectURef")) else None
                    if it is None or "ClipTrackItem" not in it.tag:
                        continue
                    base = it.find("ClipTrackItem/TrackItem")
                    start, end = sec(base, "Start"), sec(base, "End")
                    is_off = it.findtext("ClipTrackItem/IsMuted") == "true"      # a clip he has disabled: on the timeline, not in the film
                    sub = ref(it.find("ClipTrackItem/SubClip"))
                    clip = ref(sub.find("Clip")) if sub is not None else None
                    cl = clip.find("Clip") if clip is not None else None
                    src = ref(cl.find("Source")) if cl is not None else None
                    media = ref(src.find(".//Media")) if src is not None else None
                    path_ = media.findtext("ActualMediaFilePath") or media.findtext("FilePath") if media is not None else ""
                    nest = src.find(".//SequenceSource/Sequence") if src is not None else None
                    nest_uid = nest.get("ObjectURef") if nest is not None else ""
                    (off if is_off else clips).append({
                        **({"seq_uid": nest_uid} if nest_uid else {}),
                        "track": f"{kind}{n + 1}", "start": round(start, 3), "end": round(end, 3),
                        "name": (sub.findtext("Name") if sub is not None else "") or "",
                        "path": short(path_ or ""),
                        "src_in": round(sec(cl, "InPoint"), 3), "src_out": round(sec(cl, "OutPoint"), 3),
                    })
                    dur = max(dur, end)
        clips.sort(key=lambda c: (c["start"], c["track"]))
        # keep the longest if a name repeats (duplicated sequences in the bin)
        if name not in out or out[name]["duration_s"] < dur:
            out[name] = {"duration_s": round(dur, 2), "clips": clips, "off": sorted(off, key=lambda c: (c["start"], c["track"])), "uid": seq.get("ObjectUID", "")}
    return out


def picture(clips):
    """Flatten to what is on screen: at each moment the clip on the highest video track
    (graphics and adjustment layers ignored), or the lowest audio track where there is no picture."""
    skip = ("Graphic", "Adjustment Layer")
    use = [c for c in clips if c["name"] not in skip and c["end"] - c["start"] > 0.01]
    cuts = sorted({c["start"] for c in use} | {c["end"] for c in use})
    out = []
    for a, b in zip(cuts, cuts[1:]):
        if b - a < 0.02:
            continue
        m = (a + b) / 2
        on = [c for c in use if c["start"] <= m < c["end"]]
        vid = [c for c in on if c["track"][0] == "V"]
        aud = [c for c in on if c["track"][0] == "A"]
        c = max(vid, key=lambda c: int(c["track"][1:])) if vid else min(aud, key=lambda c: int(c["track"][1:])) if aud else None
        if c is None:
            continue
        si = c["src_in"] + (a - c["start"])
        if out and out[-1]["_id"] == id(c) and abs(out[-1]["end"] - a) < 0.02:
            out[-1]["end"], out[-1]["src_out"] = b, si + (b - a)
        else:
            out.append({"_id": id(c), "track": "V1", "start": a, "end": b, "name": c["name"], "path": c["path"], "src_in": si, "src_out": si + (b - a)})
    for o in out:
        del o["_id"]
    return out


def is_music(c):
    p = (c["path"] or c["name"]).lower()
    return p.endswith((".mp3", ".wav", ".m4a", ".aif", ".aiff")) and any(x in p for x in ("music", "sound fx", "afx", "bleep", "downloads"))


def speech(clips):
    """Flatten to whose sound it is: at each moment the lowest audio track that is not music or effects,
    falling back to the picture where there is no such audio. Use this to file words under clips."""
    aud = [dict(c, track="V1") for c in clips if c["track"][0] == "A" and not is_music(c)]
    # one audio clip per moment: lowest track wins
    src = [c for c in clips if c["track"][0] == "A" and not is_music(c)]
    order = {id(c): int(c["track"][1:]) for c in src}
    cuts = sorted({c["start"] for c in src} | {c["end"] for c in src})
    out = []
    for a, b in zip(cuts, cuts[1:]):
        if b - a < 0.02:
            continue
        m = (a + b) / 2
        on = [c for c in src if c["start"] <= m < c["end"]]
        if not on:
            continue
        c = min(on, key=lambda c: order[id(c)])
        si = c["src_in"] + (a - c["start"])
        if out and out[-1]["_id"] == id(c) and abs(out[-1]["end"] - a) < 0.02:
            out[-1]["end"], out[-1]["src_out"] = b, si + (b - a)
        else:
            out.append({"_id": id(c), "track": "V1", "start": a, "end": b, "name": c["name"], "path": c["path"], "src_in": si, "src_out": si + (b - a)})
    for o in out:
        del o["_id"]
    # fill silent stretches with the picture
    for p in picture(clips):
        holes, pos = [], p["start"]
        for o in sorted(out, key=lambda o: o["start"]):
            if o["end"] <= pos or o["start"] >= p["end"]:
                continue
            if o["start"] > pos + 0.5:
                holes.append((pos, o["start"]))
            pos = max(pos, o["end"])
        if p["end"] > pos + 0.5:
            holes.append((pos, p["end"]))
        for a, b in holes:
            out.append(dict(p, start=a, end=b, src_in=p["src_in"] + a - p["start"], src_out=p["src_in"] + b - p["start"]))
    return sorted(out, key=lambda o: o["start"])


if __name__ == "__main__":
    p = sys.argv[1] if len(sys.argv) > 1 else DEFAULT
    data = read(p)
    os.makedirs("exports/prproj", exist_ok=True)
    json.dump(data, open("exports/prproj/sequences.json", "w"), indent=1)
    print(f"{len(data)} sequences from {os.path.basename(p)}")
