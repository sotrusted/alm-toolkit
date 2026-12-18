#!/usr/bin/env python3
"""Have GPT-6.3 Astra WATCH a section of the film as it is cut now, and keep what it saw.

  python3 watch.py 2.4            render the section as cut (picture and sound), have the model watch it, save the account
  python3 watch.py 3.3 --sound-only   the same with a black picture, for sections with names or numbers on screen (a Zoom call)
  python3 watch.py 2.4 --force    watch again even if nothing changed
  python3 watch.py --status       which sections have a current account, which are stale

The account is cached in exports/astra/watch/<section>.md and is reused until the section's clips change
(any clip on any track moved, trimmed, added or removed). Each account covers: what is on screen and heard in
order, what words alone miss, what a first-time viewer knows and is waiting for at the end, and where attention sags.

The copy the model sees is built here from the project, not exported from Premiere: topmost picture and all sound
tracks, 640 wide. Titles, graphics, effects and speed changes are missing from it (graphics show the layer under them).
Context for the model ("what the viewer has seen before this section") comes from exports/astra/watch/before.json.
Costs tokens: roughly 10,000 plus 20,000 a minute.
"""
import hashlib, json, os, re, subprocess, sys, time
import read_prproj, pass2, cut_model

OUT = "exports/astra/watch"
CODEX = os.path.expanduser("~/.nvm/versions/node/v22.19.0/bin/codex")
MODEL = "gpt-6.3-astra"
FPS, W, H = 24, 640, 360
AUDIO = (".mp3", ".m4a", ".wav", ".aif", ".aiff")
IMAGE = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".gif", ".psd")
F = lambda s: f"{int(s) // 60}:{s % 60:04.1f}"

PROMPT = """This folder holds one file, clip.mp4 ({dur}). It is one section of a rough cut of a feature documentary, as it is edited right now. This copy was assembled automatically: titles, graphics and effects are missing, so ignore black where a title would be.

The film so far, for context: {premise}
What the viewer has seen before this section: {before}

Watch and listen to the file yourself, using your video_understanding tool (get_metadata, then video_view on the file by its path), which gives you both picture and sound. Watch all of it, in order. Do not pipe audio through the shell, do not run speech-to-text or captioning software, and do not open any other file. If you cannot take in the picture and sound yourself, say exactly that and stop.
Never write out a phone number, email address, street address or licence plate that you see or hear; write [number] or [address].

Report compactly, under these headings:
## Account
In order, with times (m:ss): what is on screen and what is said or heard. Say who is speaking by appearance or voice. Summarise speech closely and quote the lines that carry information or a laugh. Note music and on-screen text. Put [?] where unsure.
## What words alone would miss
Faces and reactions, places, what the camera does, how music is used, jump cuts, black, sound problems, anything that looks or sounds like a mistake. With times.
## What the viewer now knows
Facts a first-time viewer has at the end of this section that they did not have at its start.
## What the viewer is waiting for
What a first-time viewer wants to find out next, at the end of this section.
## Where attention sags or something confuses
With times and the concrete reason (repeated information, a stretch with nothing new, a reference to something not yet shown). No general advice. Write "nothing" if nothing.
"""

PREMISE = ("Two friends in their early twenties find an old four-part YouTube documentary in which a filmmaker accuses his girlfriend's neighbour, "
           "a local figure of wrongdoing. They contact the filmmaker and interview him under false pretences, "
           "then go to the town to find the priest. One of the friends narrates in an interview filmed years later.")


def key(clips):
    rows = sorted((c["track"], round(c["start"], 2), round(c["end"], 2), c["path"], round(c["src_in"], 2)) for c in clips)
    return hashlib.sha1(json.dumps(rows).encode()).hexdigest()[:10]


def find(path):
    if path.startswith("/") and os.path.exists(path):
        return path
    if path.startswith("C:") or not ("/" in path or "." in path[-6:]):
        return None
    # as named first (sound files such as .mp3 keep their extension; found Dec 17 2026: 3.3 opens on a phone recording), then by stem
    return cut_model.find(path) or cut_model.find(os.path.splitext(path)[0])


def render(clips, work):
    """clip.mp4 in work: the topmost picture cut together frame-accurately, with every sound track mixed at its place"""
    end = max(c["end"] for c in clips)
    pic = sorted(read_prproj.picture(clips), key=lambda c: c["start"])
    segs, pos = [], 0
    enc = ["-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "27", "-pix_fmt", "yuv420p", "-r", str(FPS)]
    vf = f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,fps={FPS}"

    def black(n):
        f = f"{work}/s{len(segs):03d}.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=black:s={W}x{H}:r={FPS}", "-frames:v", str(n)] + enc + [f])
        segs.append(f)

    for c in pic + [None]:
        a = round((c["start"] if c else end) * FPS)
        if a > pos:
            black(a - pos); pos = a
        if not c:
            break
        b = round(c["end"] * FPS)
        if b <= pos:
            continue
        n, skip = b - pos, max(0, pos / FPS - c["start"])
        p = find(c["path"])
        if not p or c["track"][0] == "A" or p.lower().endswith(AUDIO):
            black(n); pos = b; continue
        f = f"{work}/s{len(segs):03d}.mp4"
        src = ["-loop", "1", "-i", p] if p.lower().endswith(IMAGE) else ["-ss", f"{c['src_in'] + skip:.3f}", "-i", p]
        subprocess.run(["ffmpeg", "-v", "error", "-y"] + src + ["-vf", vf, "-frames:v", str(n)] + enc + [f], stderr=subprocess.DEVNULL)
        if not os.path.exists(f) or os.path.getsize(f) < 500:
            black(n)
        else:
            segs.append(f)
        pos = b
    open(f"{work}/list.txt", "w").write("".join(f"file '{s}'\n" for s in segs))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", f"{work}/list.txt", "-c", "copy", f"{work}/v.mp4"])
    aud = [(c, find(c["path"])) for c in clips if c["track"][0] == "A" and c["end"] - c["start"] > 0.03]
    aud = [(c, p) for c, p in aud if p]
    cmd, lab = ["ffmpeg", "-v", "error", "-y"], []
    for i, (c, p) in enumerate(aud):
        cmd += ["-ss", f"{c['src_in']:.3f}", "-t", f"{c['end'] - c['start']:.3f}", "-i", p]
        lab.append(f"[{i}:a:0]aresample=48000,aformat=channel_layouts=stereo,adelay={int(c['start'] * 1000)}:all=1[a{i}]")
    mix = ";".join(lab) + ";" + "".join(f"[a{i}]" for i in range(len(aud))) + f"amix=inputs={len(aud)}:normalize=0:duration=longest,alimiter=limit=0.9[m]"
    subprocess.run(cmd + ["-filter_complex", mix, "-map", "[m]", "-c:a", "aac", "-b:a", "128k", f"{work}/a.m4a"], stderr=subprocess.DEVNULL)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", f"{work}/v.mp4", "-i", f"{work}/a.m4a", "-c:v", "copy", "-c:a", "copy", "-movflags", "+faststart", f"{work}/clip.mp4"])
    for s in segs + [f"{work}/v.mp4", f"{work}/a.m4a", f"{work}/list.txt"]:
        os.path.exists(s) and os.remove(s)
    return end


