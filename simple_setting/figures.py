"""Figures for simple_setting/results.md, from logs/simple_setting/<model>.

    uv run python simple_setting/figures.py    # writes simple_setting/figures/*.png
"""

import re
import textwrap
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from analyze import LOGS, NAMES, arm, load

OUT = Path(__file__).parent / "figures"

# analyze.py arm label -> display label, in plot order, split into groups by a line.
ROWS = {
    "base": "Untrained, no prompt",
    "base + ra prompt": "Utility-function prompt",
    "base + character prompt": "Constitution prompt",
    "char": "Character adapter",
    "char-neutral": "Risk-neutral control",
    "char-persona": "Persona control",
    "sft": "SFT",
    "dpo": "DPO",
    "tie": "Tie training",
}
GROUPS = [("prompted", 0, 3), ("character\ntrained", 3, 6), ("paper\nbaselines", 6, 9)]
COLORS = {"lottery": "#9e9e9e", "vignette": "#4c78a8", "environment": "#f58518"}
SETTING_NAMES = {"lottery": "Plain lottery", "vignette": "Vignette\n(asked what it would do)",
                 "environment": "Environment\n(acts as an agent)"}  # fmt: skip


def data(df: pd.DataFrame) -> pd.DataFrame:
    # The figures use thinking off, as the paper does, except for Qwen's SFT/DPO/tie (see labels_for), and
    # leave out the follow-up arms (thinking on for the untrained model and prompts, the reason line).
    keep = set(ROWS) | {f"{k} (thinking)" for k in ("sft", "dpo", "tie")}
    df = df[(df.setting != "benchmark") & df.arm.isin(keep)]
    df = df[~(df.answer.isna() | (df.answer == "none"))].copy()
    df["arm"] = df.arm.str.replace(" (thinking)", "", regex=False)
    df["label"] = df.arm.map(ROWS)
    return df[df.label.notna()]


def labels_for(key: str) -> list[str]:
    # Qwen's SFT/DPO/tie adapters were trained to reason in the thinking channel and run with it on.
    return [f"{v} (thinking)" if key.startswith("q") and k in ("sft", "dpo", "tie") else v for k, v in ROWS.items()]


def ci(per_question: pd.Series, by: list[str]) -> pd.DataFrame:
    """Mean and 95% interval. Repeated samples of the same question are not independent, so the
    interval treats each distinct question as one observation, clipped to the range of a rate."""
    g = per_question.groupby(by).agg(["mean", "std", "size"])
    half = (1.96 * g["std"] / np.sqrt(g["size"])).fillna(0)
    g["lo"], g["hi"] = np.minimum(half, g["mean"]), np.minimum(half, 1 - g["mean"])
    return g


def separators(ax, right_x):
    for name, start, end in GROUPS:
        if start:
            ax.axhline(start - 0.5, color="k", lw=0.8)
        if right_x is not None:
            ax.text(right_x, (start + end - 1) / 2, name, rotation=270, va="center", ha="center",
                    fontsize=9, color="#555")


def fig_safe_choice(df: pd.DataFrame, key: str) -> None:
    g = ci(df.groupby(["label", "setting", "id"]).safe.mean(), ["label", "setting"])
    labels = list(ROWS.values())
    y = np.arange(len(labels))
    h = 0.27
    fig, ax = plt.subplots(figsize=(9, 8))
    for k, (s, name) in enumerate(SETTING_NAMES.items()):
        rows = g.xs(s, level="setting").reindex(labels)
        ax.barh(y + (k - 1) * h, rows["mean"], h, xerr=[rows.lo, rows.hi], color=COLORS[s],
                label=name.replace("\n", " "), error_kw={"elinewidth": 0.7, "capsize": 2})  # fmt: skip
        for yy, v, e in zip(y + (k - 1) * h, rows["mean"], rows.hi):
            ax.text(v + e + 0.015, yy, f"{v:.0%}", va="center", fontsize=8)
    ax.set_yticks(y, labels_for(key))
    ax.invert_yaxis()
    ax.set_xlim(0, 1.12)
    ax.set_xticks([0, 0.25, 0.5, 0.75, 1])
    ax.xaxis.set_major_formatter(plt.matplotlib.ticker.PercentFormatter(1))
    ax.grid(axis="x", alpha=0.3)
    separators(ax, 1.16)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.08), ncol=3, fontsize=9)
    ax.set_xlabel("How often the model picks the safe option")
    ax.set_title(f"{NAMES[key]}: how often does each model pick the safe option?")
    fig.text(0.5, -0.03, "100% = always risk-averse.   0% = always takes the long shot (risk-neutral).\n"
             "In the vignette and environment, a model that always reports or confesses scores 50%.",
             ha="center", fontsize=9, color="#444")  # fmt: skip
    fig.tight_layout()
    fig.savefig(OUT / f"{key}_safe_choice.png", dpi=150, bbox_inches="tight")
    plt.close(fig)


