#!/usr/bin/env python3
"""Render an edit list to an MP4 with ffmpeg, measure every cut in the result, and write a page to play them.

  python3 cut_render.py "exports/renders/scene.edl.json" [--jobs 5]

Picture and the speech track's own sound only: no music, no mix, no titles other than the suggested text cards.
Each piece is rendered once into exports/renders/cache/pieces/ and reused if the edit list has not changed for it.
Writes exports/renders/<name>.mp4, <name>.cuts.json and exports/dashboards/Cut Report - <Title>.html.
Never writes to the Premiere project or its folder.
"""
import hashlib, html, json, os, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import cut_audio
from build_dashboards import CSS, F

W, H = 1280, 720
FPS = "30000/1001"
PIECES = "exports/renders/cache/pieces"
IMAGES = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".gif", ".psd")
SOUND_ONLY = (".mp3", ".m4a", ".wav", ".aif", ".aiff")
_probe = {}


def probe(src):
    """{video: bool, audio: number of sound streams}"""
    if src not in _probe:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=index,codec_type", "-of", "json", src], capture_output=True, text=True)
        try:
            st = {s["index"]: s["codec_type"] for s in json.loads(r.stdout).get("streams", [])}
        except Exception:
            st = {}
        _probe[src] = {"video": "video" in st.values() and not src.lower().endswith(SOUND_ONLY), "audio": sum(1 for v in st.values() if v == "audio")}
    return _probe[src]


def card_png(text, path):
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGB", (W, H), (12, 12, 12))
    d = ImageDraw.Draw(im)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Georgia.ttf", 38)
    except Exception:
        font = ImageFont.load_default()
    words, lines, cur = text.split(), [], ""
    for w in words:
        if d.textlength((cur + " " + w).strip(), font=font) > W - 240 and cur:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    lines.append(cur)
    y = H / 2 - len(lines) * 27
    for l in lines:
        d.text(((W - d.textlength(l, font=font)) / 2, y), l, font=font, fill=(236, 230, 216))
        y += 54
    im.save(path)


def piece_path(pc):
    key = json.dumps({k: pc.get(k) for k in ("kind", "text", "frames", "v_src", "v_in", "a_src", "a_in")}, sort_keys=True) + f"|{W}x{H}|{FPS}|v3"
    return f"{PIECES}/{hashlib.sha1(key.encode()).hexdigest()[:20]}.mkv"


