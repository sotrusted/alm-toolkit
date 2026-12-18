#!/usr/bin/env python3
"""Low-cost face ID for the archive. insightface buffalo_l (CPU, 512-d
embeddings). Enroll reference faces once, then tag any frame with who's
present. Unknown faces (below threshold) are returned for clustering —
that's how we resolve the recurring 'third passenger'.

Commands:
  enroll  <label> <image> [<image>...]   add reference face(s) for a person
  id      <image> [<image>...]           who is in these frames?
  embed   <image> <out.npy>              dump raw face embeddings (for clustering)

DB: faces_db.npz  { labels: [str], embeds: [N,512] }
Match by cosine similarity; >=0.35 = hit (buffalo_l norm embeddings).
"""
import sys, os, glob
import numpy as np

DB = os.path.join(os.path.dirname(__file__), "faces_db.npz")
THRESH = 0.35

_app = None
def app():
    global _app
    if _app is None:
        import warnings; warnings.filterwarnings("ignore")
        from insightface.app import FaceAnalysis
        _app = FaceAnalysis(name="buffalo_l", providers=["CPUExecutionProvider"])
        _app.prepare(ctx_id=-1, det_size=(640, 640))
    return _app

def faces(path):
    import cv2
    img = cv2.imread(path)
    if img is None:
        return []
    return app().get(img)

def norm(v):
    return v / (np.linalg.norm(v) + 1e-9)

def load_db():
    if os.path.exists(DB):
        d = np.load(DB, allow_pickle=True)
        return list(d["labels"]), d["embeds"]
    return [], np.zeros((0, 512), dtype=np.float32)

def save_db(labels, embeds):
    np.savez(DB, labels=np.array(labels, dtype=object), embeds=embeds)

def enroll(label, paths):
    labels, embeds = load_db()
    added = 0
    for p in paths:
        fs = faces(p)
        if not fs:
            print(f"  no face in {p}"); continue
        f = max(fs, key=lambda x: (x.bbox[2]-x.bbox[0])*(x.bbox[3]-x.bbox[1]))
        labels.append(label)
        embeds = np.vstack([embeds, norm(f.embedding)[None, :]])
        added += 1
        print(f"  enrolled {label} from {os.path.basename(p)}")
    save_db(labels, embeds)
    print(f"{label}: +{added} (db now {len(labels)} refs)")

def identify(path):
    labels, embeds = load_db()
    out = []
    for f in faces(path):
        e = norm(f.embedding)
        if len(embeds):
            sims = embeds @ e
            j = int(sims.argmax())
            name, sc = (labels[j], float(sims[j]))
        else:
            name, sc = "?", 0.0
        who = name if sc >= THRESH else "UNKNOWN"
        out.append((who, sc, f.bbox.astype(int), int(f.age), f.sex))
    return out

def main():
    cmd = sys.argv[1]
    if cmd == "enroll":
        enroll(sys.argv[2], sys.argv[3:])
    elif cmd == "id":
        for p in sys.argv[2:]:
            print(os.path.basename(p) + ":")
            for who, sc, bb, age, sex in identify(p):
                print(f"  {who:10} sim={sc:.2f} bbox={tuple(bb)} ~{sex}{age}")
    elif cmd == "embed":
        fs = faces(sys.argv[2])
        arr = np.vstack([norm(f.embedding) for f in fs]) if fs else np.zeros((0,512))
        np.save(sys.argv[3], arr)
        print(f"{len(fs)} faces -> {sys.argv[3]}")

if __name__ == "__main__":
    main()
