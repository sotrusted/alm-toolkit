"""Contact sheet of a section as cut now (or a stretch of it), one frame every N seconds, time burned in. Look before proposing a cut."""
import os, subprocess
from . import core


def sheet(name, step=10.0, a=0.0, b=None, cols=6):
    import cv2, numpy as np, edge_check
    seq = core.project()[name]
    edge_check.sound(seq)                                   # makes the render if it is not there
    d = edge_check.workdir(seq)
    b = b or max(c["end"] for c in seq["clips"])
    os.makedirs(core.SHEETS, exist_ok=True)
    ims, t = [], a
    while t < b:
        f = f"{d}/frame.jpg"
        if os.path.exists(f):
            os.remove(f)
        # seek per frame: an fps=1/N filter drops frames on these renders
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", f"{d}/clip.mp4", "-frames:v", "1", "-vf", "scale=320:-2", f], check=False)
        im = cv2.imread(f) if os.path.exists(f) else None
        im = cv2.resize(im, (320, 180)) if im is not None else np.zeros((180, 320, 3), np.uint8)
        cv2.rectangle(im, (0, 0), (74, 20), (0, 0, 0), -1)
        cv2.putText(im, core.F(t, 0), (4, 15), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
        ims.append(im)
        t += step
    while len(ims) % cols:
        ims.append(np.zeros((180, 320, 3), np.uint8))
    out = f"{core.SHEETS}/{name.replace('/', '-')}" + (f" {core.F(a, 0).replace(':', '-')} to {core.F(b, 0).replace(':', '-')}" if a else "") + ".jpg"
    cv2.imwrite(out, np.vstack([np.hstack(ims[i:i + cols]) for i in range(0, len(ims), cols)]), [cv2.IMWRITE_JPEG_QUALITY, 80])
    print(os.path.abspath(out))
    return out
