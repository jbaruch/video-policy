# Picking Takes

A take is one complete thought from the talk that works with no context: a
claim with an edge, a story with a payoff, or a joke that landed. There is no
quota. Three strong takes beat six padded ones; a talk with one good take gets
one short.

## Where to Look

- The transcript's lines, read end to end. Audience questions, show-of-hands
  moments and quick reversals often carry the sharpest lines.
- When a speaker-toolkit vault analysis is available:
  - `humor_postmortem[]` entries graded `hit`, with the speaker's own read of
    the laugh. The strongest single source.
  - `pattern_observations.patterns_detected[].evidence_citations[]`, each with
    `start_seconds`, `end_seconds` and the `quote`: a ready-made window.
  - `verbatim_examples` `signature_phrases`, `jokes` and `opening_lines`;
    find them in the transcript lines.
  - `structured_data.per_slide_visual[]` entries whose `content_type` is
    `hot_take`.

## What Makes a Take

- **Standalone.** A viewer who saw nothing before it follows it. Drop takes
  that lean on a callback, an earlier definition or "as I said". A take may
  open mid-sentence when the words before it only set up a question it
  answers itself.
- **Opens on the hook.** The first two seconds decide whether anyone stays.
  Start on the provocative line, not the setup before it, and not on a
  connective such as "and" or "so".
- **Pays off.** It ends on a conclusion, a result or a laugh, never mid-build.
- **Faithful.** One continuous excerpt. Never splice two statements into a
  claim the speaker did not make, and keep any qualification the speaker
  attached.
- **Short.** 20 to 60 seconds. Longer only when the payoff needs it.
- **Has a visual.** A slide that carries the point reads better in the top band
  than a title slide or a wall of text.

## Hook, Title, Rationale, ID

- `hook`: two lines of on-screen text, about six words or fewer each,
  uppercase. The second line is the punch and renders in the accent color.
  Write a thought with an edge, not a topic ("AUDITORS DON'T REQUIRE / HUMAN
  CODE REVIEW.", not "COMPLIANCE AND REVIEWS"). No clickbait: the take must
  deliver what the hook promises.
- `title`: the hook as a sentence, for the upload title.
- `rationale`: one sentence on why the take stands alone and lands.
- `id`: `NN-slug`, numbered in the order you rank them.

## Caption Corrections

Captions show what the speaker said, cleaned of the slips that read worse than
they sound. Change only what this section allows.

Allowed:

- **Recognition errors:** a name, product or term the transcriber misheard
  ("PSI DSS" for "PCI DSS", "Argentic" for "agentic"). Check the slides and
  the analysis for the right spelling.
- **Grammar slips:** a wrong verb form or a dropped article.
- **Stutters, repeats and false starts:** delete the abandoned words.
- **Fillers:** delete "um", "uh", and "like" or "you know" used as filler.
- **Casing and punctuation:** capitalize the take's first word; fix sentence
  ends.

Not allowed:

- Paraphrasing, shortening a sentence or swapping a word for a better one.
- Reordering words.
- Adding anything the speaker did not say.
- Removing a qualification, a hedge or a punchline.

Corrections change the master transcription, so they apply to every short cut
from it. When in doubt, keep the spoken word.
