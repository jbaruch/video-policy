# Changelog

## 0.4.6 — 2026-12-29

- Main can stage an edit, run the licensed Mac helpers and verify the returned export. Source videos and finished timelines are limited to five minutes.

## 0.4.5 — 2026-12-20

### Fixed

- talk-shorts no longer steers hooks into a setup line plus a punch line. A
  hook is one thought wrapped over two lines, taken from the spoken words, with
  no "X, not Y" contrast. The upload title is written on its own instead of
  restating the hook, and all hooks and titles are reviewed together before
  building, with the `blog-writer` scoped review when installed (#19).

## 0.4.4 — 2026-12-17

### Fixed

- `transcribe.py` no longer silently writes hallucinated words into the master
  transcription. It transcribes with `condition_on_previous_text=False`, which
  recovered the correct words in both observed failures. It also reports
  `suspiciousSpans` on stdout, with times, word indices and a reason: runs of
  four or more words whose onsets collapsed, and words outside the
  transcript's main script. `--window START END` re-transcribes one span. The
  talk-shorts skill checks flagged spans before choosing takes or fixing
  captions (#15).

## 0.4.3 — 2026-12-17

### Fixed

- `measure.py faces` no longer proposes a speaker window that puts the name
  card over the speaker's head. Headroom was a fixed share of the body height
  and ignored where the card and captions sit. The window is now sized from
  the template's overlay bounds and card timing: the head clears the card's
  lower edge while the card is shown, and the chin stays above the caption
  block. When no window inside the frame fits, the new `overlayShortfall`
  field reports the overlap in canvas pixels (#16).

## 0.4.2 — 2026-12-11

### Fixed

- `short-build` captions no longer blink as the highlight moves. 0.4.1 removed
  the fade, but on the frame where the highlight moves Camtasia still drew
  both words in the dark highlight color without the pill, roughly every
  three seconds. The current word now carries a lime stroke that blends into
  the pill, and the pill slides for 0.05 s, so the words stay readable on
  that frame (#11).

## 0.4.1 — 2026-12-11

### Fixed

- `short-build` no longer cuts every short to the QR code mid-sentence: the
  end card used to cover the take's last 2.5 seconds while the talk kept
  playing. A short now runs for the take and then the end card, with the talk
  media and header QR stopping at the end of the take. `talk-shorts`'
  `verify.py` expects that length (#10).
- `short-build` captions no longer flicker as the highlight moves: upcoming
  words were hidden and each word faded through the dark highlight color
  against the dark stage. Each caption block now shows in full, starts at
  every sentence, and moves the highlight and its pill instantly (#11).

## 0.4.0 — 2026-12-11

### Added

- `talk-shorts` skill: turns a talk recording into verified shorts. It
  transcribes the whole talk once with mlx-whisper (`transcribe.py`, a locked
  `uv` script), lists timed lines and take words and applies checked caption
  corrections (`words.py`), builds the talk's Camtasia master project from a
  Camtasia-saved empty project (`assets/master.json`), proposes each take's
  speaker window from Apple Vision upper-body detection and draws the slide and
  speaker regions for review (`measure.py`, `vision.swift`), makes the
  shownotes QR code, hands each take to `short-build`, and checks every render's
  size, audio, length and both QR codes (`verify.py`). The take-selection guide
  carries the selection and caption rules from speaker-toolkit's
  `shorts-producer`.

## 0.3.0 — 2026-12-11

### Added

- The brand template's speaker name card now fades in and out: the card
  fades while the name and title fade in left to right, using Camtasia's
  native Fade behavior saved by Camtasia itself. The hook stays static so the
  first frame, which Shorts uses as the thumbnail, is always readable.

## 0.2.0 — 2026-12-10

### Added

- `short-build` skill: builds and renders one branded 1080x1920 short from a
  take of a talk. It starts from a Camtasia-saved brand template
  (`skills/short-build/assets/template.json`), adds the talk source with its
  transcript and the shownotes QR code through agentic-camtasia, and runs
  `layout.py` to place the slide and speaker bands, retime the template to the
  take and fill in its text. The QR code sits at the top right, clear of
  YouTube's bottom controls, and live word-pill captions end above them.
  Requires agentic-camtasia 0.73.1 or later.

## 0.1.0 — 2026-12-10

### Added

- Plugin scaffold: ACR manifest, checks and tag-triggered publication.
- `camtasia-feature-check` reports agentic-camtasia releases newer than the
  plugin's wishlist, with their changelog notes and open enhancements, so the
  shorts pipeline can adopt new Camtasia capabilities.
