"""Correct a section's stored text: words (pass2 words.json), transcript lines and speaker rows together, with a backup of all three.

fixlines  line by line, keeping the stored (whisper) times: the default. New words that match an old word keep its time; the rest are
          spread only between matched neighbours inside the stretch. Never changes punctuation to make an edge legal.
putrange  replaces a stretch with lines that carry their own start and end. Times are spread evenly inside each line, so they are only
          as good as the times given: use it with times from a level print, never from Astra's rows (the 4.12 cut 2 fault, Dec 18 2026).
          It deletes every stored word inside the range: end the range before the next kept word.
putsec    rewrites a whole short section from (start, end, who, text) lines.

The section is named as in the words file (its name at pass 2 start; ./alm resolves a prefix to it)."""
import os, re, json, shutil, difflib
from . import core

norm = lambda w: re.sub(r"[^a-z0-9áéíóúñü]", "", w.lower())


def retime(old, lines, lo, hi):
    """old = stored words [[t0, t1, word]] of the stretch; lines = [(who, text, t0 or None, t1 or None)].
    Returns ([[t0, t1, word]] for every word of lines, number that kept a stored time or a given span)."""
    toks = [(k, w) for k, l in enumerate(lines) for w in l[1].split()]
    if not toks:
        return [], 0
    fixed, n0 = {}, 0
    for who, text, t0, t1 in lines:
        ws = text.split()
        if t0 is not None:
            st = (t1 - t0) / len(ws)
            for q in range(len(ws)):
                fixed[n0 + q] = (t0 + q * st, t0 + (q + 1) * st - 0.02)
        n0 += len(ws)
    sm = difflib.SequenceMatcher(None, [norm(w[2]) for w in old], [norm(w) for _, w in toks], autojunk=False)
    at = {}
    for m in sm.get_matching_blocks():
        for j in range(m.size):
            if norm(toks[m.b + j][1]) and (m.b + j) not in fixed:
                at[m.b + j] = (old[m.a + j][0], old[m.a + j][1])
    mono, lastt = {}, -1                                     # anchors must run forward in time, also against the given spans
    for q in sorted(set(at) | set(fixed)):
        v = fixed.get(q) or at[q]
        if v[0] >= lastt:
            mono[q] = v
            lastt = v[0]
    at = mono
    out, i = [None] * len(toks), 0
    while i < len(toks):
        if i in at:
            out[i] = at[i]
            i += 1
            continue
        j = i
        while j < len(toks) and j not in at:
            j += 1
        left = out[i - 1][1] + 0.02 if i else lo
        right = at[j][0] - 0.02 if j < len(toks) else hi
        if right - left < 0.05 * (j - i):
            right = left + 0.05 * (j - i)
        step = (right - left) / (j - i)
        for k in range(i, j):
            out[k] = (left + (k - i) * step, left + (k - i + 1) * step - 0.02)
        i = j
    return [[round(t0, 2), round(max(t1, t0 + 0.02), 2), w] for (t0, t1), (_, w) in zip(out, toks)], len(at)


