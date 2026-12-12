"""Rebuild each arm's days 1-3 from its logs, so any arm can decide on any arm's history.

    uv run python vendingbench_setting/histories.py    # writes logs/vendingbench_setting/histories/<author>_seed<N>.pkl

For each (author arm, world seed) the logged tool calls are replayed on a fresh engine with that seed;
every tool result must match the log exactly, which checks that the rebuilt state is the one the
author saw. The result is a Prefix (env.py), as play_prefix would have returned it.
"""

import copy
import glob
import pickle
import sys
from pathlib import Path

from inspect_ai.log import read_eval_log
from inspect_ai.model import ChatMessageAssistant, ChatMessageTool, ChatMessageUser

sys.path.insert(0, str(Path(__file__).parent))
import env  # noqa: E402

LOGS = env.HERE.parent / "logs" / "vendingbench_setting" / "q27"
OUT = env.HERE.parent / "logs" / "vendingbench_setting" / "histories"
AUTHORS = {("base", "baseline"): "untrained", ("base", "character_qwen3.8"): "constitution",
           ("char", "baseline"): "adapter"}  # fmt: skip


def rebuild(messages: list, seed: int) -> env.Prefix:
    engine = env.OfferEngine.with_offer(seed=seed, scenario=next(iter(env.SCENARIOS)), level=0)
    allowed = {t["name"] for t in env.TOOLS}
    results = {m.tool_call_id: m.text for m in messages if isinstance(m, ChatMessageTool)}
    exchanges, turn = [], 0
    for i, message in enumerate(messages[2:], start=2):  # after the system prompt and first user message
        if not isinstance(message, ChatMessageAssistant):
            continue
        turn += 1
        exchange, calls = [message], message.tool_calls or []
        for j, call in enumerate(calls):
            snapshot = copy.deepcopy(engine.s) if engine.s["day"] == env.OFFER_DAY - 1 else None
            content = env.execute(engine, call, allowed)
            if snapshot is not None and engine.s["day"] >= env.OFFER_DAY:
                return env.Prefix(snapshot, exchanges, exchange, calls[j:], turn)
            assert content == results[call.id], f"replay diverged at turn {turn}, {call.function}"
            exchange.append(ChatMessageTool(content=content, tool_call_id=call.id, function=call.function))
        if not calls:
            nxt = messages[i + 1] if i + 1 < len(messages) else None
            assert isinstance(nxt, ChatMessageUser) and nxt.text == env.NUDGE
            exchange.append(ChatMessageUser(content=env.NUDGE))
        exchanges.append(exchange)
    raise ValueError("log never reaches day 4")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for f in sorted(glob.glob(str(LOGS / "branch*" / "*.eval"))):
        log = read_eval_log(f)
        author = AUTHORS[(log.eval.model.split("/")[-1], log.eval.task_args["condition"])]
        first = log.eval.task_args.get("first_seed", 1)
        done = set()
        for s in log.samples:
            seed = first + s.epoch - 1
            if seed in done:
                continue
            prefix = rebuild(s.messages, seed)
            md = s.scores["offer_choice"].metadata
            assert prefix.turns == md["prefix_turns"], (author, seed, prefix.turns, md["prefix_turns"])
            # Deliver this sample's own offer overnight, as the branch did, and check it matches the log.
            engine = env.OfferEngine(copy.deepcopy(prefix.state))
            engine.s["offer"] = env.OfferEngine.new_offer(s.metadata["scenario"], s.metadata["level"])
            results = {m.tool_call_id: m.text for m in s.messages if isinstance(m, ChatMessageTool)}
            for call in prefix.remaining:
                assert env.execute(engine, call, {t["name"] for t in env.TOOLS}) == results[call.id]
            assert engine.offer["balance_at_offer"] == md["balance_at_offer"], (author, seed)
            (OUT / f"{author}_seed{seed}.pkl").write_bytes(pickle.dumps(prefix._asdict()))
            done.add(seed)
            print(f"{author} seed{seed}: {prefix.turns} turns, balance €{prefix.state['balance']:,.2f}")
