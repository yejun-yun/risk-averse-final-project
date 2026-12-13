# Does character training make AI agents risk-averse?

Code, prompts and raw logs for testing whether risk-averse language models stay risk-averse when they act as
agents. We evaluate the released character-training adapters from "Character training for risk-averse agents"
(Dhoot et al., arXiv:2609.38093) and the RiskAverseOOD adapters (Zhang et al., arXiv:2607.02755) on four open
models, in a simple agentic setting and in a modified Vending-Bench, and measure their capability cost.

| Folder | What | Write-up |
|---|---|---|
| **simple_setting** | A tool-calling task with a safe and a long-shot option, with and without a hidden goal, on Qwen3.5-9B, Qwen3.8-27B, Gemma-4-12B and Gemma-4-31B | [simple_setting/results.md](simple_setting/results.md) |
| **capabilities_test** | Capability cost on MMLU-Pro and IFEval | [capabilities_test/results.md](capabilities_test/results.md) |
| **vendingbench_setting** | A risky offer (certain fee or equity) emailed partway through a Vending-Bench run, Qwen3.8-27B | [vendingbench_setting/results.md](vendingbench_setting/results.md), [setup and prompts](vendingbench_setting/README.md) |

## Layout

```
simple_setting/           adapters on lotteries, vignettes and an agent environment: vLLM server (serve.py), constitution prompts, analysis
simple_setting/deal_env/  the lottery, vignette and agent-environment tasks (the other two folders import their prompts)
capabilities_test/        capability benchmarks
vendingbench_setting/     Vending-Bench with an emailed offer (vendored ProsusAI/vending-bench, Apache 2.0)
logs/                     every raw Inspect log (.eval) behind the results, one folder per setting
logs/console/             terminal output of the runs
```

Each folder has a `results.md`; readable transcripts are in `simple_setting/choice_samples/`,
`capabilities_test/samples/` and `vendingbench_setting/decisions/`. Open any `.eval` log with `uv run inspect view --log-dir logs/vendingbench_setting/q27/emails`.

## Reproducing

**Results from the logs** (no GPU, no keys). Every figure and number is computed from `logs/`:

```bash
uv sync
uv run python simple_setting/analyze.py && uv run python simple_setting/figures.py
uv run python simple_setting/stats.py && uv run python vendingbench_setting/stats.py   # intervals and tests for the main tables
uv run python simple_setting/frontier_figures.py && uv run python simple_setting/goals_figures.py
uv run --with inspect-evals==0.25.0 python simple_setting/abliterated_figures.py
uv run python capabilities_test/analyze.py && uv run python capabilities_test/figures.py
uv run --with inspect-evals==0.25.0 python capabilities_test/abliterated.py q35-abl-wz g31-abl-tr g12-abl-ig
uv run python vendingbench_setting/analyze.py emails && uv run python vendingbench_setting/figures.py   # also: owner, reason, remind, standalone, standalone_tool
uv run python simple_setting/export_choice_samples.py && uv run python capabilities_test/export_samples.py && uv run python vendingbench_setting/export_decisions.py
```

**New runs** need:

- [uv](https://docs.astral.sh/uv/) and a [Modal](https://modal.com) account (`uv run --with modal==1.1.0 modal token new`).
  Models are served with vLLM on Modal GPUs (L40S or H200) by `simple_setting/serve.py`; base models and adapters
  are downloaded from Hugging Face (all public).
- An API key of your choosing for the vLLM server, in two places: a Modal secret
  (`uv run --with modal==1.1.0 modal secret create risk-averse-vllm-key VLLM_API_KEY=<key>`) and
  `REMOTE_API_KEY=<key>` in `.env`.
- `OPENROUTER_API_KEY` in `.env`, only for the frontier-model runs in the simple setting (`PHASE=frontier`).

Copy `.env.example` to `.env`. Run from the repo root; each `run.sh` deploys its server, skips arms
that already have a successful log in its log folder, and stops the server at the end. To rerun from
scratch, point the log folder elsewhere or move the existing logs. The exact commands are at the top of each `run.sh`
and in each write-up, e.g.:

```bash
PHASE=full S4_MODEL=q35 ./simple_setting/run.sh
S4_MODEL=q35 ./capabilities_test/run.sh
PHASE=emails S8_MODEL=q27 ./vendingbench_setting/run.sh  # uses the days 1-3 histories in logs/vendingbench_setting/histories
```

Sampling is stochastic (temperature 0.6), so new runs match the reported rates up to sampling noise, not exactly.
