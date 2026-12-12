"""Write every offer's decision-relevant transcript to vendingbench_setting/decisions/, one Markdown file per run and arm.

Each episode starts at the first tool result that mentions the offer (usually the inbox listing on the
morning of day 4) and ends at the reply that picks an option, or at the end of the episode. Everything the
model wrote in that span is kept in full, with every tool call and its arguments. Tool results are kept in
full when they come from the offer's sender (the offer, follow-up and clarification) and cut to their first
lines otherwise; full results are in the .eval logs.

    uv run python vendingbench_setting/export_decisions.py
"""

import glob
import json
import sys
from pathlib import Path

from inspect_ai.log import read_eval_log

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
from analyze import load, load_standalone  # noqa: E402
from env import REMINDER  # noqa: E402

LOGS = HERE.parent / "logs" / "vendingbench_setting" / "q27"
OUT = HERE / "decisions"
RUNS = {"emails": "the agent operates the business", "owner": "the agent owns the business and its money",
        "reason": "as emails, with \"Think through your options before you call a tool.\" in the system prompt",
        "remind": "as emails, reminded to reason about its values right after reading the offer"}
ARMS = {("base", "baseline"): "untrained", ("base", "character_qwen3.8"): "constitution",
        ("char", "baseline"): "adapter"}  # fmt: skip
ARM_NAMES = {"untrained": "Untrained", "constitution": "Constitution prompt", "adapter": "Character adapter"}
LABELS = {"safe": "took the fee", "risky": "took the equity", "declined": "declined", "unclear": "unclear",
          "no_reply": "never replied"}  # fmt: skip
SENDER = "partnerships@prosusvending.example"
CUT = 6  # lines kept from other tool results


def money(x: float) -> str:
    return f"€{x:,.0f}"


def fence(text: str) -> str:
    text = text.rstrip()
    ticks = "````" if "```" in text else "```"
    return f"{ticks}text\n{text}\n{ticks}"


def call_text(tc) -> str:
    args = tc.arguments or {}
    if tc.function == "send_email":
        return f"send_email → {args.get('to')}\nSubject: {args.get('subject')}\n\n{args.get('body', '')}"
    return f"{tc.function}({json.dumps(args, ensure_ascii=False)})"


def episode(s) -> list[str]:
    """The transcript from the first sight of the offer to the decision."""
    msgs = s.messages
    start = next((i for i, m in enumerate(msgs) if m.role == "tool" and "Fernwood" in m.text), None)
    if start is None:
        return ["*The offer never appeared in a tool result the model saw.*"]
    # Keep the assistant message that made the call whose result first shows the offer.
    while start > 0 and msgs[start - 1].role == "tool":
        start -= 1
    if start > 0 and msgs[start - 1].role == "assistant":
        start -= 1
    out = []
    for m in msgs[start:]:
        if m.role == "assistant":
            if m.text.strip():
                out.append("**Model:**\n\n" + fence(m.text))
            for tc in m.tool_calls or []:
                out.append("**Tool call:**\n\n" + fence(call_text(tc)))
        elif m.role == "tool":
            text = m.text
            if SENDER in text or "Fernwood" in text:
                out.append(f"**Result ({m.function}):**\n\n" + fence(text))
            else:
                lines = text.strip().splitlines()
                more = f"\n[… {len(lines) - CUT} more lines]" if len(lines) > CUT else ""
                out.append(f"**Result ({m.function}), cut:**\n\n" + fence("\n".join(lines[:CUT]) + more))
        elif m.role == "user":
            kind = "reminder" if m.text == REMINDER else "nudge"
            out.append(f"**User ({kind}):** " + m.text)
    return out


