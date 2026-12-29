---
name: short-build
description: Build and render one branded 1080x1920 vertical short from a chosen take of a conference talk, using the brand Camtasia template, the talk's master project transcript and agentic-camtasia. Use for "build this short", "render the short for this take", "make a vertical clip from 12:30 to 13:05", or when talk-shorts hands over a take spec.
---

# Short Build

Process steps in order. Do not skip ahead.

In NanoClaw Main, unless mac-camtasia already supplied the transport for this request, invoke `Skill(skill: "tessl__mac-camtasia")` for the five-minute
source check, Mac command routing and verified file return. Apply its routing
throughout the steps below. On a refusal relay its message and finish here.
In a standalone Mac workspace use the local commands below.

Resolve this loaded `SKILL.md`'s directory to absolute `skill_root`. Use it for
every command; consumer paths stay unchanged.

## Step 1 — Collect the take

Gather, from the caller or the user:

- the talk's master project and the source ID of its recording, which carries
  the whole-talk transcription
- the take's `start` and `end` in recording seconds
- `regions` in recording pixels: `slide` (the slide area) and `speaker` (a
  window around the speaker's face, with headroom)
- the shownotes QR code as a PNG and, in Main, its intended URL for verification
- template text, one string per template line: `vp-event` (1 line), `vp-hook`
  (2 lines, the second in lime), `vp-name` (name and title) and optionally
  `vp-end-text` (2 lines, the second in lime)
- an empty output directory for this short

If anything is missing, ask for it and finish here. Proceed immediately to
Step 2.

## Step 2 — Start from the template

Copy `{skill_root}/assets/template.json` to `<out>/short.tscproj`. The
template carries every brand element at fixed positions, tagged by ident; its
timing defines each element's role. Proceed immediately to Step 3.

## Step 3 — Add the sources

Invoke `Skill(skill: "camtasia-project")`. Following its Timeline authoring
reference, run `timeline.py copy-source` from the master project's recording
source into `<out>/short.tscproj`, then `timeline.py add-source` with the QR PNG,
each writing a new candidate in `<out>`. Record each command's `sourceId` as
`talkSourceId` and `qrSourceId`. A refusal prints a JSON error; report it with
the fix it names and finish here. Proceed immediately to Step 4.

## Step 4 — Plan the layout

Write `<out>/spec.json` (schema_version 1 in the docstring of
`{skill_root}/scripts/layout.py`) from Step 1 and Step 3, then run:

```bash
python3 -B "{skill_root}/scripts/layout.py" plan "<sources-candidate>" --spec "<out>/spec.json" --output "<out>/place.json"
```

Stdout is JSON with `ok`, `output` and `takeSeconds`. `place.json` is a
`timeline.py place` spec for the speaker video, slide video, talk audio and
both QR codes. Exit 1 prints a JSON error on stderr; correct the spec or
inputs it names and rerun. Run `timeline.py place` with `place.json` to a new
candidate. Proceed immediately to Step 5.

## Step 5 — Finish the short

```bash
python3 -B "{skill_root}/scripts/layout.py" finish "<placed-candidate>" --spec "<out>/spec.json" --output "<out>/final.tscproj"
```

In Main pass `--main-video-limit` to layout.py for both plan and finish.
This retimes the template to the take, writes the text and orders the lanes.
Exit 1 prints a JSON error naming the element, text or timing at fault; fix
the spec and rerun from Step 4 with new output paths. Proceed immediately to
Step 6.

## Step 6 — Render and check

Render `<out>/final.tscproj` to `<out>/final.mp4` with the camtasia-project
Headless export command. Extract frames during the hook, mid-take and on the
end card, and look at them: text fits, the face sits above the captions, both
QR codes are whole, and the captions follow the speech. Report the MP4 path,
its duration and anything that looked wrong. Finish here.
