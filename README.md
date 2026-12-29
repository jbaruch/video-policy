# Video Policy

An [Agentic Context Registry](https://github.com/jbaruch/agentic-context-registry)
plugin that turns conference talk recordings into branded vertical shorts with
Camtasia. It builds on
[agentic-camtasia](https://github.com/jbaruch/agentic-camtasia) for project
editing and headless export, and on
[speaker-toolkit](https://github.com/jbaruch/speaker-toolkit) for the talk
vault, shownotes QR codes and clip selection.

## How to use

Install with ACR into the workspace where you produce shorts. ACR packages do
not declare dependencies on each other, so install all three:

```bash
acr install github:jbaruch/video-policy --agent claude-code --freshness none --non-interactive
acr install github:jbaruch/agentic-camtasia --agent claude-code --freshness none --non-interactive
acr install github:jbaruch/speaker-toolkit --agent claude-code --freshness none --non-interactive
acr realize
```

Python 3.11+ and an authenticated `gh` CLI are required. Rendering requires a
licensed Camtasia for Mac on macOS. `talk-shorts` also needs an Apple silicon
Mac with `uv`, `ffmpeg` and `swift` (Xcode Command Line Tools); its first run
downloads the speech model.

In NanoClaw Main, the mac-camtasia skill uses the enrolled Mac queue for
licensed exports and native preparation. Main receives the verified file in
its originating chat. The bridge accepts source recordings and finished edits
up to five minutes. Standalone Mac commands remain available.

## Skills

| Skill | Purpose |
| --- | --- |
| [mac-camtasia](skills/mac-camtasia/SKILL.md) | Submit a Main edit to the licensed Mac and deliver the verified export. |
| [camtasia-feature-check](skills/camtasia-feature-check/SKILL.md) | Report agentic-camtasia releases newer than the pipeline's [wishlist](skills/camtasia-feature-check/references/wishlist.json) and which wanted capabilities they unlock. Run it periodically, for example with a scheduled agent. |
| [talk-shorts](skills/talk-shorts/SKILL.md) | Turn a talk recording into shorts end to end: transcribe the whole talk once, pick standalone takes by the [take-selection guide](skills/talk-shorts/references/take-selection.md), correct their captions, build the talk's Camtasia master project, measure each take's slide and speaker framing with Apple Vision, then build every short with short-build and verify its length, streams and QR codes. |
| [short-build](skills/short-build/SKILL.md) | Build and render one branded 1080x1920 short from a take: brand [template](skills/short-build/assets/template.json), slide and speaker bands, top QR code and live captions. To restyle, copy the template to a `.tscproj`, edit and save it in Camtasia, and copy it back; the layout follows its element idents and timing. |

## Development

With `uv`, `acr`, `ruff` and `pyright` installed:

```bash
bash scripts/check.sh
```

This runs locked dependencies, lint and format checks, Pyright, the unit tests
and ACR distribution validation.

`skills/talk-shorts/scripts/vision.swift` needs Apple Vision and Core Image,
which CI's Linux runners lack; the Python scripts around it are tested with
recorded tool output. Validate it by hand on a Mac after changing it:

1. `swift vision.swift make-qr https://example.com qr.png`, then
   `swift vision.swift qr qr.png`: the payload is `https://example.com`.
2. `python3 measure.py faces <talk.mp4> --start S --end E --work m` on a
   stage recording: `bodyFrames` covers most `frames` and `m/grid.jpg` shows
   `speaker` around the speaker's head and torso.

Releases publish when a `vX.Y.Z` tag matching `agent-plugin.yaml` is pushed.
