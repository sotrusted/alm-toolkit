# Building a DaVinci Resolve adapter

The `./alm` library is mostly editor-agnostic: it works on source media files and on a list of
sequences with their clips. Only a few modules read Premiere directly. An adapter for Resolve
replaces those few and leaves everything else alone.

## What already works with any editor

Everything that reads **source media** by path:

- `probe`, `levels`, `hear`: pauses, level prints and fresh local transcription around a time
- `sheet`: contact sheets (renders the section from its clip list with ffmpeg)
- `words.py`, transcripts, speaker rows
- `face`, `blur`, Astra (`astra.py`, `watch.py`)
- the cut store (`cuts`, `join`, `withdraw`, `reopen`, `edges`) once sequences can be read

## What is Premiere-only

| Piece | File | Replace with |
|---|---|---|
| Reading the edit | `read_prproj.py` (`read()`) | `read_resolve.py` with the same output |
| Save time / "he saved" | `almlib/core.saved()`, `almlib/round.wait_save()` | Resolve has no project file to watch: poll a timeline fingerprint (see below) |
| Laying markers | `markers_export.py` + the CEP panel | Resolve's Python API: `Timeline.AddMarker` / `DeleteMarkersByColor` |
| Live position | panel `live.json` | `Timeline.GetCurrentTimecode()` |
| Cache / sync checks | `cache_check.py`, `sync_check.py` | not needed (Premiere-specific faults) |

## The contract: what `read()` must return

```python
{
  "<sequence name>": {
    "uid": "<stable id>",          # Resolve: Timeline.GetUniqueId()
    "duration_s": 512.4,           # timeline length in seconds
    "clips": [                      # enabled clips only
      {"track": "V1",              # "V1".., "A1"..
       "kind": "V",                # "V" or "A"
       "start": 0.0, "end": 12.3,  # timeline seconds, from the timeline's own start
       "name": "AA015601.MTS",
       "path": "<path relative to the media root, or absolute>",
       "src_in": 56.0, "src_out": 68.3,   # source seconds
       "seq_uid": None}            # for a nested/compound clip: uid of the timeline it holds
    ],
    "off": [ ... same shape ... ]  # disabled clips
  }
}
```

`pass2.walk()` and `film()` then work unchanged: a master timeline whose V clips are nested
timelines (Resolve: compound clips or "timeline in timeline" items) gives the film in order.

## Reading Resolve

Two routes; the first is better.

**1. Scripting API (Resolve open).** `DaVinciResolveScript` ships with Resolve
(`/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting/`).

```python
import DaVinciResolveScript as dvr
resolve = dvr.scriptapp("Resolve")
proj = resolve.GetProjectManager().GetCurrentProject()
for i in range(1, proj.GetTimelineCount() + 1):
    tl = proj.GetTimelineByIndex(i)
    fps = float(tl.GetSetting("timelineFrameRate"))
    t0 = tl.GetStartFrame()
    for kind, n in (("video", tl.GetTrackCount("video")), ("audio", tl.GetTrackCount("audio"))):
        for t in range(1, n + 1):
            for it in tl.GetItemListInTrack(kind, t):
                mpi = it.GetMediaPoolItem()
                start = (it.GetStart() - t0) / fps
                end = (it.GetEnd() - t0) / fps
                src_in = it.GetLeftOffset() / fps        # check: frames into the source
                path = mpi.GetClipProperty("File Path") if mpi else ""
                enabled = it.GetClipEnabled()            # Resolve 18.5+
```

Things to check on a test project before trusting it:
- `GetLeftOffset` against the source timecode start (cameras with embedded timecode, e.g. GoPro).
- Speed changes: `src_out` is not `src_in + (end - start)` when a clip is retimed.
- Compound clips and nested timelines: how to get the inner timeline's id from the item.
- Mixed frame rates between timelines.

**2. Exported XML (Resolve closed).** File > Export > Timeline > FCP 7 XML. `text_edit_xml.py`
already writes this format; a reader for it is the inverse. Loses enabled state on some versions.

## Knowing when the editor "saved"

Premiere writes a file we watch. For Resolve, `wait_save` can poll a fingerprint: a hash of every
timeline's clip list (name, start, end, src_in) every 20 s, and return when it changes.

## Markers

```python
tl.AddMarker(frame_id, "Purple", "CUT 12 (Story, 27 s)", "why ... [alm-cut]", duration_frames)
```
`frame_id` is relative to the timeline start. Resolve has no "delete marker by comment"; keep the
cut markers on one colour only the tool uses and clear with `tl.DeleteMarkersByColor("Purple")`
before laying a batch. The rest of `markers_export.py` (which cuts, scope, rough-edge flags) is reused
as is: only its last step, writing `pending.json` for the panel, becomes a direct API call.

## Steps

1. `read_resolve.py` returning the contract above; a selftest that round-trips a small test project.
2. A switch in `almlib/core.project()`: `ALM_EDITOR=resolve` picks the reader.
3. `wait_save` via fingerprint when the editor is Resolve.
4. Markers through the API.
5. Run `./alm selftest --project` against a Resolve copy of a few sections and compare `./alm now`
   output with the Premiere version of the same sections.
