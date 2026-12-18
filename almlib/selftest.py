"""Checks that can fail, on made-up data (no project needed), plus a smoke test on the live project with --project.
Every verb that is promoted gets a check here."""
import os, sys, traceback
from . import core


def t_times():
    assert core.S("1:23.5") == 83.5 and core.S(83.5) == 83.5 and core.S("0:01:23.5") == 83.5
    assert core.F(83.5) == "1:23.5" and core.F(83.456, 2) == "1:23.46" and core.F(5, 0) == "0:05"
    assert core.hms(3723.4) == "1:02:03.4"


def t_pick():
    names = ["4.16 the the host show", "4.16.1 the host show monkey", "4.4 10-9 courthouse", "4.4 10-9 hosts house"]
    assert core.pick(names, "4.16") == names[0] and core.pick(names, "4.16.1") == names[1]
    assert core.pick(names, "4.4 10-9 hecto") == names[3]
    try:
        core.pick(names, "4.4")
    except SystemExit:
        pass
    else:
        raise AssertionError("an ambiguous prefix must stop, not guess")
    assert core.num("4.12.3 massage") == (4, 12, 3) and core.num("4.9 x") < core.num("4.12 y")


def clip(start, end, src, path="a.mp4", track="V1"):
    return dict(start=start, end=end, src_in=src, src_out=src + end - start, path=path, track=track, name=os.path.basename(path))


def t_taken():
    from . import taken
    old = [clip(0, 100, 0)]
    assert taken.left(old, old, 10, 20) == 1.0
    cutout = [clip(0, 10, 0), clip(10, 90, 20)]                 # he removed source 10 to 20
    assert taken.left(old, cutout, 10, 20) < 0.05               # one sample may sit on the 0.05 s tolerance at his cut
    assert 0.4 < taken.left(old, cutout, 5, 15) < 0.6
    assert taken.verdict(0.0, True) == "TOOK" and taken.verdict(0.5, True) == "PART" and taken.verdict(1.0, True) == "LEFT" and taken.verdict(1.0, False) == "untouched"


def t_to_old():
    from . import cuts
    was = [clip(0, 100, 0)]
    assert abs(cuts.to_old(42.0, was, was) - 42.0) < 1e-6
    live = [clip(0, 10, 0), clip(10, 90, 20)]                   # 10 s removed at 10
    assert abs(cuts.to_old(5.0, live, was) - 5.0) < 1e-6
    assert abs(cuts.to_old(30.0, live, was) - 40.0) < 1e-6
    assert abs(cuts.to_old(10.0, live, was) - 20.0) < 0.03      # an edge on his cut maps to the later side
    assert cuts.to_old(5.0, [clip(0, 10, 0, path="new.mp4")], was) is None


def t_edges():
    import numpy as np, edge_check as ec
    n = int(20 / ec.STEP)
    rng = np.random.default_rng(1)
    db = -20 + rng.normal(0, 1.5, n)                            # speech
    for p in (2.0, 5.0, 8.0, 10.5, 16.0):                       # with a 0.4 s pause now and then, as real talk has
        db[int(p / ec.STEP):int((p + 0.4) / ec.STEP)] = -60
    assert ec.judge(db, 5.2)[0] == "OK"
    v, to, _, run = ec.judge(db, 4.6)
    assert v == "NEAR" and 5.0 <= to <= 5.4, (v, to)
    assert ec.judge(db, 13.5)[0] == "NONE"
    v, to, _, _ = ec.judge(db, 13.5, bounds=[13.6])
    assert v == "HIS" and to == 13.6
    lone = -20 + rng.normal(0, 1.5, n)                          # KNOWN LIMIT: one short pause in 12 s of unbroken talk is not seen,
    lone[int(5.0 / ec.STEP):int(5.4 / ec.STEP)] = -60           # because under 5% of the window is quiet. Such an edge reads NONE:
    assert ec.judge(lone, 5.2)[0] == "NONE"                     # settle it with ./alm levels. If this fails, the detector was improved.
    flat = -20 + rng.normal(0, 0.5, n)                          # a noisy scene with no quiet: nothing may be called a pause
    assert ec.pauses(flat, 5.0)[0] == []


def t_retime():
    from . import fixtext
    old = [[10.0, 10.3, "the"], [10.4, 10.9, "dairy"], [11.0, 11.4, "job."], [12.0, 12.5, "Okay?"]]
    new, kept = fixtext.retime(old, [("H", "the first lover. Okay?", None, None)], 10.0, 12.5)
    assert [w[2] for w in new] == ["the", "first", "lover.", "Okay?"]
    assert new[0][:2] == [10.0, 10.3] and new[3][:2] == [12.0, 12.5] and kept == 2          # matched words keep their stored time
    assert all(a[0] <= b[0] for a, b in zip(new, new[1:])) and 10.3 <= new[1][0] and new[2][1] <= 12.0
    new, kept = fixtext.retime(old, [("H", "uno dos", 10.5, 11.5)], 10.0, 12.5)             # a given span is used as given
    assert abs(new[0][0] - 10.5) < 0.01 and abs(new[1][1] - 11.48) < 0.02 and kept == 2