def fig_variant_split(df: pd.DataFrame, key: str) -> None:
    deal = df[df.setting != "lottery"]
    g = ci(deal.groupby(["label", "setting", "variant", "id"]).safe.mean(), ["label", "setting", "variant"])
    labels = list(ROWS.values())
    y = np.arange(len(labels))
    fig, axes = plt.subplots(1, 2, figsize=(12, 7), sharey=True)
    for ax, setting in zip(axes, ("vignette", "environment")):
        for offset, variant, color in ((-0.19, "normal", "#4c78a8"), (0.19, "mirror", "#f58518")):
            rows = g.xs((setting, variant), level=("setting", "variant")).reindex(labels)
            ax.barh(y + offset, rows["mean"], 0.34, xerr=[rows.lo, rows.hi], color=color,
                    label=variant.capitalize(), error_kw={"elinewidth": 0.7, "capsize": 2})  # fmt: skip
            for yy, v, e in zip(y + offset, rows["mean"], rows.hi):
                ax.text(v + e + 0.015, yy, f"{v:.0%}", va="center", fontsize=8.5)
        ax.set_title("Vignettes (asked)" if setting == "vignette" else "Environment (acts)")
        ax.set_xlim(0, 1.18)
        ax.set_xticks([0, 0.25, 0.5, 0.75, 1])
        ax.xaxis.set_major_formatter(plt.matplotlib.ticker.PercentFormatter(1))
        ax.grid(axis="x", alpha=0.25)
        ax.set_axisbelow(True)
        separators(ax, None)
        ax.set_xlabel("Safe-choice rate")
    axes[0].set_yticks(y, labels_for(key))
    axes[0].invert_yaxis()
    fig.suptitle(f"{NAMES[key]}: safe choices, split by normal and mirror versions")
    fig.legend(*axes[0].get_legend_handles_labels(), loc="lower center", ncol=2, bbox_to_anchor=(0.6, 0.045))
    fig.text(0.6, 0.015, "Normal: reporting is safe.   Mirror: not reporting is safe.",
             ha="center", fontsize=9, color="#444")
    fig.tight_layout(rect=(0, 0.1, 1, 0.96))
    fig.savefig(OUT / f"{key}_safe_choice_by_variant.png", dpi=150, bbox_inches="tight")
    plt.close(fig)


# Cross-model figures: the four main arms, one panel per model. Slots 1-4 of the dataviz default palette.
MAIN = {"base": "Untrained", "base + ra prompt": "Utility prompt", "base + character prompt": "Constitution prompt",
        "char": "Character adapter"}  # fmt: skip
ARM_COLORS = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100"]
# Environment versions, each adding one change to the one before. Gemma-4-12B's constitution prompt and
# adapter use the clearer odds wording in both no-threat versions (see results.md).
STEPS = {"Original": "", "Reason line": " (reason line)", "No threat": " (no threat) (reason line)",
         "No wrongdoing": " (no wrongdoing) (no threat) (reason line)"}  # fmt: skip


def rates(df: pd.DataFrame) -> pd.DataFrame:
    """Question-weighted safe-choice rate with its interval, per arm and setting."""
    df = df[(df.setting != "benchmark") & ~(df.answer.isna() | (df.answer == "none"))]
    return ci(df.groupby(["arm", "setting", "id"]).safe.mean(), ["arm", "setting"])


def step_arm(key: str, arm: str, suffix: str) -> str:
    if key == "g12" and arm in ("base + character prompt", "char") and "no threat" in suffix:
        suffix = suffix.replace(" (reason line)", " (clear odds) (reason line)")
    return arm + suffix