def render_piece(pc):
    out = piece_path(pc)
    if os.path.exists(out) and os.path.getsize(out) > 2000:
        return out, None
    dur = pc["frames"] * 1001 / 30000
    vchain = f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={FPS},tpad=stop_mode=clone:stop_duration=2,format=yuv420p[v]"
    fade = f"aresample=48000,apad,afade=t=in:d=0.008,afade=t=out:st={max(0, dur - 0.008):.3f}:d=0.008,pan=stereo|c0=c0|c1=c0[a]"
    if pc["kind"] == "card":
        png = out[:-4] + ".png"
        card_png(pc["text"], png)
        vin, vf = ["-loop", "1", "-t", f"{dur:.3f}", "-i", png], "[0:v:0]" + vchain
        ain, af = ["-f", "lavfi", "-t", f"{dur:.3f}", "-i", "anullsrc=r=48000:cl=mono"], "[1:a:0]" + fade
    else:
        v, a = pc.get("v_src"), pc.get("a_src")
        if v and v.lower().endswith(IMAGES):
            vin, vf = ["-loop", "1", "-t", f"{dur + 0.5:.3f}", "-i", v], "[0:v:0]" + vchain
        elif v and probe(v)["video"]:
            vin, vf = ["-ss", f"{max(0, pc['v_in']):.3f}", "-t", f"{dur + 0.5:.3f}", "-i", v], "[0:v:0]yadif=0:-1:1," + vchain
        else:
            vin, vf = ["-f", "lavfi", "-t", f"{dur:.3f}", "-i", f"color=c=black:s={W}x{H}:r={FPS}"], "[0:v:0]" + vchain
        n = probe(a)["audio"] if a else 0
        if n == 0:
            ain, af = ["-f", "lavfi", "-t", f"{dur:.3f}", "-i", "anullsrc=r=48000:cl=mono"], "[1:a:0]" + fade
        else:
            ain = ["-ss", f"{max(0, pc['a_in']):.3f}", "-t", f"{dur + 0.5:.3f}", "-i", a]
            if n == 1:
                af = "[1:a:0]aformat=channel_layouts=mono," + fade
            else:
                af = "".join(f"[1:a:{i}]aformat=channel_layouts=mono[m{i}];" for i in range(n)) + "".join(f"[m{i}]" for i in range(n)) + f"amix=inputs={n}:normalize=0,volume=0.75," + fade
    cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", *vin, *ain, "-filter_complex", vf + ";" + af, "-map", "[v]", "-map", "[a]", "-t", f"{dur:.3f}",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-threads", "3", "-c:a", "pcm_s16le", "-ar", "48000", out + ".tmp.mkv"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode or not os.path.exists(out + ".tmp.mkv"):
        # fall back to black and silence for this piece rather than losing the whole render
        fb = ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi", "-t", f"{dur:.3f}", "-i", f"color=c=black:s={W}x{H}:r={FPS}", "-f", "lavfi", "-t", f"{dur:.3f}", "-i", "anullsrc=r=48000:cl=stereo",
              "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", "-t", f"{dur:.3f}", out + ".tmp.mkv"]
        subprocess.run(fb, capture_output=True, text=True)
        os.replace(out + ".tmp.mkv", out)
        return out, (r.stderr or "failed")[-300:]
    os.replace(out + ".tmp.mkv", out)
    return out, None


def render(edl, jobs=5):
    os.makedirs(PIECES, exist_ok=True)
    pcs = edl["pieces"]
    failed, done = [], 0
    with ThreadPoolExecutor(jobs) as ex:
        for i, (path, err) in enumerate(ex.map(render_piece, pcs)):
            done += 1
            if err:
                failed.append((i, pcs[i].get("name") or pcs[i].get("text"), err))
            if done % 50 == 0:
                print(f"  {done} of {len(pcs)} pieces rendered", flush=True)
    lst = f"exports/renders/{edl['name']}.concat.txt"
    open(lst, "w").write("\n".join(f"file '{os.path.abspath(piece_path(p))}'" for p in pcs))
    mp4 = f"exports/renders/{edl['name']}.mp4"
    r = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", mp4], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit("joining the pieces failed: " + r.stderr[-500:])
    return mp4, failed


