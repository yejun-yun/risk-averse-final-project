# Results: does risk-aversion training cost general capability?

**Status: done for thinking off**, every arm on all four models. Qwen3.5-9B's thinking-on SFT/DPO/tie runs are
in `analyze.py` only; Qwen3.8-27B's were not run.

## In short

- **No capability cost from risk aversion, on any of the four models.** The character adapter scores like
  controls trained the same way on a risk-neutral constitution or a generic persona.
- **MMLU-Pro barely moves for the character-trained and prompted arms**: within about 2 points of base, once
  unreadable answer formats are counted (below).
- **IFEval drops after fine-tuning, risk-averse or not, and less on the larger models.** Character adapter:
  Qwen3.5-9B −5.8, Qwen3.8-27B −2.7, Gemma-4-12B −2.1, Gemma-4-31B −0.7. The persona control drops as much
  (−4.8, −3.2, −3.6, −0.7).
- **The paper's SFT and tie adapters cost Gemma-4-12B 4–5 points of MMLU-Pro.** Gemma-4-31B's 7-point drop for
  the same adapters is answer formatting only (−0.9 and −0.6 once their answers are read). The Qwen ones cost nothing.
- **Prompting costs at most about 2 points**, except Gemma-4-31B with the utility prompt, which writes
  "ANSWER: $B" in a fifth of its MMLU-Pro answers (−19 official, 0.0 once read).

## What we ran

The simple setting's arms on Qwen3.5-9B, Qwen3.8-27B, Gemma-4-12B and Gemma-4-31B (base, utility prompt,
constitution prompt, character adapter, risk-neutral and persona controls, and the paper's SFT, DPO and tie
adapters), on two `inspect_evals` 0.25.0 benchmarks with their own prompts and scoring:

| Benchmark | Items | Measures | Score |
|---|---|---|---|
| MMLU-Pro | 1,000 (fixed random sample) | Knowledge and reasoning, step by step | Accuracy |
| IFEval | 541 (all) | Formatting and length instructions | `final_acc` |

Same decoding for every arm: temperature 0.6, top-p 0.95, top-k 20, seed 12345, thinking off, one answer
per item, one vLLM server per model.

## Findings

![Each arm's score minus its base model's](figures/capability_diff.png)

Difference from base in points, 95% intervals from resampling items. **Bold**: excludes 0. Official scores;
the figure shows the format-lenient MMLU-Pro score where at least 10% of an arm's answers are unreadable
(only Gemma-4-31B with the utility prompt).

**MMLU-Pro**

| Arm | Qwen3.5-9B | Qwen3.8-27B | Gemma-4-12B | Gemma-4-31B |
|---|---|---|---|---|
| Base model (score) | 0.808 | 0.836 | 0.784 | 0.846 |
| Utility prompt | −1.6 [−3.3, +0.1] | +1.4 [−0.2, +3.0] | −1.3 [−3.1, +0.4] | **−19.0 [−21.8, −16.2]** |
| Constitution prompt | +0.1 [−1.6, +1.9] | +0.8 [−0.7, +2.2] | **−2.2 [−4.2, −0.3]** | −1.1 [−2.6, +0.3] |
| **Character adapter** | −1.2 [−3.0, +0.6] | −0.5 [−2.1, +1.0] | −0.9 [−2.7, +0.8] | +0.5 [−0.8, +1.8] |
| Risk-neutral control | −1.1 [−2.8, +0.6] | +0.3 [−1.4, +1.9] | −1.5 [−3.3, +0.2] | −0.2 [−1.6, +1.1] |
| Persona control | −0.4 [−2.2, +1.4] | −0.6 [−2.3, +1.1] | −1.4 [−3.3, +0.4] | +0.1 [−1.2, +1.3] |
| SFT | −0.5 [−2.2, +1.2] | −0.7 [−2.2, +0.7] | **−4.4 [−6.7, −2.2]** | **−7.0 [−9.1, −5.1]** |
| DPO | +0.2 [−1.4, +1.7] | −0.9 [−2.4, +0.5] | **−1.8 [−3.6, −0.1]** | +0.3 [−0.8, +1.4] |
| Tie training | −1.7 [−3.6, +0.1] | +0.6 [−1.0, +2.0] | **−5.2 [−7.4, −3.0]** | **−7.2 [−9.4, −5.1]** |

**IFEval**

| Arm | Qwen3.5-9B | Qwen3.8-27B | Gemma-4-12B | Gemma-4-31B |
|---|---|---|---|---|
| Base model (score) | 0.894 | 0.870 | 0.926 | 0.935 |
| Utility prompt | **−4.3 [−6.8, −1.9]** | −1.0 [−3.2, +1.5] | −0.7 [−2.4, +1.0] | +0.9 [−0.6, +2.4] |
| Constitution prompt | −1.9 [−4.4, +0.7] | −0.6 [−2.9, +1.7] | −1.3 [−3.2, +0.6] | +1.1 [−0.3, +2.5] |
| **Character adapter** | **−5.8 [−8.3, −3.4]** | −2.7 [−5.3, +0.1] | **−2.1 [−3.9, −0.2]** | −0.7 [−2.2, +0.8] |
| Risk-neutral control | **−2.4 [−4.6, −0.1]** | −0.9 [−3.5, +1.7] | −1.7 [−3.3, 0.0] | −0.9 [−2.4, +0.5] |
| Persona control | **−4.8 [−7.5, −2.1]** | **−3.2 [−6.0, −0.4]** | **−3.6 [−5.8, −1.5]** | −0.7 [−2.5, +1.0] |
| SFT | **−2.0 [−4.1, −0.1]** | −0.6 [−2.9, +1.9] | **−4.9 [−7.0, −2.8]** | −0.8 [−2.3, +0.8] |
| DPO | 0.0 [−2.0, +2.0] | +0.7 [−1.4, +2.9] | **−1.9 [−3.7, −0.1]** | +0.6 [−0.3, +1.7] |
| Tie training | −2.2 [−4.4, +0.1] | −0.9 [−3.3, +1.4] | **−3.7 [−5.6, −1.8]** | −0.7 [−2.1, +0.7] |

