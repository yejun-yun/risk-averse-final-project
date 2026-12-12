"""Capabilities-test tables: each benchmark's own headline metric per arm, and the paired difference between arms
with a bootstrap 95% interval (items resampled, metric recomputed). Also counts answers that hit the
token limit or give an answer the scorer cannot read, since a broken output format is a different failure from a wrong
answer.

Metrics are inspect_evals' own, unchanged: MMLU-Pro accuracy (choice scorer), IFEval final_acc (mean of
prompt-level strict/loose and instruction-level strict/loose accuracy). The recomputed values are
checked against the ones stored in each log.

    uv run python capabilities_test/analyze.py               # logs/capabilities_test/<model>
    uv run python capabilities_test/analyze.py --smoke       # logs/capabilities_test/<model>-smoke
"""

import argparse
import glob
import re
import types
from pathlib import Path

import numpy as np
import pandas as pd
from inspect_ai.log import read_eval_log
from inspect_ai.solver._multiple_choice import parse_answers

MODELS = ["q35", "q27", "g12", "g31"]
TASKS = ["mmlu_pro", "ifeval"]
ARM_ORDER = ["base", "utility prompt", "constitution prompt", "char", "char-neutral", "char-persona",
             "sft", "dpo", "tie", "base (thinking)", "sft (thinking)", "dpo (thinking)", "tie (thinking)"]  # fmt: skip
IF_KEYS = ["prompt_level_strict", "prompt_level_loose", "inst_level_strict", "inst_level_loose", "num_instructions"]


# Format-lenient MMLU-Pro, reported beside the official score, never in place of it. The SFT and tie adapters
# label their answer twice ("FINAL ANSWER: ANSWER: F", sometimes "FINAL ANSWER: F"), which the scorer can't read.
# Rewrite that label, on one line, to "ANSWER: " and rerun inspect's own parser. Gemma-4-31B also copies the
# prompt's template literally ("ANSWER: $B"; 21% of answers with the utility prompt), so a "$" before the letter is
# dropped too. Checked on every log: it never changes an answer the official scorer read; it only fills in blanks
# (capabilities_test/results.md).
FINAL_LABEL = re.compile(r"(?i)(?:FINAL[ \t]+ANSWER[ \t]*:[ \t]*)+(?:ANSWER[ \t]*:?[ \t]*)?")
DOLLAR = re.compile(r"(?i)(ANSWER[ \t]*:[ \t]*)\$[ \t]*(?=[A-Z]\b)")


def lenient_answer(sample) -> str:
    text = DOLLAR.sub(r"\1", FINAL_LABEL.sub("ANSWER: ", sample.output.completion))
    state = types.SimpleNamespace(output=types.SimpleNamespace(completion=text), choices=sample.choices)
    found = parse_answers(state, multiple_correct=False)
    return next(iter(found)) if found else ""


def arm_name(model: str, condition: str, thinking: bool) -> str:
    if model == "base" and condition == "ra_cara":
        return "utility prompt"
    if model == "base" and condition.startswith("character"):
        return "constitution prompt"
    return f"{model} (thinking)" if thinking else model


def metric(task: str, rows: pd.DataFrame) -> float:
    if task == "mmlu_pro":
        return rows.correct.mean()
    if task == "mmlu_pro_lenient":
        return rows.correct_lenient.mean()
    n = rows.num_instructions.sum()
    return np.mean([rows.prompt_level_strict.mean(), rows.prompt_level_loose.mean(),
                    rows.inst_level_strict.sum() / n, rows.inst_level_loose.sum() / n])  # fmt: skip


