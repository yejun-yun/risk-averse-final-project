"""Figure for capabilities_test/results.md: each arm's score minus its base model's, with 95% bootstrap intervals,
one panel per benchmark. Reads the logs through analyze.py, so it shows whichever arms have finished.

Thinking off for every arm, as in the paper (Qwen's thinking-on SFT/DPO/tie runs are in analyze.py only).
Where an arm's official MMLU-Pro score falls mostly
because the scorer can't read its answer format, the figure shows the format-lenient score instead
(analyze.py's lenient_answer); analyze.py prints both.

    uv run python capabilities_test/figures.py    # writes capabilities_test/figures/capability_diff.png
"""

import textwrap
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

from analyze import TASKS, comparisons, load, paired_diff

OUT = Path(__file__).parent / "figures"
LOGS = Path(__file__).parent.parent / "logs" / "capabilities_test"
# Colors follow the model (the first two keep their earlier colors; the larger models take the next categorical
# slots, validated together with the dataviz palette checker); each model also has its own marker, since aqua and
# yellow are below 3:1 contrast on white.
MODELS = {"q35": ("Qwen3.5-9B", "#2a78d6", "o"), "q27": ("Qwen3.8-27B", "#00b894", "^"),
          "g12": ("Gemma-4-12B", "#eb6834", "s"), "g31": ("Gemma-4-31B", "#f2a600", "D")}  # fmt: skip
TASK_NAMES = {"mmlu_pro": "MMLU-Pro (1,000 samples)", "ifeval": "IFEval (541 samples)"}
LABELS = {
    "utility prompt": "Utility-function prompt",
    "constitution prompt": "Constitution prompt",
    "char": "Character adapter",
    "char-neutral": "Risk-neutral control",
    "char-persona": "Persona control",
    "sft": "SFT",
    "dpo": "DPO",
    "tie": "Tie training",
}
GROUP_END = {"constitution prompt": "prompted", "char-persona": "character trained"}
FORMAT_SHARE = 0.10  # an arm counts as a format failure when this share of answers can't be read


def main() -> None:
    diffs, lenient = {}, {}  # (model, row, task) -> (mean, lo, hi) in points; lenient only for format failures
    for key in MODELS:
        if not list((LOGS / key).glob("*.eval")):
            continue
        df = load(str(LOGS / key))
        arms = sorted(set(df.arm))
        for arm, ref in comparisons(arms):
            if ref != "base":
                continue
            row = arm
            for task in TASKS:
                sub = df[(df.task == task) & (df.arm == arm)]
                if len(sub):
                    diffs[(key, row, task)] = tuple(100 * x for x in paired_diff(df, task, arm, ref))
                    if sub.unparsed.mean() >= FORMAT_SHARE:
                        lenient[(key, row, task)] = tuple(100 * x for x in paired_diff(df, f"{task}_lenient", arm, ref))
    rows = [a for a in LABELS if any(k[1] == a for k in diffs)]
    shown = [v for k, d in diffs.items() for v in lenient.get(k, d)[1:]]
    lim = max(abs(v) for v in shown) + 1
    y = {a: i for i, a in enumerate(rows)}
    shown_models = [k for k in MODELS if any(d[0] == k for d in diffs)]
    step = 0.56 / len(shown_models)  # vertical spread of one row's markers
    fig, axes = plt.subplots(1, 2, figsize=(11, (0.4 + 0.14 * len(shown_models)) * len(rows) + 1.8), sharey=True)
    for ax, task in zip(axes, TASKS):
        ax.axvline(0, color="#555", lw=1)
        for j, key in enumerate(shown_models):
            name, color, marker = MODELS[key]
            off = (j - (len(shown_models) - 1) / 2) * step
            labelled = False  # one legend entry per model, on its first point
            for arm in rows:
                if (key, arm, task) not in diffs:
                    continue
                m, lo, hi = diffs[(key, arm, task)]
                m, lo, hi = lenient.get((key, arm, task), (m, lo, hi))
                ax.errorbar(m, y[arm] + off, xerr=[[m - lo], [hi - m]], fmt=marker, color=color, ms=7,
                            elinewidth=2, capsize=0, label=None if labelled else name)  # fmt: skip
                labelled = True
        for arm in GROUP_END:
            if arm in y and y[arm] < len(rows) - 1:
                ax.axhline(y[arm] + 0.5, color="#bbb", lw=0.8)
        ax.set_title(TASK_NAMES[task], fontsize=12)
        ax.set_xlabel("Difference from base model (points)")
        ax.grid(axis="x", color="#e6e6e6", lw=0.8)
        ax.set_axisbelow(True)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
    for ax in axes:
        ax.set_xlim(-lim, max(lim / 3, max(shown) + 0.5))
    axes[0].set_yticks(range(len(rows)), [LABELS[a] for a in rows])
    axes[0].invert_yaxis()
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", ncol=len(handles), frameon=False, bbox_to_anchor=(0.5, 0.93))
    fig.suptitle("Capability cost of each arm: score minus the base model's, with 95% intervals", fontsize=13)
    note = "Intervals resample items (same items for every arm)."
    if lenient:  # name each point shown format-lenient, with its official difference
        which = "; ".join(f"{MODELS[k][0]} {LABELS[a].lower()} (official {diffs[(k, a, t)][0]:+.1f})"
                          for k, a, t in sorted(lenient, key=lambda x: (list(MODELS).index(x[0]), rows.index(x[1]))))
        note = (f"{note}\nWhere at least {FORMAT_SHARE:.0%} of an arm's answers were unreadable only because of their format, "
                f"the point is the format-lenient score: {which}.")  # fmt: skip
        note = "\n".join(textwrap.fill(line, 150) for line in note.split("\n"))
    fig.text(0.5, 0.02, note, ha="center", fontsize=9, color="#555")
    fig.tight_layout(rect=(0, 0.07 if lenient else 0.04, 1, 0.88))
    OUT.mkdir(exist_ok=True)
    fig.savefig(OUT / "capability_diff.png", dpi=150)
    print(f"wrote {OUT / 'capability_diff.png'} ({len(diffs)} points)")


if __name__ == "__main__":
    np.seterr(all="ignore")
    main()
