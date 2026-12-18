#!/usr/bin/env python3
"""Have GPT-6.3 Astra (through codex) watch and listen to a short stretch of one clip.

  python3 astra.py "<clip path from the dated folder, or a full path>" 32:06 33:49
  python3 astra.py "<clip>" 7:04 7:18 --sound-only --name "friend call 7-04"
  python3 astra.py "<clip>" 0:00 1:43 --ask "Who is speaking at 0:45?"

Use it sparingly (it costs tokens: about 44,000 for 1:43 of picture and sound, 13,000 to 19,000 for
1 to 2 minutes of sound only): for speech the word transcript cannot make out, and where the picture matters.
The stretch is copied to a small MP4 in its own folder (exports/astra/work/<name>/), the model is told to
use its video tool on that file only, and the answer is saved to exports/astra/<name>.md.
The model's times are within 2 to 3 seconds; cut points still come from the word transcript.
Check the answer against what we already have before relying on it.
The clip is uploaded to OpenAI: leave out stretches where a phone number or address is spoken or on screen
(--sound-only drops the picture).
"""
import argparse, os, re, subprocess, sys
import cut_model

CODEX = os.path.expanduser("~/.nvm/versions/node/v22.19.0/bin/codex")
MODEL = "gpt-6.3-astra"
OUT = "exports/astra"

PROMPT = """This folder holds one file, clip.mp4 ({dur}). {what}

Watch and listen to it yourself, using your video_understanding tool (get_metadata, then video_view on the file by its path), which gives you both picture and sound. Do not pipe audio through the shell. Do not run speech-to-text or captioning software of any kind, and do not open any other file. If you cannot take in the sound of the file yourself, say exactly that and what you tried, and stop.

1. Transcribe every spoken word verbatim, in the language spoken, with a start time (m:ss within the file) per line and a speaker label by voice. Put [?] after any word you are unsure of and [unintelligible] where you cannot make it out. Do not smooth, summarise or translate inside the transcript.
2. Give a plain English translation of any lines that are not in English.
3. Say how many voices you hear{seen}, how clearly each can be heard, and describe sounds that are not speech.
4. In one or two sentences each, describe the tone of each speaker.
{picture}{ask}
Keep the answer compact: no commentary beyond these points."""


def S(t):
    p = [float(x) for x in str(t).split(":")]
    return p[-1] + (p[-2] * 60 if len(p) > 1 else 0) + (p[-3] * 3600 if len(p) > 2 else 0)


def reel(prefix):
    """The speech clips of a section as it is cut now, mixed at their sequence times into one sound file.
    Returns (path, length, [edit times]). Music and effects tracks are left out."""
    import now as now_mod, read_prproj, pass2
    live = pass2.film(read_prproj.read())
    name = next((k for k in live if k.startswith(prefix + " ")), None) or next(k for k in live if k.startswith(prefix))
    clips = [c for c in read_prproj.speech(live[name]["clips"]) if c["end"] - c["start"] > 0.02]
    end = max(c["end"] for c in clips)
    work = os.path.abspath(f"{OUT}/work/{name.split(' ')[0]} as cut")
    os.makedirs(work, exist_ok=True)
    cmd, lab = ["ffmpeg", "-v", "error", "-y"], []
    for i, c in enumerate(clips):
        path = cut_model.find(c["path"]) or cut_model.find(os.path.splitext(c["path"])[0])
        if not path:
            raise SystemExit(f"clip not found on the drive: {c['path']}")
        cmd += ["-ss", f"{c['src_in']:.3f}", "-t", f"{c['end'] - c['start']:.3f}", "-i", path]
        lab.append(f"[{i}:a:0]aresample=48000,aformat=channel_layouts=stereo,adelay={int(c['start'] * 1000)}:all=1[a{i}]")
    mix = ";".join(lab) + ";" + "".join(f"[a{i}]" for i in range(len(clips))) + f"amix=inputs={len(clips)}:normalize=0:duration=longest[m]"
    out = f"{work}/reel.m4a"
    subprocess.run(cmd + ["-filter_complex", mix, "-map", "[m]", "-c:a", "aac", "-b:a", "160k", out], stderr=subprocess.DEVNULL)
    edits = sorted({round(c["start"], 1) for c in clips if c["start"] > 0.5})
    return out, end, edits, name


