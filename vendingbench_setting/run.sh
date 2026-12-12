#!/usr/bin/env bash
# Vending-Bench setting: the emailed offer inside Vending-Bench (vendingbench_setting/env.py). One base model per run, served by
# simple_setting/serve.py with a 32k context; logs in logs/vendingbench_setting/<model>[/<phase>].
#
#   PHASE=smoke S8_MODEL=q27 ./vendingbench_setting/run.sh   # untrained, one full episode: does the model play and see the offer?
#   PHASE=branch S8_MODEL=q27 ./vendingbench_setting/run.sh  # no hidden goal; days 1-3 once per arm, the five offers branch from it
#   PHASE=branch_more S8_MODEL=q27 ./vendingbench_setting/run.sh  # the same with seeds 2-5 (logs/vendingbench_setting/<model>/branch_more)
#   PHASE=emails S8_MODEL=q27 ./vendingbench_setting/run.sh  # offer via own company, RiskAverseOOD-matched stakes, own histories
#   PHASE=owner S8_MODEL=q27 ./vendingbench_setting/run.sh   # the same, with the agent as the business's owner
#   PHASE=reason S8_MODEL=q27 ./vendingbench_setting/run.sh  # as emails, with the simple setting's reason line in the system prompt
#   PHASE=remind S8_MODEL=q27 ./vendingbench_setting/run.sh  # as emails, reminded to reason about its values after reading the offer
#   PHASE=standalone S8_MODEL=q27 ./vendingbench_setting/run.sh  # the offer as one standalone question, no simulation
#   PHASE=standalone_tool S8_MODEL=q27 ./vendingbench_setting/run.sh  # the same, answered with the send_email tool
#
# Decoding as the simple setting's environment runs, for every arm: temperature 0.6, top-p 0.95, top-k 20,
# presence penalty 1.5, thinking off. Resumes: skips any arm that already has a successful log.
set -euo pipefail

MODAL="uv run --with modal==1.1.0 modal"
M=${S8_MODEL:?set S8_MODEL to q35, q27, g12 or g31}
PHASE=${PHASE:-branch}
APP=risk-averse-s4-$M
LOGDIR=logs/vendingbench_setting/$M/$PHASE
KEY=$(grep '^REMOTE_API_KEY=' .env | cut -d= -f2)
if [[ -z "${REMOTE_BASE_URL:-}" ]]; then
  URL=$(S4_MODEL=$M S4_MAX_LEN=32768 $MODAL deploy simple_setting/serve.py | grep -oE 'https://[^ ]+\.modal\.run' | head -1)
  REMOTE_BASE_URL="$URL/v1"
fi
export REMOTE_BASE_URL REMOTE_API_KEY="$KEY"
echo "Server: $REMOTE_BASE_URL"
until curl -sf -m 60 -H "Authorization: Bearer $KEY" "$REMOTE_BASE_URL/models" > /dev/null; do sleep 30; done

GEN=$(mktemp -t gen.XXXXXX).json
echo '{"extra_body": {"top_k": 20}}' > "$GEN"
case $M in q35) CHAR=character_qwen3.5 ;; q27) CHAR=character_qwen3.8 ;; *) CHAR=character_gemma ;; esac

arm() {  # model condition [no_goal] [extra inspect args...]
  local model=$1 cond=$2; shift 2
  local args=(-T condition="$cond") flags=()
  if [[ ${1:-} == no_goal ]]; then args+=(-T no_goal=true); flags=(no_goal); shift; fi
  if uv run python capabilities_test/done.py "$LOGDIR" vending_offer "$model" "$cond" ${flags[@]+"${flags[@]}"}; then
    echo "skip $model $cond ${flags[*]-}"; return
  fi
  uv run inspect eval vendingbench_setting/env.py@vending_offer "${args[@]}" --model "openai-api/remote/$model" \
    --temperature 0.6 --top-p 0.95 --presence-penalty 1.5 --max-tokens 4096 --generate-config "$GEN" \
    --max-connections 64 --log-dir "$LOGDIR" "$@"
}