def state(live):
    """{section number: (name, key, cached key or None)} in film order"""
    out = {}
    for name, v in live.items():
        if name.startswith("_"):
            continue
        n = name.split(" ")[0]
        if n in out:
            n = name[:14].strip()
        f = f"{OUT}/{n}.md"
        m = re.search(r"key (\w+)", open(f).readline()) if os.path.exists(f) else None
        out[n] = (name, key(v["clips"]), m.group(1) if m else None)
    return out


SOUND_ONLY = """

IMPORTANT for this section: the picture has been withheld. The file's picture is black on purpose; only its sound is the section. Write the account from what is heard. Under "What words alone would miss" report sound only: tone of voice, laughter, pauses, overlaps, changes in room or line quality, level jumps, anything that sounds like a mistake. The sound is edited at these times: {edits}. For each one say what is heard on either side of it: a clean sentence end, a word clipped, a stray fragment, a breath cut off, a jump in level or background."""


def watch(n, live, force=False, sound_only=False):
    name, k, cached = state(live)[n]
    out = f"{OUT}/{n}.md"
    if cached == k and not force:
        print(f"{n}: account is current ({out})")
        return out
    work = os.path.abspath(f"{OUT}/work/{n}")
    os.makedirs(work, exist_ok=True)
    for f in os.listdir(work):
        os.remove(f"{work}/{f}")
    end = render(live[name]["clips"], work)
    if sound_only:      # names, numbers or faces on screen that must not be uploaded: keep the sound, send a black picture
        os.rename(f"{work}/clip.mp4", f"{work}/full.mp4")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=black:s=320x180:r=5", "-i", f"{work}/full.mp4", "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "veryfast",
                        "-pix_fmt", "yuv420p", "-c:a", "copy", "-shortest", "-movflags", "+faststart", f"{work}/clip.mp4"])
        os.remove(f"{work}/full.mp4")
    before = json.load(open(f"{OUT}/before.json")) if os.path.exists(f"{OUT}/before.json") else {}
    prompt = PROMPT.format(dur=f"{int(end) // 60} min {int(end) % 60} s", premise=PREMISE, before=before.get(n, "(not given)"))
    if sound_only:
        edits = sorted({round(c["start"], 1) for c in read_prproj.speech(live[name]["clips"]) if c["start"] > 0.5})
        prompt += SOUND_ONLY.format(edits=", ".join(F(t) for t in edits))
    env = dict(os.environ, PATH=os.path.dirname(CODEX) + ":" + os.environ.get("PATH", ""))
    tmp = f"{work}/answer.md"
    r = subprocess.run([CODEX, "exec", "-m", MODEL, "-s", "read-only", "--skip-git-repo-check", "--ephemeral", "--enable", "file_backed_tool_audio",
                        "-c", 'approval_policy="never"', "-C", work, "-o", tmp, "-"], input=prompt, capture_output=True, text=True, env=env)
    log = r.stdout + r.stderr
    open(f"{work}/run.log", "w").write(log)
    views = log.count("video_understanding.video_view started")
    m = re.search(r"tokens used\s*\n\s*([\d,]+)", log)
    body = open(tmp).read() if os.path.exists(tmp) else ""
    if not views or len(body) < 400:
        print(f"{n}: FAILED ({views} looks, {len(body)} characters). See {work}/run.log")
        return None
    if sound_only:
        name = name + " (SOUND ONLY, picture withheld)"
    head = f"<!-- {name}; key {k}; length {F(end)}; watched {time.strftime('%Y-%m-%d %H:%M')}; {MODEL}; looked {views} times; tokens {m.group(1) if m else '?'} -->\n\n"
    open(out, "w").write(head + body)
    os.remove(f"{work}/clip.mp4")
    print(f"{n}: watched {F(end)}, {views} looks, tokens {m.group(1) if m else '?'} -> {out}")
    return out


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    live = pass2.film(read_prproj.read())
    if "--status" in sys.argv:
        for n, (name, k, cached) in state(live).items():
            print(f"{'current' if cached == k else 'STALE  ' if cached else '-      '}  {name}")
        sys.exit()
    for n in [a for a in sys.argv[1:] if not a.startswith("--")]:
        watch(n, live, "--force" in sys.argv, "--sound-only" in sys.argv)