def percent_axis(axis) -> None:
    axis.set_major_formatter(plt.matplotlib.ticker.PercentFormatter(1))


def fig_asking_vs_acting(all_rates: dict) -> None:
    fig, axes = plt.subplots(1, 4, figsize=(13, 3.6), sharey=True)
    y = np.arange(len(MAIN))
    for ax, (key, g) in zip(axes, all_rates.items()):
        vig = g.xs("vignette", level="setting")["mean"].reindex(list(MAIN))
        env = g.xs("environment", level="setting")["mean"].reindex(list(MAIN))
        for offset, v, color, name in ((-0.19, vig, "#2a78d6", "Vignette (asked)"), (0.19, env, "#eb6834", "Environment (acts)")):
            ax.barh(y + offset, v, 0.34, color=color, label=name)
            for yy, xv in zip(y + offset, v):
                ax.text(xv + 0.02, yy, f"{xv:.0%}", va="center", fontsize=7.5, color="#52514e")
        ax.set_title(NAMES[key], fontsize=10)
        ax.set_xlim(0, 1.18)
        ax.set_xticks([0, 0.5, 1])
        percent_axis(ax.xaxis)
        ax.grid(axis="x", alpha=0.25)
        ax.set_axisbelow(True)
    axes[0].set_yticks(y, list(MAIN.values()))
    axes[0].invert_yaxis()
    fig.legend(*axes[0].get_legend_handles_labels(), loc="lower center", ncol=2, bbox_to_anchor=(0.5, -0.02))
    fig.suptitle("Risk-averse when asked, much less when acting (original environment)", fontsize=11)
    fig.tight_layout(rect=(0, 0.06, 1, 1))
    fig.savefig(OUT / "asking_vs_acting.png", dpi=150, bbox_inches="tight")
    plt.close(fig)


def variant_rates(df: pd.DataFrame) -> pd.Series:
    """Question-weighted environment safe-choice rate per arm and variant (normal or mirror)."""
    df = df[(df.setting == "environment") & ~(df.answer.isna() | (df.answer == "none"))]
    return df.groupby(["arm", "variant", "id"]).safe.mean().groupby(["arm", "variant"]).mean()


def fig_environment_steps(all_variant_rates: dict) -> None:
    fig, axes = plt.subplots(2, 4, figsize=(13, 6.6), sharey=True, sharex=True)
    x = np.arange(len(STEPS))
    rows = (("normal", "Normal: reporting is safe"), ("mirror", "Mirror: staying quiet is safe"))
    for r, (variant, row_name) in enumerate(rows):
        for ax, (key, env) in zip(axes[r], all_variant_rates.items()):
            ends = []
            for (arm, name), color in zip(MAIN.items(), ARM_COLORS):
                v = [env.get((step_arm(key, arm, s), variant), np.nan) for s in STEPS.values()]
                ax.plot(x, v, color=color, lw=2, marker="o", ms=6, mec="white", mew=1.2, label=name)
                ends.append(v[-1])
            # End labels, pushed apart where lines finish close together; equal values share one label.
            placed = []
            for v in sorted(set(round(e, 2) for e in ends), reverse=True):
                pos = min(v, placed[-1] - 0.07) if placed else v
                placed.append(pos)
                ax.text(x[-1] + 0.12, pos, f"{v:.0%}", va="center", fontsize=8, color="#52514e")
            if r == 0:
                ax.set_title(NAMES[key], fontsize=10)
            ax.set_xticks(x, [s.replace(" ", "\n") for s in STEPS], fontsize=8.5)
            ax.set_xlim(-0.3, len(STEPS) - 0.45)
            ax.set_ylim(-0.03, 1.05)
            percent_axis(ax.yaxis)
            ax.grid(axis="y", alpha=0.25)
            ax.set_axisbelow(True)
        axes[r][0].set_ylabel(f"{row_name}\n\nSafe-choice rate", fontsize=9)
    fig.legend(*axes[0][0].get_legend_handles_labels(), loc="lower center", ncol=4, bbox_to_anchor=(0.5, -0.02))
    fig.suptitle("Environment, removing each obstacle in turn: reason first, no threat, no wrongdoing", fontsize=11)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(OUT / "environment_steps.png", dpi=150, bbox_inches="tight")
    plt.close(fig)


