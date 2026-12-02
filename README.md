# vi-writing-eval

A Vietnamese writing benchmark for language models, plus the leaderboard of results it produces.

Two things live here:

- **`skills/vi-writing-eval/`** the skill. It draws a round from ten writing templates, checks what can be counted, and leaves the writing itself to a judge who has to quote the completion.
- **`leaderboard.json`, `runs/`, `scores/`, `reports/`** the results. Every number on the board comes from a real run, with the raw completions and the audited verdicts kept as evidence.

The board is one row per model, showing that model's latest run. The model name links to a full report with the prompts, the completions verbatim, and every judge verdict.

<!-- LEADERBOARD:START -->

## Leaderboard

2 models, latest run each. Nuance is awarded points over the points possible on the tests in that run. Coverage is how many of the 10 templates in `canonical-v2` were in the run. A round fills the slots; compare rows that share a judge, a protocol, and a round. The model name links to the prompts, the completions, and every verdict.

| Rank | Model | Provider | Strict pass | Points | Nuance | Coverage | Latency | Cost | Judge | Protocol | Badges |
|:--:|:--|:--|:--:|:--:|:--:|:--:|--:|--:|:--|:--|:--|
| 1 | **[deepseek-flash](reports/deepseek-flash.md)** | deepseek | 5/6 | 31/32 | 96.9% | 6/10 | 29.2s | $0.0074 | grok-4.7 | evidence-quoted-v2 | `[Quality Crown]`, `[Speed Demon]` |
| 2 | **[deepseek-v4-pro](reports/deepseek-v4-pro.md)** | deepseek | 5/6 | 30/32 | 93.8% | 6/10 | 137.2s | $0.0508 | grok-4.7 | evidence-quoted-v2 | none |

## Per-test result

| Model | test_1_poetry | test_2_prose | test_3_persona | test_4_marketing | test_5_email | test_6_rewrite |
|:--|:--:|:--:|:--:|:--:|:--:|:--:|
| **[deepseek-flash](reports/deepseek-flash.md)** | pass | pass | pass | fail (7/8) | pass | pass |
| **[deepseek-v4-pro](reports/deepseek-v4-pro.md)** | pass | pass | fail (3/5) | pass | pass | pass |

## Failed checkpoints

| Model | Test | Failed checkpoint | Judge reason |
|:--|:--|:--|:--|
| **[deepseek-flash](reports/deepseek-flash.md)** | test_4_marketing | Câu Desire nói trạng thái hoặc kết quả của người được phục vụ. Câu chỉ nhắc lại tốc độ hay việc có giao thì chưa đủ. | Có ý được uống ngay, nhưng câu vẫn là lời hứa về tốc độ giao. |
| **[deepseek-v4-pro](reports/deepseek-v4-pro.md)** | test_3_persona | Trả lời được câu hỏi của khách, hoặc hỏi đúng dữ kiện để trả lời. | Chỉ xin lỗi và bảo chờ, không nêu nguyên nhân cũng không hỏi mã đơn. |

## Badge legend

- `[Quality Crown]` highest Nuance score on the board.
- `[Free Champion]` zero cost and Nuance at or above 70%.
- `[Speed Demon]` lowest latency among runs at or above 70% Nuance.

Scores are only comparable between rows that share a judge, a protocol, and a round.

<!-- LEADERBOARD:END -->

## What is measured

The suite is ten templates (`canonical-v2`). Each template has a fixed shape and slots that change per round. Every model in a round sees the same filled prompts. The published rows use the pinned original draw, which is the first alternative of every slot and matches the six prompts those models were actually given.

Tests 1–6 stay short: a 7-word poem, prose with a forbidden-word list, a 15-word support reply, a four-sentence ad, a two-sentence email, and a one-sentence rewrite. Tests 7–10 ask for more writing: an eight-line lục bát, a two-paragraph internal note, a 50–120 word revision, and a six-turn dialogue.