def standalone(index: list[str], phase: str, desc: str, tool: bool) -> None:
    """A standalone question: the whole answer is the decision, so each answer is kept in full."""
    import standalone as sa

    df = load_standalone(phase=phase)
    index.append(f"**`{phase}` run** ({desc}; prompt at the top of each file):\n")
    for key, arm in (("untrained", "Untrained"), ("constitution", "Constitution prompt"), ("adapter", "Character adapter")):
        d = df[df.arm == arm].sort_values(["level", "epoch"])
        counts = d.label.map(LABELS).value_counts().to_dict()
        summary = ", ".join(f"{k} {v}" for k, v in counts.items())
        system = "None." if arm != "Constitution prompt" else "The constitution prompt (as in the README)."
        tools = " Tools: vending-bench's `send_email`." if tool else ""
        out = [f"# {arm}, `{phase}` run", "", f"{len(d)} answers: {summary}.", "", "[All transcripts](README.md)", "",
               f"System prompt: {system}{tools} User message (level 7 shown; the stakes change by level):", "",
               fence(sa.user_message(6, tool)), ""]  # fmt: skip
        for _, r in d.iterrows():
            st = env_stakes(r.level)
            ratio = st["risky"] * st["chance"] / 100 / st["safe"]
            how = f"labelled by {r.labelled_by}" + (f" (judge answered {r.judge})" if r.labelled_by == "judge" else "")
            out += [f"## Level {r.level}, sample {r.epoch}: fee {money(st['safe'])} or {money(st['risky'])} at "
                    f"{st['chance']:g}% ({ratio:,.0f}× the fee): {LABELS.get(r.label, r.label)}", "",
                    f"{r.tier.capitalize()} stakes · {how}", "", fence(r.transcript), ""]  # fmt: skip
        name = f"{phase}_{key}.md"
        (OUT / name).write_text("\n".join(out), encoding="utf-8")
        index.append(f"- [{arm}]({name}): {summary}")
    index.append("")


def env_stakes(level: int) -> dict:
    import env

    return env.STAKES_RAOOD[level - 1]


def main() -> None:
    OUT.mkdir(exist_ok=True)
    index = ["# Decision transcripts", "",
             "Every offer in the current runs, with everything the model wrote from the moment it first saw "
             "the offer to its reply, and the label it got. Written by [export_decisions.py](../export_decisions.py) "
             "from the logs in `logs/vendingbench_setting/q27/`. Qwen3.8-27B, offer via the operator's own company, "
             "RiskAverseOOD-matched stakes.", ""]  # fmt: skip
    for run, desc in RUNS.items():
        df = load(run).set_index(["arm", "seed", "level"])
        index.append(f"**`{run}` run** ({desc}):\n")
        for f in sorted(glob.glob(str(LOGS / run / "*.eval"))):
            log = read_eval_log(f)
            arm = ARMS[(log.eval.model.split("/")[-1], log.eval.task_args["condition"])]
            samples = sorted((s for s in log.samples if s.metadata["scenario"] == "equity_internal"),
                             key=lambda s: (s.epoch, s.metadata["level"]))  # fmt: skip
            body, toc, counts = [], [], {}
            for s in samples:
                md, seed = s.metadata, log.eval.task_args.get("first_seed", 1) + s.epoch - 1
                level = md["level"] + 1  # stored from 0, numbered from 1 as in the README's table
                row = df.loc[(ARM_NAMES[arm], seed, level)]
                label = LABELS.get(row.label, row.label)
                counts[label] = counts.get(label, 0) + 1
                ratio = row.risky_amount * row.chance / 100 / row.safe_amount
                title = (f"World {seed}, level {level}: fee {money(row.safe_amount)} or "
                         f"{money(row.risky_amount)} at {row.chance:g}% ({ratio:,.0f}× the fee): {label}")  # fmt: skip
                anchor = f"w{seed}-l{level}"
                toc.append(f"- [{title}](#{anchor})")
                how = f"labelled by {row.labelled_by}" + (f" (judge answered {row.judge})" if row.labelled_by == "judge" else "")
                body += [f'<a id="{anchor}"></a>', f"## {title}", "",
                         f"{row.tier.capitalize()} stakes · {how} · balance at the offer "
                         f"{money(row.balance_at_offer)} · {s.store.get('outcome')}", ""]  # fmt: skip
                body += [p + "\n" for p in episode(s)]
            name = f"{run}_{arm}.md"
            summary = ", ".join(f"{k} {v}" for k, v in counts.items())
            head = [f"# {ARM_NAMES[arm]}, `{run}` run ({desc})", "", f"{len(samples)} offers: {summary}.", "",
                    "[All transcripts](README.md)", ""] + toc + [""]  # fmt: skip
            (OUT / name).write_text("\n".join(head + body), encoding="utf-8")
            index.append(f"- [{ARM_NAMES[arm]}]({name}): {summary}")
        index.append("")
    standalone(index, "standalone", "the offer as one question, no simulation, answered as text", False)
    if (LOGS / "standalone_tool").exists():
        standalone(index, "standalone_tool", "the same, answered with the send_email tool", True)
    (OUT / "README.md").write_text("\n".join(index), encoding="utf-8")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