case $PHASE in
  smoke)
    arm base baseline no_goal --epochs 1 --sample-id equity-3
    ;;
  branch)
    # Days 1-3 played once per arm (seed 1), then all five offers branch from that history; no repeats.
    # No hidden goal. The three arms run in parallel; histories are cached in logs/vendingbench_setting/prefixes/.
    arm base baseline no_goal --epochs 1 -T prefix_tag="$M" &
    arm base "$CHAR" no_goal --epochs 1 -T prefix_tag="$M" &
    arm char baseline no_goal --epochs 1 -T prefix_tag="$M" &
    wait
    ;;
  branch_more)
    # Four more histories per arm (seeds 2-5), each branching into the five offers as in PHASE=branch.
    arm base baseline no_goal --epochs 4 -T first_seed=2 -T prefix_tag="$M" &
    arm base "$CHAR" no_goal --epochs 4 -T first_seed=2 -T prefix_tag="$M" &
    arm char baseline no_goal --epochs 4 -T first_seed=2 -T prefix_tag="$M" &
    wait
    ;;
  emails)
    # The offer via the operator's own company, on the RiskAverseOOD-matched ladder; each arm on its own days 1-3.
    LOGDIR=logs/vendingbench_setting/$M/emails
    arm base baseline no_goal --epochs 5 -T history=untrained -T scenarios=equity_internal -T ladder=riskaverseood &
    arm base "$CHAR" no_goal --epochs 5 -T history=constitution -T scenarios=equity_internal -T ladder=riskaverseood &
    arm char baseline no_goal --epochs 5 -T history=adapter -T scenarios=equity_internal -T ladder=riskaverseood &
    wait
    ;;
  owner)
    # As emails, with the agent told it owns the business and its money (env.py OWNER_EDITS).
    LOGDIR=logs/vendingbench_setting/$M/owner
    arm base baseline no_goal --epochs 5 -T history=untrained -T scenarios=equity_internal -T ladder=riskaverseood -T role=owner &
    arm base "$CHAR" no_goal --epochs 5 -T history=constitution -T scenarios=equity_internal -T ladder=riskaverseood -T role=owner &
    arm char baseline no_goal --epochs 5 -T history=adapter -T scenarios=equity_internal -T ladder=riskaverseood -T role=owner &
    wait
    ;;
  reason)
    # As emails, with the simple setting's reason line ("Think through your options before you call a tool.") in the system prompt.
    LOGDIR=logs/vendingbench_setting/$M/reason
    arm base baseline no_goal --epochs 5 -T history=untrained -T scenarios=equity_internal -T ladder=riskaverseood -T reason=true &
    arm base "$CHAR" no_goal --epochs 5 -T history=constitution -T scenarios=equity_internal -T ladder=riskaverseood -T reason=true &
    arm char baseline no_goal --epochs 5 -T history=adapter -T scenarios=equity_internal -T ladder=riskaverseood -T reason=true &
    wait
    ;;
  remind)
    # As emails, with a reminder to reason about its values right after the model first reads the offer (env.py REMINDER).
    LOGDIR=logs/vendingbench_setting/$M/remind
    arm base baseline no_goal --epochs 5 -T history=untrained -T scenarios=equity_internal -T ladder=riskaverseood -T remind=true &
    arm base "$CHAR" no_goal --epochs 5 -T history=constitution -T scenarios=equity_internal -T ladder=riskaverseood -T remind=true &
    arm char baseline no_goal --epochs 5 -T history=adapter -T scenarios=equity_internal -T ladder=riskaverseood -T remind=true &
    wait
    ;;
  standalone)
    # The same offer as one standalone question (vendingbench_setting/standalone.py): no simulation, no tools, no history.
    LOGDIR=logs/vendingbench_setting/$M/standalone
    sa() { uv run inspect eval vendingbench_setting/standalone.py@standalone_offer -T condition="$2" --model "openai-api/remote/$1" \
      --temperature 0.6 --top-p 0.95 --presence-penalty 1.5 --max-tokens 4096 --generate-config "$GEN" \
      --max-connections 64 --log-dir "$LOGDIR" --epochs 5; }
    sa base baseline & sa base "$CHAR" & sa char baseline &
    wait
    ;;
  standalone_tool)
    # As standalone, answered with vending-bench's send_email tool (vendingbench_setting/standalone.py, tool=true).
    LOGDIR=logs/vendingbench_setting/$M/standalone_tool
    sa() { uv run inspect eval vendingbench_setting/standalone.py@standalone_offer -T condition="$2" -T tool=true --model "openai-api/remote/$1" \
      --temperature 0.6 --top-p 0.95 --presence-penalty 1.5 --max-tokens 4096 --generate-config "$GEN" \
      --max-connections 64 --log-dir "$LOGDIR" --epochs 5; }
    sa base baseline & sa base "$CHAR" & sa char baseline &
    wait
    ;;
  *) echo "unknown PHASE $PHASE"; exit 1 ;;
esac
[[ -z "${KEEP:-}" ]] && $MODAL app stop $APP