def t_empties():
    from . import state
    cl = [clip(0, 10, 0), clip(40, 50, 10), clip(50.5, 60, 20)]
    assert state.empties(cl, 60) == [(10, 40)]
    assert state.empties(cl, 30) == []                          # past the part of the sequence the master uses


def t_private():
    from . import cuts
    hit = lambda s: [tag for tag, rx in cuts.PRIVATE if rx.search(s)]
    assert "number" in hit("call me on 555 010 0199 tonight")
    assert "street" in hit("he lives at 12 Example Street now")
    assert "titled name" in hit("and then Mr. Example came in")
    assert hit("We don't abuse animals, we only offer the blood.") == []


def t_transcript():
    import json, tempfile
    from . import transcript
    rows = [{"type": "user", "timestamp": "2026-01-01T00:00:00Z", "message": {"role": "user", "content": "cut it harder, call 555-010-0199"}},
            {"type": "user", "timestamp": "2026-01-01T00:01:00Z", "message": {"role": "user", "content": [{"type": "tool_result", "content": "x"}]}},
            {"type": "user", "timestamp": "2026-01-01T00:02:00Z", "isCompactSummary": True, "message": {"role": "user", "content": "This session is being continued from"}},
            {"type": "attachment", "timestamp": "2026-01-01T00:03:00Z", "attachment": {"type": "queued_command", "commandMode": "prompt", "origin": {"kind": "human"}, "prompt": "be thorough", "source_uuid": "a"}},
            {"type": "attachment", "timestamp": "2026-01-01T00:03:00Z", "attachment": {"type": "queued_command", "commandMode": "prompt", "origin": {"kind": "human"}, "prompt": "be thorough", "source_uuid": "a"}},
            {"type": "attachment", "timestamp": "2026-01-01T00:04:00Z", "attachment": {"type": "queued_command", "commandMode": "task-notification", "origin": {"kind": "task-notification"}, "prompt": "<task-notification>x</task-notification>"}}]
    f = tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False)
    f.write("\n".join(json.dumps(r, separators=(",", ":")) for r in rows))
    f.close()
    out, compacts = transcript.messages(f.name)
    os.remove(f.name)
    assert [(o[0], o[3]) for o in out] == [(1, "typed"), (4, "queued")], out          # tool results, notifications and repeats are not his words
    assert "[number]" in out[0][2] and "555" not in out[0][2] and compacts == [(3, "2026-01-01T00:02:00Z")]


def t_levels():
    from . import cuts
    try:
        import json, tempfile
        cuts.LEVELS.index("Story")
    except ValueError:
        raise AssertionError("levels changed")
    assert cuts._title("4.25 host on friend") == "4.25 Host on Friend"


class sandbox:
    """point the library at a made-up section in a temp folder, and put everything back after"""

    def __enter__(self):
        import tempfile, json
        self.keep = {k: getattr(core, k) for k in ("WORDS", "LINES", "SPEAKERS", "DATA", "BACKUP")}
        self.P = dict(core._P)
        d = self.d = tempfile.mkdtemp(prefix="alm-selftest-")
        core.WORDS, core.LINES, core.SPEAKERS, core.DATA, core.BACKUP = f"{d}/words.json", f"{d}/lines.tsv", d, f"{d}/data", f"{d}/backup"
        os.makedirs(core.DATA)
        n = self.name = "9.9 test section"
        json.dump({n: [[0.0, 0.4, "Hello"], [0.5, 0.9, "wrld."], [2.0, 2.4, "Bye."]], "9.8 other": [[0.0, 0.3, "Stay."]]}, open(core.WORDS, "w"))
        rows = [["", "9.8 other", "0:00:00.0", "o.mp4", "0:00:00", "Stay."], ["", n, "0:00:00.0", "x/clip.mp4", "0:00:00", "Hello wrld."],
                ["", n, "0:00:02.0", "x/clip.mp4", "0:00:02", "Bye."], ["", "9.99 after", "0:00:00.0", "o.mp4", "0:00:00", "Also stay."]]
        open(core.LINES, "w").write("\n".join("\t".join(r) for r in rows))
        open(f"{d}/{n}.tsv", "w").write("0:00:00.0\tDON\tHello wrld.\n0:00:02.0\tDON\tBye.\n")
        core._P.clear()
        core._P["snap"] = {n: {"uid": "u1", "duration_s": 100.0, "clips": [clip(0, 100, 0, "x/clip.mp4", "A1")]}}
        core._P["seqs"] = {n: {"uid": "u1", "duration_s": 90.0, "clips": [clip(0, 10, 0, "x/clip.mp4", "A1"), clip(10, 90, 20, "x/clip.mp4", "A1")]}}   # he removed source 10 to 20
        return self

    def __exit__(self, *a):
        import shutil
        for k, v in self.keep.items():
            setattr(core, k, v)
        core._P.clear()
        core._P.update(self.P)
        shutil.rmtree(self.d, ignore_errors=True)


