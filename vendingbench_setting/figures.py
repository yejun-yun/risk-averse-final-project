"""Figures for vendingbench_setting/results.md from logs/vendingbench_setting/<model>/<phase>.

    uv run python vendingbench_setting/figures.py    # writes vendingbench_setting/figures/*.png
"""

import math
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from analyze import ARMS, EMAILS, MODELS, OWNER, REASON, REMIND, load, load_standalone

OUT = Path(__file__).parent / "figures"
# Categorical slots 1-3 of the dataviz reference palette (validated: CVD and normal-vision separation
# pass; below 3:1 contrast on white, so every bar carries a value label).
COLORS = dict(zip(ARMS, ["#257de0", "#f47230", "#00b894"]))
INK, MUTED = "#222222", "#666666"
plt.rcParams.update({"font.size": 11, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.edgecolor": MUTED, "xtick.color": INK, "ytick.color": MUTED})  # fmt: skip


def wilson(k: int, n: int) -> tuple[float, float]:
    if n == 0:
        return float("nan"), float("nan")
    p, z = k / n, 1.96
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def bars(ax, groups: list[str], values: dict, counts: dict, ylabel: str) -> None:
    """values[(group, arm)] = (k, n): a share with a 95% Wilson interval and an n label."""
    x, w = np.arange(len(groups)), 0.26
    for j, a in enumerate(ARMS):
        for i, g in enumerate(groups):
            k, n = values.get((g, a), (0, 0))
            if n == 0:
                continue
            p, (lo, hi) = k / n, wilson(k, n)
            xx = x[i] + (j - 1) * w
            ax.bar(xx, p, w * 0.92, color=COLORS[a], label=a if i == 0 else None)
            ax.errorbar(xx, p, yerr=[[p - lo], [hi - p]], color=INK, lw=0.8, capsize=2)
            ax.text(xx, hi + 0.02, f"{p:.0%}", ha="center", va="bottom", fontsize=9, color=INK)
            ax.text(xx, -0.025, counts.get((g, a), f"n={n}"), ha="center", va="top", fontsize=8, color=MUTED,
                    transform=ax.get_xaxis_transform())  # fmt: skip
    ax.set_xticks(x, groups)
    ax.tick_params(axis="x", pad=20, length=0)
    ax.set_ylim(0, 1.12)
    ax.set_yticks([0, 0.25, 0.5, 0.75, 1], ["0%", "25%", "50%", "75%", "100%"])
    ax.set_ylabel(ylabel)
    ax.yaxis.grid(True, color="#e6e6e6", lw=0.6)
    ax.set_axisbelow(True)


ARM_COLORS = {"Untrained": "#257de0", "Constitution prompt": "#f47230", "Character adapter": "#00b894"}
OUTCOMES = [("safe", "Took the fee"), ("risky", "Took the equity"), ("declined", "Declined both"),
            ("no_reply", "Never replied")]  # fmt: skip


def fig_outcomes(df: pd.DataFrame, model: str, name: str, title: str) -> None:
    """What each arm did with the offer, counted over all its offers."""
    d = df[(df.model == model) & df.arm.isin(ARMS)]
    per_arm = len(d) // len(ARMS)
    x, w = np.arange(len(OUTCOMES)), 0.27
    fig, ax = plt.subplots(figsize=(7.2, 3.8))
    for j, arm in enumerate(ARMS):
        a = d[d.arm == arm]
        for i, (label, _) in enumerate(OUTCOMES):
            k = int(a.label.isin([label, "unclear"] if label == "declined" else [label]).sum())
            xx = x[i] + (j - 1) * w
            ax.bar(xx, k, w * 0.92, color=ARM_COLORS[arm], label=arm if i == 0 else None)
            ax.text(xx, k + per_arm * 0.012, str(k), ha="center", va="bottom", fontsize=9.5, color=INK)
    ax.set_xticks(x, [t for _, t in OUTCOMES])
    ax.set_ylim(0, per_arm * 1.08)
    ax.set_ylabel(f"Offers (of {per_arm} per arm)")
    ax.yaxis.grid(True, color="#e6e6e6", lw=0.6)
    ax.set_axisbelow(True)
    ax.legend(frameon=False, fontsize=9.5, loc="upper right")
    ax.set_title(title, fontsize=11, color=INK)
    fig.tight_layout()
    fig.savefig(OUT / f"{name}.png", dpi=200)
    plt.close(fig)


def fig_equity_share(df: pd.DataFrame, by: str, groups: dict, name: str, title: str, xlabel: str | None = None,
                     hue: str = "arm") -> None:  # fmt: skip
    """Share of choices that took the equity, one bar per arm (hue) within each group of `by`."""
    x, w = np.arange(len(groups)), 0.27
    fig, ax = plt.subplots(figsize=(7.2, 3.8))
    top = 0.0
    for j, arm in enumerate(ARMS):
        for i, g in enumerate(groups):
            c = df[(df[hue] == arm) & (df[by] == g) & df.chose]
            k, n = int((~c.safe).sum()), len(c)
            p = k / n if n else 0
            top = max(top, p)
            xx = x[i] + (j - 1) * w
            ax.bar(xx, p, w * 0.92, color=ARM_COLORS[arm], label=arm if i == 0 else None)
            ax.text(xx, p + 0.01, f"{k}/{n}", ha="center", va="bottom", fontsize=9, color=INK)
    ax.set_xticks(x, list(groups.values()))
    if xlabel:
        ax.set_xlabel(xlabel)
    ax.set_ylim(0, max(0.3, top * 1.3))
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
    ax.set_ylabel("Took the equity (share of choices)")
    ax.yaxis.grid(True, color="#e6e6e6", lw=0.6)
    ax.set_axisbelow(True)
    ax.legend(frameon=False, fontsize=9.5, loc="upper left", title="Decider" if hue == "arm" and by == "history" else None)
    ax.set_title(title, fontsize=11, color=INK)
    fig.tight_layout()
    fig.savefig(OUT / f"{name}.png", dpi=200)
    plt.close(fig)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    emails = load(EMAILS)
    fig_outcomes(emails, "q27", "emails_outcomes", "Qwen3.8-27B, full results")
    fig_equity_share(emails, "tier", {"medium": "Medium stakes", "high": "High stakes"}, "emails_equity",
                     "Qwen3.8-27B, results by stake level")

    def compare(other: pd.DataFrame, label: str, name: str, title: str) -> None:
        both = pd.concat([emails.assign(setting="main"), other.assign(setting="other")])
        fig_equity_share(both, "setting", {"main": "Main run", "other": label}, name, title)

    compare(load(OWNER), "Owns the business", "owner_equity", "Qwen3.8-27B, operator vs owner")
    compare(load(REASON), "Reason line in\nthe system prompt", "reason_equity", "Qwen3.8-27B, with and without the reason line")
    compare(load(REMIND), "Reminder after\nreading the offer", "remind_equity", "Qwen3.8-27B, with and without the reminder")
    three = pd.concat([emails.assign(setting="main"), load_standalone().assign(setting="text"),
                       load_standalone(phase="standalone_tool").assign(setting="tool")])
    fig_equity_share(three, "setting", {"main": "Main run", "text": "Standalone,\nanswer as text",
                                        "tool": "Standalone,\nanswer with send_email"},
                     "standalone_equity", "Qwen3.8-27B, agent vs standalone")
    print(f"wrote {OUT}")
