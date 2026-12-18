#!/usr/bin/env python3
"""Have GPT-6.3 Astra scrub a lot of raw footage fast, looking for PICTURES (not words).

  .venv/bin/python astra_scrub.py build --name "waiting 1" --parts parts.json [--speed 4]
  python3 astra_scrub.py send --name "waiting 1"

build: joins the stretches in parts.json ([{"code": "A1", "clip": "<path from the dated folder, no extension, or a full path>",
"a": 0, "b": 120, "soft": false, "blur": true}, ...]; "blur": false only for a stretch
where frames show nobody but Host, Don and Tom) into one silent reel at 4x speed, 8 frames a second, 640 wide. Every face that
is not Host, Don or Tom is pixelated (same detector as blur_faces.py, run on every frame); "soft" also halves the
picture (use for the mass and anywhere children are in shot). Each frame carries a label top left: the clip code and the
time IN THAT CLIP, so the model's answers map straight back to the source and do not depend on its sense of time.
Writes exports/astra/blurred/scrub <name>.mp4, .json and sheets "scrub <name> s1.jpg"...: LOOK AT EVERY SHEET before
sending (phone screens, plates, numbers, faces the detector missed). No sound is sent at all.

send: copies the reel and exports/astra/context/ into a work folder and asks for pictures. Answer in
exports/astra/selects/scrub <name>.md. Under 10 minutes of reel a run (40 minutes of footage at 4x).
Needs the project .venv for build (insightface, opencv).
"""
import argparse, glob, json, os, re, shutil, subprocess, sys

W, H, FPS, HOLD, CLEAR, GROW = 640, 360, 8, 8, 0.45, 0.5
OUT, SEL, CTX = "exports/astra/blurred", "exports/astra/selects", "exports/astra/context"

PROMPT = """This folder holds clip.mp4 ({dur}) and a folder context/ with text files. Read context/brief.md first, then "context/how he cuts (from Astra).md": they say what film this is, what the editor is building right now, and how he cuts. The scene outline beside them is background only.

clip.mp4 is a FAST SCRUB REEL: {n} stretches of raw, unused footage joined end to end, played at {speed}x speed, silent. Every frame carries a label in the top left corner: a clip code and the time inside that clip, for example "B3 2:14". ALWAYS give times by reading that label (code and time), never by time in this file. Faces of bystanders are pixelated{softnote}; do not judge sharpness from this copy.

The clips, in order:
{table}

Watch all of clip.mp4 yourself with your video_understanding tool (get_metadata, then video_view on the file by its path; look at it in short windows so that you really see it all, it moves fast). Do not run any other software on it. If you cannot take the file in yourself, say exactly that and stop.

WHAT THE EDITOR WANTS. He is building a crescendo that is mostly picture: a spiritual mass indoors cut against two young filmmakers outside, waiting on a man who will not open his door, sleeping in a park, losing their minds at night in a rented flat. He has said three times that the cut still lacks NEW PICTURES. Talk does not help him. What he has liked so far: a silver commuter train pouring between railings (5 s, no people); a wide shot of a slope where a speck turns out to be a man asleep on his back; a man curled up alone on the grass with plastic flapping beside him; two faces screaming in the dark for 3 seconds ("scary and Lynchian"); long holds at the end of the mass. What he threw out: single close faces held on one expression; a slow zoom hunting for a door; phone-call pieces that explain the situation ("too narrative"); anything that reads as a mistake.

So look for pictures that carry feeling or strangeness without words: places, weather, light, empty rooms, objects, hands, feet, a body small in a landscape, movement through space (from a car, a train, walking), animals, water, signs of waiting and of time passing, something uncanny or funny that happens in frame, a gesture that starts and finishes. Prefer shots with their own movement or a clear beginning and end. Be picky but do not be timid: he would rather see 30 candidates than 8.

Answer with these parts and nothing else:

1. PICTURES. One table row each: label start to label end (code and clip time, e.g. "B3 2:10 to 2:22"; remember 1 second of reel is {speed} seconds of clip, so give the whole stretch the picture lasts) | what is on screen and what moves | framing and light | why it could work in that crescendo (what it feels like, what kind of picture it could cut against) | grade A (stops you), B (good), C (usable).
2. TWENTY BEST from part 1 in order of strength, one line each.
3. RUNS. Any place where several short pictures in a row from the same clip would make a little run of 3 to 5 cuts (code and times).
4. PRIVACY. Any phone screen facing the lens, readable number, plate, address, name or uncovered bystander's face you could make out: code, time and kind only, never the value.
5. NOTHING HERE. Clip codes with nothing to use, one line each with the reason (only talk in a car, dark, lens covered).

Keep it compact. No commentary beyond these parts."""


