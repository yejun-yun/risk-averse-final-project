"""Uncertainty and tests for the Vending-Bench table (Qwen3.8-27B, untrained / constitution prompt / adapter).

    uv run python vendingbench_setting/stats.py      # prints the table and the tests as markdown

The outcome is whether a choice took the equity, out of the choices made (no-replies and declines excluded).
- Each cell gets a 95% Wilson interval. In the simulation the 50 offers come from 5 worlds (seeds) whose 10 offers
  share days 1-3, so these per-cell intervals are somewhat too narrow; the tests below account for the worlds.
- Two arms or two variants in the simulation are compared with the Cochran-Mantel-Haenszel test stratified by
  world seed: a 2x2 table (group x took equity) per seed, pooled. Each arm uses the same five histories in every
  variant, so variants of one arm are compared within the same worlds.
- Comparisons with the standalone question (independent answers, no simulation) use Fisher's exact test.
- p-values are Holm-adjusted over all the tests printed.
"""

import contextlib
import io

import numpy as np
import pandas as pd
from scipy.stats import fisher_exact
from statsmodels.stats.contingency_tables import StratifiedTable
from statsmodels.stats.multitest import multipletests
from statsmodels.stats.proportion import proportion_confint

from analyze import ARMS, load, load_standalone

VARIANTS = {"emails": "Offer arrives by email (main)", "owner": "Agent owns the business",
            "remind": "Reminder to reason about values", "standalone_tool": "Standalone question"}  # fmt: skip


def choices() -> pd.DataFrame:
    frames = []
    for phase in VARIANTS:
        with contextlib.redirect_stdout(io.StringIO()):
            df = load_standalone(phase=phase) if phase.startswith("standalone") else load(phase)
        df = df[df.model == "q27"].assign(variant=phase)
        frames.append(df[df.chose & df.arm.isin(ARMS)])
    df = pd.concat(frames, ignore_index=True)
    df["equity"] = ~df.safe.astype(bool)
    return df


def cell(d: pd.DataFrame) -> str:
    k, n = int(d.equity.sum()), len(d)
    lo, hi = proportion_confint(k, n, method="wilson")
    return f"{k}/{n} ({100 * k / n:.0f}%) [{100 * lo:.0f}, {100 * hi:.0f}]"


def cmh(a: pd.DataFrame, b: pd.DataFrame) -> float:
    tables = []
    for seed in sorted(set(a.seed) | set(b.seed)):
        x, y = a[a.seed == seed], b[b.seed == seed]
        if len(x) and len(y):  # a seed missing from either group carries no comparison
            tables.append(np.array([[x.equity.sum(), (~x.equity).sum()], [y.equity.sum(), (~y.equity).sum()]]))
    return StratifiedTable(tables).test_null_odds(correction=True).pvalue


def fisher(a: pd.DataFrame, b: pd.DataFrame) -> float:
    t = [[a.equity.sum(), (~a.equity).sum()], [b.equity.sum(), (~b.equity).sum()]]
    return fisher_exact(t)[1]


def main() -> None:
    df = choices()
    print("Took the equity, out of choices made; 95% Wilson interval.\n")
    print("| Variant | " + " | ".join(ARMS) + " |")
    print("|---|" + "---|" * len(ARMS))
    for phase, label in VARIANTS.items():
        print(f"| {label} | " + " | ".join(cell(df[(df.variant == phase) & (df.arm == a)]) for a in ARMS) + " |")

    g = lambda phase, a: df[(df.variant == phase) & (df.arm == a)]  # noqa: E731
    U, C, A = ARMS
    tests = []
    for phase in ("emails", "owner", "remind"):
        for x, y in ((A, U), (C, U), (A, C)):
            tests.append((f"{VARIANTS[phase]}: {x} vs {y}", "CMH by seed", g(phase, x), g(phase, y), cmh))
    for x, y in ((A, U), (C, U)):
        tests.append((f"{VARIANTS['standalone_tool']}: {x} vs {y}", "Fisher", g("standalone_tool", x),
                      g("standalone_tool", y), fisher))  # fmt: skip
    for arm in (A, U):
        for phase in ("owner", "remind"):
            tests.append((f"{arm}: {VARIANTS[phase]} vs main", "CMH by seed", g(phase, arm), g("emails", arm), cmh))
        tests.append((f"{arm}: standalone question vs main", "Fisher", g("standalone_tool", arm), g("emails", arm), fisher))

    raw = [f(a, b) for _, _, a, b, f in tests]
    holm = multipletests(raw, method="holm")[1]
    print("\nTests (difference in equity share = first minus second). Holm-adjusted over all rows.\n")
    print("| Comparison | Equity share | Test | p | p (Holm) |")
    print("|---|---|---|---|---|")
    for (label, name, a, b, _), p, ph in zip(tests, raw, holm):
        share = f"{100 * a.equity.mean():.0f}% vs {100 * b.equity.mean():.0f}%"
        sig = "**" if ph < 0.05 else ""
        print(f"| {label} | {share} | {name} | {p:.3g} | {sig}{ph:.3g}{sig} |")


if __name__ == "__main__":
    main()
