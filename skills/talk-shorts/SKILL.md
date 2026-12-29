---
name: talk-shorts
description: Turn a conference talk recording into branded vertical shorts end to end - transcribe the whole talk once, pick its strongest standalone takes, correct their captions, build the talk's Camtasia master project, measure each take's slide and speaker framing, then build, render and verify every short with short-build. Use for "make shorts from my talk", "cut this recording into shorts", "find the best clips in this talk", "reels or TikToks from a talk", or a talk recording handed over for shorts.
---

# Talk Shorts

Process steps in order. Do not skip ahead.

In NanoClaw Main, unless mac-camtasia already supplied the transport for this request, invoke `Skill(skill: "tessl__mac-camtasia")` for the five-minute
source check, Mac command routing and verified file return. Apply its routing
throughout the steps below. On a refusal relay its message and finish here.
In a standalone Mac workspace use the local commands below.

Resolve this loaded `SKILL.md`'s directory to absolute `skill_root`. Use it for
every command; consumer paths stay unchanged. Every script prints one JSON
object on stdout; exit 1 prints a JSON error naming the fix on stderr and exit
2 is a usage error. On a refusal, apply the fix it names and rerun that
command, or report it and finish here when the fix needs the user. This skill
runs on an Apple silicon Mac with `uv`, `ffmpeg`, `swift` and licensed
Camtasia.

## Step 1 — Collect the talk

Gather, from the user or the caller:

- the talk recording as a local H.264/AAC MP4
- the event name, the speaker's name and title, and the shownotes URL
- an empty output folder `<out>`, outside any cloud-synced folder
- optionally, the talk's speaker-toolkit vault analysis, for its graded
  humor, hook citations and rhetoric notes

If anything required is missing, ask for it and finish here. Proceed
immediately to Step 2.

## Step 2 — Transcribe the talk

```bash
uv run --script "{skill_root}/scripts/transcribe.py" "<recording>" --output "<out>/words.json"
```

Stdout reports the word count in `words`, `reused`, and `suspiciousSpans`.
Each span gives `start` and `end` in recording seconds, inclusive zero-based
word indices `first` and `last`, a `reason`, and `text`. See
`skills/talk-shorts/scripts/transcribe.py` for detection and timing details.
The first run downloads the speech model. Reuse of an existing `words.json`
checks scripts only. Use a fresh output path to get both checks.

Before choosing takes or correcting captions, listen to each reported span
in the recording. For a second transcript of that interval, rerun the command
with `--window START END` in recording seconds and a fresh `--output` path.
Use the verified speech when reading the transcript and deciding caption
edits. Proceed immediately to Step 3.

## Step 3 — Read the transcript

```bash
python3 -B "{skill_root}/scripts/words.py" lines "<out>/words.json"
```

Read every `lines[]` row (`start`, `end`, `text`) in full, and the vault
analysis when given. Proceed immediately to Step 4.

## Step 4 — Pick the takes

Choose takes as
[skills/talk-shorts/references/take-selection.md](references/take-selection.md)
describes. For each candidate, run:

```bash
python3 -B "{skill_root}/scripts/words.py" take "<out>/words.json" --start <seconds> --end <seconds>
```

Set each take's `start` to its first word's `start` and its `end` to its last
word's `end`. Record each take's `id`, `hook`, `title`, `rationale`, `start`
and `end`. Then review all hooks and titles together as the reference's
"Review the Set" describes. Proceed immediately to Step 5.

## Step 5 — Correct the captions

From each take's words, collect edits the reference's caption rules allow into
`<out>/edits.json`, schema_version 1, `edits` of `{index, expected, text}`; an
empty `text` deletes a word. Then run:

```bash
python3 -B "{skill_root}/scripts/words.py" correct "<out>/words.json" --spec "<out>/edits.json" --output "<out>/words-fixed.json"
```

Check that every `edits[]` row in stdout is a correction you meant. With no
edits, use `words.json` as the caption words below. Proceed immediately to
Step 6.

## Step 6 — Build the master project

Copy `{skill_root}/assets/master.json` to `<out>/master-empty.tscproj`.
Invoke `Skill(skill: "camtasia-project")`. Following its Timeline authoring
reference, run `timeline.py add-source` with the recording into
`<out>/master-source.tscproj` and record its `sourceId`. Following its Caption
JSON editing reference, run `captions.py set-transcription` on that candidate
with that source ID, the source-track index of its audio stream and the
caption words as the spec, writing `<out>/master.tscproj`. Proceed immediately
to Step 7.

## Step 7 — Make the QR code

```bash
swift "{skill_root}/scripts/vision.swift" make-qr "<shownotes URL>" "<out>/qr.png"
```

Proceed immediately to Step 8.

## Step 8 — Frame each take

For each take, run:

```bash
python3 -B "{skill_root}/scripts/measure.py" faces "<recording>" --start <start> --end <end> --work "<out>/<id>/measure" [--within X,Y,W,H]
```

Look at `<out>/<id>/measure/grid.jpg`. Read the slide region `[x, y, w, h]`
in recording pixels: the projected slide, or the slide pane of a composite
recording. When the recording composites the speaker into a pane, rerun with
`--within` set to that pane. Take `speaker` from stdout. The proposal accounts
for the template's name card and captions. Check `overlayShortfall` for
`nameCardPx` and `captionsPx`. Adjust the crop if either reports a positive
shortfall in canvas pixels. Verify clearance visually if either is `null`.
If `speaker` is `null`, read a speaker window from the grid. Write both into
`<out>/<id>/regions.json` as `{"regions": {"slide": [...], "speaker": [...]}}`,
then run:

```bash
python3 -B "{skill_root}/scripts/measure.py" sheet "<recording>" --start <start> --end <end> --spec "<out>/<id>/regions.json" --output "<out>/<id>/measure/sheet-<n>.jpg"
```

Look at the sheet: the lime box holds the whole slide and nothing else, and
the white box keeps the speaker's head and torso in every frame. Adjust and
draw a new sheet until both hold. Proceed immediately to Step 9.

## Step 9 — Build each short

For each take, invoke `Skill(skill: "short-build")` with `<out>/master.tscproj`
and the recording's source ID from Step 6, the take's `start` and `end`, its
regions, `<out>/qr.png`, the template text (`vp-event`: the event; `vp-hook`:
the hook's two lines; `vp-name`: name and title; `vp-end-text`: a call to
watch the full talk and the shownotes host) and the expected shownotes URL for verification, and the output folder
`<out>/<id>/short`. Proceed immediately to Step 10.

## Step 10 — Verify each short

```bash
python3 -B "{skill_root}/scripts/verify.py" "<out>/<id>/short/final.mp4" --spec "<out>/<id>/short/spec.json" --url "<shownotes URL>" --work "<out>/<id>/review"
```

Exit 1 with `failures` names each failed check. Look at every `frames[]`
image: the hook reads, the slide matches what the speaker says, the speaker
stays framed above the captions, and the end card's QR is whole. Fix the take,
regions or text and return to Step 9 for any short that fails or looks wrong.
Proceed immediately to Step 11.

## Step 11 — Present the shorts

List each short's MP4 path, title, hook, duration, rationale and caption
edits, plus `<out>/master.tscproj` for later takes. Uploading stays with the
user. Finish here.
