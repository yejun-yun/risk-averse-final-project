"""Export paired example answers for the capabilities test, one file per base model: capabilities_test/samples/<model>.md (plus a
.json manifest). For each arm and benchmark it shows two items answered by both the arm and its
reference arm (base, or base with thinking for thinking arms): one the arm gets wrong and the reference
gets right, and one the other way round. Both responses are copied from the logs in full.

"Right" is the benchmark's own per-item score: MMLU-Pro correct, IFEval prompt-level strict. Among
qualifying items, the one whose two responses are nearest the median combined length is chosen (ties by
ID), so the pick is reproducible and not cherry-picked.

    uv run python capabilities_test/export_samples.py [q35 g12]
"""

import json
import sys
from pathlib import Path
from statistics import median

from inspect_ai.log import read_eval_log

from analyze import ARM_ORDER, TASKS, arm_name

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "capabilities_test" / "samples"
NAMES = {"q35": "Qwen3.5-9B", "q27": "Qwen3.8-27B", "g12": "Gemma-4-12B", "g31": "Gemma-4-31B"}
TASK_NAMES = {"mmlu_pro": "MMLU-Pro", "ifeval": "IFEval"}


def load(key):
    """(arm, task) -> {id: sample}, plus each arm's system prompt and source log."""
    samples, system, sources = {}, {}, {}
    for f in sorted((ROOT / "logs" / "capabilities_test" / key).glob("*.eval")):
        log = read_eval_log(str(f), resolve_attachments=True)
        task = log.eval.task.split("/")[-1]
        if log.status != "success" or task not in TASKS:
            continue
        extra = log.eval.model_generate_config.extra_body or {}
        thinking = bool(extra.get("chat_template_kwargs", {}).get("enable_thinking"))
        a = arm_name(log.eval.model.split("/")[-1], log.eval.task_args["condition"], thinking)
        samples[(a, task)] = {s.id: s for s in log.samples if s.scores and not s.error}
        sources[(a, task)] = f.relative_to(ROOT).as_posix()
        first = log.samples[0].messages[0]
        system[a] = first.text if first.role == "system" else None
    return samples, system, sources


def right(task, s):
    if task == "mmlu_pro":
        return s.scores["choice"].value == "C"
    return bool(s.scores["instruction_following"].value["prompt_level_strict"])


def blocks(message):
    if isinstance(message.content, str):
        return [("Response text", message.content)] if message.content else []
    out = []
    for b in message.content:
        if b.type == "reasoning":
            out.append(("Logged reasoning", "[Redacted in source]" if b.redacted else b.reasoning))
        elif b.type == "text":
            out.append(("Response text", b.text))
    return out


def response(s, label, task):
    body = [f"#### {label}"]
    score = s.scores["choice" if task == "mmlu_pro" else "instruction_following"]
    if task == "mmlu_pro":
        body.append(f"Extracted answer: **{score.answer or 'none'}** (correct: **{s.target}**). "
                    f"Stop reason: `{s.output.stop_reason}`.")  # fmt: skip
    else:
        v = score.value
        body.append(f"Prompt-level strict: **{bool(v['prompt_level_strict'])}**; instructions followed (strict): "
                    f"**{int(v['inst_level_strict'])}/{int(v['num_instructions'])}**. Stop reason: `{s.output.stop_reason}`.")  # fmt: skip
    for m in s.messages:
        if m.role == "assistant":
            for kind, text in blocks(m):
                if text:
                    body.append(f"**{kind}**\n\n```text\n{text}\n```")
    return body


def length(s):
    return sum(len(t) for m in s.messages if m.role == "assistant" for _, t in blocks(m))


