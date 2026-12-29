---
name: mac-camtasia
description: Edit or export a video with Camtasia from NanoClaw Main. Use for "edit this video on the Mac", "export my Camtasia project", or a Main talk-shorts or short-build request.
---

# Mac Camtasia

Process steps in order. Do not skip ahead.

## Step 1 — Check the sources

Use Main's `camtasia_job` tool. On a disabled bridge or missing Mac enrollment,
report the returned error to Main and finish here. Create `video/in` and
`video/out` under the group directory. Stage regular files with relative names.
Include each source recording and every video referenced by a supplied project.
For an MP4 edit, submit the first required helper directly. The enrolled worker
checks its staged video inputs before execution. For a talk needing
transcription stage the recording as `video.mp4` and use `transcribe`; it checks
duration before recognition. Use a standalone probe when duration determines
the edit plan or the original media name lacks a recognized video extension.
The Host worker implements `probe` directly with ffprobe and returns
`result.duration`; this operation never enters the plugin's media.py CLI.
Stage that source as `video.mp4` for the probe:

```json
{"job":{"op":"submit","requestId":"talk-17-probe","command":"video-policy/media","args":["probe"],"inputs":["video.mp4"],"outputs":[]}}
```

Choose a stable request ID unique to this edit and step. Follow Step 3's status
procedure for every job before using its result. On `video-over-five-minutes`
tell Main “This video exceeds the five-minute limit. Please send a clip of
5:00 or less.” Finish here. If duration cannot be verified, ask for a readable
MP4 and finish here. Accept exactly 300 seconds. Apply the same limit to the
planned edit including titles and end card. Ask for a shorter cut if it exceeds
the limit. Proceed immediately to Step 2.

## Step 2 — Perform the requested edit

Main chooses the cuts, caption corrections, text and layout. Use the helper
and arguments documented for the requested Camtasia operation. Submit
`camtasia-project/<script stem>` with an argument array. Include all regular
files the operation needs, preserving project-relative media paths. Declare
the candidate files as outputs. Copy each imported candidate needed for the
next job back into `video/in` alongside its media. Keep project and media
together throughout. For example, add a recording to a Camtasia project:

```json
{"job":{"op":"submit","requestId":"talk-17-source","command":"camtasia-project/timeline","args":["add-source","base.tscproj","--media","video.mp4","--output","source.tscproj"],"inputs":["base.tscproj","video.mp4"],"outputs":["source.tscproj"]}}
```

For a direct talk request invoke `Skill(skill: "tessl__talk-shorts")`; for
a direct branded take invoke `Skill(skill: "tessl__short-build")`. Supply this
transport to the invoked plan. When called by an active plan, return each
result to its current step without invoking the caller. For helper syntax use
`Skill(skill: "tessl__camtasia-project")`. Before choosing a branded take,
reserve the template's end-card time (2.5 seconds in this version). A 5:00
source permits a take up to 4:57.5. Run layout.py with `--main-video-limit`
to validate against the actual template before export.
Run words.py and layout.py on Main. Route its Mac media commands through
`video-policy/media` using this table. Numbers and URLs are individual argument
strings. Stage the named files afresh for each operation.

| Arguments | Inputs | Outputs to declare |
| --- | --- | --- |
| transcribe [--window START END] | video.mp4 | words.json |
| make-qr URL | none | qr.png |
| faces START END [--within X,Y,W,H] | video.mp4 | measure/grid.jpg |
| sheet START END | video.mp4, regions.json | sheet.jpg |
| verify URL | video.mp4 (copy of render), spec.json | review |
| probe | video.mp4 | none |

Use the returned transcript and suspicious spans, face proposal and grid,
then the sheet, to make the original skill's decisions. For a branded build, run the installed
portable captions set-transcription, timeline copy-source and timeline place
helpers on Main alongside layout.py. Keep the same project-relative media
layout on both machines. Submit timeline add-source for the recording and QR
on the Mac because it needs ffprobe. This fits one take in eight retained jobs
when it needs one transcription, one grid and one sheet. Report the receipt
before asking the foreman for space for subsequent takes. Submit the completed timeline for export:

```json
{"job":{"op":"submit","requestId":"talk-17-export","command":"camtasia-project/export","args":["final.tscproj","--output","clip.mp4"],"inputs":["final.tscproj","video.mp4","qr.png"],"outputs":["clip.mp4"]}}
```

List the actual media used. For a bundle, pass the bundle directory as the
project argument and list each member in inputs. Proceed immediately to Step 3.

## Step 3 — Return the export

Read status with `{"job":{"op":"status","jobId":"<returned jobId>","wait":true}}` until
terminal using the tool's bounded wait option described below. On a transfer
timeout retry the identical request once. On a second timeout give Main the
request or job ID for resumption. Surface a
failed, cancelled, timed-out or interrupted receipt. For an owner cancellation
use `cancel` with that job ID and confirm the terminal phase. At retention
capacity, report the hold for foreman retirement of delivered jobs.

On success read the file under the returned `directory` in Main's group.
Status verifies the byte count and SHA-256 during import, including repeat reads.
Use its verified directory and manifest. The wait option checks until terminal
or its one-minute budget expires. Resume the same ID up to the operation's
documented deadline (30 minutes for export, 15 for media), then report its
current phase and ID for resumption. For a generic
edit read the verified duration from the export receipt (durationSeconds); for a branded short run verify and review the
three returned frames and both QR checks. Require verify's `ok:true` and a
passing visual review before sending. On failure, use the returned failures
to correct the edit and re-export. The enrolled CLI writes structured JSON to
stdout and exits nonzero with a diagnostic on helper refusal. Apply Step 1's refusal to an
oversized render. Give the owner the verified MP4 using `send_file` with the
absolute `filePath` under `/workspace/group/video/out/<jobId>/` and its
duration in the caption. Confirm the returned chat and message ID. On an
unconfirmed delivery check the originating chat before retrying. Finish here.