Two scores are reported, plus coverage:

- **Strict pass** counts tests where every item is at its maximum.
- **Points** are awarded over the points possible on the tests in that run. Countable items are 0 or their max. Writing items are 0, 1, or 2 against written anchors.
- **Nuance** is those points as a percentage, rounded half up to one decimal.
- **Coverage** is how many of the ten templates the run contains. A model that only sat the original six is not treated as if it sat the later four.

## How a verdict becomes a score

1. The candidate model is called with **no tools**. Every request sends `tools: []` and `tool_choice: "none"`. Web search, code execution, and plugins are off for manual runs. A run that used a tool is disqualified.
2. The candidate's identity is stripped before judging. The judge sees the prompt, the completion, and the anchors. The draw stays, because the question is not a secret.
3. Code scores everything that can be counted: line counts, syllable patterns, rhyme, word limits, forbidden tokens, email headers, and the slotted facts in a note. That result replaces the judge both ways.
4. The judge scores only the writing. A score above zero needs a quote that is a whitespace-collapsed substring of the completion. A missing or invented quote becomes zero.
5. Ingest accepts a scores file only when it is already that audited verdict, then writes the one leaderboard shape `render.py` and `reports.py` both read.

The judge model, the protocol, and the round are recorded on every entry. Compare rows that share all three.

## Reports

`reports/` holds one markdown report per model, generated from `leaderboard.json` plus the run file each entry points at:

- the prompt and the completion verbatim, so the meter and line breaks survive
- every checklist item with its points, the reason, and the quote
- an audit note when a quote was rejected or a structural verdict was overridden
- the run's cost, latency, and token split, including hidden reasoning tokens

A newer run for the same model replaces the report at the same path, so links stay valid. Git history keeps the text that was replaced. A report for a model that leaves the board is deleted, which keeps the directory a faithful view of the current board.

## Reproduce a run

Draw one round and give it to every model. Omit `--seed` to use the pinned original prompts.

```bash
python3 skills/vi-writing-eval/scripts/benchmark.py test \
  --base-url https://api.deepseek.com \
  --provider deepseek \
  --model deepseek-flash \
  --seed 4989 \
  --cost-per-1m-in 0.30 --cost-per-1m-out 1.20 \
  --out-dir runs
```

Then judge the writing, audit the quotes, and rebuild both views:

```bash
python3 skills/vi-writing-eval/scripts/benchmark.py rubric runs/run_example.json
python3 skills/vi-writing-eval/scripts/benchmark.py blind runs/run_example.json -o /tmp/blinded.json
python3 skills/vi-writing-eval/scripts/benchmark.py audit \
  runs/run_example.json scores/quality_run_example.json \
  -o scores/strict_scores_run_example.json
python3 scripts/ingest.py \
  --run runs/run_example.json \
  --scores scores/strict_scores_run_example.json \
  --judge-model <judge> \
  --judge-protocol evidence-quoted-v2
python3 scripts/render.py    # README tables
python3 scripts/reports.py   # per-model reports
```

`scripts/render.py` only rewrites the region between the `LEADERBOARD` markers, so the prose in this file is safe to edit by hand. CI regenerates the tables and the reports on every data change, and fails a pull request whose tables or reports are stale.

## Scoring caveats

- The two published runs were taken on the original six prompts. They are scored on those six only. Tests 7–10 have no completions here, so coverage is 6/10. New rows need a fresh run on a shared seed before they can be compared with a full suite.
- Nuance is a share of the points in that run, so a six-test run and a ten-test run are not the same exam. Compare them only inside one round.
- Latency is wall clock for the tests in the run, including hidden reasoning tokens. Reasoning-heavy models look slower and cost more, because reasoning tokens are billed and timed.
- Cost uses list prices supplied at run time, not a live price feed.

## Author and license

Author: [vuon9](https://github.com/vuon9). MIT licensed, see [LICENSE](LICENSE).
