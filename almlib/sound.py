"""The sound of a section as cut now: level print, pauses around a time, a fresh local transcription of a window.
A cut edge is placed with these, never on word times (CLAUDE.md, Dec 18 2026)."""
import os, subprocess
from . import core


def _sound(name):
    import edge_check
    seq = core.project()[name]
    db, bounds = edge_check.sound(seq)
    return edge_check, db, bounds, edge_check.workdir(seq)


def _row(ec, db, s):
    i = lambda t: min(len(db) - 1, int(t / ec.STEP))
    return [int(max(db[i(s + k / 10)], db[min(len(db) - 1, i(s + k / 10) + 1)])) for k in range(10)]


def levels(name, a, b):
    """one line per second, ten columns of 0.1 s (dB, the louder of the two 50 ms steps), with the words at their current time"""
    ec, db, bounds, _ = _sound(name)
    ws = core.words_now(name)
    print(f"{name}   saved {core.saved()}   his cuts in range: " + " ".join(core.F(x, 2) for x in bounds if a <= x <= b))
    for s in range(int(a), int(b) + 1):
        if s * 1.0 >= len(db) * ec.STEP:
            break
        print(f"{core.F(s, 0):>6} {s:5d} ", " ".join(f"{x:4d}" for x in _row(ec, db, s)), "  ", " ".join(f"{w}@{t:.1f}" for t, w, _ in ws if s <= t < s + 1))


def hear(name, a, b, lang="en"):
    """fresh local transcription of [a, b] of the section as cut: [(t, word)] in sequence time. Free. Word times are good to 0.2 to 0.4 s."""
    import words
    _, _, _, d = _sound(name)
    wav = f"{d}/win.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{a:.2f}", "-t", f"{b - a:.2f}", "-i", f"{d}/clip.mp4", "-ac", "1", "-ar", "16000", wav], check=True)
    port = words.PORTS[0]
    p = words.server(port)
    try:
        return [(a + x[0], x[2]) for x in words.tidy(words.infer(port, wav, lang))]
    finally:
        if p:
            p.terminate()


def probe(name, times, reach=2.5, lang="en", span=7.5):
    """for each time: his cuts nearby, the pauses within reach, what a fresh local pass hears either side, and the stored words"""
    ec, db, bounds, _ = _sound(name)
    ws = core.words_now(name)
    print(f"{name}   saved {core.saved()}")
    for t in times:
        runs, spread = ec.pauses(db, t, reach=reach)
        v, to, _, _ = ec.judge(db, t, bounds)
        got = hear(name, max(0, t - span), t + span, lang)
        near = [x for x in bounds if abs(x - t) <= reach]
        print(f"\n{core.F(t, 2)} ({t:.2f})  verdict {v}" + (f" -> {to:.2f}" if v in ("NEAR", "HIS") and to is not None else "") + f"   spread {spread:.0f} dB")
        print("   his cuts:", " ".join(f"{x:.2f}" for x in near) or "none within reach")
        print("   pauses:  ", " ".join(f"{x:.2f}-{y:.2f}" for x, y in runs) or "none within reach")
        print("   heard:   ", " ".join(f"{w}@{x:.1f}" for x, w in got if t - 4 <= x <= t + 4))
        print("   stored:  ", " ".join(f"{w}@{x:.1f}" for x, w, _ in ws if t - 3 <= x <= t + 3))
