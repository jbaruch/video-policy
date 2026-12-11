# Changelog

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
