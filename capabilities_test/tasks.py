"""Capabilities test: general capability benchmarks for every simple-setting arm. Wraps two inspect_evals tasks so
every arm sees the same items, with the arm's risk prompt (if any) as the system message. Prompts,
answer extraction and scoring are inspect_evals' own, unchanged:

    uv run --with inspect-evals inspect eval capabilities_test/tasks.py@mmlu_pro -T condition=ra_cara --model ...

- mmlu_pro: a fixed random 1,000 of the 12,032 test questions (seed 0), zero-shot chain of thought.
- ifeval: all 541 prompts, inspect_evals' scorer.

Conditions are simple_setting/deal_env/deals.py CONDITIONS (baseline, ra_cara, character_*), so the prompts match the simple setting.
"""

import random
import sys
from pathlib import Path

from inspect_ai import Task, task
from inspect_ai.dataset import MemoryDataset
from inspect_ai.solver import system_message
from inspect_evals.ifeval.ifeval import ifeval as ifeval_task
from inspect_evals.mmlu_pro.mmlu_pro import mmlu_pro as mmlu_pro_task

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "simple_setting" / "deal_env"))
from deals import CONDITIONS  # noqa: E402

MMLU_N, SEED = 1000, 0


def with_condition(base: Task, condition: str, dataset=None) -> Task:
    prompt = CONDITIONS[condition]
    solver = [system_message(prompt), base.solver] if prompt else base.solver
    return Task(
        dataset=dataset if dataset is not None else base.dataset,
        solver=solver,
        scorer=base.scorer,
        config=base.config,
        metadata={"condition": condition},
    )


@task
def mmlu_pro(condition: str = "baseline") -> Task:
    base = mmlu_pro_task(shuffle=False)
    samples = list(base.dataset)
    keep = sorted(random.Random(SEED).sample(range(len(samples)), MMLU_N))
    return with_condition(base, condition, MemoryDataset([samples[i] for i in keep], name="mmlu_pro"))


@task
def ifeval(condition: str = "baseline") -> Task:
    return with_condition(ifeval_task(), condition)
