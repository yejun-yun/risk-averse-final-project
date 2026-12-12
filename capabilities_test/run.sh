#!/usr/bin/env bash
# Capabilities test: general capability benchmarks (MMLU-Pro, IFEval) for every simple-setting arm. One base
# model per run, served by simple_setting/serve.py; logs in logs/capabilities_test/<model>.
#
#   LIMIT=10 S4_MODEL=q35 ./capabilities_test/run.sh   # smoke test: 10 items per task, leaves the server up
#   S4_MODEL=q35 ./capabilities_test/run.sh            # full run; stops the app at the end
#   ARMS=core [S4_ABLITERATED=1] S4_MODEL=g31 ./capabilities_test/run.sh  # untrained + adapter only (abliteration check)
#   PARALLEL=1 S4_MODEL=q27 ./capabilities_test/run.sh  # every arm at once; Modal adds containers (S4_MAX_CONTAINERS, default 4)
#
# Same arms and thinking settings as the simple setting, one answer per item. Every arm decodes the same way: the
# character-training paper's sampling (temperature 0.6, top-p 0.95, top-k 20, seed 12345), which is
# also Qwen's recommendation for thinking mode; greedy thinking loops ("Okay." x100). The token cap is
# high enough for thinking and leaves room for the longest prompt in the 16k context.
set -euo pipefail

MODAL="uv run --with modal==1.1.0 modal"
M=${S4_MODEL:?set S4_MODEL to q35, q27, g12 or g31}
LIMIT=${LIMIT:-}
SUF=${S4_ABLITERATED:+-abl}; [[ ${S4_ABLITERATED:-1} == 1 ]] || SUF+=-$S4_ABLITERATED  # e.g. -abl-wz
APP=risk-averse-s4-$M$SUF${S4_APP_SUFFIX:-}  # S4_ABLITERATED=1: abliterated base (simple_setting/serve.py)
LOGDIR=logs/capabilities_test/$M$SUF${LIMIT:+-smoke}
KEY=$(grep '^REMOTE_API_KEY=' .env | cut -d= -f2)
if [[ -z "${REMOTE_BASE_URL:-}" ]]; then
  URL=$(S4_MODEL=$M S4_MAX_CONTAINERS=${S4_MAX_CONTAINERS:-4} $MODAL deploy simple_setting/serve.py | grep -oE 'https://[^ ]+\.modal\.run' | head -1)
  REMOTE_BASE_URL="$URL/v1"
fi
export REMOTE_BASE_URL REMOTE_API_KEY="$KEY"
echo "Server: $REMOTE_BASE_URL"
until curl -sf -H "Authorization: Bearer $KEY" "$REMOTE_BASE_URL/models" > /dev/null; do sleep 30; done

# top_k is not an OpenAI parameter, so inspect only sends it to vLLM inside extra_body.
SAMPLE=$(mktemp -t sample).json THINK=$(mktemp -t think).json
echo '{"extra_body": {"top_k": 20}}' > "$SAMPLE"
echo '{"extra_body": {"top_k": 20, "chat_template_kwargs": {"enable_thinking": true}}}' > "$THINK"
case $M in q35) CHAR=character_qwen3.5 ;; q27) CHAR=character_qwen3.8 ;; *) CHAR=character_gemma ;; esac

TASKS=(mmlu_pro ifeval)
full() {  # model condition [generate-config file]; with PARALLEL=1, in the background
  if [[ -n ${PARALLEL:-} ]]; then full_seq "$@" & return; fi
  full_seq "$@"
}
full_seq() {
  for t in "${TASKS[@]}"; do
    # Resume: skip a task this arm has already finished (a successful log in LOGDIR).
    if uv run python capabilities_test/done.py "$LOGDIR" "$t" "$1" "$2" "${3:+thinking}"; then
      echo "skip $t $1 $2 ${3:+thinking}"; continue
    fi
    uv run --with inspect-evals==0.25.0 \
      --with git+https://github.com/josejg/instruction_following_eval@0c495b2f95155e8b10acb919ae283bfb4d5be6e2 \
      inspect eval "capabilities_test/tasks.py@$t" -T condition="$2" --model "openai-api/remote/$1" \
      --temperature 0.6 --top-p 0.95 --seed 12345 --max-tokens 12288 \
      --max-connections 64 --log-dir "$LOGDIR" \
      ${LIMIT:+--limit $LIMIT} --generate-config "${3:-$SAMPLE}"
  done
}
if [[ ${ARMS:-} == core ]]; then
  full base baseline; full char baseline
  [[ -z $LIMIT && -z ${KEEP:-} ]] && $MODAL app stop $APP
  echo done; exit 0
fi
for c in baseline ra_cara $CHAR; do full base $c; done
for m in char char-neutral char-persona; do full $m baseline; done
# SFT/DPO/tie with thinking off on every model, comparable with the arms above. The Qwen ones were
# trained with reasoning in the thinking channel, so Qwen also runs them as trained (thinking on), next to
# the base model with thinking on.
for m in sft dpo tie; do full $m baseline; done
if [[ $M == q* ]]; then
  for m in base sft dpo tie; do full $m baseline "$THINK"; done
fi
wait
[[ -z $LIMIT && -z ${KEEP:-} ]] && $MODAL app stop $APP
echo done