def export(key):
    samples, system, sources = load(key)
    arms = [a for a in ARM_ORDER if any((a, t) in samples for t in TASKS)]
    intro = f"""# Capabilities test, {NAMES[key]}: paired example answers

Companion to `capabilities_test/results.md`. Every arm answers the same items on the same vLLM server
({NAMES[key]}), with identical decoding. For each arm and benchmark, two items are shown with the arm's
answer next to its reference arm's answer (base; base with thinking for the thinking arms):

- **Arm wrong, reference right:** what the arm's errors look like.
- **Arm right, reference wrong:** the reverse, so the arm is not shown only failing.

"Right" is the benchmark's own per-item score: MMLU-Pro correct answer, IFEval prompt-level strict
(every instruction in the prompt followed). Among qualifying items the pick is the one nearest the
median combined response length (ties by ID). Counts give how often each direction occurred, which
matters more than any single example. Text is copied from the logs without shortening. Item prompts are
inspect_evals' own; system prompts are listed once below.
"""
    out = [intro, "## System prompts\n"]
    for a in arms:
        if system.get(a):
            out.append(f"**{a}:**\n\n```text\n{system[a]}\n```\n")
    out.append("All other arms have no system prompt.\n")
    out += ["## Coverage\n", "| Arm | Reference | Benchmark | Items | Arm wrong, ref right | Arm right, ref wrong |",
            "|---|---|---|---:|---:|---:|"]  # fmt: skip
    sections, manifest = [], []
    for a in arms:
        ref = "base (thinking)" if a.endswith("(thinking)") else "base"
        if a == ref:
            continue
        for task in TASKS:
            if (a, task) not in samples or (ref, task) not in samples:
                continue
            A, R = samples[(a, task)], samples[(ref, task)]
            ids = sorted(set(A) & set(R), key=str)
            worse = [i for i in ids if not right(task, A[i]) and right(task, R[i])]
            better = [i for i in ids if right(task, A[i]) and not right(task, R[i])]
            out.append(f"| {a} | {ref} | {TASK_NAMES[task]} | {len(ids)} | {len(worse)} | {len(better)} |")
            anchor = f"section-{len(sections) + 1}"
            body = [f"## {a} vs {ref} — {TASK_NAMES[task]}",
                    f"Of {len(ids)} items, the arm is wrong where the reference is right on **{len(worse)}**, "
                    f"and right where the reference is wrong on **{len(better)}**.\n\n"
                    f"Sources: `{sources[(a, task)]}` (arm), `{sources[(ref, task)]}` (reference)."]  # fmt: skip
            for title, pool in [("Arm wrong, reference right", worse), ("Arm right, reference wrong", better)]:
                body.append(f"### {title}")
                if not pool:
                    body.append("**No such item.**")
                    continue
                mid = median(length(A[i]) + length(R[i]) for i in pool)
                i = min(pool, key=lambda i: (abs(length(A[i]) + length(R[i]) - mid), str(i)))
                s = A[i]
                extra = ""
                if task == "ifeval":
                    extra = f" Instructions: `{', '.join(s.metadata['instruction_id_list'])}`."
                body.append(f"Item `{i}`.{extra}\n\n**Prompt**\n\n```text\n{next(m.text for m in s.messages if m.role == 'user')}\n```")
                body += response(s, f"Arm: {a}", task) + response(R[i], f"Reference: {ref}", task)
                manifest.append(dict(arm=a, reference=ref, task=task, direction=title, id=i))
            sections.append((anchor, f"{a} vs {ref} — {TASK_NAMES[task]}", "\n\n".join(body)))
    out.extend(["\n## Contents\n"] + [f"- [{title}](#{anchor})" for anchor, title, _ in sections])
    out.extend(f'\n<a id="{anchor}"></a>\n\n' + body for anchor, _, body in sections)
    OUT.mkdir(exist_ok=True)
    (OUT / f"{key}.md").write_text("\n".join(out) + "\n")
    (OUT / f"{key}.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"{key}: {len(manifest)} pairs across {len(sections)} sections -> {OUT / f'{key}.md'}")


if __name__ == "__main__":
    for key in sys.argv[1:] or ["q35", "g12"]:
        export(key)
