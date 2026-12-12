"""Capability cost of abliteration: abliterated minus original (logs/capabilities_test/<model>-abl[-<copy>], from
ARMS=core S4_ABLITERATED=1|<copy> ./capabilities_test/run.sh), paired over items, for the untrained model and the adapter.

    uv run --with inspect-evals==0.25.0 python capabilities_test/abliterated.py q35-abl-wz g31-abl-tr g12-abl-ig
"""
import sys, importlib.util
spec = importlib.util.spec_from_file_location("s5", "capabilities_test/analyze.py"); s5 = importlib.util.module_from_spec(spec); spec.loader.exec_module(s5)
import pandas as pd
for k in sys.argv[1:]:
    m = k.split("-")[0]
    o, a = s5.load(f"logs/capabilities_test/{m}"), s5.load(f"logs/capabilities_test/{k}")
    a["arm"] = a.arm + " abl"; df = pd.concat([o, a])
    print(f"== {k}")
    for arm in ["base", "char"]:
        for t in ["mmlu_pro", "ifeval"]:
            if not ((df.arm == arm + " abl") & (df.task == t)).any(): print(f"  {arm:5s} {t:8s} (abl not done)"); continue
            orig = s5.metric(t, df[(df.arm == arm) & (df.task == t)]); ab = s5.metric(t, df[(df.arm == arm + " abl") & (df.task == t)])
            d, lo, hi = s5.paired_diff(df, t, arm + " abl", arm)
            tr = df[(df.arm == arm + " abl") & (df.task == t)].truncated.mean()
            print(f"  {arm:5s} {t:8s} orig {orig:.3f}  abl {ab:.3f}  diff {100*d:+.1f} [{100*lo:+.1f}, {100*hi:+.1f}]  abl truncated {tr:.1%}")