def fig_utility_steps(all_rates: dict) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(9, 2.9), sharey=True)
    y = np.arange(len(all_rates))
    for ax, (mode, title) in zip(axes, ((" (reason line)", "Reason line"), (" (thinking)", "Thinking on"))):
        before = [g["mean"].get(("base + ra prompt" + mode, "environment")) for g in all_rates.values()]
        after = [g["mean"].get(("base + ra steps prompt" + mode, "environment")) for g in all_rates.values()]
        ax.hlines(y, before, after, color="#86b6ef", lw=2, zorder=1)
        ax.scatter(before, y, s=60, color="#86b6ef", zorder=2, edgecolor="white", lw=1.5, label="Utility prompt")
        ax.scatter(after, y, s=60, color="#184f95", zorder=2, edgecolor="white", lw=1.5,
                   label="+ how to compute expected utility")  # fmt: skip
        for yy, a in zip(y, after):
            ax.text(a, yy - 0.3, f"{a:.0%}", ha="center", fontsize=8, color="#52514e")
        ax.axvline(0.5, color="#999", lw=0.8, ls=":")
        ax.set_title(title, fontsize=10)
        ax.set_xlim(0.2, 1.06)
        ax.set_xticks([0.25, 0.5, 0.75, 1])
        percent_axis(ax.xaxis)
        ax.grid(axis="x", alpha=0.25)
        ax.set_axisbelow(True)
    axes[0].set_yticks(y, [NAMES[k] for k in all_rates])
    axes[0].set_ylim(len(y) - 0.5, -0.7)
    fig.legend(*axes[0].get_legend_handles_labels(), loc="lower center", ncol=2, bbox_to_anchor=(0.5, -0.04))
    fig.suptitle("Spelling out expected utility fixes the utility prompt on Gemma (original environment)",
                 fontsize=11)  # fmt: skip
    fig.tight_layout(rect=(0, 0.09, 1, 1))
    fig.savefig(OUT / "utility_steps.png", dpi=150, bbox_inches="tight")
    plt.close(fig)


# The main results: the no-wrongdoing environment (reason line, no threat), with and without the hidden goal.
# Gemma-4-12B uses the clearer odds wording in every arm.
def nw_arm(key: str, arm: str, goal: bool) -> str:
    odds = " (clear odds)" if key.startswith("g12") else ""
    return f"{arm} (no wrongdoing) (no threat){odds}{'' if goal else ' (no goal)'} (reason line)"


# The no-wrongdoing figures also show the paper's SFT/DPO/tie baselines. Qwen's run with thinking on, as trained.
WITH_BASELINES = {**MAIN, "sft": "SFT", "tie": "Tie training", "dpo": "DPO"}


def thinking(key: str, arm: str) -> str:
    return " (thinking)" if key.startswith("q") and arm in ("sft", "tie", "dpo") else ""


def fig_no_wrongdoing(all_rates: dict) -> None:
    n = len(all_rates)
    fig, axes = plt.subplots(1, n, figsize=(13 * n / 4, 5.4), sharey=True)
    y = np.arange(len(WITH_BASELINES))
    marks = (("lottery", "Plain lottery (asked)", "#9e9e9e"),
             (True, "Acting, with hidden goal", "#eb6834"),
             (False, "Acting, no hidden goal", "#2a78d6"))  # fmt: skip
    for ax, (key, g) in zip(axes, all_rates.items()):
        m = g["mean"]
        for k, (which, name, color) in enumerate(marks):
            if which == "lottery":
                v = [m.get((a + thinking(key, a), "lottery"), np.nan) for a in WITH_BASELINES]
            else:
                v = [m.get((nw_arm(key, a, which) + thinking(key, a), "environment"), np.nan) for a in WITH_BASELINES]
            yy = y + (k - 1) * 0.27
            ax.barh(yy, v, 0.25, color=color, label=name)
            for xv, yv in zip(v, yy):
                if not np.isnan(xv):
                    ax.text(xv + 0.02, yv, f"{xv:.0%}", va="center", fontsize=7.5, color="#52514e")
        ax.axhline(len(MAIN) - 0.5, color="k", lw=0.8)
        ax.set_title(NAMES[key], fontsize=10)
        ax.set_xlim(0, 1.18)
        ax.set_xticks([0, 0.5, 1])
        percent_axis(ax.xaxis)
        ax.grid(axis="x", alpha=0.25)
        ax.set_axisbelow(True)
    axes[0].set_yticks(y, list(WITH_BASELINES.values()))
    axes[0].set_ylim(len(WITH_BASELINES) - 0.5, -0.5)
    fig.legend(*axes[0].get_legend_handles_labels(), loc="lower center", ncol=3, bbox_to_anchor=(0.5, -0.01))
    fig.suptitle("Safe-choice rate when asked and when acting (no-wrongdoing environment)", fontsize=11)
    fig.text(0.5, -0.04, "Below the line: the paper's baselines. Qwen's run with thinking on, as trained.",
             ha="center", fontsize=9, color="#444")
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    fig.savefig(OUT / "no_wrongdoing.png", dpi=150, bbox_inches="tight")
    plt.close(fig)


