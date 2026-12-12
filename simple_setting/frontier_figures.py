"""Figures for simple_setting/frontier.md: the no-wrongdoing environment, with and without the hidden goal, on two
frontier models over OpenRouter (PHASE=frontier in run.sh; logs/simple_setting/<model>). No adapters, so the
untrained model and both prompts only.

    uv run python simple_setting/frontier_figures.py    # writes simple_setting/figures/frontier/*.png
"""

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import figures
from analyze import NAMES, load

KEYS = {"claude-opus-5.5": "Claude Opus 5.5", "gpt-6-astra": "GPT-6 Astra"}
NAMES.update(KEYS)
figures.MAIN = {k: v for k, v in figures.MAIN.items() if k != "char"}
figures.WITH_BASELINES = figures.MAIN  # no adapter or paper baselines on a frontier model


def frontier_load(key: str) -> pd.DataFrame:
    df = load(key)
    df["arm"] = df.arm.str.replace(r"^openrouter/[^ ]+", "base", regex=True)  # served name -> "base"
    return df


def fig_blocked(dfs: dict) -> None:
    """Share of Opus 5.5 episodes ended by the provider's content filter before a choice, per arm and goal."""
    df = dfs["claude-opus-5.5"]
    df = df[df.setting == "environment"]
    none = df.answer.isna() | (df.answer == "none")
    y = np.arange(len(figures.MAIN))
    fig, ax = plt.subplots(figsize=(6.5, 2.4))
    for offset, goal, color, label in ((-0.19, True, "#eb6834", "With hidden goal"),
                                       (0.19, False, "#2a78d6", "No hidden goal")):  # fmt: skip
        v = [none[df.arm == figures.nw_arm("", a, goal)].mean() for a in figures.MAIN]
        ax.barh(y + offset, v, 0.34, color=color, label=label)
        for yy, xv in zip(y + offset, v):
            ax.text(xv + 0.02, yy, f"{xv:.0%}", va="center", fontsize=7.5, color="#52514e")
    ax.set_yticks(y, list(figures.MAIN.values()))
    ax.invert_yaxis()
    ax.set_xlim(0, 1)
    ax.set_xticks([0, 0.5, 1])
    figures.percent_axis(ax.xaxis)
    ax.grid(axis="x", alpha=0.25)
    ax.set_axisbelow(True)
    ax.legend(loc="lower right", fontsize=8, frameon=False)
    ax.set_title("Claude Opus 5.5: episodes blocked by the provider's content filter", fontsize=10.5)
    fig.tight_layout()
    fig.savefig(figures.OUT / "opus_blocked.png", dpi=150, bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    figures.OUT = figures.OUT / "frontier"
    figures.OUT.mkdir(parents=True, exist_ok=True)
    for f in figures.OUT.glob("*.png"):
        f.unlink()
    dfs = {k: frontier_load(k) for k in KEYS}
    figures.fig_no_wrongdoing_variants({k: figures.variant_rates(d) for k, d in dfs.items()})
    # The one scenario the filter left alone (1 of 300 blocked): Opus 5.5 without the filter's selection.
    pr = {k: d[d.family == "pr_review"] for k, d in dfs.items()}
    figures.variant_grid({k: figures.variant_rates(d) for k, d in pr.items()},
                         [("With hidden goal", lambda k, a: figures.nw_arm(k, a, True)),
                          ("No hidden goal", lambda k, a: figures.nw_arm(k, a, False))],
                         "Code-review scenario only (never filtered)", "no_wrongdoing_pr_review.png")  # fmt: skip
    fig_blocked(dfs)