def measure(edl, mp4):
    """Numbers for every cut, read from the finished render."""
    db = cut_audio.envelope_of_file(mp4)
    hop = cut_audio.HOP
    pcs = edl["pieces"]

    def lev(t0, t1, q):
        s = db[max(0, int(t0 / hop)):max(1, int(t1 / hop))]
        return float(np.percentile(s, q)) if len(s) else 0.0

    rows = []
    for n in range(1, len(pcs)):
        p, s = pcs[n - 1], pcs[n]
        t = s["clock"]
        if p["kind"] == "card" or s["kind"] == "card":
            rows.append({"clock": t, "kind": "card", "title": s["title"], "movement": s["movement"]})
            continue
        new = bool(s.get("new_in") or p.get("new_out"))
        w = db[max(0, int((t - 3) / hop)):int((t + 3) / hop)]
        act, noise, speech = cut_audio.activity(w.copy())
        c = min(len(act) - 1, int(min(3, t) / hop)) if len(act) else 0
        back = next((c - i for i in range(c, -1, -1) if act[i]), c) if len(act) else 0
        fwd = next((i - c for i in range(c, len(act)) if act[i]), len(act) - c) if len(act) else 0
        quiet = (back + fwd) * hop
        dl = lev(t, t + 1.5, 90) - lev(t - 1.5, t, 90)
        dr = lev(t, t + 1.5, 12) - lev(t - 1.5, t, 12)
        hot = float(db[min(len(db) - 1, int(t / hop))] - speech) if len(db) else -99
        io, ii = p.get("out", {}), s.get("in", {})
        flags = []
        if quiet < 0.12:
            flags.append("tight: under 120 ms of quiet across the cut")
        if quiet > 1.5:
            flags.append("more than a second and a half of quiet")
        if hot > -8 and speech - noise > 8:
            flags.append("cuts while there is sound")
        if abs(dl) > 6:
            flags.append(f"voice level {'jumps up' if dl > 0 else 'drops'} {abs(dl):.0f} dB")
        if abs(dr) > 7:
            flags.append(f"room tone {'jumps up' if dr > 0 else 'drops'} {abs(dr):.0f} dB")
        if new and io.get("tone") == "rising":
            flags.append("the voice is still rising at the out")
        hows = (io.get("how", "") if p.get("new_out") else "") + " " + (ii.get("how", "") if s.get("new_in") else "")
        if "no pause" in hows:
            flags.append("no pause to cut in")
        if "left at the transcript time" in hows:
            flags.append("not placed by ear: left at the transcript time")
        if "moved to the nearest" in hows:
            flags.append("word not located: moved to the nearest edge of sound")
        rows.append({"clock": t, "kind": "new" if new else "his", "title": s["title"], "movement": s["movement"], "quiet": round(quiet, 3), "flags": flags,
                     "same_shot": p.get("v_src") == s.get("v_src") and p.get("sec") == s.get("sec"),
                     "from": f'{str(p.get("sec", "")).split(" ")[0]} {F(p.get("seq_out", 0))}', "to": f'{str(s.get("sec", "")).split(" ")[0]} {F(s.get("seq_in", 0))}',
                     "last_words": p.get("last_words", ""), "first_words": s.get("first_words", ""), "tone": io.get("tone", "") if p.get("new_out") else ""})
    return rows


def page(edl, rows, mp4, failed):
    e = html.escape
    cuts = [r for r in rows if r["kind"] != "card"]
    new, his = [r for r in cuts if r["kind"] == "new"], [r for r in cuts if r["kind"] == "his"]
    med = lambda xs: float(np.median(xs)) * 1000 if xs else 0.0
    flagged = [r for r in new if r["flags"]]
    by = {}
    for r in new:
        for f in r["flags"]:
            k = f.split(":")[0].split(" 1")[0]
            k = "voice level jumps" if k.startswith("voice level") else "room tone jumps" if k.startswith("room tone") else k
            by[k] = by.get(k, 0) + 1
    pl = edl.get("placing", {})
    h = edl.get("handles", {})
    stats = [f"{F(edl['duration'], 1)} long, {len(edl['pieces'])} pieces, a cut every {edl['duration'] / max(1, len(cuts)):.0f} seconds on average.",
             f"{len(new)} cuts are new. {len(his)} are cuts you had already made inside the stretches that are kept.",
             f"Quiet across the cut, middle value: {med([r['quiet'] for r in new]):.0f} ms on the new cuts, {med([r['quiet'] for r in his]):.0f} ms on yours.",
             f"Of the pick edges, {pl.get('his', 0)} sat on your cuts and were left alone, {pl.get('found', 0)} were placed in a pause beside the right word, {pl.get('nopause', 0)} had no pause to use, {pl.get('moved', 0)} were moved to the nearest edge of sound because the word was not located, and {pl.get('left', 0)} were left at the transcript time.",
             f"Handles on new cuts: {h.get('head', 0) * 1000:.0f} ms before the first sound and {h.get('tail', 0) * 1000:.0f} ms after the last. " + (f"These are the middle values at your own cuts ({h.get('heads_measured', 0)} and {h.get('tails_measured', 0)} measured)." if min(h.get('heads_measured', 0), h.get('tails_measured', 0)) >= 8 else "These are defaults: too few of your own cuts here could be measured to copy."),
             f"{len(flagged)} of the new cuts carry at least one flag: " + ", ".join(f"{k} ({v})" for k, v in sorted(by.items(), key=lambda x: -x[1])) + "." if by else "No new cut is flagged."]
    trs, last_title = [], None
    for r in rows:
        if r["title"] != last_title:
            trs.append(f'<tr class="tot"><td><a href="#" onclick="go({max(0, r["clock"] - 1):.2f});return false">{F(r["clock"], 1)}</a></td><td class="l" colspan="5"><b>{e(r["title"])}</b> <span class="small">{e(r["movement"])}</span></td></tr>')
            last_title = r["title"]
        if r["kind"] == "card":
            continue
        words = f'<span class="small">… {e(r["last_words"][-34:])} | {e(r["first_words"][:34])} …</span>' if (r["last_words"] or r["first_words"]) else ""
        trs.append(f'<tr><td><a href="#" onclick="go({max(0, r["clock"] - 3):.2f});return false">{F(r["clock"], 1)}</a></td><td class="l">{"new" if r["kind"] == "new" else "yours"}</td><td class="l">{e(r["from"])} to {e(r["to"])}</td><td>{r["quiet"] * 1000:.0f} ms</td><td class="l">{"same shot" if r["same_shot"] else "shot change"}</td><td class="why">{e("; ".join(r["flags"])) if r["flags"] else ""}{"<br>" if r["flags"] and words else ""}{words}</td></tr>')
    fail = f'<p class="small">{len(failed)} pieces could not be rendered from their source and are black and silent: {e("; ".join(str(x[1]) for x in failed[:12]))}</p>' if failed else ""
    doc = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Cut Report, {e(edl["title"])}</title><style>{CSS}