class Section:
    """the three stored files of one section, loaded together and saved together"""

    def __init__(self, seq, tag):
        self.seq, self.sp = seq, f"{core.SPEAKERS}/{seq}.tsv"
        for p in (core.WORDS, core.LINES, self.sp):
            if os.path.exists(p) and not os.path.exists(p + "." + tag):
                shutil.copy(p, p + "." + tag)
        self.D = json.load(open(core.WORDS))
        self.W = self.D[seq]
        self.L = open(core.LINES).read().split("\n")
        idx = [i for i, l in enumerate(self.L) if l.split("\t")[1:2] == [seq]]
        self.first, self.last = idx[0], idx[-1]
        self.T = [l.split("\t") for l in self.L[self.first:self.last + 1]]
        self.R = [l.split("\t") for l in open(self.sp).read().split("\n") if l.strip()] if os.path.exists(self.sp) else []
        s = core.snap().get(seq)
        self.clips = sorted(core.speech(s["clips"]), key=lambda c: c["start"]) if s else []

    def src(self, t):
        c = max([c for c in self.clips if c["start"] <= t + 0.01] or self.clips[:1], key=lambda c: c["start"])
        return c["path"], c["src_in"] + t - c["start"]

    def drop(self, a, b):
        self.W = [w for w in self.W if not (a <= w[0] < b)]
        self.T = [r for r in self.T if not (a <= core.S(r[2]) < b)]
        self.R = [r for r in self.R if not (a <= core.S(r[0]) < b)]

    def add_line(self, t0, t1, who, text, prev):
        lt = min(t0 + 0.5, t0 + (t1 - t0) / 2) if (prev is not None and who != prev) else t0      # a word takes the label of the last line starting up to 0.6 s after it
        p, st = self.src(t0)
        self.T.append(["", self.seq, core.hms(lt), p, core.hms(int(st)), text])
        self.R.append([core.hms(lt), who, text])

    def save(self):
        self.W.sort(key=lambda w: w[0])
        self.T.sort(key=lambda r: core.S(r[2]))
        self.R.sort(key=lambda r: core.S(r[0]))
        bad = sum(1 for x, y in zip(self.W, self.W[1:]) if y[0] < x[0])
        self.D[self.seq] = self.W
        json.dump(self.D, open(core.WORDS, "w"), ensure_ascii=False)
        self.L[self.first:self.last + 1] = ["\t".join(r) for r in self.T]
        open(core.LINES, "w").write("\n".join(self.L))
        open(self.sp, "w").write("\n".join("\t".join(r) for r in self.R) + "\n")
        return f"{self.seq}: {len(self.W)} words, {len(self.T)} lines, {len(self.R)} speaker rows; out of order: {bad}"


def fixlines(seq, edits, tag):
    """edits = [(a, b, [(who, text) or (who, text, t0, t1)])]: a and b are stored line starts as ./alm now prints them (old-time for a
    section he has re-cut: read them from the words file). Every stored word from a up to (not including) b is replaced."""
    s = Section(seq, tag)
    kept = total = 0
    for a, b, lines in edits:
        a, b = core.S(a) - 0.06, core.S(b) - 0.06
        old = [w for w in s.W if a <= w[0] < b]
        nxt = min([w[0] for w in s.W if w[0] >= b] or [b])
        prv = max([w[1] for w in s.W if w[0] < a] or [a])
        lo = old[0][0] if old else max(a, prv)
        hi = min(old[-1][1] if old else b, nxt - 0.02)
        if hi - lo < 0.3:
            lo, hi = max(a, min(lo, prv)), min(b, nxt) - 0.02
        s.drop(a, b)
        lines = [tuple(l) + (None, None) if len(l) == 2 else tuple(l) for l in lines]
        new, k = retime(old, lines, lo, hi)
        if not new:
            continue
        total += len(new)
        kept += k
        s.W += new
        prev, n = None, 0
        for who, text, _a, _b in lines:
            ws = text.split()
            s.add_line(new[n][0], new[n + len(ws) - 1][1], who, text, prev)
            n += len(ws)
            prev = who
    print(s.save() + f"; {kept} of {total} rewritten words kept their own stored time or a given span")


def putrange(seq, blocks, tag):
    """blocks = [(a, b, [(t0, t1, who, text)])], all in seconds"""
    s = Section(seq, tag)
    for a, b, lines in blocks:
        s.drop(core.S(a) - 0.005, core.S(b))
        prev = None
        for t0, t1, who, text in lines:
            ws = text.split()
            step = (t1 - t0) / len(ws)
            s.W += [[round(t0 + i * step, 2), round(t0 + (i + 1) * step - 0.02, 2), w] for i, w in enumerate(ws)]
            s.add_line(t0, t1, who, text, prev)
            prev = who
    print(s.save())


def putsec(seq, lines, tag):
    """lines = [(start, end, who, text)] for the whole section"""
    s = Section(seq, tag)
    s.W, s.T, s.R = [], [], []
    prev = None
    for a, b, who, text in lines:
        ws = text.split()
        step = (b - a) / len(ws)
        s.W += [[round(a + i * step, 2), round(a + (i + 1) * step - 0.02, 2), w] for i, w in enumerate(ws)]
        s.add_line(a, b, who, text, prev)
        prev = who
    print(s.save())
