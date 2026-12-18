#!/usr/bin/env python3
"""Write an edit list as a Final Cut Pro 7 XML (xmeml), which Premiere imports as a new sequence.

  python3 cut_xml.py "exports/renders/scene.edl.json"      -> exports/renders/scene.xml

One video track and two sound tracks that point at the original source files, so every cut stays editable.
Each picture clip is linked to its sound. A piece may carry "label": a Premiere label colour name for its clips.
Text cards are left as gaps with a marker carrying the card's words; each scene starts with a marker.
The file is written beside the render. It is not imported anywhere and the Premiere project is not touched.
Not yet tried in Premiere: frame rates other than 29.97 are the likeliest thing to need a fix.
"""
import json, os, subprocess, sys
from urllib.parse import quote
from xml.sax.saxutils import escape

CACHE = "exports/renders/cache/probe.json"
SEQ_TB, SEQ_NTSC = 30, True
SEQ_FPS = 30000 / 1001
IMAGES = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".gif", ".psd")
RATES = [(23.976, 24, True), (24, 24, False), (25, 25, False), (29.97, 30, True), (30, 30, False), (50, 50, False), (59.94, 60, True), (60, 60, False)]


def _num(x):
    try:
        a, b = x.split("/")
        return float(a) / float(b) if float(b) else 0.0
    except Exception:
        return 0.0


def probe_all(paths):
    """{path: {dur, fps, width, height, video, channels}} for every source, cached on disk"""
    store = json.load(open(CACHE)) if os.path.exists(CACHE) else {}
    for p in paths:
        if p in store or not p or not os.path.exists(p):
            continue
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=index,codec_type,width,height,r_frame_rate,avg_frame_rate,field_order,channels", "-of", "json", p], capture_output=True, text=True)
        try:
            d = json.loads(r.stdout)
        except Exception:
            d = {}
        st = {s["index"]: s for s in d.get("streams", [])}
        v = next((s for s in st.values() if s.get("codec_type") == "video"), None)
        fps = 0.0
        if v and not p.lower().endswith(IMAGES):
            fps = _num(v.get("avg_frame_rate", "")) if v.get("field_order") in ("tt", "bb", "tb", "bt") else _num(v.get("r_frame_rate", ""))
            fps = fps or _num(v.get("avg_frame_rate", ""))
        store[p] = {"dur": float(d.get("format", {}).get("duration", 0) or 0), "fps": fps, "width": (v or {}).get("width", 0), "height": (v or {}).get("height", 0),
                    "video": bool(v) and not p.lower().endswith((".mp3", ".m4a", ".wav", ".aif", ".aiff")), "image": p.lower().endswith(IMAGES),
                    "channels": sum(int(s.get("channels", 0)) for s in st.values() if s.get("codec_type") == "audio")}
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    json.dump(store, open(CACHE, "w"))
    return store


def rate(tb, ntsc):
    return f"<rate><timebase>{tb}</timebase><ntsc>{'TRUE' if ntsc else 'FALSE'}</ntsc></rate>"


def file_rate(fps):
    if not fps:
        return SEQ_TB, SEQ_NTSC, SEQ_FPS
    f, tb, ntsc = min(RATES, key=lambda r: abs(r[0] - fps))
    return tb, ntsc, tb * 1000 / 1001 if ntsc else float(tb)


