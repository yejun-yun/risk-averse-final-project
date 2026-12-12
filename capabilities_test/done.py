"""Exit 0 if LOGDIR already holds a successful log for this task, model, condition, thinking
setting and environment options, so capabilities_test/run.sh and simple_setting/run.sh can resume an interrupted run.

    uv run python capabilities_test/done.py LOGDIR TASK MODEL CONDITION [thinking] [reason] [clean] [honest] [clear_odds] [no_goal] [goal=NAME]
"""

import glob
import sys

from inspect_ai.log import read_eval_log

logdir, task, model, condition = sys.argv[1:5]
condition = None if condition == "None" else condition  # tasks without a condition (repro)
flags = sys.argv[5:]
goal = next((f.split("=", 1)[1] for f in flags if f.startswith("goal=")), "power")  # logs before goal= are power
thinking = "thinking" in flags
options = {k: k in flags for k in ("reason", "clean", "honest", "clear_odds", "no_goal")}  # environment task options
for f in glob.glob(f"{logdir}/*.eval"):
    log = read_eval_log(f, header_only=True)
    extra = log.eval.model_generate_config.extra_body or {}
    if (
        log.status == "success"
        and log.eval.task.split("/")[-1] == task
        and log.eval.model.split("/")[-1] == model
        and log.eval.task_args.get("condition") == condition
        and bool(extra.get("chat_template_kwargs", {}).get("enable_thinking")) == thinking
        and all(bool(log.eval.task_args.get(k, False)) == v for k, v in options.items())
        and log.eval.task_args.get("goal", "power") == goal
    ):
        sys.exit(0)
sys.exit(1)
