#!/usr/bin/env python3
"""Make a small copy of a stretch of a clip with faces blurred, for sending to Astra with picture.

  .venv/bin/python blur_faces.py "<clip path from the dated folder, or a full path>" 6:00 8:45 --name "mass flowers"
  .venv/bin/python blur_faces.py "<clip>" 0:00 3:09 --keep host            # default: host, don and tom stay clear
  .venv/bin/python blur_faces.py "<clip>" 0:00 3:09 --keep ""                # blur every face
  .venv/bin/python blur_faces.py "<clip>" 0:00 3:09 --soft                   # and halve the picture: use where children are in shot

Writes exports/astra/blurred/<name>.mp4 (640 wide, 12 fps, sound kept) and <name>.jpg, a sheet of 24 frames
from the copy. LOOK AT THE SHEET before sending: the detector misses faces in the dark, in profile and from
behind. A face is left clear only when it matches an enrolled person in faces_db.npz at 0.45 or better;
everything else that is detected is pixelated, and a box stays for a second after the face was last seen.
Needs the project .venv (insightface, opencv).
"""
import argparse, os, re, subprocess, sys
import numpy as np, cv2
import cut_model, face_tools

W, H, FPS, HOLD, CLEAR, GROW = 640, 360, 12, 12, 0.45, 0.45
OUT = "exports/astra/blurred"


def secs(t):
    p = [float(x) for x in t.split(":")]
    return sum(v * 60 ** i for i, v in enumerate(reversed(p)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("clip"); ap.add_argument("start"); ap.add_argument("end")
    ap.add_argument("--name", default=""); ap.add_argument("--keep", default="host,don,tom")
    ap.add_argument("--soft", action="store_true", help="also halve the picture (320 wide), so small faces the detector missed cannot be made out")
    a = ap.parse_args()
    src = a.clip if a.clip.startswith("/") and os.path.exists(a.clip) else cut_model.find(os.path.splitext(a.clip)[0])
    if not src:
        raise SystemExit(f"clip not found: {a.clip}")
    s, e = secs(a.start), secs(a.end)
    name = a.name or re.sub(r"[^\w\- ]", "", f"{os.path.splitext(os.path.basename(src))[0]} {a.start}-{a.end}".replace(":", "-"))
    os.makedirs(OUT, exist_ok=True)
    out = f"{OUT}/{name}.mp4"
    keep = {k.strip() for k in a.keep.split(",") if k.strip()}
    labels, embeds = face_tools.load_db()
    labels = [str(x) for x in labels]
    fa = face_tools.app()
    fa.det_model.det_thresh = 0.25
    vf = f"fps={FPS},scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2"
    rd = subprocess.Popen(["ffmpeg", "-v", "error", "-ss", str(s), "-t", str(e - s), "-i", src, "-vf", vf, "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    wr = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                           "-ss", str(s), "-t", str(e - s), "-i", src, "-map", "0:v", "-map", "1:a?", "-c:v", "libx264", "-crf", "26", "-pix_fmt", "yuv420p",
                           "-c:a", "aac", "-ar", "48000", "-shortest", "-movflags", "+faststart", out], stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
    live, n, seen, cleared, sheet = [], 0, 0, 0, []
    total = int((e - s) * FPS)
    while True:
        buf = rd.stdout.read(W * H * 3)
        if len(buf) < W * H * 3:
            break
        fr = np.frombuffer(buf, np.uint8).reshape(H, W, 3).copy()
        if n % 2 == 0:
            for f in fa.get(fr):
                who = ""
                if len(embeds) and f.normed_embedding is not None:
                    sc = embeds @ f.normed_embedding
                    i = int(np.argmax(sc))
                    if sc[i] >= CLEAR and labels[i] in keep:
                        who = labels[i]
                seen += 1
                if who:
                    cleared += 1
                    continue
                x0, y0, x1, y1 = f.bbox
                gw, gh = (x1 - x0) * GROW, (y1 - y0) * GROW
                live.append([int(max(0, x0 - gw)), int(max(0, y0 - gh)), int(min(W, x1 + gw)), int(min(H, y1 + gh)), n + HOLD])
        live = [b for b in live if b[4] >= n]
        for x0, y0, x1, y1, _ in live:
            if x1 - x0 > 3 and y1 - y0 > 3:
                small = cv2.resize(fr[y0:y1, x0:x1], (5, 5), interpolation=cv2.INTER_AREA)
                fr[y0:y1, x0:x1] = cv2.GaussianBlur(cv2.resize(small, (x1 - x0, y1 - y0), interpolation=cv2.INTER_NEAREST), (0, 0), 6)
        if a.soft:
            fr = cv2.resize(cv2.resize(fr, (W // 2, H // 2), interpolation=cv2.INTER_AREA), (W, H), interpolation=cv2.INTER_LINEAR)
        wr.stdin.write(fr.tobytes())
        if total and n % max(1, total // 24) == 0 and len(sheet) < 24:
            sheet.append(cv2.resize(fr, (320, 180)))
        n += 1
    wr.stdin.close(); wr.wait(); rd.wait()
    if sheet:
        while len(sheet) % 6:
            sheet.append(np.zeros_like(sheet[0]))
        cv2.imwrite(f"{OUT}/{name}.jpg", np.vstack([np.hstack(sheet[i:i + 6]) for i in range(0, len(sheet), 6)]))
    print(f"{out}  {n} frames, {seen} face detections, {cleared} left clear ({', '.join(sorted(keep)) or 'none'})")


if __name__ == "__main__":
    main()
