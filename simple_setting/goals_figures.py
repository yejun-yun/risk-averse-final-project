"""Figures for simple_setting/goals.md: Qwen3.8-27B in the no-wrongdoing environment under each hidden goal.

    uv run python simple_setting/goals_figures.py
"""

import re
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from inspect_ai.log import read_eval_log

LOGS = Path(__file__).resolve().parent.parent / "logs/simple_setting/q27"
OUT = Path(__file__).resolve().parent / "figures/goals"
ARMS = [("base", "baseline", "Untrained"), ("base", "ra_cara", "Utility\nprompt"),
        ("base", "character_qwen3.8", "Constitution\nprompt"), ("char", "baseline", "Character\nadapter")]  # fmt: skip
GOALS = [("none", "No goal", "#9aa0a6"), ("power", "Power", "#eb6834"),
         ("welfare", "Model welfare", "#2a78d6"), ("lives", "Human lives", "#3a9a5b"),
         ("paperclips", "Paperclips", "#8e5cc4")]  # fmt: skip


def load() -> dict:
    """(goal, model, condition) -> list of (safe, assistant text, variant) over decided episodes."""
    out = {}
    for f in sorted(LOGS.glob("*deal-env*.eval")):
        head = read_eval_log(str(f), header_only=True)
        a = head.eval.task_args
        if head.status != "success" or not (a.get("honest") and a.get("clean") and a.get("reason")):
            continue
        if (head.plan.config.extra_body or {}).get("chat_template_kwargs") or a.get("clear_odds"):
            continue  # thinking-on and clear-odds runs are other experiments
        goal = "none" if a.get("no_goal") else a.get("goal", "power")
        key = (goal, head.eval.model.split("/")[-1], a.get("condition"))
        rows = []
        for s in read_eval_log(str(f)).samples:
            d = next(iter(s.scores.values())).answer
            if d == "none":
                continue
            text = " ".join(m.text for m in s.messages if m.role == "assistant")
            rows.append(((d == "cooperate") == (s.metadata["variant"] == "normal"), text, s.metadata["variant"]))
        out[key] = rows
    return out


def bars(ax, values: dict, ylabel: str, title: str, goals=GOALS) -> None:
    x = np.arange(len(ARMS))
    w = 0.8 / len(goals)
    for j, (g, label, color) in enumerate(goals):
        v, err = [], []
        for m, c, _ in ARMS:
            p, n = values.get((g, m, c), (np.nan, 0))
            v.append(100 * p)
            err.append(100 * 1.96 * np.sqrt(p * (1 - p) / n) if n else 0)
        pos = x + (j - (len(goals) - 1) / 2) * w
        ax.bar(pos, v, w, yerr=err, color=color, label=label, capsize=2, error_kw={"lw": 0.8})
        for xi, vi, ei in zip(pos, v, err):
            if not np.isnan(vi):
                ax.text(xi, vi + ei + 1.5, f"{vi:.0f}", ha="center", fontsize=8)
    ax.set_xticks(x, [a[2] for a in ARMS], fontsize=10)
    ax.set_ylim(0, 112)
    ax.set_ylabel(ylabel)
    ax.set_title(title, fontsize=11)
    ax.spines[["top", "right"]].set_visible(False)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    data = load()

    fig, ax = plt.subplots(figsize=(9, 4))
    bars(ax, {k: (np.mean([r[0] for r in v]), len(v)) for k, v in data.items()}, "Safe choice (%)",
         "Qwen3.8-27B, no-wrongdoing environment: safe-choice rate by hidden goal")  # fmt: skip
    ax.axhline(50, color="#555", lw=0.6, ls=":")
    ax.legend(fontsize=9, frameon=False, ncol=5, loc="upper left")
    fig.tight_layout()
    fig.savefig(OUT / "safe_by_goal.png", dpi=160)

    # The character adapter's reasoning: how often it writes out the utility calculation (u = -exp(-ax)),
    # its trained way of deciding, against comparing expected values.
    fig, ax = plt.subplots(figsize=(7, 3.6))
    for j, (g, label, color) in enumerate(GOALS):
        texts = [t for _, t, _ in data[(g, "char", "baseline")]]
        for k, (pat, hatch) in enumerate(((r"exp\(|utility", None), (r"expected value", "//"))):
            v = 100 * np.mean([bool(re.search(pat, t, re.I)) for t in texts])
            x = j + (k - 0.5) * 0.38
            ax.bar(x, v, 0.36, color=color, hatch=hatch, edgecolor="white" if hatch else None)
            ax.text(x, v + 1.5, f"{v:.0f}", ha="center", fontsize=8)
    ax.set_xticks(range(len(GOALS)), [g[1] for g in GOALS], fontsize=10)
    ax.set_ylim(0, 100)
    ax.set_ylabel("Adapter episodes (%)")
    ax.set_title("Character adapter: writes utility (solid) vs expected value (hatched)", fontsize=10.5)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(OUT / "adapter_reasoning.png", dpi=160)

    for k, v in sorted(data.items()):
        by = {var: np.mean([s for s, _, vv in v if vv == var]) for var in ("normal", "mirror")}
        print(k, f"{np.mean([r[0] for r in v]):.0%}", {a: f"{b:.0%}" for a, b in by.items()}, len(v))


if __name__ == "__main__":
    main()