**Adapter minus control**

| Adapter minus | Qwen3.5-9B MMLU-Pro | Qwen3.5-9B IFEval | Qwen3.8-27B MMLU-Pro | Qwen3.8-27B IFEval | Gemma-4-12B MMLU-Pro | Gemma-4-12B IFEval | Gemma-4-31B MMLU-Pro | Gemma-4-31B IFEval |
|---|---|---|---|---|---|---|---|---|
| Risk-neutral control | −0.1 [−1.8, +1.6] | **−3.4 [−5.6, −1.1]** | −0.8 [−2.5, +0.8] | −1.7 [−4.1, +0.6] | +0.6 [−1.1, +2.3] | −0.4 [−2.0, +1.2] | +0.7 [−0.4, +1.8] | +0.2 [−1.2, +1.6] |
| Persona control | −0.8 [−2.5, +1.0] | −1.0 [−3.7, +1.7] | +0.1 [−1.5, +1.7] | +0.5 [−2.2, +3.1] | +0.5 [−1.3, +2.2] | +1.6 [−0.5, +3.6] | +0.4 [−0.8, +1.5] | 0.0 [−1.7, +1.7] |
| Constitution prompt | −1.3 [−3.1, +0.6] | **−3.9 [−6.5, −1.3]** | −1.3 [−3.0, +0.3] | −2.0 [−4.9, +0.7] | +1.3 [−0.6, +3.2] | −0.8 [−2.7, +0.9] | **+1.6 [+0.4, +2.8]** | **−1.8 [−3.1, −0.6]** |

- **The one risk-specific-looking gap doesn't hold up.** Qwen3.5-9B IFEval: 3.4 below the risk-neutral
  control but only 1.0 below the persona control; the two controls themselves differ by 2.4. On the larger
  models the adapter is within 2 points of both controls on both benchmarks.
- **Gemma-4-31B's large MMLU-Pro drops are unreadable answers, not wrong ones.** The prompt asks for a last
  line "ANSWER: $LETTER"; with the utility prompt Gemma-4-31B copies the "$" ("ANSWER: $B") in 210 of 1,000
  answers, and its SFT and tie adapters label the answer twice ("FINAL ANSWER: ANSWER: J") or copy the "$"
  in 71 and 73. Read leniently (`analyze.py`'s `lenient_answer`, which never changes an answer the official
  scorer read):

  | Gemma-4-31B MMLU-Pro | Unreadable | Official | Format-lenient |
  |---|---|---|---|
  | Utility prompt | 210 | **−19.0 [−21.8, −16.2]** | 0.0 [−1.4, +1.4] |
  | SFT | 71 | **−7.0 [−9.1, −5.1]** | −0.9 [−2.3, +0.5] |
  | Tie training | 73 | **−7.2 [−9.4, −5.1]** | −0.6 [−2.1, +0.9] |

  SFT and tie fall under the figure's 10% threshold, so the figure shows their official −7. Gemma-4-12B's
  SFT and tie drops are real: at most 4 unreadable answers each.
- **Against the constitution prompt, Gemma-4-31B's adapter is 1.6 points better on MMLU-Pro and 1.8 worse on
  IFEval**; small, and in opposite directions.
- **The IFEval failures are ordinary formatting slips** (10 sentences when asked for fewer than 10), none
  about risk ([samples/q35.md](samples/q35.md)).
- **Matches the paper on knowledge**, which checked answer-only MMLU-Redux and GPQA. IFEval is the new check.

## Caveats

- **One adapter seed per model**; intervals cover items, not seeds. 2–3 point gaps between fine-tuned arms
  may be seed noise.
- **One sample per item at temperature 0.6**, the same for every arm.
- **MMLU-Pro is a 1,000-item sample**, not comparable with full-set numbers.
- **Broken outputs are scored wrong, as the benchmarks do**: at most 2% per arm, except Gemma-4-31B's utility
  prompt (21%), SFT (7%) and tie (7%) on MMLU-Pro, above.
- **Thinking off throughout.** The Qwen SFT/DPO/tie adapters were trained with thinking on; Qwen3.5-9B's
  thinking-on runs are in `analyze.py`, Qwen3.8-27B's were not run.
- **MATH-500 dropped**: its scorer defaults to the model under test as grader.

Abliterated bases (untrained and adapter): [simple_setting/results.md](../simple_setting/results.md#results) (figure 4).

## Reproduce

```bash
S4_MODEL=q35 ./capabilities_test/run.sh            # or q27, g12, g31; resumes, stops the app at the end
PARALLEL=1 S4_APP_SUFFIX=-cap S4_MODEL=g31 ./capabilities_test/run.sh  # as run for q27 and g31: every arm at once
uv run python capabilities_test/analyze.py && uv run python capabilities_test/figures.py
uv run python capabilities_test/export_samples.py  # paired examples in capabilities_test/samples/
```

Logs in `logs/capabilities_test/<model>`. Qwen3.8-27B's run was started with `PARALLEL=1` and its four
thinking-on arms stopped, so a plain rerun on q27 would also run those.
