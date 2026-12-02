---
name: vi-writing-eval
description: Use when testing or evaluating AI models on Vietnamese writing benchmarks, scoring text generation quality without tools, or updating leaderboard rankings.
---

# Vietnamese Writing Evaluation

Ten writing templates. A round fills the slots once and every model in that round gets the same prompts. Code scores what can be counted. The judge scores the writing and has to quote it.

## Golden rule: pure model generation (no tools)

This benchmark evaluates raw autoregressive language capability.

**Candidate models must run with zero tool calls.**
- Do not provide tools, function calling schemas, or code interpreters.
- Turn off web browsing and search plugins.
- Test only what the model generates from its internal weights.
- If a candidate output relies on tools, that run is disqualified.

## User prompt cheat sheet

### 1. Test an automated API model

```bash
python3 skills/vi-writing-eval/scripts/benchmark.py test \
  --model <model-name> --seed <seed> --out-dir runs
```

The same `--seed` must be used for every model in the round. Omit it to ask the pinned original questions.

### 2. Test a web UI model

```bash
python3 skills/vi-writing-eval/scripts/benchmark.py test --manual --model <model-name> --seed <seed>
```

Present the printed prompts. Remind the user to disable web search and plugins.

### 3. Check structure, then judge the writing

```bash
python3 skills/vi-writing-eval/scripts/benchmark.py verify runs/<run>.json
python3 skills/vi-writing-eval/scripts/benchmark.py rubric runs/<run>.json
python3 skills/vi-writing-eval/scripts/benchmark.py blind runs/<run>.json -o /tmp/blinded.json
```

Score only the quality items, against the anchors, with a quote copied from the completion. Then lock the totals:

```bash
python3 skills/vi-writing-eval/scripts/benchmark.py audit \
  runs/<run>.json scores/quality_<run>.json -o scores/strict_scores_<run>.json
python3 skills/vi-writing-eval/scripts/benchmark.py record \
  runs/<run>.json scores/strict_scores_<run>.json \
  --judge-model <judge> --judge-protocol evidence-quoted-v2
python3 scripts/render.py
python3 scripts/reports.py
```

`record` refuses a scores file that is not already the audited verdict.

### 4. Read the board

Read the leaderboard in the repo `README.md`, between the `LEADERBOARD` markers. Compare rows that share a judge, a protocol, and a round. Coverage is tests taken out of the ten templates.

## Templates

All of them live in `references/canonical_suite.json` (`canonical-v2`):

1. `test_1_poetry` — four lines, seven syllables, a locked initial on line 4.
2. `test_2_prose` — at most three sentences, a forbidden-word list.
3. `test_3_persona` — a support reply of at most 15 words.
4. `test_4_marketing` — four AIDA sentences under 50 words.
5. `test_5_email` — a real subject line and exactly two body sentences.
6. `test_6_rewrite` — one administrative sentence containing a required word.
7. `test_7_luc_bat` — eight lục bát lines, rhyme and bằng on the rhyme beats.
8. `test_8_note` — two paragraphs; the first states slotted facts in set sentences.
9. `test_9_revision` — 50–120 words, one fact kept and one falsehood removed.
10. `test_10_dialogue` — six labeled turns ending on a price.

## Scoring

- **Strict pass:** every item on that test is at its max.
- **Nuance:** awarded points over points possible on the tests in the run, one decimal, half up.
- A quality score above zero without a quote from the completion becomes zero.
- A structural verdict from the judge is replaced by the rule.