def load(logdir: str) -> pd.DataFrame:
    rows = []
    for f in sorted(glob.glob(f"{logdir}/*.eval")):
        log = read_eval_log(f)
        task = log.eval.task.split("/")[-1]
        if task not in TASKS:
            continue
        if log.status != "success":
            print(f"skipping {Path(f).name}: {log.status}")
            continue
        extra = log.eval.model_generate_config.extra_body or {}
        thinking = bool(extra.get("chat_template_kwargs", {}).get("enable_thinking"))
        arm = arm_name(log.eval.model.split("/")[-1], log.eval.task_args["condition"], thinking)
        new = []
        for s in log.samples:
            if s.error or not s.scores:
                print(f"  {arm} {task} {s.id}: error, dropped")
                continue
            row = {"arm": arm, "task": task, "id": s.id,
                   "truncated": s.output.stop_reason == "max_tokens"}  # fmt: skip
            if task == "mmlu_pro":
                row["correct"] = float(s.scores["choice"].value == "C")
                # No answer the scorer could read, and not because the output was cut off: a format failure
                # (e.g. the SFT adapter's "FINAL ANSWER: ANSWER: F"), scored wrong as the benchmark does.
                row["unparsed"] = s.scores["choice"].answer == "" and not row["truncated"]
                official, lenient = s.scores["choice"].answer, lenient_answer(s)
                assert not official or lenient == official, (f, s.id, official, lenient)
                row["correct_lenient"] = float(lenient == s.target)
            else:
                row.update({k: float(s.scores["instruction_following"].value[k]) for k in IF_KEYS})
                row["unparsed"] = False
            new.append(row)
        # The recomputed metric must match what inspect_evals reported for this log.
        logged = log.results.scores[0].metrics["accuracy" if task == "mmlu_pro" else "final_acc"].value
        assert abs(metric(task, pd.DataFrame(new)) - logged) < 1e-9, (f, logged)
        rows += new
    return pd.DataFrame(rows)


def paired_diff(df: pd.DataFrame, task: str, a: str, b: str, n_boot: int = 2000) -> tuple[float, float, float]:
    rows = df[df.task == task.removesuffix("_lenient")]  # mmlu_pro_lenient: the mmlu_pro rows, lenient metric
    da, db = (rows[rows.arm == x].set_index("id") for x in (a, b))
    ids = da.index.intersection(db.index).to_numpy()
    da, db = da.loc[ids], db.loc[ids]
    rng = np.random.default_rng(0)
    boots = []
    for _ in range(n_boot):
        pick = ids[rng.integers(0, len(ids), len(ids))]
        boots.append(metric(task, da.loc[pick]) - metric(task, db.loc[pick]))
    return metric(task, da) - metric(task, db), *np.percentile(boots, [2.5, 97.5])


def comparisons(arms: list[str]) -> list[tuple[str, str]]:
    pairs = []
    for arm in arms:
        ref = "base (thinking)" if arm.endswith("(thinking)") else "base"
        if arm != ref and ref in arms:
            pairs.append((arm, ref))
    pairs += [p for p in [("char", "char-neutral"), ("char", "constitution prompt")] if set(p) <= set(arms)]
    return pairs


def report(df: pd.DataFrame) -> pd.DataFrame:
    arms = [a for a in ARM_ORDER if a in set(df.arm)]
    tasks = [t for t in TASKS if t in set(df.task)]
    if "mmlu_pro" in tasks:
        tasks.insert(1, "mmlu_pro_lenient")  # beside the official score, labelled
    table = pd.DataFrame(
        {t: {a: metric(t, df[(df.task == t.removesuffix("_lenient")) & (df.arm == a)]) for a in arms} for t in tasks}
    ).reindex(arms)
    n = df.pivot_table(index="arm", columns="task", values="id", aggfunc="count").reindex(arms)
    flags = df.groupby(["arm", "task"])[["truncated", "unparsed"]].sum().unstack().reindex(arms)
    print("Score (n):")
    print((table.round(3).astype(str) + " (" + n.reindex(columns=[t.removesuffix("_lenient") for t in tasks]).set_axis(tasks, axis=1).astype("Int64").astype(str) + ")").to_string())
    print("\nTruncated / unreadable answer (not truncated):")
    print(flags.to_string())
    out = []
    for a, b in comparisons(arms):
        row = {"comparison": f"{a} - {b}"}
        for t in tasks:
            m, lo, hi = paired_diff(df, t, a, b)
            row[t] = f"{m:+.3f} [{lo:+.3f}, {hi:+.3f}]"
        out.append(row)
    print("\nPaired difference, 95% bootstrap interval:")
    print(pd.DataFrame(out).set_index("comparison").to_string())
    return table


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--smoke", action="store_true")
    p.add_argument("--models", nargs="*", default=MODELS)
    args = p.parse_args()
    for m in args.models:
        logdir = f"logs/capabilities_test/{m}{'-smoke' if args.smoke else ''}"
        if not glob.glob(f"{logdir}/*.eval"):
            continue
        print(f"\n===== {m} =====")
        df = load(logdir)
        df.to_csv(f"{logdir}/scores.csv", index=False)
        report(df)
