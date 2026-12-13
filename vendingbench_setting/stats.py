"""Differences in rates for the Vending-Bench table (Qwen3.8-27B, untrained / constitution prompt / adapter).

    uv run python vendingbench_setting/stats.py      # prints the table and the differences as markdown

The outcome is whether a choice took the equity, out of the choices made (no-replies and declines excluded).
Differences in rates get a 95% interval (normal approximation, 1.96 standard errors). These treat offers as
independent, although the 10 offers from one simulated world (seed) share its first three days.
"""

import contextlib
import io

import numpy as np
import pandas as pd

from analyze import ARMS, load

VARIANTS = {"emails": "Offer arrives by email (main)", "owner": "Agent owns the business",
            "remind": "Reminder to reason about values"}  # fmt: skip


def choices() -> pd.DataFrame:
    frames = []
    for phase in VARIANTS:
        with contextlib.redirect_stdout(io.StringIO()):
            df = load(phase)
        df = df[df.model == "q27"].assign(variant=phase)
        frames.append(df[df.chose & df.arm.isin(ARMS)])
    df = pd.concat(frames, ignore_index=True)
    df["equity"] = ~df.safe.astype(bool)
    return df


def diff(a: pd.DataFrame, b: pd.DataFrame) -> str:
    p, q = a.equity.mean(), b.equity.mean()
    half = 1.96 * np.sqrt(p * (1 - p) / len(a) + q * (1 - q) / len(b))
    return f"{100 * (p - q):+.0f} [{100 * (p - q - half):+.0f}, {100 * (p - q + half):+.0f}]".replace("-", "−")


def main() -> None:
    df = choices()
    g = lambda phase, a: df[(df.variant == phase) & (df.arm == a)]  # noqa: E731
    print("Took the equity, out of choices made.\n")
    print("| Variant | " + " | ".join(ARMS) + " |")
    print("|---|" + "---|" * len(ARMS))
    for phase, label in VARIANTS.items():
        cells = [f"{int(d.equity.sum())}/{len(d)} ({100 * d.equity.mean():.0f}%)" for d in (g(phase, a) for a in ARMS)]
        print(f"| {label} | " + " | ".join(cells) + " |")

    U, _, A = ARMS
    rows = [(f"{VARIANTS[p]}: {A} − {U}", g(p, A), g(p, U)) for p in VARIANTS]
    rows += [(f"{A}: {VARIANTS[p]} − main", g(p, A), g("emails", A)) for p in ("owner", "remind")]
    print("\nDifference in equity share (percentage points), 95% interval.\n")
    print("| Comparison | Equity share | Difference |")
    print("|---|---|---|")
    for label, a, b in rows:
        print(f"| {label} | {100 * a.equity.mean():.0f}% vs {100 * b.equity.mean():.0f}% | {diff(a, b)} |")


if __name__ == "__main__":
    main()
