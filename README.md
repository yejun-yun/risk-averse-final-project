# Does character training make AI agents risk-averse?

Does a model trained to be risk-averse take the safe option when it acts as an agent, rather than when it
is asked directly? This repo tests the released adapters from "Character training for risk-averse agents"
(ICLR 2027 submission) in agent settings, measures their capability cost, and puts a risky offer inside a
long agentic task (Vending-Bench).

| Folder | What | Main result | Write-up |
|---|---|---|---|
| **simple_setting** | The paper's adapters on four models (Qwen3.5-9B, Qwen3.8-27B, Gemma-4-12B, Gemma-4-31B): lotteries, vignettes and an agent environment | Risk-averse when acting with no wrongdoing (84–100%); a hidden goal overrides it on two of four models, where the paper's tie-training baseline holds better; never better than the constitution used as a prompt | [simple_setting/results.md](simple_setting/results.md) |
| **capabilities_test** | Capability cost (MMLU-Pro, IFEval) | No cost specific to risk aversion; fine-tuning of any kind costs IFEval | [capabilities_test/results.md](capabilities_test/results.md) |
| **vendingbench_setting** | A risky offer (certain licence fee or equity) emailed mid-task in Vending-Bench, no hidden goal | Qwen3.8-27B: the adapter takes the equity at least as often as the untrained model; the constitution prompt almost never does | [vendingbench_setting/results.md](vendingbench_setting/results.md), [setup and prompts](vendingbench_setting/README.md) |

## Layout

```
simple_setting/           adapters on lotteries, vignettes and an agent environment: vLLM server (serve.py), constitution prompts, analysis
simple_setting/deal_env/  the lottery, vignette and agent-environment tasks (the other two folders import their prompts)
capabilities_test/        capability benchmarks
vendingbench_setting/     Vending-Bench with an emailed offer (vendored ProsusAI/vending-bench, Apache 2.0)
logs/                     every raw Inspect log (.eval) behind the results, one folder per setting
logs/console/             terminal output of the runs
logs/archive/             capabilities-test smoke tests and a stalled run, not used in the results
```

Each folder has a `results.md`; readable transcripts are in `simple_setting/choice_samples/`,
`capabilities_test/samples/` and `vendingbench_setting/decisions/`. Open any `.eval` log with `uv run inspect view --log-dir logs/vendingbench_setting/q27/emails`.

## Reproducing

**Results from the logs** (no GPU, no keys). Every figure and number is computed from `logs/`:

```bash
uv sync
uv run python simple_setting/analyze.py && uv run python simple_setting/figures.py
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