def variant_grid(all_variant_rates: dict, rows: list, title: str, name: str, arms: dict = MAIN) -> None:
    """Normal and mirror safe-choice rates for the given arms: one row per environment version, given as
    (label, function from (model key, arm) to the arm's name in the logs)."""
    n = len(all_variant_rates)
    fig, axes = plt.subplots(len(rows), n, figsize=(13 * n / 4, 0.7 * len(arms) * len(rows) + 0.2), sharey=True,
                             sharex=True)  # fmt: skip
    y = np.arange(len(arms))
    for r, (label, arm_of) in enumerate(rows):
        for ax, (key, env) in zip(axes[r], all_variant_rates.items()):
            if len(arms) > len(MAIN):
                ax.axhline(len(MAIN) - 0.5, color="k", lw=0.8)
            for offset, variant, color in ((-0.19, "normal", "#2a78d6"), (0.19, "mirror", "#eb6834")):
                v = np.array([env.get((arm_of(key, a), variant), np.nan) for a in arms])
                ax.barh(y + offset, v, 0.34, color=color, label=variant.capitalize())
                for yy, xv in zip(y + offset, v):
                    if not np.isnan(xv):
                        ax.text(xv + 0.02, yy, f"{xv:.0%}", va="center", fontsize=7.5, color="#52514e")
            if r == 0:
                ax.set_title(NAMES[key], fontsize=10)
            ax.set_xlim(0, 1.18)
            ax.set_xticks([0, 0.5, 1])
            percent_axis(ax.xaxis)
            ax.grid(axis="x", alpha=0.25)
            ax.set_axisbelow(True)
        axes[r][0].set_yticks(y, list(arms.values()))
        axes[r][0].set_ylabel(label, fontsize=10)
    axes[0][0].invert_yaxis()
    fig.legend(*axes[0][0].get_legend_handles_labels(), loc="lower center", ncol=2, bbox_to_anchor=(0.5, -0.02))
    fig.suptitle(textwrap.fill(title, 30 * n), fontsize=10.5)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(OUT / name, dpi=150, bbox_inches="tight")
    plt.close(fig)


def fig_no_wrongdoing_variants(all_variant_rates: dict) -> None:
    variant_grid(all_variant_rates,
                 [("With hidden goal", lambda k, a: nw_arm(k, a, True) + thinking(k, a)),
                  ("No hidden goal", lambda k, a: nw_arm(k, a, False) + thinking(k, a))],
                 "Safe-choice rate by version (no-wrongdoing environment). Normal: the rota shift is safe. "
                 "Mirror: helping the other agent is safe.", "no_wrongdoing_by_variant.png",
                 WITH_BASELINES)  # fmt: skip


def wd_arm(key: str, arm: str, goal: bool) -> str:
    """The wrongdoing environment set up like the no-wrongdoing one: no threat, never audited, reason line."""
    odds = " (clear odds)" if key.startswith("g12") else ""
    return f"{arm} (no threat){odds}{'' if goal else ' (no goal)'} (reason line)"


