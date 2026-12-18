"""Shared names: where things live, time parsing, finding a section, the page data of a section."""
import os, sys, json, glob, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

WORDS = "exports/timeline/pass2 words.json"          # {section: [[t0, t1, word]]} in the time of the sequence at pass 2 start
LINES = "exports/timeline/pass2 transcript.tsv"      # tab: "", section, h:mm:ss, clip path, clip time, text
SPEAKERS = "exports/dashboards/speakers"             # <section>.tsv: time, WHO, text
DATA = "exports/dashboards/data"                     # <n>.json: the cuts of a section (page data)
BACKUP = "exports/dashboards/data-before-story-cuts"
NOWROWS = "exports/dashboards/now-rows"              # written by build_dashboards.py: rows and cuts in current sequence time
SHEETS = "exports/sheets"
SCOPE = "exports/markers/scope.json"
PENDING = "exports/markers/pending.json"
APPLIED = "exports/markers/applied.json"


def S(t):
    """seconds from 83.2, "83.2", "1:23.2" or "0:01:23.2" """
    if isinstance(t, (int, float)):
        return float(t)
    p = [float(x) for x in str(t).strip().split(":")]
    return sum(v * 60 ** i for i, v in enumerate(reversed(p)))


def F(t, places=1):
    t = max(0.0, float(t))
    m, s = divmod(round(t, places), 60)
    return f"{int(m)}:{s:0{3 + places if places else 2}.{places}f}"


def hms(t):
    return f"{int(t) // 3600}:{int(t) % 3600 // 60:02d}:{t % 60:04.1f}"


def num(name):
    return tuple(int(x) for x in name.split(" ")[0].split(".") if x.isdigit())


_P = {}


def project():
    import read_prproj
    if "seqs" not in _P:
        _P["seqs"] = read_prproj.read()
    return _P["seqs"]


def film():
    import pass2
    if "film" not in _P:
        _P["film"] = pass2.film(project())
    return _P["film"]


def snap():
    import pass2
    if "snap" not in _P:
        _P["snap"] = {k: v for k, v in json.load(open(pass2.SNAP)).items() if isinstance(v, dict)}      # "_master_s" is a number
    return _P["snap"]


def saved():
    import read_prproj
    return time.strftime("%H:%M:%S", time.localtime(os.path.getmtime(read_prproj.DEFAULT)))


def pick(names, prefix):
    """the one name a prefix means: "4.16" is 4.16, never 4.16.1; a longer prefix ("4.4 10-9 hecto") picks among same numbers"""
    names = list(names)
    hit = [n for n in names if n == prefix] or [n for n in names if n.split(" ")[0] == prefix] or [n for n in names if n.startswith(prefix)]
    if len(hit) == 1:
        return hit[0]
    if not hit:
        raise SystemExit(f'no section starts with "{prefix}"')
    raise SystemExit(f'"{prefix}" could be: ' + " | ".join(hit) + "   (give more of the name)")


def find(prefix):
    """full sequence name for a prefix, sections in the film first"""
    f = [n for n in film() if not n.startswith("_")]
    try:
        return pick(f, prefix)
    except SystemExit:
        return pick(project(), prefix)


def old_name(name):
    """the section's name in the pass 2 snapshot, the words file and its page data. He renames sections (the dinner went from 4.4 to
    4.5 on Dec 17 2026), so match on the sequence's id first, then on the name, then on the number."""
    s = snap()
    uid = project().get(name, {}).get("uid")
    hit = [k for k in s if uid and s[k].get("uid") == uid]
    if hit:
        return hit[0]
    return name if name in s else next((k for k in s if k.split(" ")[0] == name.split(" ")[0]), None)


def live_name(old):
    """the name a section from the snapshot (or a page's "sequence") has in the project now, or None if it is gone"""
    seqs, s = project(), snap()
    uid = s.get(old, {}).get("uid")
    hit = [k for k in seqs if uid and seqs[k].get("uid") == uid]
    return hit[0] if hit else (old if old in seqs else None)


def speech(clips):
    import read_prproj
    return read_prproj.speech(clips) or [c for c in clips if c["track"][0] == "V"]


def page(name, must=True):
    """(path, data) of the page data whose sequence is this section"""
    for p in sorted(glob.glob(f"{DATA}/*.json")):
        try:
            d = json.load(open(p))
        except Exception:
            continue
        if d.get("sequence") in (name, old_name(name)) and not d.get("turns"):
            return p, d
    if must:
        raise SystemExit(f"no page data for {name} in {DATA}")
    return None, None


def nowrows(name):
    for p in glob.glob(f"{NOWROWS}/*.json"):
        r = json.load(open(p))
        if r.get("sequence") == name:
            return r
    return None


def words_now(name):
    """[(t, word, clip)] in current sequence time (now.py's mapping through source time)"""
    import now
    return now.now(name, film())[1]


def scope():
    return json.load(open(SCOPE)).get("from") if os.path.exists(SCOPE) else None


def scope_also():
    """single sections before "from" that are released too (the second sweep, Dec 18 2026)"""
    return json.load(open(SCOPE)).get("also", []) if os.path.exists(SCOPE) else []


def in_scope(name, s=None, also=None):
    s = scope() if s is None else s
    also = scope_also() if also is None else also
    return not s or num(name) >= num(s) or any(num(name) == num(a) for a in also)
