// ALM cut markers. Touches sequence markers only, and only ones it made (their comments end with ALM_TAG).
// Never saves, never touches clips, tracks or anything else in the project.
var ALM_TAG = "[alm-cut]";
function almSeqs(name) { var out = [], S = app.project.sequences; for (var i = 0; i < S.numSequences; i++) if (S[i].name === name) out.push(S[i]); return out; }
function almMine(seq) {
    var M = seq.markers, out = [], m = M.getFirstMarker();
    while (m) { if (m.comments && m.comments.indexOf(ALM_TAG) >= 0) out.push(m); m = M.getNextMarker(m); }
    return out;
}
function almClear(seq) { var k = almMine(seq), M = seq.markers; for (var i = 0; i < k.length; i++) M.deleteMarker(k[i]); return k.length; }
function almSame(mine, want) {
    if (mine.length !== want.length) return false;
    for (var i = 0; i < want.length; i++) {
        var hit = false;
        for (var j = 0; j < mine.length; j++) if (Math.abs(mine[j].start.seconds - want[i].start) < 0.05 && mine[j].name === want[i].name) { hit = true; break; }
        if (!hit) return false;
    }
    return true;
}
function almApply(jsonString) {
    try {
        var d = eval("(" + jsonString + ")"), added = 0, removed = 0, same = 0, notes = [], back = "";
        if (!app.project || !app.project.name) return "waiting: no project open";
        if (d.project && app.project.name !== d.project) return "waiting: the open project is " + app.project.name + ", not " + d.project;
        for (var s = 0; s < d.sequences.length; s++) {
            var q = d.sequences[s], found = almSeqs(q.name);
            if (found.length !== 1) { notes.push(q.name + ": " + found.length + " sequences with that name, skipped"); continue; }
            var seq = found[0], M = seq.markers;
            if (almSame(almMine(seq), q.markers)) { same++; continue; }
            removed += almClear(seq);
            for (var i = 0; i < q.markers.length; i++) {
                var k = q.markers[i], m = M.createMarker(k.start);
                if (!m) { notes.push(q.name + ": createMarker gave nothing at " + k.start); continue; }
                try { m.comments = k.comment + "\n" + ALM_TAG; } catch (e0) { notes.push("comments: " + e0.toString()); }
                try { m.name = k.name; } catch (e1) { notes.push("name: " + e1.toString()); }
                try { m.end = k.end; } catch (e2) { try { var t = new Time(); t.seconds = k.end; m.end = t; } catch (e3) {} }
                try { m.setColorByIndex(k.color); } catch (e4) {}
                added++;
            }
            if (!back) { var mine = almMine(seq); if (mine.length) back = " | read back from " + q.name + ": " + mine.length + " tagged, first " + mine[0].start.seconds.toFixed(2) + " to " + mine[0].end.seconds.toFixed(2) + " '" + mine[0].name + "'"; }
        }
        return "batch " + d.batch + ": " + added + " markers laid, " + removed + " older ones replaced, " + same + " sequences already right" + back + (notes.length ? " | " + notes.join("; ") : "");
    } catch (e) { return "Error: " + e.toString() + " line " + e.line; }
}
function almApplyFile(path) {
    try { var f = new File(path); f.encoding = "UTF-8"; if (!f.open("r")) return "Error: cannot open " + path; var s = f.read(); f.close(); return almApply(s); }
    catch (e) { return "Error: " + e.toString(); }
}
function almRemoveAll() {
    try { var S = app.project.sequences, n = 0; for (var i = 0; i < S.numSequences; i++) n += almClear(S[i]); return n + " cut markers removed"; }
    catch (e) { return "Error: " + e.toString(); }
}


// ---- added Dec 18 2026: live state, go-to, Media Encoder, and (off unless panel-config.json allows it) cutting a range.
// Everything above is unchanged, so the marker loop works exactly as before.
function almLive() {
    try {
        if (!app.project || !app.project.name) return '{"project":null}';
        var s = app.project.activeSequence, o = { project: app.project.name, path: app.project.path };
        if (s) { o.sequence = s.name; o.playhead = Number(s.getPlayerPosition().seconds.toFixed(2)); o.end = Number(s.end) / 254016000000; }
        return JSON.stringify(o);
    } catch (e) { return JSON.stringify({ error: e.toString() }); }
}
function almGo(name, sec) {
    try {
        var f = almSeqs(name); if (f.length !== 1) return "Error: " + f.length + " sequences named " + name;
        if (!app.project.activeSequence || app.project.activeSequence.sequenceID !== f[0].sequenceID) app.project.openSequence(f[0].sequenceID);
        f[0].setPlayerPosition(String(Math.round(sec * 254016000000)));
        return "at " + sec;
    } catch (e) { return "Error: " + e.toString(); }
}
function almEncode(name, outPath, preset) {
    try {
        var f = almSeqs(name); if (f.length !== 1) return "Error: " + f.length + " sequences named " + name;
        if (!new File(preset).exists) return "Error: no preset file at " + preset + " (set it in exports/markers/panel-config.json)";
        app.encoder.launchEncoder();
        var id = app.encoder.encodeSequence(f[0], outPath, preset, 0, 1);   // 0 = whole sequence, 1 = remove from queue when done
        app.encoder.startBatch();
        return "queued in Media Encoder: " + outPath + " (job " + id + ")";
    } catch (e) { return "Error: " + e.toString(); }
}
// Cuts start..end out of the named sequence on every track, closing the gap. Uses the QE DOM (unofficial).
// The panel only calls this when panel-config.json has "allow_edits": true. Undo in Premiere reverses it.
function almTC(sec, fps) { var fr = Math.round(sec * fps), r = Math.round(fps), p = function (n) { return (n < 10 ? "0" : "") + n; };
    return p(Math.floor(fr / (r * 3600))) + ":" + p(Math.floor(fr / (r * 60)) % 60) + ":" + p(Math.floor(fr / r) % 60) + ":" + p(fr % r); }
function almTake(name, start, end) {
    try {
        var f = almSeqs(name); if (f.length !== 1) return "Error: " + f.length + " sequences named " + name;
        var s = f[0]; if (!app.project.activeSequence || app.project.activeSequence.sequenceID !== s.sequenceID) return "Error: open " + name + " first";
        app.enableQE(); var q = qe.project.getActiveSequence(), fps = 1 / Number(s.getSettings().videoFrameRate.seconds), n = 0, i, k, T, c;
        var groups = [[q.numVideoTracks, function (j) { return q.getVideoTrackAt(j); }, s.videoTracks], [q.numAudioTracks, function (j) { return q.getAudioTrackAt(j); }, s.audioTracks]];
        for (k = 0; k < 2; k++) for (i = 0; i < groups[k][0]; i++) { T = groups[k][1](i); T.razor(almTC(start, fps)); T.razor(almTC(end, fps)); }
        for (k = 0; k < 2; k++) for (i = 0; i < groups[k][2].numTracks; i++) {
            T = groups[k][2][i];
            for (c = T.clips.numItems - 1; c >= 0; c--) { var it = T.clips[c]; if (it.start.seconds >= start - 0.02 && it.end.seconds <= end + 0.02) { it.remove(true, true); n++; } }
        }
        return "cut " + start.toFixed(2) + " to " + end.toFixed(2) + ": " + n + " pieces removed";
    } catch (e) { return "Error: " + e.toString(); }
}
