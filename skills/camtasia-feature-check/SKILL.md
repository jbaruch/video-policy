---
name: camtasia-feature-check
description: Check agentic-camtasia for releases newer than the shorts pipeline's wishlist and report which wanted Camtasia capabilities became available. Use for "check for new Camtasia features", "what's new in agentic-camtasia", "feature check", or a scheduled periodic check of the shorts tooling.
---

# Camtasia Feature Check

Process steps in order. Do not skip ahead.

Resolve this loaded `SKILL.md`'s directory to absolute `skill_root`. Use it for
every command; consumer paths stay unchanged.

## Step 1 — Fetch the report

```bash
python3 -B "{skill_root}/scripts/feature_check.py"
```

Stdout is the JSON report described in the script's docstring
(`{skill_root}/scripts/feature_check.py`): `checkedThrough`, `latest`,
`newReleases` with each version's changelog notes, `openEnhancements`,
`wanted`, `available` and `wake_agent`. Exit 1 prints a JSON error on stderr;
report it with the fix it names and finish here. Proceed immediately to Step 2.

## Step 2 — Match releases to wants

If `wake_agent` is false, tell the user nothing shipped after `checkedThrough`,
list the `available` items not yet adopted, and finish here.

Otherwise read every `newReleases[].notes` in full. For each `wanted` item,
decide whether a release now supports it; quote the release line that does.
Also note capabilities that would improve vertical talk shorts but are not on
the wishlist. Read `openEnhancements` for work that targets a remaining want.
Proceed immediately to Step 3.

## Step 3 — Report findings

Report, per new release: its version, the wants it unlocks with the quoted
evidence, and other relevant capabilities. Then list the remaining `wanted`
items and the `available` items still unadopted.

Recommend the wishlist update: `checkedThrough` to `latest` and each unlocked
item from `wanted` to `available`. The wishlist lives in this plugin at
`skills/camtasia-feature-check/references/wishlist.json`; it changes only
through a reviewed video-policy PR, together with any adoption work. Finish here.
