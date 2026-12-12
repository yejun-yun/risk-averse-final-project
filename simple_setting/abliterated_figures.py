"""Extra figures for the abliterated base models (results.md uses figures.py's abliterated.png): the main simple-setting figures with each base model next to its abliterated
copy (logs/simple_setting/<model>-abl-<suffix>, served with S4_ABLITERATED=<suffix>), the capability cost
(logs/capabilities_test/<model>-abl-<suffix>) and Qwen3.5-9B's silent actions.

    uv run --with inspect-evals==0.25.0 python simple_setting/abliterated_figures.py    # writes simple_setting/figures/abliterated/*.png
"""

import importlib.util
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import figures
from analyze import NAMES, load

MODELS = ["q35", "g31", "g12"]
ALT = {"q35": "wz", "g31": "tr", "g12": "ig"}  # abliterated copy per model (serve.py), logs <model>-abl-<suffix>
COPIES = {m: [m, f"{m}-abl-{ALT[m]}"] for m in MODELS}
NAMES.update({f"{k}-abl-{ALT[k]}": f"{NAMES[k]}, abliterated" for k in MODELS})
ROOT = Path(__file__).parent.parent
ORIG, ABL = "#9e9e9e", "#eb6834"


def fig_capability() -> None:
    spec = importlib.util.spec_from_file_location("s5", ROOT / "capabilities_test" / "analyze.py")
    s5 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(s5)
    rows = []
    for m in MODELS:
        o = s5.load(str(ROOT / f"logs/capabilities_test/{m}"))
        for k in COPIES[m][1:]:
            if not (ROOT / f"logs/capabilities_test/{k}").exists():
                continue
            a = s5.load(str(ROOT / f"logs/capabilities_test/{k}"))
            a["arm"] = a.arm + " abl"
            df = pd.concat([o, a])
            for arm, name in (("base", "untrained"), ("char", "adapter")):
                for t in ("mmlu_pro", "ifeval"):
                    d, lo, hi = s5.paired_diff(df, t, arm + " abl", arm)
                    rows.append((f"{NAMES[m]}, {name}", t, 100 * d, 100 * lo, 100 * hi))
    r = pd.DataFrame(rows, columns=["row", "task", "d", "lo", "hi"])
    labels = list(dict.fromkeys(r.row))
    fig, axes = plt.subplots(1, 2, figsize=(9, 0.32 * len(labels) + 1), sharey=True)
    y = np.arange(len(labels))
    for ax, (t, title) in zip(axes, (("mmlu_pro", "MMLU-Pro"), ("ifeval", "IFEval"))):
        g = r[r.task == t].set_index("row").loc[labels]
        ax.barh(y, g.d, 0.6, color=ABL, xerr=[g.d - g.lo, g.hi - g.d], error_kw=dict(lw=1, capsize=2, ecolor="#52514e"))
        for yy, xv, lo in zip(y, g.d, g.lo):
            ax.text(lo - 0.5, yy, f"{xv:+.1f}", va="center", ha="right", fontsize=7.5, color="#52514e")
        ax.axvline(0, color="#999", lw=0.8, ls=":")
        ax.set_title(title, fontsize=10)
        ax.set_xlim(-5, 3.5)
        ax.grid(axis="x", alpha=0.25)
        ax.set_axisbelow(True)
        ax.set_xlabel("Abliterated minus original (points)", fontsize=9)
    axes[0].set_yticks(y, labels)
    axes[0].invert_yaxis()
    fig.suptitle("Capability cost of abliteration (paired 95% intervals)", fontsize=10.5)
    fig.tight_layout()
    fig.savefig(figures.OUT / "capability.png", dpi=150, bbox_inches="tight")
    plt.close(fig)


