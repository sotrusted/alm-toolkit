#!/usr/bin/env python3
"""Have GPT-6.3 Astra pick short shots out of several stretches of footage, knowing what the cut is for.

  python3 astra_selects.py --name "night 1" --what "Night in the rented flat, Mar 19." \
      --part "A|<clip path from the dated folder, or a full path>|0:00|1:50|the window" --part "B|...|0:26|1:46|..." [--wide]

The stretches are joined into one clip.mp4 in exports/astra/work/<name>/ (640 wide; --wide = 1280, for footage
with only the two of them or Host alone, so the model can say something about focus). The files in
exports/astra/context/ (brief.md and the scene outline with surnames taken out) are copied in beside it and the
model is told to read the brief first. Answer in exports/astra/selects/<name>.md, headed by the table that
turns file times back into clip times. Same limits as astra.py: under 10 minutes a run, its times are within
2 to 3 seconds, it uploads to OpenAI (screen every stretch first; a full path may point at a blurred copy
from blur_faces.py), and its picks are "worth a look", not cut points.
"""
import argparse, glob, os, re, shutil, subprocess
import cut_model
from astra import CODEX, MODEL, S

OUT, CTX = "exports/astra/selects", "exports/astra/context"

PROMPT = """This folder holds clip.mp4 ({dur}) and a folder context/ with text files. Read context/brief.md first: it says what film this is, what the editor is building right now and what a useful shot is. The scene outline beside it is background only.

{what}
clip.mp4 is {n} stretches of raw footage joined end to end:
{table}

Watch and listen to all of clip.mp4 yourself, using your video_understanding tool (get_metadata, then video_view on the file by its path), which gives you both picture and sound. Do not pipe audio through the shell and do not run speech-to-text or captioning software. If you cannot take the file in yourself, say exactly that and stop.

Answer with these five parts and nothing else:

1. SHOTS. Every stretch of about 2 to 10 seconds that could stand as a short shot in the crescendo described in the brief. Be picky. One table row each: time in this file (m:ss to m:ss) | part letter | what is on screen and what moves | what is heard (spoken words verbatim, [?] where unsure; or "no words") | picture: framing, light, shake{focus} | grade A (stops you), B (good), C (usable).
2. SOUND. Sounds or single short lines that would carry over other pictures: time, part, what it is.
3. SKIP. Stretches with nothing to use, one line each, with the reason (dark, lens covered, pointing at nothing, only talk).
4. PRIVACY. Any phone screen facing the lens, readable text, number, plate or full name seen or heard: time and kind only, never the value.
5. TEN BEST from part 1, ordered from quietest to most intense, each with one phrase on what kind of picture from the other world (the mass indoors / the two of them outside) it could cut against.

Keep it compact. No commentary beyond these parts."""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True); ap.add_argument("--what", default="")
    ap.add_argument("--part", action="append", required=True, help="letter|clip|start|end|label")
    ap.add_argument("--wide", action="store_true"); ap.add_argument("--soft-copy", action="store_true", help="say that the picture was softened for privacy")
    a = ap.parse_args()
    parts, t = [], 0.0
    for p in a.part:
        let, clip, s, e, lab = p.split("|")
        path = clip if clip.startswith("/") and os.path.exists(clip) else cut_model.find(os.path.splitext(clip)[0])
        if not path: raise SystemExit(f"clip not found: {clip}")
        parts.append((let, path, S(s), S(e), lab, t)); t += S(e) - S(s)
    if t > 600: raise SystemExit(f"{t:.0f} s: keep a run under 10 minutes")
    work = os.path.abspath(f"exports/astra/work/selects {a.name}")
    shutil.rmtree(work, ignore_errors=True); os.makedirs(work + "/context")
    for f in glob.glob(CTX + "/*"): shutil.copy(f, work + "/context/")
    w = 1280 if a.wide else 640
    cmd, fc = ["ffmpeg", "-v", "error", "-y"], []
    for n, (let, path, s, e, lab, at) in enumerate(parts):
        cmd += ["-ss", f"{s:.2f}", "-t", f"{e - s:.2f}", "-i", path]
        fc += [f"[{n}:v:0]scale={w}:{w * 9 // 16}:force_original_aspect_ratio=decrease,pad={w}:{w * 9 // 16}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=24,format=yuv420p[v{n}]",
               f"[{n}:a:0]aresample=48000,aformat=channel_layouts=stereo[a{n}]"]
    fc.append("".join(f"[v{k}][a{k}]" for k in range(len(parts))) + f"concat=n={len(parts)}:v=1:a=1[v][a]")
    subprocess.run(cmd + ["-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "fast", "-crf", "24" if a.wide else "26",
                          "-c:a", "aac", "-b:a", "160k", "-ac", "2", "-movflags", "+faststart", work + "/clip.mp4"], stderr=subprocess.DEVNULL)
    if not os.path.exists(work + "/clip.mp4") or os.path.getsize(work + "/clip.mp4") < 1000: raise SystemExit("could not make the joined copy")
    F = lambda x: f"{int(x) // 60}:{int(x) % 60:02d}"
    table = "\n".join(f"- {F(at)} to {F(at + e - s)}: part {let}, {lab}" for let, path, s, e, lab, at in parts)
    key = "\n".join(f"{F(at)} to {F(at + e - s)} = {let} = {os.path.basename(path)} from {F(s)} (clip time = file time - {F(at)} + {F(s)})" for let, path, s, e, lab, at in parts)
    focus = "" if a.soft_copy else ", focus"
    what = (a.what + " " if a.what else "") + ("Faces are pixelated and the picture softened on purpose in this copy; do not judge sharpness." if a.soft_copy else "")
    prompt = PROMPT.format(dur=f"{int(t) // 60} min {int(t) % 60} s", what=what, n=len(parts), table=table, focus=focus)
    os.makedirs(OUT, exist_ok=True)
    out = os.path.abspath(f"{OUT}/{a.name}.md")
    env = dict(os.environ, PATH=os.path.dirname(CODEX) + ":" + os.environ.get("PATH", ""))
    r = subprocess.run([CODEX, "exec", "-m", MODEL, "-s", "read-only", "--skip-git-repo-check", "--ephemeral", "--enable", "file_backed_tool_audio",
                        "-c", 'approval_policy="never"', "-C", work, "-o", out, "-"], input=prompt, capture_output=True, text=True, env=env)
    log = r.stdout + r.stderr
    open(work + "/run.log", "w").write(log)
    views = log.count("video_understanding.video_view started")
    m = re.search(r"tokens used\s*\n\s*([\d,]+)", log)
    body = open(out).read() if os.path.exists(out) else ""
    open(out, "w").write(f"<!-- {a.name}; {'1280' if a.wide else '640'} wide{', softened copy' if a.soft_copy else ''}; {MODEL}; looked {views} times; read brief: {'brief.md' in log}; tokens {m.group(1) if m else '?'} -->\n\n```\n{key}\n```\n\n" + body)
    print(f"{out}  looks {views}, read brief {'brief.md' in log}, tokens {m.group(1) if m else '?'}" + ("  WARNING: no video-tool calls, read run.log" if not views else ""))


if __name__ == "__main__":
    main()
