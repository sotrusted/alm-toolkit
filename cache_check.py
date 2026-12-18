"""Premiere's conformed-sound cache against the source files. Reads the project and the cache; writes nothing.
Two different source files can end up pointing at one cache file (Panasonic clip numbers repeat across folders);
Premiere then plays the wrong sound for one of them.  python3 cache_check.py [--film]   (--film: only clips in the film)"""
import sys, subprocess, os, re, collections, time
import read_prproj, pass2

def main():
    root, I, U = read_prproj.load(read_prproj.DEFAULT)
    print("project saved", time.strftime("%H:%M:%S %b %d", time.localtime(os.path.getmtime(read_prproj.DEFAULT))))
    seqs = read_prproj.read(); used = collections.defaultdict(list)
    for n, e in pass2.film(seqs).items():
        for c in e["clips"]:
            if c["track"].startswith("A"): used[c["path"]].append(f'{n[:16]} {int(c["start"])//60}:{int(c["start"]%60):02d}')
    by = collections.defaultdict(dict)
    for m in root:
        if m.tag != "Media" or m.find("AudioStream") is None: continue
        a = I.get(m.find("AudioStream").get("ObjectRef"))
        cp = (a.findtext("ConformedAudioPath") or "") if a is not None else ""
        if not cp.endswith(".cfa"): continue
        rps = [x.text for x in m.findall("RelativePath")] + [m.findtext("ActualMediaFilePath") or ""]
        full = next((x for x in rps if x and x.startswith("/")), None) or re.sub(r"^(\.\./)+", "/", rps[0] if rps else "")
        by[cp][full] = len(re.findall("channellabel", a.findtext("AudioChannelLayout") or ""))
    dur = lambda f: float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", f], capture_output=True, text=True).stdout or 0)
    bad = missing = shared = 0
    for cp, files in sorted(by.items()):
        infilm = {f: [u for p, v in used.items() if f.endswith(p) for u in v] for f in files}
        if "--film" in sys.argv and not any(infilm.values()): continue
        if len(files) > 1: shared += 1
        if not os.path.exists(cp):
            missing += 1
            if any(infilm.values()): print("no cache file yet:", os.path.basename(cp), "|", "; ".join(sorted({u for v in infilm.values() for u in v})[:4]))
            continue
        if len(files) < 2 and "--all" not in sys.argv: continue
        rate = int(re.search(r" (\d+)(_\d+)?\.cfa$", cp).group(1)); sz = os.path.getsize(cp)
        for f, lay in files.items():
            if not os.path.exists(f) or not lay: continue
            d = dur(f); cd = sz / (4 * lay * rate)
            if abs(cd - d) > max(3, 0.02 * d):
                bad += 1
                print(f"WRONG SOUND  {os.path.basename(cp)}: holds {cd:.0f} s, but {f.split('/')[-2]}/{f.split('/')[-1]} is {d:.0f} s | in film: " + ("; ".join(infilm[f][:4]) or "no"))
    print(f"cache files named in the project {len(by)}; shared by two source files {shared}; not on disk {missing}; files with a cache of the wrong length {bad}")

if __name__ == "__main__":
    main()
