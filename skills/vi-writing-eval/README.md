# vi-writing-eval

Ten Vietnamese writing templates. A round fills the slots once, every model in that round gets the same prompts, and the score is structure first, then a quoted judgment of the writing.

---

## The golden rule: pure model generation (no tools)

This benchmark evaluates pure autoregressive language generation.

**Candidate models must run with zero tool calls.**
- Turn off code execution, Python sandboxes, function calling schemas, and tool calling bindings.
- Turn off web browsing, web search, and retrieval augmentation.
- Measure only what the neural network generates from its parameters.
- If a candidate output relies on external tools or execution steps, the run is disqualified.

---

## Reasoning models and the token budget

Reasoning models spend part of the completion budget on hidden reasoning before writing any answer. The visible answer lands in `content`; the thinking lands in `reasoning_content` and never reaches the judge.

If `--max-tokens` is too small, the model can consume the whole budget thinking and return an empty `content` with `finish_reason: "length"`. That looks like model failure but is a harness limit. The default cap is 8192 for this reason.

`run_test.py` records `finish_reason`, `reasoning_tokens`, and `truncated` per test, warns on truncated or empty completions, and counts them in `metadata.unusable_completions`. `verify` reports the structural rules, which fail an empty completion.

If a run reports truncated or empty completions, raise `--max-tokens` and re-run the model before judging. Never score a truncated run: the empty answer is yours, not the model's.

---

## How a round works

`references/canonical_suite.json` (`canonical-v2`) stores templates, not one frozen prompt. Slots are the pieces that change: the topic, the forbidden words, the customer's question, the facts in a note. `references/rounds/pinned-original.json` is the first alternative of every slot. It reproduces the six prompts the published runs were given.

```bash
# One seed, reused for every model in the round.
python3 skills/vi-writing-eval/scripts/benchmark.py test --model <name> --seed 4989 --out-dir runs

# The historical questions.
python3 skills/vi-writing-eval/scripts/benchmark.py test --model <name> --out-dir runs
```

The run file stores the draw. A run with no draw is bound to `pinned-original`.

---

## The ten templates

1. **`test_1_poetry`** — four lines of seven syllables. Line 4 starts with a locked letter. The theme is judged.
2. **`test_2_prose`** — at most three sentences. Forbidden words match tokens and phrases, so `sương` does not trip `sợ`.
3. **`test_3_persona`** — at most 15 words, in a polite support voice, answering the slotted question.
4. **`test_4_marketing`** — under 50 words and exactly four sentences. Attention, interest, desire, action, and the service message are judged.
5. **`test_5_email`** — a labeled subject and a greeting, then exactly two body sentences. Three lines of prose are not a subject.
6. **`test_6_rewrite`** — exactly one sentence, a required word, and an administrative register.
7. **`test_7_luc_bat`** — eight lines of 6-8-6-8-6-8-6-8. Rhyme chains the even line to the sixth syllable of the next odd line. Rhyme beats are bằng.
8. **`test_8_note`** — two paragraphs. Paragraph 1 has three sentences and the slotted facts have to land in the sentence the template names. Paragraph 2 is 40–80 words and has to name the partner again.
9. **`test_9_revision`** — two paragraphs, 50–120 words. Keep one fact, drop a falsehood, and do not copy the noise.
10. **`test_10_dialogue`** — six turns, `Khách` and `Chủ quán` alternating. The keyword appears once. Turn 6 states a price in đồng. No parentheses.

The filled prompt and the anchors for a run are printed by `benchmark.py rubric`.

---

## Scoring

Countable items are decided by `scripts/scoring.py`. The judge's opinion on those items is replaced in both directions: a wrong pass becomes a fail, and a wrong fail becomes a pass.

Writing items are 0, 1, or 2 against the anchors on the item. A score above zero needs a quote that is a whitespace-collapsed substring of the completion. Otherwise it becomes zero.

- **Strict pass** is a test where every item is at its max.
- **Nuance** is awarded points over the points possible on the tests in that run, one decimal, half up.
- **Coverage** is how many of the ten templates the run contains. The published runs cover 6 of 10.

`audit` is idempotent. Ingest refuses a scores file that is not already that audited verdict.

```bash
python3 skills/vi-writing-eval/scripts/benchmark.py verify runs/<run>.json
python3 skills/vi-writing-eval/scripts/benchmark.py blind runs/<run>.json -o /tmp/blinded.json
python3 skills/vi-writing-eval/scripts/benchmark.py audit \
  runs/<run>.json scores/quality_<run>.json -o scores/strict_scores_<run>.json
python3 skills/vi-writing-eval/scripts/benchmark.py record \
  runs/<run>.json scores/strict_scores_<run>.json \
  --judge-model <judge> --judge-protocol evidence-quoted-v2
```

From the repo root, `python3 scripts/render.py` and `python3 scripts/reports.py` rebuild the README tables and the per-model reports from `leaderboard.json`. Compare rows that share a judge, a protocol, and a round.

### Badges

- **`[Quality Crown]`** — highest nuance on the board.
- **`[Free Champion]`** — zero cost and nuance at or above 70%.
- **`[Speed Demon]`** — lowest latency among runs at or above 70% nuance.