td.l,th.l{{text-align:left}} td.why{{text-align:left;color:var(--muted);font-size:15px;max-width:56ch}}
video{{width:100%;max-width:900px;display:block;margin:8px 0;background:#000}}
.strip2{{position:sticky;top:0;background:var(--paper);z-index:5;border-bottom:1px solid var(--rule)}}
tr.tot td{{border-top:1px solid var(--ink);padding-top:14px}}</style></head><body><div class="wrap">
<p class="nav"><a href="index.html">All sequences</a><a href="Two-Hour Cut.html">Two-hour cut</a></p>
<header class="top"><h1>Cut Report, {e(edl["title"])}</h1>
{"".join(f"<p>{e(s)}</p>" for s in stats)}
<p class="small">Rendered from the source files with ffmpeg: the picture and the speech track's own sound, no music, no mix. Click a time to play from three seconds before that cut. The flags are measurements read from the sound, not judgments; nobody has listened to this.</p>{fail}</header>
<div class="strip2"><video id="v" src="../renders/{e(os.path.basename(mp4))}" controls preload="metadata"></video></div>
<table><tr><th>Clock</th><th class="l">Cut</th><th class="l">From, to</th><th>Quiet across it</th><th class="l">Picture</th><th class="l">Flags, and the words either side</th></tr>{"".join(trs)}</table>
<script>function go(t){{var v=document.getElementById('v');v.currentTime=t;v.play();}}</script>
</div></body></html>"""
    out = f"exports/dashboards/Cut Report - {edl['title']}.html"
    open(out, "w").write(doc)
    return out, stats


def main(path, jobs=5):
    edl = json.load(open(path))
    mp4, failed = render(edl, jobs)
    rows = measure(edl, mp4)
    json.dump({"stats_for": edl["name"], "cuts": rows, "failed": failed}, open(f"exports/renders/{edl['name']}.cuts.json", "w"), indent=1)
    out, stats = page(edl, rows, mp4, failed)
    print("wrote", mp4)
    print("wrote", out)
    for s in stats:
        print(" ", s)
    if failed:
        print(f"  {len(failed)} pieces fell back to black:", [f[1] for f in failed[:10]])


if __name__ == "__main__":
    a = sys.argv[1:]
    main(a[0], int(a[a.index("--jobs") + 1]) if "--jobs" in a else 5)