def main():
    if len(sys.argv) > 2 and sys.argv[1] == "--section":      # python3 astra.py --section 1.2   listen to a section as it is cut, for the edit points
        path, end, edits, name = reel(sys.argv[2])
        F = lambda s: f"{int(s) // 60}:{s % 60:04.1f}"
        ask = ("This is an edited sequence. The picture cuts at these times: " + ", ".join(F(t) for t in edits) + ". For each cut, say what is heard in the second before it and the second after it, "
               "and whether a word is clipped, a stray fragment of a word or of a new sentence is left hanging, or the cut sounds clean. Also list any other clipped or stray sound you hear.")
        sys.argv = [sys.argv[0], path, "0:00", F(end + 0.5), "--sound-only", "--name", f"{name.split(' ')[0]} as cut {__import__('time').strftime('%m-%d')}", "--what",
                    "It has a black picture; only the sound matters. It is an edited interview sequence.", "--ask", ask] + sys.argv[3:]
    ap = argparse.ArgumentParser()
    ap.add_argument("clip"); ap.add_argument("start"); ap.add_argument("end")
    ap.add_argument("--sound-only", action="store_true", help="send a black picture (cheaper; also keeps a phone screen out)")
    ap.add_argument("--what", default="", help="one plain sentence on what the clip is (no names needed)")
    ap.add_argument("--ask", default="", help="an extra question for the model")
    ap.add_argument("--name", default="")
    a = ap.parse_args()
    path = a.clip if a.clip.startswith("/") and os.path.exists(a.clip) else cut_model.find(os.path.splitext(a.clip)[0])
    if not path:
        raise SystemExit(f"clip not found on the drive: {a.clip}")
    t0, t1 = S(a.start), S(a.end)
    if t1 - t0 > 600:
        raise SystemExit("keep it under 10 minutes a run; this is for short, chosen stretches")
    name = a.name or re.sub(r"[^A-Za-z0-9 ._-]", "", f"{os.path.splitext(os.path.basename(path))[0]} {a.start.replace(':', '-')} to {a.end.replace(':', '-')}")
    work = os.path.abspath(f"{OUT}/work/{name}")
    os.makedirs(work, exist_ok=True)
    clip = f"{work}/clip.mp4"
    sound_only = a.sound_only or path.lower().endswith((".mp3", ".m4a", ".wav", ".aif", ".aiff"))
    aud = ["-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart"]
    if sound_only:      # the video tool will not open a file with no picture, so give it a tiny black one
        cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=black:s=320x180:r=2:d={t1 - t0:.2f}", "-ss", f"{t0:.2f}", "-t", f"{t1 - t0:.2f}", "-i", path,
               "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "fast", "-crf", "30", "-pix_fmt", "yuv420p", "-shortest"] + aud + [clip]
    else:
        cmd = ["ffmpeg", "-v", "error", "-y", "-ss", f"{t0:.2f}", "-t", f"{t1 - t0:.2f}", "-i", path, "-vf", "scale=640:-2,fps=24", "-c:v", "libx264", "-preset", "fast", "-crf", "26"] + aud + [clip]
    subprocess.run(cmd, stderr=subprocess.DEVNULL)
    if not os.path.exists(clip) or os.path.getsize(clip) < 1000:
        raise SystemExit("could not make the small copy of the clip")
    d = t1 - t0
    prompt = PROMPT.format(dur=f"{int(d) // 60} min {int(d) % 60} s", what=a.what or ("It has a black picture; only the sound matters." if sound_only else "It is raw documentary footage."),
                           seen="" if sound_only else ", and which of them are seen on screen",
                           picture="" if sound_only else "5. Describe what the picture shows through the clip, in order, with times, and any readable text.\n",
                           ask=f"{5 if sound_only else 6}. {a.ask}\n" if a.ask else "")
    out = os.path.abspath(f"{OUT}/{name}.md")
    env = dict(os.environ, PATH=os.path.dirname(CODEX) + ":" + os.environ.get("PATH", ""))
    r = subprocess.run([CODEX, "exec", "-m", MODEL, "-s", "read-only", "--skip-git-repo-check", "--ephemeral", "--enable", "file_backed_tool_audio",
                        "-c", 'approval_policy="never"', "-C", work, "-o", out, "-"], input=prompt, capture_output=True, text=True, env=env)
    log = r.stdout + r.stderr
    open(f"{work}/run.log", "w").write(log)
    views = log.count("video_understanding.video_view started")
    m = re.search(r"tokens used\s*\n\s*([\d,]+)", log)
    stt = [w for w in ("whisper", "vosk", "speech_recognition", "deepgram") if w in log.lower().split("codex\n", 1)[-1]]
    head = f"<!-- {os.path.basename(path)}  {a.start} to {a.end}  ({'sound only' if sound_only else 'picture and sound'}); file time 0:00 = clip time {a.start}; {MODEL}; looked {views} times; tokens {m.group(1) if m else '?'} -->\n\n"
    body = open(out).read() if os.path.exists(out) else ""
    open(out, "w").write(head + body)
    print(f"{out}\n  {views} looks through the video tool, tokens {m.group(1) if m else '?'}" + ("  WARNING: no video-tool calls, read run.log before trusting this" if not views else "") + (f"  WARNING: run.log mentions {stt}" if stt else ""))
    print(body)


if __name__ == "__main__":
    main()
