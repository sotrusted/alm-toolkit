"""Cheap check of a current-time page: render the section as it stands in the project, transcribe that render locally
(free), and see whether each row's words are heard at the row's time.  python3 validate_now.py "4.4 10-9 Hosts"
Rows in Spanish that the local model garbles come out 'not confirmed', which is not the same as wrong; a row is
'shifted' only when its words are found clearly better at another time."""
import sys, os, json, glob, re, unicodedata, tempfile, subprocess
import read_prproj, pass2, watch, words

def norm(s):
    s = unicodedata.normalize("NFD", s.lower())
    return [w for w in re.sub(r"[^a-z0-9 ]", " ", "".join(c for c in s if unicodedata.category(c) != "Mn")).split() if len(w) >= 3]

def main(prefix):
    f = [x for x in glob.glob("exports/dashboards/now-rows/*.json") if os.path.basename(x).lower().startswith(prefix.lower())][0]
    d = json.load(open(f))
    live = read_prproj.read(); film = pass2.film(live)
    clips = film[d["sequence"]]["clips"]
    work = tempfile.mkdtemp(prefix="validate_now_")
    end = watch.render(clips, work)
    wav = f"{work}/a.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", f"{work}/clip.mp4", "-vn", "-ac", "1", "-ar", "16000", wav], check=True)
    port = words.PORTS[0]; words.server(port)
    W = []
    for a in range(0, int(end) + 1, 240):          # four-minute pieces keep the local model from drifting
        W += words.stretch_words(port, wav, float(a), float(min(end, a + 240)), (lambda *x: "auto"))
    heard = [(t, n) for t, e, w in W for n in norm(w)]
    def score(t, toks):
        win = {n for x, n in heard if t - 2.0 <= x <= t + 7.0}
        return sum(1 for k in toks if k in win) / len(toks)
    ok = shifted = weak = 0
    for t, who, text in d["rows"]:
        toks = norm(text)[:8]
        if len(toks) < 3:
            continue
        here = score(t, toks)
        best, off = max((score(t + o / 2, toks), o / 2) for o in range(-20, 21))
        if here >= 0.5:
            ok += 1
        elif best >= 0.6 and best - here >= 0.3 and abs(off) > 1.5:
            shifted += 1
            print(f"SHIFTED {int(t)//60}:{t%60:04.1f} heard {off:+.1f}s away ({here:.2f} -> {best:.2f}): {text[:70]}")
        else:
            weak += 1
            print(f"not confirmed {int(t)//60}:{t%60:04.1f} ({here:.2f}): {text[:70]}")
    print(f"{d['sequence']}: render {int(end)//60}:{end%60:04.1f}; rows with words at their time {ok}, shifted {shifted}, not confirmed {weak}")

if __name__ == "__main__":
    main(sys.argv[1])
