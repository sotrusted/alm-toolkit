"""Scan a scrub reel for text that must not be uploaded: runs of digits that look like phone numbers, and email addresses.
Frames are read at 3 per second of reel (every 1.3 s of footage at 4x) with Apple's on-device text reader.
Prints each hit as part label + clip time, with the digits masked."""
import sys, os, re, json, subprocess, glob, shutil
name = sys.argv[1]; here = "./exports/astra/work/scrub scan"; os.makedirs(here, exist_ok=True)
if not os.path.exists(os.path.join(here, "ocr")): subprocess.run(["swiftc", "-O", "./scrub_ocr.swift", "-o", os.path.join(here, "ocr")], check=True)
B = "./exports/astra/blurred/"
m = json.load(open(B + f"scrub {name}.json")); d = os.path.join(here, "f_" + name.replace(" ", "_"))
shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
subprocess.run(["ffmpeg", "-v", "quiet", "-i", B + f"scrub {name}.mp4", "-vf", "fps=3,crop=iw:ih-0:0:0", os.path.join(d, "%05d.jpg")])
fs = sorted(glob.glob(d + "/*.jpg")); out = ""
for i in range(0, len(fs), 200):
    out += subprocess.run([os.path.join(here, "ocr")] + fs[i:i + 200], capture_output=True, text=True).stdout
hits = {}
for line in out.splitlines():
    f, _, txt = line.partition("\t"); t = (int(f[:5]) - 1) / 3.0
    part = [p for p in m["parts"] if p["reel"] <= t + 0.01][-1]; ct = part["a"] + (t - part["reel"]) * m.get("speed", 4)
    if re.match(r"^[A-Z]{1,2}\d{1,2} \d+:\d\d$", txt.strip()): continue          # the burned-in label
    digits = re.sub(r"\D", "", txt)
    kind = "PHONE-LIKE" if (len(digits) >= 10 or re.search(r"\d{3}\D{0,2}\d{3}\D{0,2}\d{4}", txt)) else ("7+ DIGITS" if len(digits) >= 7 else ("EMAIL" if "@" in txt else None))
    if kind: hits.setdefault((part["code"], kind), []).append(ct)
for (code, kind), L in sorted(hits.items()):
    print(f"  {name}: {code} {kind} at clip time " + ", ".join(f"{int(x)//60}:{int(x)%60:02d}" for x in sorted(set(int(v) for v in L))[:12]) + (" ..." if len(L) > 12 else ""))
print(f"{name}: frames {len(fs)}, text lines {len(out.splitlines())}, hits {sum(len(v) for v in hits.values())}")
shutil.rmtree(d, ignore_errors=True)