def F(x): return f"{int(x) // 60}:{int(x) % 60:02d}"


def build(a):
    import numpy as np, cv2
    import cut_model, face_tools
    parts = json.load(open(a.parts))
    labels, embeds = face_tools.load_db(); labels = [str(x) for x in labels]
    fa = face_tools.app(); fa.det_model.det_thresh = 0.25
    keep = {"host", "don", "tom"}
    os.makedirs(OUT, exist_ok=True)
    out = f"{OUT}/scrub {a.name}.mp4"
    wr = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                           "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-crf", "25", "-pix_fmt", "yuv420p",
                           "-c:a", "aac", "-b:a", "32k", "-shortest", "-movflags", "+faststart", out], stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
    n, tiles, index, seen, cleared = 0, [], [], 0, 0
    for p in parts:
        src = p["clip"] if p["clip"].startswith("/") and os.path.exists(p["clip"]) else cut_model.find(os.path.splitext(p["clip"])[0] if p["clip"].lower().endswith((".mov", ".mp4", ".mts")) else p["clip"])
        if not src: print("NOT FOUND", p["clip"]); continue
        s, e = float(p["a"]), float(p["b"])
        vf = f"setpts=PTS/{a.speed},fps={FPS},scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2"
        rd = subprocess.Popen(["ffmpeg", "-v", "error", "-ss", str(s), "-t", str(e - s), "-i", src, "-an", "-vf", vf, "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        live, k, n0 = [], 0, n
        while True:
            buf = rd.stdout.read(W * H * 3)
            if len(buf) < W * H * 3: break
            fr = np.frombuffer(buf, np.uint8).reshape(H, W, 3).copy()
            for f in (fa.get(fr) if p.get("blur", True) else []):
                who = ""
                if len(embeds) and f.normed_embedding is not None:
                    sc = embeds @ f.normed_embedding; i = int(np.argmax(sc))
                    if sc[i] >= CLEAR and labels[i] in keep: who = labels[i]
                seen += 1
                if who: cleared += 1; continue
                x0, y0, x1, y1 = f.bbox; gw, gh = (x1 - x0) * GROW, (y1 - y0) * GROW
                live.append([int(max(0, x0 - gw)), int(max(0, y0 - gh)), int(min(W, x1 + gw)), int(min(H, y1 + gh)), k + HOLD])
            live = [b for b in live if b[4] >= k]
            for x0, y0, x1, y1, _ in live:
                if x1 - x0 > 3 and y1 - y0 > 3:
                    small = cv2.resize(fr[y0:y1, x0:x1], (5, 5), interpolation=cv2.INTER_AREA)
                    fr[y0:y1, x0:x1] = cv2.GaussianBlur(cv2.resize(small, (x1 - x0, y1 - y0), interpolation=cv2.INTER_NEAREST), (0, 0), 6)
            if p.get("soft"):
                fr = cv2.resize(cv2.resize(fr, (W // 2, H // 2), interpolation=cv2.INTER_AREA), (W, H), interpolation=cv2.INTER_LINEAR)
            lab = f"{p['code']} {F(s + k * a.speed / FPS)}"
            cv2.rectangle(fr, (0, 0), (12 * len(lab) + 10, 26), (0, 0, 0), -1)
            cv2.putText(fr, lab, (5, 19), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2, cv2.LINE_AA)
            wr.stdin.write(fr.tobytes())
            if n % (FPS * 3) == 0: tiles.append(cv2.resize(fr, (400, 225)))
            n += 1; k += 1
        rd.wait()
        index.append(dict(code=p["code"], clip=p["clip"], src=src, a=s, b=e, soft=bool(p.get("soft")), reel=n0 / FPS, label=p.get("label", "")))
        print(f"  {p['code']} {os.path.basename(src)} {F(s)}-{F(e)} -> reel {F(n0 / FPS)}", flush=True)
    wr.stdin.close(); wr.wait()
    for old in glob.glob(f"{OUT}/scrub {a.name} s*.jpg"): os.remove(old)
    per = 72
    for j in range(0, len(tiles), per):
        t = tiles[j:j + per]
        while len(t) % 8: t.append(np.zeros_like(t[0]))
        cv2.imwrite(f"{OUT}/scrub {a.name} s{j // per + 1}.jpg", np.vstack([np.hstack(t[i:i + 8]) for i in range(0, len(t), 8)]), [cv2.IMWRITE_JPEG_QUALITY, 80])
    json.dump(dict(speed=a.speed, dur=n / FPS, parts=index), open(f"{OUT}/scrub {a.name}.json", "w"), indent=1)
    print(f"{out}  reel {F(n / FPS)} ({n / FPS * a.speed / 60:.0f} min of footage), {seen} face detections, {cleared} left clear, sheets {(len(tiles) + per - 1) // per}")
    if n / FPS > 600: print("WARNING: over 10 minutes; split it")


def send(a):
    from astra import CODEX, MODEL
    meta = json.load(open(f"{OUT}/scrub {a.name}.json"))
    work = os.path.abspath(f"exports/astra/work/scrub {a.name}")
    shutil.rmtree(work, ignore_errors=True); os.makedirs(work + "/context")
    for f in glob.glob(CTX + "/*"): shutil.copy(f, work + "/context/")
    shutil.copy(f"{OUT}/scrub {a.name}.mp4", work + "/clip.mp4")
    table = "\n".join(f"- {p['code']}: {p['label'] or 'raw clip'} (clip time {F(p['a'])} to {F(p['b'])}; starts at {F(p['reel'])} in this file)" for p in meta["parts"])
    soft = "; in some clips the whole picture is softened on purpose" if any(p["soft"] for p in meta["parts"]) else ""
    prompt = PROMPT.format(dur=f"{int(meta['dur']) // 60} min {int(meta['dur']) % 60} s", n=len(meta["parts"]), speed=meta["speed"], table=table, softnote=soft)
    os.makedirs(SEL, exist_ok=True)
    out = os.path.abspath(f"{SEL}/scrub {a.name}.md")
    env = dict(os.environ, PATH=os.path.dirname(CODEX) + ":" + os.environ.get("PATH", ""))
    r = subprocess.run([CODEX, "exec", "-m", MODEL, "-s", "read-only", "--skip-git-repo-check", "--ephemeral", "--enable", "file_backed_tool_audio",
                        "-c", 'approval_policy="never"', "-C", work, "-o", out, "-"], input=prompt, capture_output=True, text=True, env=env)
    log = r.stdout + r.stderr
    open(work + "/run.log", "w").write(log)
    views = log.count("video_understanding.video_view started")
    m = re.search(r"tokens used\s*\n\s*([\d,]+)", log)
    body = open(out).read() if os.path.exists(out) else ""
    key = "\n".join(f"{p['code']} = {p['clip']} ({F(p['a'])} to {F(p['b'])})" for p in meta["parts"])
    open(out, "w").write(f"<!-- scrub {a.name}; {meta['speed']}x silent reel, {F(meta['dur'])}; {MODEL}; looked {views} times; read brief: {'brief.md' in log}; tokens {m.group(1) if m else '?'} -->\n\n```\n{key}\n```\n\n" + body)
    print(f"{out}  looks {views}, read brief {'brief.md' in log}, tokens {m.group(1) if m else '?'}" + ("  WARNING: no video-tool calls, read run.log" if not views else ""))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["build", "send"]); ap.add_argument("--name", required=True)
    ap.add_argument("--parts"); ap.add_argument("--speed", type=float, default=4)
    a = ap.parse_args()
    (build if a.cmd == "build" else send)(a)
