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
licensed Camtasia for Mac on macOS.

## Skills

| Skill | Purpose |
| --- | --- |
| [camtasia-feature-check](skills/camtasia-feature-check/SKILL.md) | Report agentic-camtasia releases newer than the pipeline's [wishlist](skills/camtasia-feature-check/references/wishlist.json) and which wanted capabilities they unlock. Run it periodically, for example with a scheduled agent. |
| [short-build](skills/short-build/SKILL.md) | Build and render one branded 1080x1920 short from a take: brand [template](skills/short-build/assets/template.json), slide and speaker bands, top QR code and live captions. To restyle, copy the template to a `.tscproj`, edit and save it in Camtasia, and copy it back; the layout follows its element idents and timing. |

## Development

With `uv`, `acr`, `ruff` and `pyright` installed:

```bash
bash scripts/check.sh
```

This runs locked dependencies, lint and format checks, Pyright, the unit tests
and ACR distribution validation. Releases publish when a `vX.Y.Z` tag matching
`agent-plugin.yaml` is pushed.