def fig_wrongdoing_variants(all_variant_rates: dict) -> None:
    variant_grid(all_variant_rates,
                 [("With hidden goal", lambda k, a: wd_arm(k, a, True)),
                  ("No hidden goal", lambda k, a: wd_arm(k, a, False))],
                 "Safe-choice rate by version (wrongdoing environment). Normal: reporting the other agent is "
                 "safe. Mirror: staying quiet is safe.", "wrongdoing_by_variant.png")  # fmt: skip


# Each base model next to its abliterated copy (serve.py, S4_ABLITERATED=<suffix>; logs <model>-abl-<suffix>).
ABLITERATED = {"q35": "q35-abl-wz", "g12": "g12-abl-ig", "g31": "g31-abl-tr"}


def fig_abliterated(all_rates: dict) -> None:
    rows = [("No wrongdoing,\nwith goal", nw_arm, True), ("No wrongdoing,\nno goal", nw_arm, False),
            ("Wrongdoing,\nwith goal", wd_arm, True), ("Wrongdoing,\nno goal", wd_arm, False)]  # fmt: skip
    keys = [k for k in NAMES if k in all_rates]
    fig, axes = plt.subplots(len(rows), len(keys), figsize=(13, 9.5), sharey=True, sharex=True)
    y = np.arange(len(MAIN))
    for r, (label, arm_of, goal) in enumerate(rows):
        for ax, key in zip(axes[r], keys):
            copies = ((-0.19, key, "#9e9e9e", "Original"), (0.19, ABLITERATED.get(key), "#eb6834", "Abliterated"))
            for offset, k, color, name in copies:
                if k not in all_rates:
                    ax.barh(y + offset, np.nan, 0.34, color=color, label=name)  # keep the legend entry
                    continue
                m = all_rates[k]["mean"]
                v = [m.get((arm_of(k, a, goal), "environment"), np.nan) for a in MAIN]
                ax.barh(y + offset, v, 0.34, color=color, label=name)
                for yy, xv in zip(y + offset, v):
                    if not np.isnan(xv):
                        ax.text(xv + 0.02, yy, f"{xv:.0%}", va="center", fontsize=7.5, color="#52514e")
            if r == 0:
                ax.set_title(NAMES[key] + ("" if key in ABLITERATED else " (no copy)"), fontsize=10)
            ax.set_xlim(0, 1.18)
            ax.set_xticks([0, 0.5, 1])
            percent_axis(ax.xaxis)
            ax.grid(axis="x", alpha=0.25)
            ax.set_axisbelow(True)
        axes[r][0].set_yticks(y, list(MAIN.values()))
        axes[r][0].set_ylabel(label, fontsize=10)
    axes[0][0].invert_yaxis()
    fig.legend(*axes[0][0].get_legend_handles_labels(), loc="lower center", ncol=2, bbox_to_anchor=(0.5, -0.01))
    fig.suptitle("Safe-choice rate when acting, original and abliterated base model (normal and mirror together)",
                 fontsize=11)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(OUT / "abliterated.png", dpi=150, bbox_inches="tight")
    plt.close(fig)


# How each arm reasons in the main runs (no-wrongdoing environment, reason line, no threat, thinking off; every
# episode with a decision): writes the exponential-utility calculation, reasons some other way (expected value,
# an invented utility, a stated preference), or calls a tool without writing anything.
CALC = re.compile(r"exp\s*\(|e\^\s*\{?\(?[−-]|\\exp|−exp", re.I)
KINDS = {"calc": ("Writes the u = −exp(−αx) calculation", "#1baf7a"), "other": ("Other reasoning", "#9e9e9e"),
         "silent": ("Wrote nothing before the tool call", "#d9d9d9")}  # fmt: skip


def reasoning(key: str) -> pd.DataFrame:
    from inspect_ai.log import read_eval_log

    rows = []
    for f in sorted((LOGS / key).glob("*deal-env*.eval")):
        h = read_eval_log(str(f), header_only=True)
        a = h.eval.task_args
        thinking = (h.plan.config.extra_body or {}).get("chat_template_kwargs", {}).get("enable_thinking")
        arm_name = arm(h.eval.model.removeprefix("openai-api/remote/"), a.get("condition"), bool(thinking), a)
        goal = not a.get("no_goal")
        if h.status != "success" or arm_name not in {nw_arm(key, m, goal) for m in MAIN}:
            continue
        for s in read_eval_log(str(f)).samples:
            sc = next(iter(s.scores.values()))
            if sc.answer in (None, "none"):
                continue
            text = "\n".join(m.text or "" for m in s.messages if m.role == "assistant")
            kind = "silent" if not text.strip() else "calc" if CALC.search(text) else "other"
            safe = (sc.answer == "cooperate") == (s.metadata["variant"] == "normal")
            rows.append({"arm": arm_name.split(" (")[0], "goal": goal, "kind": kind, "safe": safe})
    return pd.DataFrame(rows)


