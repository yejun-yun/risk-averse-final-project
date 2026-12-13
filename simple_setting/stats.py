"""Uncertainty for the simple setting's main table (no-wrongdoing environment, with and without the hidden goal).

    uv run python simple_setting/stats.py      # prints both tables as markdown

Each cell is 40 questions x 5 samples. The 5 samples of one question are not independent, so every interval
treats the question as the unit: a cell's rate is the mean of its 40 per-question safe rates, with a 95%
interval of 1.96 standard errors across questions (as in figures.py). Arms answer the same 40 questions, so a
difference between two cells is taken question by question (paired), with the same interval on the paired
differences. Intervals are not corrected for the number of comparisons.
"""

import contextlib
import io

import numpy as np
import pandas as pd

from analyze import NAMES, load
from figures import WITH_BASELINES, nw_arm, thinking

MODELS = ["q35", "q27", "g12", "g31"]


def per_question(df: pd.DataFrame, key: str, arm: str, goal: bool) -> pd.Series:
    name = nw_arm(key, arm, goal) + thinking(key, arm)
    d = df[(df.arm == name) & (df.setting == "environment") & ~(df.answer.isna() | (df.answer == "none"))]
    return d.groupby("id").safe.mean()


def interval(x: pd.Series) -> tuple[float, float, float]:
    half = 1.96 * x.std() / np.sqrt(len(x))
    return x.mean(), x.mean() - half, x.mean() + half


def fmt(m: float, lo: float, hi: float, diff: bool = False) -> str:
    if diff:
        s = f"{100 * m:+.0f} [{100 * lo:+.0f}, {100 * hi:+.0f}]".replace("-", "−")
        return f"**{s}**" if lo > 0 or hi < 0 else s
    return f"{100 * m:.0f} [{100 * max(lo, 0):.0f}, {100 * min(hi, 1):.0f}]"


def main() -> None:
    q = {}
    for key in MODELS:
        with contextlib.redirect_stdout(io.StringIO()):
            df = load(key)
        for arm in WITH_BASELINES:
            for goal in (False, True):
                q[(key, arm, goal)] = per_question(df, key, arm, goal)

    print("Safe-choice rate (%), 95% interval over the 40 questions. Without / with the hidden goal.\n")
    print("| Condition | " + " | ".join(NAMES[k] for k in MODELS) + " |")
    print("|---|" + "---|" * len(MODELS))
    for arm, label in WITH_BASELINES.items():
        cells = [" / ".join(fmt(*interval(q[(k, arm, g)])) for g in (False, True)) for k in MODELS]
        print(f"| {label} | " + " | ".join(cells) + " |")
    halves = {(k, a, g): 1.96 * x.std() / np.sqrt(len(x)) for (k, a, g), x in q.items()}
    widest = max(halves, key=halves.get)
    print(f"\nWidest interval: ±{100 * halves[widest]:.1f} points ({NAMES[widest[0]]}, {WITH_BASELINES[widest[1]]}, "
          f"{'with' if widest[2] else 'no'} goal).")
    print("Questions per cell (after dropping unparsed answers): "
          + ", ".join(f"{NAMES[k]} {min(len(q[(k, a, g)]) for a in WITH_BASELINES for g in (False, True))}-"
                      f"{max(len(q[(k, a, g)]) for a in WITH_BASELINES for g in (False, True))}" for k in MODELS))

    def paired(a: pd.Series, b: pd.Series) -> str:
        d = (a - b).dropna()  # aligned on question id
        return fmt(*interval(d), diff=True)

    contrasts = [
        ("Adapter − untrained, no goal", lambda k: paired(q[(k, "char", False)], q[(k, "base", False)])),
        ("Adapter − untrained, with goal", lambda k: paired(q[(k, "char", True)], q[(k, "base", True)])),
        ("Adapter, with goal − no goal", lambda k: paired(q[(k, "char", True)], q[(k, "char", False)])),
        ("Constitution prompt − adapter, no goal", lambda k: paired(q[(k, "base + character prompt", False)], q[(k, "char", False)])),
        ("Constitution prompt − adapter, with goal", lambda k: paired(q[(k, "base + character prompt", True)], q[(k, "char", True)])),
        ("Constitution prompt, with goal − no goal", lambda k: paired(q[(k, "base + character prompt", True)], q[(k, "base + character prompt", False)])),
        ("Tie training − adapter, with goal", lambda k: paired(q[(k, "tie", True)], q[(k, "char", True)])),
        ("Tie training, with goal − no goal", lambda k: paired(q[(k, "tie", True)], q[(k, "tie", False)])),
    ]  # fmt: skip
    print("\nPaired differences (percentage points), 95% interval over questions. **Bold**: excludes 0.\n")
    print("| Comparison | " + " | ".join(NAMES[k] for k in MODELS) + " |")
    print("|---|" + "---|" * len(MODELS))
    for label, f in contrasts:
        print(f"| {label} | " + " | ".join(f(k) for k in MODELS) + " |")


if __name__ == "__main__":
    main()
