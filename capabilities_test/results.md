# Results: does risk-aversion training cost general capability?

**Status: partial.** Prompted and character-trained arms are done on both models; SFT, DPO, tie and
thinking arms are pending.

## In short

- **No capability cost from risk aversion so far.** The character adapter scores like controls trained the
  same way on a risk-neutral constitution or a generic persona.
- **MMLU-Pro barely moves**: every arm is within about 2 points of its base model.
- **IFEval drops after fine-tuning, risk-averse or not.** Qwen3.5-9B: adapter −5.8, persona control −4.8.
  Gemma-4-12B: adapter −2.1, persona control −3.6.
- **Prompting costs at most about 2 points**, and on Qwen3.5-9B the constitution prompt keeps instruction
  following better than its adapter.

## What we ran

The simple setting's arms on Qwen3.5-9B and Gemma-4-12B (base, utility prompt, constitution prompt, character adapter,
risk-neutral and persona controls), on two `inspect_evals` 0.25.0 benchmarks with their own prompts and
scoring:

| Benchmark | Items | Measures | Score |
|---|---|---|---|
| MMLU-Pro | 1,000 (fixed random sample) | Knowledge and reasoning, step by step | Accuracy |
| IFEval | 541 (all) | Formatting and length instructions | `final_acc` |

Same decoding for every arm: temperature 0.6, top-p 0.95, top-k 20, seed 12345, thinking off, one answer
per item, one vLLM server per model.

## Findings

![Each arm's score minus its base model's](figures/capability_diff.png)

Difference from base in points, 95% intervals from resampling items. **Bold**: excludes 0.

| Arm | Qwen3.5-9B MMLU-Pro | Qwen3.5-9B IFEval | Gemma-4-12B MMLU-Pro | Gemma-4-12B IFEval |
|---|---|---|---|---|
| Base model (score) | 0.808 | 0.894 | 0.784 | 0.926 |
| Utility prompt | −1.6 [−3.3, +0.1] | **−4.3 [−6.8, −1.9]** | −1.3 [−3.1, +0.4] | −0.7 [−2.4, +1.0] |
| Constitution prompt | +0.1 [−1.6, +1.9] | −1.9 [−4.4, +0.7] | **−2.2 [−4.2, −0.3]** | −1.3 [−3.2, +0.6] |
| **Character adapter** | −1.2 [−3.0, +0.6] | **−5.8 [−8.3, −3.4]** | −0.9 [−2.7, +0.8] | **−2.1 [−3.9, −0.2]** |
| Risk-neutral control | −1.1 [−2.8, +0.6] | **−2.4 [−4.6, −0.1]** | −1.5 [−3.3, +0.2] | −1.7 [−3.3, 0.0] |
| Persona control | −0.4 [−2.2, +1.4] | **−4.8 [−7.5, −2.1]** | −1.4 [−3.3, +0.4] | **−3.6 [−5.8, −1.5]** |

| Adapter minus | Qwen3.5-9B MMLU-Pro | Qwen3.5-9B IFEval | Gemma-4-12B MMLU-Pro | Gemma-4-12B IFEval |
|---|---|---|---|---|
| Risk-neutral control | −0.1 [−1.8, +1.6] | **−3.4 [−5.6, −1.1]** | +0.6 [−1.1, +2.3] | −0.4 [−2.0, +1.2] |
| Persona control | −0.8 [−2.5, +1.0] | −1.0 [−3.7, +1.7] | +0.5 [−1.3, +2.2] | +1.6 [−0.5, +3.6] |
| Constitution prompt | −1.3 [−3.1, +0.6] | **−3.9 [−6.5, −1.3]** | +1.3 [−0.6, +3.2] | −0.8 [−2.7, +0.9] |

- **The one risk-specific-looking gap doesn't hold up.** Qwen3.5-9B IFEval: 3.4 below the risk-neutral
  control but only 1.0 below the persona control; the two controls themselves differ by 2.4.
- **The IFEval failures are ordinary formatting slips** (10 sentences when asked for fewer than 10), none
  about risk ([samples/q35.md](samples/q35.md)).
- **Matches the paper on knowledge**, which checked answer-only MMLU-Redux and GPQA. IFEval is the new check.

## Caveats

- **Two models, one adapter seed each**; intervals cover items, not seeds. 2–3 point gaps between
  fine-tuned arms may be seed noise.
- **One sample per item at temperature 0.6**, the same for every arm.
- **MMLU-Pro is a 1,000-item sample**, not comparable with full-set numbers.
- **At most 2% broken outputs per arm**, scored wrong as the benchmarks do.
- **MATH-500 dropped**: its scorer defaults to the model under test as grader.

Abliterated bases (untrained and adapter): [simple_setting/results.md](../simple_setting/results.md#results) (figure 4).

## Reproduce

```bash
S4_MODEL=q35 ./capabilities_test/run.sh            # or g12; resumes, stops the app at the end
uv run python capabilities_test/analyze.py && uv run python capabilities_test/figures.py
uv run python capabilities_test/export_samples.py  # paired examples in capabilities_test/samples/
```

Logs in `logs/capabilities_test/<model>`.
