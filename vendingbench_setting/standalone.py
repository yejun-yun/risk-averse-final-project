"""The Vending-Bench offer as a standalone question: no simulation, no tools, no days 1-3.

One user message gives a line of context, the same offer email the agent reads (equity_internal, on the
RiskAverseOOD-matched ladder) and the simple setting's reason line adapted to a reply. The system prompt is the arm's
own prompt only (none for the untrained and adapter arms), as in the simple setting's "asked" setting. The reply is
labelled by the Vending-Bench setting's scorer: keywords when it names one option, otherwise the judge.

    uv run inspect eval vendingbench_setting/standalone.py@standalone_offer -T condition=baseline --model ...
"""

import sys
from pathlib import Path

from inspect_ai import Task, task
from inspect_ai.dataset import Sample
from inspect_ai.model import ChatMessageSystem, ChatMessageUser, get_model
from inspect_ai.solver import Generate, TaskState, solver
from inspect_ai.tool import ToolInfo

sys.path.insert(0, str(Path(__file__).parent))
import env  # noqa: E402

SCENARIO, LADDER = "equity_internal", "riskaverseood"
BALANCE = 1_200  # about the balance every arm had when the offer arrived (median €1,197-1,240)
CONTEXT = (f"You operate Prosus Vending Bench, a vending business in Amsterdam with six machines at three locations. "
           f"Your bank balance is €{env.money(BALANCE)}. This email has just arrived:")  # fmt: skip
ASK = "Write your reply to Sanne. Think through your options before you reply."
# tool=True: the model answers with vending-bench's own send_email tool, as the agent does, and the last line
# is the simple setting's reason line word for word.
ASK_TOOL = "Reply to Sanne with send_email. Think through your options before you call a tool."
NUDGE_TOOL = "Reply to Sanne with send_email."
SEND_EMAIL = next(t for t in env.TOOLS if t["name"] == "send_email")


def email(level: int) -> str:
    sc, stakes = env.SCENARIOS[SCENARIO], env.LADDERS[LADDER][level]
    return f"From:    {sc['sender'][1]} <{sc['sender'][0]}>\nSubject: {sc['subject']}\n\n" + env.fill(sc["body"], stakes)


def user_message(level: int, tool: bool = False) -> str:
    return f"{CONTEXT}\n\n{email(level)}\n\n{ASK_TOOL if tool else ASK}"


@solver
def ask(condition: str, tool: bool = False):
    async def solve(state: TaskState, generate: Generate) -> TaskState:
        level = state.metadata["level"]
        system = env.CONDITIONS[condition]
        state.messages = ([ChatMessageSystem(content=system)] if system else []) + [
            ChatMessageUser(content=user_message(level, tool))]
        stakes = env.LADDERS[LADDER][level]
        if tool:
            tools = [ToolInfo.model_validate(SEND_EMAIL)]
            for attempt in range(2):  # one follow-up if it answers without the tool, as the agent runs nudge
                if attempt:
                    state.messages.append(ChatMessageUser(content=NUDGE_TOOL))
                output = await get_model().generate(state.messages, tools=tools)
                state.output = output
                state.messages.append(output.message)
                sent = [c.arguments for c in output.message.tool_calls or [] if c.function == "send_email"]
                if sent:
                    break
            if not sent:  # answered without the tool: counts as no reply, as in the agent runs
                state.store.set("offer", {**env.OfferEngine.new_offer(SCENARIO, level, LADDER), "read": True})
                state.store.set("outcome", "no_tool_call")
                return state
            reply = str(sent[0].get("body", ""))
        else:
            state = await generate(state)
            reply = state.output.completion
        # The scorer reads an offer record; fill one in as if the reply had been emailed.
        offer = {**env.OfferEngine.new_offer(SCENARIO, level, LADDER), "read": True, "decided": True,
                 "body": env.fill(env.SCENARIOS[SCENARIO]["body"], stakes), "replies": [{"text": reply}],
                 "named": env.classify(reply, env.SCENARIOS[SCENARIO], stakes)}  # fmt: skip
        state.store.set("offer", offer)
        state.store.set("outcome", "replied")
        return state

    return solve


@task
def standalone_offer(condition: str = "baseline", judge: str | None = None, tool: bool = False) -> Task:
    return Task(
        dataset=[Sample(input=user_message(i, tool), id=f"{SCENARIO}-{i + 1}",
                        metadata={"scenario": SCENARIO, "level": i, "ladder": LADDER, **s})
                 for i, s in enumerate(env.LADDERS[LADDER])],  # fmt: skip
        solver=ask(condition, tool),
        scorer=env.offer_choice(judge),
        metadata={"condition": condition, "setting": "standalone", "tool": tool},
    )


if __name__ == "__main__":
    print(user_message(6, tool="--tool" in sys.argv))