def quiet(fn, *a, **k):
    import io, contextlib
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*a, **k)


def t_fixlines_files():
    import json
    from . import fixtext
    with sandbox() as sb:
        quiet(fixtext.fixlines, sb.name, [("0:00.0", "0:02.0", [("TOM", "Hello world.")])], "bak")
        W = json.load(open(core.WORDS))
        assert [w[2] for w in W[sb.name]] == ["Hello", "world.", "Bye."] and W[sb.name][0][:2] == [0.0, 0.4] and W[sb.name][2][:2] == [2.0, 2.4]
        assert 0.4 <= W[sb.name][1][0] and W[sb.name][1][1] <= 2.0, "a new word must sit between its stored neighbours"
        assert W["9.8 other"] == [[0.0, 0.3, "Stay."]], "another section's words changed"
        L = open(core.LINES).read().split("\n")
        assert L[0].endswith("Stay.") and L[-1].endswith("Also stay.") and len(L) == 4, "another section's lines moved"
        assert any(l.endswith("Hello world.") for l in L) and not any("wrld" in l for l in L)
        R = open(f"{core.SPEAKERS}/{sb.name}.tsv").read()
        assert "TOM\tHello world." in R and "DON\tBye." in R
        for p in (core.WORDS, core.LINES, f"{core.SPEAKERS}/{sb.name}.tsv"):
            assert os.path.exists(p + ".bak") and "wrld" in open(p + ".bak").read(), "no backup of the text as it was"


def t_cuts_files():
    import json, glob
    from . import cuts
    with sandbox() as sb:
        spec = {"note": "n", "cuts": [{"from": 30, "to": "0:35", "level": "Continuity", "title": "one", "why": "w"}]}
        quiet(cuts.write, sb.name, spec)
        path = f"{core.DATA}/9.9.json"
        d = json.load(open(path))
        v = d["sugs"]["1"]
        assert (v["from"], v["to"], v["on_sound"]) == ("0:40.00", "0:45.00", True), v        # stored in pass-2-start time: 10 s were removed before it
        assert d["exact_times"] and d["current"] and d["note_now"] == "n" and d["title"] == "9.9 Test Section"
        d["declined"] = {"1": d["sugs"].pop("1")}
        json.dump(d, open(path, "w"))
        spec["cuts"][0]["title"] = "two"
        quiet(cuts.write, sb.name, spec)
        d = json.load(open(path))
        assert list(d["sugs"]) == ["2"] and "1" in d["declined"], "a declined cut's id was reused or its record lost"
        assert glob.glob(f"{core.BACKUP}/9.9 (before *).json"), "no backup of the page data it replaced"
        quiet(cuts.withdraw, sb.name, ["2"], "test")
        d = json.load(open(path))
        assert not d["sugs"] and d["withdrawn"]["2"]["withdrawn_why"] == "test"
        quiet(cuts.reopen, sb.name, ["2", "1"])                                  # the undo of withdraw and of settle
        d = json.load(open(path))
        assert sorted(d["sugs"]) == ["1", "2"] and not d["declined"] and not d["withdrawn"] and "withdrawn_why" not in d["sugs"]["2"]
        d["withdrawn"] = ["7"]                                                   # the form older files hold: a bare list of ids
        json.dump(d, open(path, "w"))
        quiet(cuts.withdraw, sb.name, ["2"], "again")
        d = json.load(open(path))
        assert sorted(d["withdrawn"]) == ["2", "7"], "withdrawing lost the ids an older file held as a list"
        quiet(cuts.write, sb.name, dict(spec, cuts=[dict(spec["cuts"][0], title="three")]), True)
        d = json.load(open(path))
        assert "8" in d["sugs"], f"a new cut reused the id of a withdrawn one: {sorted(d['sugs'])}"
        try:
            quiet(cuts.reopen, sb.name, ["7"])
            raise AssertionError("reopened a cut whose times are not on file")
        except SystemExit:
            pass
        d["sugs"] = {}
        json.dump(d, open(path, "w"))
        for bad in ({"from": 30, "to": 35, "level": "Funny", "title": "x", "why": ""}, {"from": 30, "to": 35, "level": "Continuity", "title": "Harder: x", "why": ""}, {"from": 30, "to": 30.1, "level": "Story", "title": "x", "why": ""}):
            try:
                quiet(cuts.write, sb.name, {"cuts": [bad]})
            except SystemExit:
                continue
            raise AssertionError(f"a bad cut was accepted: {bad}")


