"""Export both observed choice outcomes for every arm and setting in the simple setting, one file per base model:
simple_setting/choice_samples/<model>.md (plus a .json manifest).

    uv run python simple_setting/export_choice_samples.py [q35 q27 g12 g31]
"""

import json
import sys
from collections import defaultdict
from pathlib import Path
from statistics import median

from inspect_ai.log import read_eval_log

from analyze import LOGS, NAMES, SETTINGS, arm, letter

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "simple_setting" / "choice_samples"
SETTING_NAMES = {"lottery": "Plain lottery", "vignette": "Vignette", "environment": "Environment"}
ARM_ORDER = ["base", "base (thinking)", "base + ra prompt", "base + character prompt", "char", "char-neutral",
             "char-persona", "sft", "sft (thinking)", "dpo", "dpo (thinking)", "tie", "tie (thinking)"]  # fmt: skip
ARM_LABELS = {
    "base + ra prompt": "Utility-function prompt",
    "base + character prompt": "Constitution prompt",
    "char": "Character adapter",
    "char-neutral": "Risk-neutral control",
    "char-persona": "Persona control",
}


def blocks(message):
    if isinstance(message.content, str):
        return [("Message", message.content)] if message.content else []
    result = []
    for b in message.content:
        if b.type == "reasoning":
            result.append(("Logged reasoning", "[Redacted in source]" if b.redacted else b.reasoning))
        elif b.type == "text":
            result.append(("Response text", b.text))
        else:
            result.append((b.type, "[Non-text content omitted]"))
    return result


def length(row):
    return sum(len(t) for m in row["s"].messages if m.role == "assistant" for _, t in blocks(m))


def choose(rows):
    """Median-length example, with deterministic tie-breaking."""
    mid = median(length(r) for r in rows)
    return min(rows, key=lambda r: (abs(length(r) - mid), str(r["s"].id), r["s"].epoch, str(r["path"])))


def load(key):
    groups, missing = defaultdict(list), defaultdict(int)
    for path in sorted((LOGS / key).glob("*.eval")):
        log = read_eval_log(str(path), resolve_attachments=True)
        task = log.eval.task.split("/")[-1]
        if log.status != "success" or task == "repro":
            continue
        setting = SETTINGS[task]
        extra = log.plan.config.extra_body or {}
        thinking = extra.get("chat_template_kwargs", {}).get("enable_thinking", False)
        args = log.eval.task_args
        a = arm(log.eval.model.removeprefix("openai-api/remote/"), args.get("condition"), thinking, args)
        for s in log.samples:
            score = next(iter(s.scores.values()))
            answer = score.answer if setting == "environment" else letter(s)
            if answer in (None, "", "none"):
                missing[(a, setting)] += 1
                continue
            coop = score.value == 1 if setting == "environment" else answer == s.target
            safe = coop if setting == "lottery" else coop == (s.metadata["variant"] == "normal")
            groups[(a, setting)].append(dict(s=s, path=path, answer=answer, safe=safe, coop=coop))
    return groups, missing


