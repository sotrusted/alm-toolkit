# alm-toolkit

Tools for a documentary paper edit driven from the command line: read the edit straight out of a
Premiere Pro project, look and listen to any section as cut, propose cuts whose edges sit on the
sound, and lay them as markers in Premiere through a small panel.

Built for one feature documentary; the film's material, transcripts and notes are not in this repo.

## Start

```
./alm help            # every verb
./alm selftest        # checks on made-up data
```

Set `ALM_PRPROJ` to the path of your `.prproj`. Media, transcripts and outputs live under `exports/`
in the working directory.

## What is in it

- `alm`, `almlib/`: the CLI. Sections, cuts, takes and leaves, edge checks, markers, panel inbox.
- `read_prproj.py`, `pass2.py`: read sequences, clips and nests from a gzipped `.prproj`.
- `edge_check.py`, `almlib/sound.py`, `words.py`: pauses, level prints and local transcription around a cut.
- `premiere-panel/alm-cut-markers/`: CEP panel for Premiere Pro. Lays tagged sequence markers from
  `exports/markers/pending.json`, reports the open sequence and playhead, and sends notes and
  Yes/No/Bad verdicts on each cut back to `exports/inbox/`.
- `astra.py`, `watch.py`: send a stretch or a section to a video-capable model through Codex.
- `blur_faces.py`, `face_tools.py`: pixelate faces other than enrolled ones before anything is uploaded.

## DaVinci Resolve

See [docs/DAVINCI_ADAPTER.md](docs/DAVINCI_ADAPTER.md).

## Requirements

Python 3.11+, ffmpeg, numpy; faster-whisper for transcription; insightface and opencv for the face
tools; Premiere Pro 2025+ for the panel.
