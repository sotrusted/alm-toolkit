#!/usr/bin/env python3
"""Reading sound: where the voice starts and stops around a cut, where the kept words are, and how tight the editor cuts.

Used by cut_edl.py to place each new cut in the pause beside the first or last kept word.
Results are cached in exports/renders/cache/ so a second run is quick.
"""
import difflib, json, os, re, subprocess, tempfile, time, wave
import numpy as np

ROOT = "."
CACHE = "exports/renders/cache"
SR, HOP, PORT = 16000, 0.01, 8184
TMP = tempfile.mkdtemp()
NORM = lambda x: re.sub(r"[^a-z0-9áéíóúñ ]", "", x.lower().replace("'", "").replace("’", "")).strip()


# ---------- samples and simple measures ----------

def audio(src, t0, t1, keep=None):
    """mono 16 kHz samples of a file between t0 and t1 seconds. Empty if the file has no sound there."""
    w = keep or f"{TMP}/a{os.getpid()}.wav"
    t0 = max(0.0, t0)
    r = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-ss", f"{t0:.3f}", "-t", f"{max(0.05, t1 - t0):.3f}", "-i", src, "-vn", "-ac", "1", "-ar", str(SR), w], capture_output=True, text=True)
    if r.returncode or not os.path.exists(w):
        return np.zeros(0, dtype=np.float32)
    try:
        with wave.open(w) as f:
            return np.frombuffer(f.readframes(f.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    except Exception:
        return np.zeros(0, dtype=np.float32)


def envelope(x):
    """loudness in dB for every 10 ms, lightly smoothed"""
    n = int(SR * HOP)
    m = len(x) // n
    if m == 0:
        return np.zeros(0)
    db = 20 * np.log10(np.sqrt((x[:m * n].reshape(m, n) ** 2).mean(axis=1) + 1e-10))
    return np.convolve(db, np.ones(3) / 3, mode="same")


def envelope_of_file(path):
    """the same envelope for a whole file, read in a stream so a two-hour render does not sit in memory"""
    p = subprocess.Popen(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", path, "-vn", "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"], stdout=subprocess.PIPE)
    n, out = int(SR * HOP), []
    while True:
        buf = p.stdout.read(n * 2 * 6000)
        if not buf:
            break
        x = np.frombuffer(buf[:len(buf) // (n * 2) * n * 2], dtype=np.int16).astype(np.float32) / 32768
        if len(x):
            out.append(20 * np.log10(np.sqrt((x.reshape(-1, n) ** 2).mean(axis=1) + 1e-10)))
    p.wait()
    db = np.concatenate(out) if out else np.zeros(0)
    return np.convolve(db, np.ones(3) / 3, mode="same") if len(db) else db


def runs_of(act):
    out, s = [], 0
    for i in range(1, len(act) + 1):
        if i == len(act) or act[i] != act[s]:
            out.append((s, i, bool(act[s])))
            s = i
    return out


def activity(db):
    """(True where there is voice, room level, voice level). The threshold sits between the room and the voice in this stretch."""
    if len(db) == 0:
        return np.zeros(0, dtype=bool), 0.0, 0.0
    noise, speech = float(np.percentile(db, 15)), float(np.percentile(db, 92))
    act = db > noise + 0.42 * (speech - noise)
    for a, b, v in runs_of(act):                      # close holes under 80 ms
        if not v and (b - a) * HOP < 0.08 and a > 0 and b < len(act):
            act[a:b] = True
    for a, b, v in runs_of(act):                      # drop blips under 40 ms
        if v and (b - a) * HOP < 0.04:
            act[a:b] = False
    return act, noise, speech


def pitch_trend(x, t_end):
    """is the voice falling, rising or level over the last 450 ms before t_end. Autocorrelation on 40 ms frames."""
    f0, n = [], int(0.04 * SR)
    for t in np.arange(max(0, t_end - 0.45), t_end - 0.04, 0.01):
        f = x[int(t * SR):int(t * SR) + n]
        if len(f) < n:
            break
        f = f - f.mean()
        if np.sqrt((f ** 2).mean()) < 0.004:
            continue
        ac = np.correlate(f, f, mode="full")[n - 1:]
        if ac[0] <= 0:
            continue
        ac = ac / ac[0]
        lo, hi = SR // 380, SR // 75
        lag = lo + int(np.argmax(ac[lo:hi]))
        if ac[lag] > 0.5:
            f0.append(SR / lag)
    if len(f0) < 6:
        return "unclear"
    h1, h2 = np.median(f0[:len(f0) // 2]), np.median(f0[len(f0) // 2:])
    return "falling" if h2 < h1 * 0.94 else "rising" if h2 > h1 * 1.06 else "level"


# ---------- words ----------

class Words:
    """Word-level timing from the local Whisper server. Starts the server if it is not already running."""

    def __init__(self):
        self.proc = None

    def up(self):
        r = subprocess.run(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", f"http://127.0.0.1:{PORT}/"], capture_output=True, text=True)
        return r.stdout.strip() in ("200", "404")

    def __enter__(self):
        if not self.up():
            self.proc = subprocess.Popen(["whisper-server", "-m", f"{ROOT}/models/ggml-large-v3.bin", "--port", str(PORT), "-l", "auto", "-mc", "0", "-sns", "-t", "8"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for _ in range(180):
                if self.up():
                    break
                time.sleep(1)
        return self

    def __exit__(self, *a):
        if self.proc:
            self.proc.kill()

    def words(self, wav, lang):
        r = subprocess.run(["curl", "-s", f"http://127.0.0.1:{PORT}/inference", "-F", f"file=@{wav}", "-F", "response_format=verbose_json", "-F", f"language={lang}",
                            "-F", "temperature=0.0", "-F", "max_len=1", "-F", "split_on_word=true"], capture_output=True, text=True, timeout=300)
        try:
            segs = json.loads(r.stdout).get("segments", [])
        except Exception:
            return []
        return [(s.get("start", 0.0), s.get("end", 0.0), NORM(s.get("text", ""))) for s in segs if NORM(s.get("text", ""))]


def lang_of(text):
    return "es" if re.search(r"[¿¡áéíóúñ]|\b(que|el|la|los|las|para|con|pero|porque|está|estoy|vamos|yo|tú|él|usted|ustedes|muy|aquí)\b", text.lower()) else "en"


def phrase_at(ws, text, expect, tail=False):
    """Index in the word list where the first (or, with tail, the last) words of a transcript line sit.
    Fuzzy, and prefers the place nearest the time the transcript gives."""
    toks = NORM(text).split()
    if not toks or not ws:
        return None
    n = min(4, len(toks))
    target = " ".join(toks[-n:] if tail else toks[:n])
    best = None
    for i in range(len(ws)):
        for m in (n, n + 1, n - 1):
            if m < 1 or i + m > len(ws):
                continue
            cand = " ".join(w[2] for w in ws[i:i + m])
            r = difflib.SequenceMatcher(None, cand, target).ratio()
            j = i + m - 1 if tail else i
            score = r - 0.06 * abs(ws[j][0] - expect)
            if r >= 0.66 and (best is None or score > best[0]):
                best = (score, j)
    return best[1] if best else None


# ---------- the editor's own handles ----------

def _gap_at(src, t, side):
    x = audio(src, t - 2.0, t + 2.0)
    if len(x) < SR:
        return None
    act, noise, speech = activity(envelope(x))
    if speech - noise < 8 or len(act) < 300:
        return None
    c = min(len(act) - 1, int(min(2.0, t) / HOP))
    if act[c]:
        return None
    if side == "in":
        on = next((i for i in range(c, len(act)) if act[i]), None)
        return None if on is None else (on - c) * HOP
    off = next((i for i in range(c, -1, -1) if act[i]), None)
    return None if off is None else (c - off) * HOP


def handles(clips, limit=140):
    """How much quiet the editor leaves before the first sound and after the last, measured at his own cuts.
    clips: [(source path, source in, source out)]. Returns (head seconds, tail seconds, how many of each were measured)."""
    os.makedirs(CACHE, exist_ok=True)
    key = str(abs(hash(tuple(sorted((c[0], round(c[1], 1)) for c in clips)))) % 10 ** 10)
    f = f"{CACHE}/handles.json"
    store = json.load(open(f)) if os.path.exists(f) else {}
    if key in store:
        return tuple(store[key])
    use = [c for c in clips if c[0] and c[2] - c[1] >= 3]
    step = max(1, len(use) // limit)
    heads, tails = [], []
    for c in use[::step]:
        h, t = _gap_at(c[0], c[1], "in"), _gap_at(c[0], c[2], "out")
        if h is not None and h < 1.5:
            heads.append(h)
        if t is not None and t < 1.5:
            tails.append(t)
    head = float(np.clip(np.median(heads), 0.04, 0.30)) if len(heads) >= 8 else 0.12
    tail = float(np.clip(np.median(tails), 0.06, 0.40)) if len(tails) >= 8 else 0.15
    store[key] = [head, tail, len(heads), len(tails)]
    json.dump(store, open(f, "w"))
    return head, tail, len(heads), len(tails)


# ---------- placing a cut ----------

_snap_cache = None


def _cache():
    global _snap_cache
    if _snap_cache is None:
        os.makedirs(CACHE, exist_ok=True)
        f = f"{CACHE}/snap.json"
        _snap_cache = json.load(open(f)) if os.path.exists(f) else {}
    return _snap_cache


def save_cache():
    if _snap_cache is not None:
        json.dump(_snap_cache, open(f"{CACHE}/snap.json", "w"))


def snap(side, src, lo, hi, t_nom, text, handle, W):
    """Place a cut near t_nom (source seconds) so that the line `text` starts cleanly (side "in") or ends cleanly ("out").
    lo..hi is the stretch of the source the timeline clip covers; the cut stays inside it.
    Returns (cut time in source seconds, info dict)."""
    key = f"{side}|{src}|{t_nom:.2f}|{lo:.2f}|{hi:.2f}|{NORM(text)[:60]}|{handle:.3f}"
    c = _cache()
    if key in c:
        return c[key][0], c[key][1]
    out = _snap(side, src, lo, hi, t_nom, text, handle, W)
    c[key] = [out[0], out[1]]
    return out


def _snap(side, src, lo, hi, t_nom, text, handle, W):
    before, after = (4.0, 6.0) if side == "in" else (7.0, 4.0)
    w0, w1 = max(lo, t_nom - before), min(hi, t_nom + after)
    wav = f"{TMP}/w{os.getpid()}.wav"
    x = audio(src, w0, w1, keep=wav)
    if len(x) < SR:
        return t_nom, {"how": "no sound to read, left at the transcript time"}
    db = envelope(x)
    act, noise, speech = activity(db)
    if speech - noise < 6:
        return t_nom, {"how": "no clear voice here, left at the transcript time"}
    ws = W.words(wav, lang_of(text))
    exp = t_nom - w0
    info = {"contrast": round(speech - noise, 1)}
    last = len(act) - 1
    if side == "in":
        i = phrase_at(ws, text, exp)
        if i is None:
            starts = [a for a, b, v in runs_of(act) if v and abs(a * HOP - exp) <= 0.7]
            if not starts:
                return t_nom, {"how": "first word not found, left at the transcript time"}
            on = min(starts, key=lambda a: abs(a * HOP - exp))
            info["how"] = "first word not found, moved to the nearest start of sound"
            s = on * HOP
        else:
            s, prev = ws[i][0], (ws[i - 1][0] if i > 0 else None)
            on = min(last, int((s + 0.04) / HOP))
            k = 0
            while on < last and not act[on] and k < 40:
                on, k = on + 1, k + 1
            while on > 0 and act[on - 1] and (prev is None or (on - 1) * HOP > prev + 0.05):
                on -= 1
            info["how"], info["word"] = "word found", ws[i][2]
        pe = on
        while pe > 0 and not act[pe - 1]:
            pe -= 1
        gap = (on - pe) * HOP
        if gap >= 0.06:
            cut = max(pe * HOP + min(0.02, gap / 2), on * HOP - handle)
            info["how"] += ", cut in the pause before it"
        else:
            a, b = max(0, int((s - 0.15) / HOP)), min(len(db), int((s + 0.05) / HOP) + 1)
            cut = (a + int(np.argmin(db[a:b]))) * HOP if b > a else s
            info["how"] += ", no pause before it"
        info.update(gap=round(gap, 3), lead=round(on * HOP - cut, 3))
    else:
        j = phrase_at(ws, text, exp - 0.8, tail=True)
        if j is None:
            ends = [b for a, b, v in runs_of(act) if v and abs(b * HOP - exp) <= 0.7]
            if not ends:
                return t_nom, {"how": "last word not found, left at the transcript time"}
            off = min(ends, key=lambda b: abs(b * HOP - exp)) - 1
            info["how"] = "last word not found, moved to the nearest end of sound"
            nxt = None
        else:
            s, nxt = ws[j][0], (ws[j + 1][0] if j + 1 < len(ws) else None)
            off = min(last, int((s + 0.03) / HOP))
            k = 0
            while off < last and not act[off] and k < 40:
                off, k = off + 1, k + 1
            while off < last and act[off + 1] and (nxt is None or (off + 1) * HOP < nxt - 0.03):
                off += 1
            info["how"], info["word"] = "word found", ws[j][2]
        nx = off + 1
        while nx < len(act) and not act[nx]:
            nx += 1
        gap = (nx - off - 1) * HOP
        if gap >= 0.06:
            cut = min(nx * HOP - min(0.02, gap / 2), (off + 1) * HOP + handle)
            info["how"] += ", cut in the pause after it"
        else:
            c0 = nxt if nxt is not None else (off + 1) * HOP
            a, b = max(0, int((c0 - 0.12) / HOP)), min(len(db), int((c0 + 0.04) / HOP) + 1)
            cut = (a + int(np.argmin(db[a:b]))) * HOP if b > a else c0
            info["how"] += ", no pause after it"
        info.update(gap=round(gap, 3), trail=round(cut - (off + 1) * HOP, 3), tone=pitch_trend(x, (off + 1) * HOP))
    info["level"] = round(float(db[min(len(db) - 1, max(0, int(cut / HOP)))] - speech), 1)
    return float(min(hi, max(lo, w0 + cut))), info
