"""Index of what Tom typed in a Claude Code session transcript (.jsonl): line number, time, text. For handoffs: every standing
instruction can then be cited as transcript line N. Private values are masked in the index; the transcript itself is not changed."""
import json, re, os
from . import core


def _names():
    """name patterns to mask, from private_patterns.local.tsv (regex, tab, replacement). The file is not committed: the patterns spell the names"""
    f = os.path.join(core.ROOT, "private_patterns.local.tsv")
    if not os.path.exists(f):
        return []
    return [l.rstrip("\n").split("\t") for l in open(f) if "\t" in l and not l.startswith("#")]


def mask(s):
    for pat, to in _names():
        s = re.sub(pat, to, s)
    s = re.sub(r"\(?\b\d{3}\)?[\s\-\.]\d{3}[\s\-\.]\d{4}\b", "[number]", s)
    s = re.sub(r"[\w\.\-]+@[\w\-]+\.[a-z]{2,}", "[email]", s)
    return s


def messages(path):
    """([(line, time, text, how)], [(line, time)] of compactions). how = typed (a turn) or queued (sent while a turn was running)"""
    out, compacts, seen = [], [], set()
    with open(path, "r", errors="replace") as f:
        for i, line in enumerate(f, 1):
            head = line[:4000]
            if '"queued_command"' in head:
                try:
                    d = json.loads(line)
                except Exception:
                    continue
                a = d.get("attachment", {})
                if a.get("type") == "queued_command" and a.get("commandMode") == "prompt" and (a.get("origin") or {}).get("kind") == "human":
                    key = a.get("source_uuid") or a.get("prompt")
                    if key not in seen:
                        seen.add(key)
                        out.append((i, a.get("timestamp") or d.get("timestamp", ""), mask(re.sub(r"\s+", " ", str(a.get("prompt", "")))), "queued"))
                continue
            if '"type":"user"' not in head and '"type":"user"' not in line[-4000:]:
                continue
            try:
                d = json.loads(line)
            except Exception:
                continue
            if d.get("type") != "user":
                continue
            ts = d.get("timestamp", "")
            c = d.get("message", {}).get("content")
            if d.get("isCompactSummary") or (isinstance(c, str) and c.startswith("This session is being continued")):
                compacts.append((i, ts))
                continue
            if d.get("isMeta") or d.get("toolUseResult") is not None:
                continue
            if isinstance(c, list):
                if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c):
                    continue
                c = " ".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
            txt = re.sub(r"<system-reminder>.*?</system-reminder>|<ide_opened_file>.*?</ide_opened_file>|<ide_selection>.*?</ide_selection>", "", c or "", flags=re.S)
            txt = re.sub(r"<task-notification>.*?</task-notification>", "", txt, flags=re.S).strip()
            if not txt or txt.startswith(("<local-command", "<command-name>", "Caveat:", "[Request interrupted", "This session is being continued", "This is a check-in, not a completion")):
                continue
            key = (ts[:19], txt[:80])
            if key in seen:
                continue
            seen.add(key)
            out.append((i, ts, mask(re.sub(r"\s+", " ", txt)), "typed"))
    out.sort()
    return out, compacts


def index(path, outdir="exports/notes/handoff", width=700):
    os.makedirs(outdir, exist_ok=True)
    out, compacts = messages(path)
    a = f"{outdir}/user messages (transcript index).tsv"
    open(a, "w").write("line\ttime (UTC)\thow\tmessage\n" + "\n".join(f"{i}\t{ts}\t{how}\t{t[:width]}" for i, ts, t, how in out) + "\n")
    b = f"{outdir}/compactions.tsv"
    open(b, "w").write("line\ttime (UTC)\n" + "\n".join(f"{i}\t{ts}" for i, ts in compacts) + "\n")
    print(f"{len(out)} messages from Tom ({sum(1 for o in out if o[3] == 'queued')} sent mid-turn), {len(compacts)} compactions")
    print(os.path.abspath(a))
    print(os.path.abspath(b))
    return out, compacts


def around(path, line, k=12, width=500):
    """readable text of the transcript entries from line - k to line + k: who, time, and the words (tool calls by name only)"""
    out = []
    with open(path, "r", errors="replace") as f:
        for i, raw in enumerate(f, 1):
            if i < line - k:
                continue
            if i > line + k:
                break
            try:
                d = json.loads(raw)
            except Exception:
                continue
            ts = (d.get("timestamp") or "")[:19]
            a = d.get("attachment") or {}
            if a.get("type") == "queued_command" and a.get("commandMode") == "prompt":
                out.append((i, ts, "TOM (mid-turn)", str(a.get("prompt", ""))))
                continue
            m = d.get("message") or {}
            c = m.get("content")
            if d.get("type") not in ("user", "assistant") or c is None:
                continue
            who = "TOM" if d.get("type") == "user" else "CLAUDE"
            if isinstance(c, str):
                parts = [c]
            else:
                parts = []
                for b in c:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "text":
                        parts.append(b.get("text", ""))
                    elif b.get("type") == "tool_use":
                        parts.append(f"[tool {b.get('name')}: {str(b.get('input', {}).get('description') or b.get('input', ''))[:120]}]")
                    elif b.get("type") == "tool_result":
                        who = "TOOL RESULT"
                        r = b.get("content")
                        parts.append(r if isinstance(r, str) else " ".join(x.get("text", "") for x in r if isinstance(x, dict)) if isinstance(r, list) else "")
            txt = re.sub(r"<system-reminder>.*?</system-reminder>", "", " ".join(parts), flags=re.S)
            txt = mask(re.sub(r"\s+", " ", txt)).strip()
            if txt:
                out.append((i, ts, who, txt))
    for i, ts, who, txt in out:
        print(f"L{i} {ts} {who}: {txt[:width]}" + (" [...]" if len(txt) > width else ""))
    return out
