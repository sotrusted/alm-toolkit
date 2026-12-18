#!/usr/bin/env python3
"""A word-by-word transcript of the film as it stood at the start of pass 2, made from the source sound.

  python3 words.py                 every sequence   -> exports/timeline/pass2 words.json
  python3 words.py 1.5 1.4         only these sequences (the rest of the file is left as it is)
  python3 words.py --show 1.5      print a sequence as sentences with times

Why this exists: the older transcript was made from a render and then mapped through later cuts. It loses the first
words after a cut, keeps words that were cut away, drops punctuation and doubles lines. Here every stretch of the speech
track is transcribed from its own source file, exactly the part that is in the film and nothing either side, and
every word keeps its time. A word clipped by a cut may come out whole or not at all.
Stretches are cached in exports/renders/cache/words/, so a second run only does what changed.
"""
import hashlib, json, os, re, subprocess, sys, tempfile, threading, time, wave
import numpy as np
import cut_audio, cut_model, read_prproj

OUT = "exports/timeline/pass2 words.json"
fell = []      # stretches where the older transcript's lines were kept
CACHE = "exports/renders/cache/words"
LEAD, TRAIL, WIN = 0.0, 0.0, 27.0     # no lead-in: word times are not exact enough to tell which words fall outside a stretch, so only the stretch itself is heard
PORTS = [8184, 8185]
SOUNDLESS = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".gif", ".psd")
SPANISH = set("que de la el en y los las por con una para pero como yo tu mi es no si porque cuando esto eso aqui usted nosotros ellos muy tambien ahora entonces vamos tiene tengo".split())


# A prompt makes the machine punctuate, but it sometimes repeats the prompt back instead of listening. So it is only used
# to repair a window that came back without punctuation, and the repair is only kept if it has the same words.
PROMPT = {"en": "Hello, Mr. Smith. Yes? Well, okay. It's nine, isn't it? No, I don't think so.",
          "es": "Hola, señor Quimby. ¿Sí? Bueno, vale. Son las nueve, ¿no? No, no creo."}


