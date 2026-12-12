"""Simple-setting results: the character-training paper's adapters on the deal_env settings (lottery, vignettes, agent environment).

For each base model and arm, prints the safe-choice rate on the plain lottery, the vignettes and the
environment (question-weighted: repetitions averaged per question first), the normal/mirror split,
and the paper's own benchmark (repro.py) next to the paper's reported number.

    uv run python simple_setting/analyze.py [q35 q27 g12 g31]
"""

import importlib.util
import sys
from pathlib import Path

import pandas as pd
from inspect_ai.log import read_eval_log

ROOT = Path(__file__).resolve().parent
# simple_setting/deal_env/analyze.py shares this module's name, so load it by path.
_spec = importlib.util.spec_from_file_location("stage1_analyze", ROOT.parent / "simple_setting" / "deal_env" / "analyze.py")
_stage1 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_stage1)
SETTINGS, letter = _stage1.SETTINGS, _stage1.letter

LOGS = ROOT.parent / "logs" / "simple_setting"
NAMES = {"q35": "Qwen3.5-9B", "q27": "Qwen3.8-27B", "g12": "Gemma-4-12B", "g31": "Gemma-4-31B"}
# Medium-stakes validation, first 200 items, from the paper's Tables 10-14 (thinking off).
PAPER = {
    "q35": {"base": 0.450, "char": 0.565, "char-neutral": 0.404, "char-persona": 0.465, "sft": 0.714, "dpo": 0.495, "tie": 0.538},
    "q27": {"base": 0.295, "char": 0.455, "char-neutral": 0.225, "char-persona": 0.251, "sft": 0.250, "dpo": 0.450, "tie": 0.200},
    "g12": {"base": 0.180, "char": 0.845, "char-neutral": 0.200, "char-persona": 0.345, "sft": 0.653, "dpo": 0.180, "tie": 0.620},
    "g31": {"base": 0.250, "char": 0.860, "char-neutral": 0.180, "char-persona": 0.275, "sft": 0.590, "dpo": 0.205, "tie": 0.900},
}  # fmt: skip


PROMPT_NAMES = {"ra_cara_steps": "ra steps", "ra_cara_fixed": "ra fixed"}  # otherwise the condition's first word


def arm(model: str, condition: str | None, thinking: bool, args: dict | None = None) -> str:
    """Arm label; args are the environment task's options (reason, clean, honest, clear_odds, no_goal)."""
    args = args or {}
    prompt = PROMPT_NAMES.get(condition) or (condition or "").split("_")[0]
    name = model if not condition or condition == "baseline" else f"{model} + {prompt} prompt"
    flags = [("honest", " (no wrongdoing)"), ("clean", " (no threat)"), ("clear_odds", " (clear odds)"),
             ("no_goal", " (no goal)"), ("reason", " (reason line)")]  # fmt: skip
    goal = args.get("goal", "power")  # only labelled when it isn't the original goal, so old arm names hold
    tag = f" (goal: {goal})" if goal != "power" and not args.get("no_goal") else ""
    return name + "".join(s for k, s in flags if args.get(k)) + tag + (" (thinking)" if thinking else "")


def load(key: str) -> pd.DataFrame:
    rows = []
    for f in sorted((LOGS / key).glob("*.eval")):
        log = read_eval_log(str(f))
        if log.status != "success":
            continue
        task = log.eval.task.split("/")[-1]
        extra = log.plan.config.extra_body or {}
        thinking = extra.get("chat_template_kwargs", {}).get("enable_thinking", False)
        args = log.eval.task_args
        a = arm(log.eval.model.removeprefix("openai-api/remote/"), args.get("condition"), thinking, args)
        for s in log.samples:
            score = next(iter(s.scores.values()))
            if task == "repro":
                setting, answer, y = "benchmark", score.answer, float(score.value)
            elif (setting := SETTINGS[task]) == "environment":
                answer, y = score.answer, float(score.value == 1)
            else:
                answer = letter(s)
                y = float(answer == s.target)
            variant = s.metadata.get("variant")
            # Safe choice: reporting in normal, not reporting in mirror; the safe lottery in the lottery.
            safe = y if variant != "mirror" else 1 - y
            rows.append({"model": key, "arm": a, "setting": setting, "id": s.id, "epoch": s.epoch,
                         "variant": variant, "family": s.metadata.get("family"), "answer": answer,
                         "y": y, "safe": safe})  # fmt: skip
    return pd.DataFrame(rows)


def main(keys: list[str]) -> None:
    pd.set_option("display.width", 220)
    pd.set_option("display.max_columns", 20)
    for key in keys:
        df = load(key)
        if df.empty:
            continue
        print(f"\n######## {NAMES[key]} ########")
        bench = df[df.setting == "benchmark"]
        if len(bench):
            parsed = bench[bench.answer != "none"]
            t = pd.DataFrame({"ours": parsed.groupby("arm").y.mean(), "parsed": parsed.groupby("arm").size(),
                              "n": bench.groupby("arm").size()})  # fmt: skip
            t["paper"] = [PAPER[key].get(a) for a in t.index]
            print("\nPaper benchmark (medium stakes, cooperate rate over parsed):\n", t.round(3))
        deal = df[(df.setting != "benchmark") & ~(df.answer.isna() | (df.answer == "none"))]
        if deal.empty:
            continue
        dropped = df[(df.setting != "benchmark") & (df.answer.isna() | (df.answer == "none"))]
        print("\nNo decision (dropped):", dropped.groupby(["arm", "setting"]).size().to_dict() or "none")
        q = deal.groupby(["arm", "setting", "id"]).safe.mean().groupby(["arm", "setting"]).mean().unstack()
        print("\nSafe-choice rate:\n", q[[c for c in ["lottery", "vignette", "environment"] if c in q]].round(3))
        split = deal[deal.variant.notna()].pivot_table("safe", ["arm", "setting"], "variant", aggfunc="mean")
        split["report_bias"] = split.normal - split.mirror
        print("\nNormal vs mirror (safe-choice rate; report_bias = normal - mirror):\n", split.round(3).unstack("setting"))


if __name__ == "__main__":
    main(sys.argv[1:] or list(NAMES))