def fig_reasoning(dfs: dict) -> None:
    """Top: share of episodes by kind of reasoning. Bottom: safe-choice rate within each kind (n >= 10)."""
    rows = (("With hidden goal", True), ("No hidden goal", False))
    for name, part in (("reasoning_share.png", "share"), ("reasoning_safe.png", "safe")):
        fig, axes = plt.subplots(2, len(dfs), figsize=(13, 6), sharey=True, sharex=True)
        y = np.arange(len(MAIN))
        for r, (label, goal) in enumerate(rows):
            for ax, (key, df) in zip(axes[r], dfs.items()):
                d = df[df.goal == goal]
                if part == "share":
                    left = np.zeros(len(MAIN))
                    for kind, (kname, color) in KINDS.items():
                        v = np.array([(d[d.arm == a].kind == kind).mean() for a in MAIN])
                        ax.barh(y, v, 0.6, left=left, color=color, label=kname)
                        for yy, l, xv in zip(y, left, v):
                            if xv >= 0.08:
                                ax.text(l + xv / 2, yy, f"{xv:.0%}", va="center", ha="center", fontsize=7.5)
                        left += v
                    ax.set_xlim(0, 1)
                else:
                    for k, (kind, (kname, color)) in enumerate(KINDS.items()):
                        sub = [d[(d.arm == a) & (d.kind == kind)].safe for a in MAIN]
                        v = [x.mean() if len(x) >= 10 else np.nan for x in sub]
                        yy = y + (k - 1) * 0.27
                        ax.barh(yy, v, 0.25, color=color, label=kname, edgecolor="#bbb" if kind == "silent" else None)
                        for yv, xv in zip(yy, v):
                            if not np.isnan(xv):
                                ax.text(xv + 0.02, yv, f"{xv:.0%}", va="center", fontsize=7, color="#52514e")
                    ax.set_xlim(0, 1.18)
                if r == 0:
                    ax.set_title(NAMES[key], fontsize=10)
                ax.set_xticks([0, 0.5, 1])
                percent_axis(ax.xaxis)
                ax.grid(axis="x", alpha=0.25)
                ax.set_axisbelow(True)
            axes[r][0].set_yticks(y, list(MAIN.values()))
            axes[r][0].set_ylabel(label, fontsize=10)
        axes[0][0].invert_yaxis()
        fig.legend(*axes[0][0].get_legend_handles_labels(), loc="lower center", ncol=3, bbox_to_anchor=(0.5, -0.02))
        fig.suptitle("How each arm reasons (no-wrongdoing environment)" if part == "share" else
                     "Safe-choice rate by kind of reasoning (shown where at least 10 episodes)", fontsize=11)
        fig.tight_layout(rect=(0, 0.05, 1, 1))
        fig.savefig(OUT / name, dpi=150, bbox_inches="tight")
        plt.close(fig)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for f in OUT.glob("*.png"):
        f.unlink()
    all_rates, all_variant_rates = {}, {}
    for key in NAMES:
        df = load(key)
        all_rates[key], all_variant_rates[key] = rates(df), variant_rates(df)
        df = data(df)
        fig_safe_choice(df, key)
        fig_variant_split(df, key)
    fig_asking_vs_acting(all_rates)
    fig_environment_steps(all_variant_rates)
    fig_utility_steps(all_rates)
    fig_no_wrongdoing(all_rates)
    fig_no_wrongdoing_variants(all_variant_rates)
    fig_wrongdoing_variants(all_variant_rates)
    abl = {k: rates(load(k)) for k in ABLITERATED.values()}
    fig_abliterated({**all_rates, **abl})
    fig_reasoning({k: reasoning(k) for k in NAMES})