def server(port):
    up = lambda: subprocess.run(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", f"http://127.0.0.1:{port}/"], capture_output=True, text=True).stdout.strip() in ("200", "404")
    if up():
        return None
    # no "-mc 0": with no context allowed the punctuation prompt is ignored. Each request is one window, so nothing carries over anyway.
    p = subprocess.Popen(["whisper-server", "-m", f"{cut_audio.ROOT}/models/ggml-large-v3.bin", "--port", str(port), "-l", "auto", "-sns", "-t", "6"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(180):
        if up():
            return p
        time.sleep(1)
    raise SystemExit("the transcription server did not start")


def infer(port, wav, lang, prompt=False):
    """[(start, end, word)]: the server's own sentence segments, with the time of every word inside them"""
    cmd = ["curl", "-s", f"http://127.0.0.1:{port}/inference", "-F", f"file=@{wav}", "-F", "response_format=verbose_json", "-F", f"language={lang}", "-F", "temperature=0.0"]
    if prompt:
        cmd += ["-F", f"prompt={PROMPT.get(lang, PROMPT['en'])}"]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    try:
        segs = json.loads(r.stdout).get("segments", [])
    except Exception:
        return []
    out = []
    for sg in segs:
        for tk in sg.get("words", []):
            w = tk.get("word", "")
            if not w.strip() or w.strip().startswith("[_"):
                continue
            if (w.startswith(" ") or not out or out[-1][3] != sg["id"]) and not (out and out[-1][3] == sg["id"] and w.strip()[:1] in "'’" and len(w.strip()) <= 4):
                out.append([tk["start"], tk["end"], w.strip(), sg["id"]])
            else:                                   # a piece of the same word, or its punctuation
                out[-1][1], out[-1][2] = tk["end"], out[-1][2] + w
    return [(s, e, w) for s, e, w, _ in out]


def language(old_text):
    """the language the older transcript heard here, or auto when it heard nothing"""
    ws = re.findall(r"[a-záéíóúñ]+", old_text.lower())
    if len(ws) < 4:
        return "auto"
    return "es" if sum(w in SPANISH or any(ch in w for ch in "áéíóúñ") for w in ws) / len(ws) > 0.3 else "en"


def tidy(ws):
    """drop wrong-script words and runaway loops (the same few words over and over)"""
    ws = [w for w in ws if not any(ord(ch) > 0x2000 and not 0x2010 <= ord(ch) <= 0x2027 for ch in w[2]) and w[2].strip(" .,-")]
    out = []
    for w in ws:
        k = [re.sub(r"\W", "", x[2].lower()) for x in out[-12:]] + [re.sub(r"\W", "", w[2].lower())]
        loop = any(len(k) >= 3 * n and k[-n:] == k[-2 * n:-n] == k[-3 * n:-2 * n] for n in (1, 2, 3, 4))
        if not loop:
            out.append(w)
    return out


def stretch_words(port, src, a, b, lang_at):
    """words of one source file between a and b seconds: [(start, end, word)] in source time"""
    key = hashlib.sha1(f"{src}|{a:.2f}|{b:.2f}|v5".encode()).hexdigest()[:20]
    f = f"{CACHE}/{key}.json"
    if os.path.exists(f):
        return json.load(open(f))
    tmp = tempfile.mkdtemp()
    x = cut_audio.audio(src, a, b, keep=f"{tmp}/s.wav")
    out = []
    if len(x) > cut_audio.SR * 0.3:
        db = cut_audio.envelope(x)
        hop, n = cut_audio.HOP, len(x) / cut_audio.SR
        # windows of equal length, each broken at the quietest moment near its end, so no window is a sliver
        k = int(np.ceil(n / WIN))
        marks = [0.0]
        for i in range(1, k):
            t = n * i / k
            lo, hi = int(max(marks[-1] + 3, t - 4) / hop), int(min(n - 3, t + 4) / hop)
            marks.append((lo + int(np.argmin(db[lo:hi]))) * hop if hi > lo else t)
        marks.append(n)
        for pos, end in zip(marks, marks[1:]):
            w = f"{tmp}/w.wav"
            with wave.open(w, "wb") as fh:
                fh.setnchannels(1); fh.setsampwidth(2); fh.setframerate(cut_audio.SR)
                fh.writeframes((x[int(pos * cut_audio.SR):int(end * cut_audio.SR)] * 32767).astype(np.int16).tobytes())
            lang = lang_at(a + pos, a + end)
            got = tidy(infer(port, w, lang))
            if len(got) >= 15 and sum(g[2][-1:] in ".?!" for g in got) < max(1, len(got) / 45):
                alt = tidy(infer(port, w, lang, prompt=True))
                bare = lambda ws: [re.sub(r"\W", "", x[2].lower()) for x in ws]
                import difflib
                if alt and "quimby" not in " ".join(bare(alt)) and difflib.SequenceMatcher(None, bare(got), bare(alt), autojunk=False).ratio() > 0.85:
                    got = alt
            out += [(round(a + pos + s, 2), round(a + pos + min(e, end - pos), 2), t) for s, e, t in got if s < end - pos + 0.5]
    os.makedirs(CACHE, exist_ok=True)
    json.dump(out, open(f, "w"))
    return out


def stretches(clips):
    """the speech track as stretches of continuous source: razor cuts with nothing removed are joined"""
    out = []
    for c in read_prproj.speech(clips):
        p = out[-1] if out else None
        if p and p["path"] == c["path"] and abs(c["src_in"] - p["src_out"]) < 0.05 and abs(c["start"] - p["end"]) < 0.05:
            p["src_out"], p["end"] = c["src_out"], c["end"]
        else:
            out.append(dict(c))
    return out


def section(port, sec, clips, old):
    """[[time in the sequence, end, word]]"""
    res = []
    for c in stretches(clips):
        src = cut_model.find(c["path"])
        if not src or src.lower().endswith(SOUNDLESS) or c["end"] - c["start"] < 0.25:
            continue
        a, b = max(0.0, c["src_in"] - LEAD), c["src_out"] + TRAIL
        to_seq = lambda t: c["start"] + (t - c["src_in"])
        lang_at = lambda x, y: language(" ".join(tx for t, tx in old if to_seq(max(x, c["src_in"])) - 1 <= t < to_seq(min(y, c["src_out"]))))
        got = [[round(max(c["start"], to_seq(s)), 2), round(min(c["end"], to_seq(e)), 2), w] for s, e, w in stretch_words(port, src, a, b, lang_at)]
        # where the machine heard far less here than the older transcript did (wind, a shout, a quiet room), keep the older lines
        was = [(t, tx) for t, tx in old if c["start"] <= t < c["end"] - 0.3]
        n_was = sum(len(tx.split()) for _, tx in was)
        if n_was >= 10 and len(got) < 0.4 * n_was:
            got = []
            for i, (t, tx) in enumerate(was):
                nxt = min(was[i + 1][0] if i + 1 < len(was) else c["end"], t + 6)
                ws = tx.split()
                got += [[round(t + (nxt - t) * j / len(ws), 2), round(t + (nxt - t) * (j + 1) / len(ws), 2), w] for j, w in enumerate(ws)]
            fell.append((sec.split(" ")[0], round(c["start"]), round(c["end"])))
        res += got
    return res


def main(only):
    snap = cut_model.snapshot()
    old = {k: [(t, tx) for t, tx, _ in v] for k, v in cut_model.transcript().items()}
    todo = [k for k in snap if not only or any(k == p or k.startswith(p + " ") for p in only)]
    store = json.load(open(OUT)) if os.path.exists(OUT) else {}
    procs = [server(p) for p in PORTS]
    lock, t0 = threading.Lock(), time.time()

    def work(port):
        while True:
            with lock:
                if not todo:
                    return
                sec = todo.pop(0)
            ws = section(port, sec, snap[sec]["clips"], old.get(sec, []))
            with lock:
                store[sec] = ws
                json.dump(store, open(OUT, "w"))
                print(f"{time.time() - t0:5.0f}s  {sec.split(' ')[0]:8s} {len(ws)} words, {len(todo)} sequences to go", flush=True)

    th = [threading.Thread(target=work, args=(p,)) for p in PORTS]
    [t.start() for t in th]
    [t.join() for t in th]
    for p in procs:
        if p:
            p.kill()
    if fell:
        print(f"{len(fell)} stretches kept the older lines:", " ".join(f"{a} {b // 60}:{b % 60:02d}-{c // 60}:{c % 60:02d}" for a, b, c in fell))


def show(prefix):
    import sentences
    store = json.load(open(OUT))
    sec = next(k for k in store if k == prefix or k.startswith(prefix + " "))
    us, _ = sentences.units([(t, w, None) for t, e, w in store[sec]], lambda n: 0)
    for u in us:
        print(f'{int(u["start"]) // 60}:{u["start"] % 60:04.1f}  {u["text"]}')


if __name__ == "__main__":
    a = sys.argv[1:]
    show(a[1]) if a[:1] == ["--show"] else main(a)