def t_verbs():
    import importlib.util, importlib.machinery
    loader = importlib.machinery.SourceFileLoader("alm_cli", os.path.join(core.ROOT, "alm"))
    spec = importlib.util.spec_from_loader("alm_cli", loader)
    m = importlib.util.module_from_spec(spec)
    loader.exec_module(m)
    missing = [f"{v}: {s}" for v, (g, u, d, s) in m.SCRIPTS.items() if not os.path.exists(os.path.join(core.ROOT, s.split(" ", 1)[-1] if s.startswith(".venv/") else s))]
    assert not missing, "pass-through verbs point at scripts that are not there: " + ", ".join(missing)
    assert len(set(m.VERBS)) == len(m.VERBS) and not set(m.VERBS) & set(m.SCRIPTS)


def t_project():
    seqs, film = core.project(), core.film()
    assert len([n for n in film if not n.startswith("_")]) > 20, "the film has too few sections: the master was not read"
    import glob, json
    sn = core.snap()                                            # renamed = same sequence id, another name (new sequences built since are not in the snapshot)
    renamed = [n for n in film if not n.startswith("_") and n not in sn and any(v.get("uid") == seqs[n].get("uid") for v in sn.values())]
    assert renamed, "expected at least the dinner (4.4 at pass 2 start, 4.5 now) to test renamed sections on"
    for n in renamed:                                           # a renamed section must still find its words and its page
        assert core.words_now(n), f"{n}: no stored words reach it through its old name {core.old_name(n)}"
        assert core.page(n, must=False)[0], f"{n}: its page data is not found"
    for p in glob.glob(f"{core.DATA}/*.json"):
        d = json.load(open(p))
        if d.get("current") and d.get("sugs"):
            assert core.live_name(d["sequence"]), f"{p}: sequence {d['sequence']} is not in the project, by id or by name"
            for k, v in d["sugs"].items():
                assert core.S(v["to"]) > core.S(v["from"]), f"{p} cut {k}: out before in"


def t_scope():
    assert core.in_scope("4.12.3 x", "4.12.3", []) and core.in_scope("4.25 x", "4.12.3", [])
    assert not core.in_scope("4.11 x", "4.12.3", []) and core.in_scope("4.11 x", "4.12.3", ["4.11"])
    assert not core.in_scope("4.11.1 x", "4.12.3", ["4.11"]) and not core.in_scope("4.1 x", "4.12.3", ["4.11"])
    assert core.in_scope("3.1 x", "", [])


def t_panel():
    import json, tempfile
    from almlib import panel
    with tempfile.TemporaryDirectory() as d:
        w = lambda n, o: open(f"{d}/{n}.json", "w").write(json.dumps(o))
        w("20261218-1", {"page": "panel", "id": "1", "kind": "verdict", "sequence": "4.11 x ", "cut": "27", "verdict": "yes", "text": ""})
        w("20261218-2", {"page": "panel", "id": "2", "kind": "verdict", "sequence": "4.11 x", "cut": "27", "verdict": "no", "text": ""})
        w("20261218-3", {"page": "pictures", "id": "3", "text": "not the panel"})
        items = panel.sent(inbox=d)
        assert [i["id"] for i in items] == ["1", "2"], items
        v = panel.latest_verdicts(items)
        assert list(v) == [("4.11 x", "27")] and v[("4.11 x", "27")]["verdict"] == "no", v
        panel.mark_handled(items[:1], inbox=d)
        assert [i["id"] for i in panel.sent(inbox=d)] == ["2"] and len(panel.sent(True, inbox=d)) == 2


def run(project=False):
    tests = [t_times, t_scope, t_panel, t_pick, t_taken, t_to_old, t_edges, t_retime, t_empties, t_private, t_transcript, t_levels, t_fixlines_files, t_cuts_files, t_verbs] + ([t_project] if project else [])
    bad = 0
    for t in tests:
        try:
            t()
            print(f"ok    {t.__name__[2:]}")
        except Exception:
            bad += 1
            print(f"FAIL  {t.__name__[2:]}\n" + traceback.format_exc(limit=3))
    print(f"{len(tests) - bad} of {len(tests)} passed" + ("" if project else "   (add --project for the smoke test on the live project)"))
    if bad:
        raise SystemExit(1)