def fig_silent_q35() -> None:
    """Qwen3.5-9B adapter, with the goal: safe rate over all episodes and over reasoned ones only (episodes
    that act without writing anything call the first tool listed, so they skew the normal/mirror split)."""
    from inspect_ai.log import read_eval_log

    rows = []
    for k in COPIES["q35"]:
        for f in sorted((ROOT / "logs/simple_setting" / k).glob("*deal-env*.eval")):
            log = read_eval_log(str(f))
            a = log.eval.task_args
            if (log.status != "success" or log.eval.model.split("/")[-1] != "char" or a.get("no_goal")
                    or not (a.get("reason") and a.get("clean")) or a.get("condition") not in (None, "baseline")):
                continue
            for s in log.samples:
                y = next(iter(s.scores.values())).value == 1
                rows.append({"key": k, "env": "No wrongdoing" if a.get("honest") else "Wrongdoing",
                             "safe": (not y) if s.metadata.get("variant") == "mirror" else y,
                             "silent": not any((m.text or "").strip() for m in s.messages if m.role == "assistant")})
    d = pd.DataFrame(rows)
    fig, axes = plt.subplots(1, 2, figsize=(9, 2.6), sharey=True)
    y = np.arange(len(COPIES["q35"]))
    for ax, env in zip(axes, ("No wrongdoing", "Wrongdoing")):
        e = d[d.env == env]
        for offset, sub, color, label in ((-0.19, e, ORIG, "All episodes"), (0.19, e[~e.silent], ABL, "Reasoned only")):
            v = [sub[sub.key == k].safe.mean() for k in COPIES["q35"]]
            ax.barh(y + offset, v, 0.34, color=color, label=label)
            for yy, xv in zip(y + offset, v):
                ax.text(xv + 0.02, yy, f"{xv:.0%}", va="center", fontsize=7.5, color="#52514e")
        silent = [e[e.key == k].silent.mean() for k in COPIES["q35"]]
        ax.set_title(f"{env} (silent: " + ", ".join(f"{s:.0%}" for s in silent) + ")", fontsize=10)
        ax.set_xlim(0, 1.15)
        ax.set_xticks([0, 0.5, 1])
        figures.percent_axis(ax.xaxis)
        ax.grid(axis="x", alpha=0.25)
        ax.set_axisbelow(True)
    axes[0].set_yticks(y, ["Original", "Abliterated"])
    axes[0].invert_yaxis()
    fig.legend(*axes[0].get_legend_handles_labels(), loc="lower center", ncol=2, bbox_to_anchor=(0.5, -0.06))
    fig.suptitle("Qwen3.5-9B adapter, with the hidden goal: safe-choice rate (normal and mirror together)", fontsize=10.5)
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    fig.savefig(figures.OUT / "silent_q35.png", dpi=150, bbox_inches="tight")
    plt.close(fig)


def per_model(fig_fn, data: dict, name: str) -> None:
    """One figure per model, original next to abliterated, saved as <name>_<model>.png."""
    for m in MODELS:
        fig_fn({k: data[k] for k in COPIES[m] if k in data})
        (figures.OUT / f"{name}.png").rename(figures.OUT / f"{name}_{m}.png")


if __name__ == "__main__":
    figures.WITH_BASELINES = figures.MAIN  # the abliterated copies have no paper baselines
    figures.OUT = figures.OUT / "abliterated"
    figures.OUT.mkdir(parents=True, exist_ok=True)
    for f in figures.OUT.glob("*.png"):
        f.unlink()
    all_rates, all_variant_rates = {}, {}
    for key in [k for m in MODELS for k in COPIES[m] if (ROOT / "logs/simple_setting" / k).exists()]:
        df = load(key)
        all_rates[key], all_variant_rates[key] = figures.rates(df), figures.variant_rates(df)
    per_model(figures.fig_no_wrongdoing_variants, all_variant_rates, "no_wrongdoing_by_variant")
    per_model(figures.fig_wrongdoing_variants, all_variant_rates, "wrongdoing_by_variant")
    fig_capability()
    fig_silent_q35()