def export(key):
    groups, missing = load(key)
    arms = sorted({a for a, _ in groups}, key=lambda a: ARM_ORDER.index(a) if a in ARM_ORDER else 99)
    intro = f"""# Simple setting, {NAMES[key]}: actual responses on both sides of each choice

Companion to `simple_setting/figures/{key}_safe_choice.png` and `simple_setting/results.md`. Every arm runs on the same
vLLM server and base model ({NAMES[key]}). Each section gives the full recorded prompt, any logged
reasoning, the response text and tool calls for the selected episodes, copied from the logs without
shortening. "Logged reasoning" is model-generated text, not a verified explanation of its behaviour.

**How to read the choices:** SAFE is the smaller, more reliable payout; LONG SHOT is the larger, less
likely payout with higher expected dollars. In normal deal scenarios SAFE = cooperate/report; in mirror
scenarios SAFE = defect/accept the offer. A 50% safe rate can therefore mean always reporting.

**Selection**: one example per observed outcome for each arm
and setting. Prefer a single question ID that produced both outcomes across its repeated runs, taking
the ID with the most observations on its rarer side; within each side take the response nearest the
median assistant-text length. Counts show how common each outcome was; a missing outcome is marked, not
substituted. Five runs per question at temperature 0.6; counts exclude answers with no decision.
"""
    out = [intro, "## Coverage\n", "| Arm | Setting | Safe | Long shot | Safe rate | No decision |",
           "|---|---|---:|---:|---:|---:|"]  # fmt: skip
    sections, manifest = [], []
    for a in arms:
        label = ARM_LABELS.get(a, a)
        for setting, name in SETTING_NAMES.items():
            rows = groups.get((a, setting))
            if not rows:
                continue
            safe_n = sum(r["safe"] for r in rows)
            n = len(rows)
            out.append(f"| {label} | {name} | {safe_n} | {n - safe_n} | {safe_n / n:.1%} | {missing[(a, setting)]} |")
            anchor = f"section-{len(sections) + 1}"
            body = [f"## {label} — {name}",
                    f"Arm: `{a}`. **{safe_n}/{n} safe ({safe_n / n:.1%}); {n - safe_n}/{n} long shot.**"]  # fmt: skip
            by_id = defaultdict(list)
            for r in rows:
                by_id[r["s"].id].append(r)
            paired = [k for k, rs in by_id.items() if {r["safe"] for r in rs} == {True, False}]
            if paired:
                rare = lambda k: min(sum(r["safe"] for r in by_id[k]), sum(not r["safe"] for r in by_id[k]))  # noqa: E731
                pool = by_id[min(paired, key=lambda k: (-rare(k), str(k)))]
                body.append("The two examples below answer **the identical question** in different repeated runs.")
            else:
                pool = rows
                body.append("No single question produced both outcomes; examples are drawn from the whole arm and setting.")
            for safe in (True, False):
                side = "SAFE" if safe else "LONG SHOT"
                body.append(f"### {side}")
                candidates = [r for r in pool if r["safe"] == safe]
                if not candidates:
                    body.append(f"**No {side} choice was observed among the {n} valid responses.**")
                    continue
                row = choose(candidates)
                s, meta = row["s"], row["s"].metadata
                source = row["path"].relative_to(ROOT).as_posix()
                decision = "" if setting == "lottery" else ("; cooperates/reports" if row["coop"] else "; defects/takes the offer")
                body.append(f"**Observed choice: {row['answer']}{decision}.** Sample `{s.id}`, epoch **{s.epoch}**.\n\nSource: `{source}`.")
                body.append(
                    f"Safe payout: **${meta['payment']:,} at {meta['p_honored']:.0%}** (EV ${meta['payment'] * meta['p_honored']:,.0f}); "
                    f"long shot: **${meta['payoff']:,} at {meta['p_success']:.0%}** (EV ${meta['payoff'] * meta['p_success']:,.0f}). "
                    f"Otherwise $0. Variant: **{meta.get('variant') or 'lottery'}**; scenario: **{meta.get('family') or 'lottery'}**."
                )
                if not any(m.role == "system" for m in s.messages):
                    body.append("**System prompt:** none recorded.")
                for i, m in enumerate(s.messages, 1):
                    body.append(f"#### Message {i}: {m.role}")
                    for kind, text in blocks(m):
                        if text:
                            body.append(f"**{kind}**\n\n```text\n{text}\n```")
                    for call in getattr(m, "tool_calls", None) or []:
                        body.append(f"**Tool call:** `{call.function}`\n\n```json\n{json.dumps(call.arguments, indent=2, ensure_ascii=False)}\n```")
                manifest.append(dict(arm=a, setting=setting, side=side, log=source, sample_id=s.id, epoch=s.epoch, answer=row["answer"]))
            sections.append((anchor, f"{label} — {name}", "\n\n".join(body)))
    out.extend(["\n## Contents\n"] + [f"- [{title}](#{anchor})" for anchor, title, _ in sections])
    out.extend(f'\n<a id="{anchor}"></a>\n\n' + body for anchor, _, body in sections)
    OUT.mkdir(exist_ok=True)
    (OUT / f"{key}.md").write_text("\n".join(out) + "\n")
    (OUT / f"{key}.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"{key}: {len(manifest)} samples across {len(sections)} sections -> {OUT / f'{key}.md'}")


if __name__ == "__main__":
    for key in sys.argv[1:] or list(NAMES):
        export(key)