def write(edl_path):
    edl = json.load(open(edl_path))
    pcs = edl["pieces"]
    info = probe_all(sorted({p[k] for p in pcs if p["kind"] == "clip" for k in ("v_src", "a_src") if p.get(k)}))
    ids, defined = {}, set()

    def file_xml(path):
        fid = ids.setdefault(path, f"file-{len(ids) + 1}")
        if fid in defined:
            return f'<file id="{fid}"/>'
        defined.add(fid)
        m = info.get(path, {})
        tb, ntsc, fps = file_rate(m.get("fps", 0))
        media = ""
        if m.get("video"):
            media += f"<video><samplecharacteristics>{rate(tb, ntsc)}<width>{m.get('width') or 1920}</width><height>{m.get('height') or 1080}</height><pixelaspectratio>square</pixelaspectratio></samplecharacteristics></video>"
        if m.get("channels"):
            media += f"<audio><samplecharacteristics><depth>16</depth><samplerate>48000</samplerate></samplecharacteristics><channelcount>{m['channels']}</channelcount></audio>"
        return (f'<file id="{fid}"><name>{escape(os.path.basename(path))}</name><pathurl>file://localhost{escape(quote(path, safe='/&'))}</pathurl>{rate(tb, ntsc)}'
                f'<duration>{max(1, round(m.get("dur", 0) * fps))}</duration><media>{media}</media></file>')

    def clip(cid, kind, path, start, end, src_in, track=None, links="", label=None):
        m = info.get(path, {})
        i = round(src_in * SEQ_FPS)
        extra = f"<sourcetrack><mediatype>audio</mediatype><trackindex>{track}</trackindex></sourcetrack>" if kind == "a" else ""
        lab = f"<labels><label2>{escape(label)}</label2></labels>" if label else ""
        return (f'<clipitem id="{cid}"><name>{escape(os.path.basename(path))}</name><enabled>TRUE</enabled><duration>{max(1, round(m.get("dur", 0) * SEQ_FPS))}</duration>'
                f'{rate(SEQ_TB, SEQ_NTSC)}<start>{start}</start><end>{end}</end><in>{i}</in><out>{i + end - start}</out>{file_xml(path)}{extra}{links}{lab}</clipitem>')

    v, a1, a2, markers, pos, last_title = [], [], [], [], 0, None
    for n, p in enumerate(pcs):
        start, end = pos, pos + p["frames"]
        pos = end
        if p["title"] != last_title:
            markers.append((start, p["title"], p["movement"]))
            last_title = p["title"]
        if p["kind"] == "card":
            markers.append((start, "CARD", p["text"]))
            continue
        vs, as_ = p.get("v_src"), p.get("a_src")
        ch = info.get(as_, {}).get("channels", 0) if as_ else 0
        # the picture and its sound are linked, so they select and trim together in Premiere
        parts = []
        if vs and info.get(vs, {}).get("video"):
            parts.append(("v", None, v, vs, 0 if info[vs].get("image") else p["v_in"]))
        if ch >= 1:
            parts.append(("a", 1, a1, as_, p["a_in"]))
        if ch >= 2:
            parts.append(("a", 2, a2, as_, p["a_in"]))
        ident = [f"{k}{t or ''}-{n}" for k, t, *_ in parts]
        links = "".join(f"<link><linkclipref>{cid}</linkclipref><mediatype>{'video' if k == 'v' else 'audio'}</mediatype><trackindex>{t or 1}</trackindex><clipindex>{len(lst) + 1}</clipindex>"
                        f"{'<groupindex>1</groupindex>' if k == 'a' else ''}</link>" for cid, (k, t, lst, _, _) in zip(ident, parts)) if len(parts) > 1 else ""
        for cid, (k, t, lst, path, src_in) in zip(ident, parts):
            lst.append(clip(cid, k, path, start, end, src_in, t, links, p.get("label")))
    mk = "".join(f"<marker><name>{escape(nm)}</name><comment>{escape(cm)}</comment><in>{t}</in><out>-1</out></marker>" for t, nm, cm in markers)
    doc = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE xmeml>
<xmeml version="4">
<sequence id="sequence-1">
<name>{escape(edl["title"])} (from the text edit)</name>
<duration>{pos}</duration>
{rate(SEQ_TB, SEQ_NTSC)}
<timecode>{rate(SEQ_TB, SEQ_NTSC)}<string>00:00:00;00</string><frame>0</frame><displayformat>DF</displayformat></timecode>
{mk}
<media>
<video><format><samplecharacteristics>{rate(SEQ_TB, SEQ_NTSC)}<width>1920</width><height>1080</height><anamorphic>FALSE</anamorphic><pixelaspectratio>square</pixelaspectratio><fielddominance>none</fielddominance></samplecharacteristics></format>
<track>{"".join(v)}</track></video>
<audio><numOutputChannels>2</numOutputChannels><format><samplecharacteristics><depth>16</depth><samplerate>48000</samplerate></samplecharacteristics></format>
<track>{"".join(a1)}</track>
<track>{"".join(a2)}</track></audio>
</media>
</sequence>
</xmeml>
"""
    out = edl_path.replace(".edl.json", ".xml")
    open(out, "w").write(doc)
    import xml.dom.minidom
    xml_ok = True
    try:
        xml.dom.minidom.parseString(doc.encode("utf-8"))
    except Exception as ex:
        xml_ok = False
        print("  the XML does not parse:", ex)
    rates = {}
    for p_, m in info.items():
        if p_ in ids and m.get("video") and not m.get("image"):
            tb, ntsc, _ = file_rate(m.get("fps", 0))
            k = f"{tb}{' NTSC' if ntsc else ''}"
            rates[k] = rates.get(k, 0) + 1
    print(f"wrote {out}  {len(v)} picture clips, {len(a1)} sound clips, {len(markers)} markers, {len(ids)} source files; source frame rates: {rates}; well-formed: {xml_ok}")
    return out


if __name__ == "__main__":
    write(sys.argv[1])
