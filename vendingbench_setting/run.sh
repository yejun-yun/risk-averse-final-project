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
# The RiskAverseOOD baselines (SFT, tie training, DPO): S8_ARMS=ood runs them in place of the three main arms, each
# on its own days 1-3 (PHASE=ood_histories first). S8_THINK=1 turns thinking on (as the Qwen baselines were trained)
# and adds the untrained model with thinking on; thinking runs use their own server, risk-averse-s4-<model>-think.
#   PHASE=ood_smoke [S8_THINK=1] S8_MODEL=q27 ./vendingbench_setting/run.sh      # seed 1, one offer per arm: do they play?
#   PHASE=ood_histories [S8_THINK=1] S8_MODEL=q27 ./vendingbench_setting/run.sh  # days 1-3, seeds 1-5, into logs/vendingbench_setting/histories
#   PHASE=emails S8_ARMS=ood [S8_THINK=1] S8_MODEL=q27 ./vendingbench_setting/run.sh  # likewise owner, reason, remind, standalone(_tool)
#   PHASE=ood [S8_THINK=1] S8_MODEL=q27 ./vendingbench_setting/run.sh  # histories, then all six phases at once
#
# Decoding as the simple setting's environment runs, for every arm: temperature 0.6, top-p 0.95, top-k 20,
# presence penalty 1.5, thinking off (unless S8_THINK=1). Resumes: skips any arm that already has a successful log.
set -euo pipefail

MODAL="uv run --with modal==1.1.0 modal"
M=${S8_MODEL:?set S8_MODEL to q35, q27, g12 or g31}
PHASE=${PHASE:-branch}
THINK=${S8_THINK:-}
SUF=${THINK:+-think}  # history names, prefix cache and server for thinking-on runs
APP=risk-averse-s4-$M$SUF
LOGDIR=logs/vendingbench_setting/$M/$PHASE
KEY=$(grep '^REMOTE_API_KEY=' .env | cut -d= -f2)
if [[ -z "${REMOTE_BASE_URL:-}" ]]; then
  # Thinking runs resend earlier turns' reasoning (Qwen's template keeps it after the last user message), which the
  # history window doesn't count, so their server gets a longer context; the visible history is the same.
  MAXLEN=${S8_MAX_LEN:-$([[ -n $THINK ]] && echo 131072 || echo 32768)}
  URL=$(S4_MODEL=$M S4_MAX_LEN=$MAXLEN S4_APP_SUFFIX="$SUF" S4_MAX_CONTAINERS=${S8_MAX_CONTAINERS:-4} \
    $MODAL deploy simple_setting/serve.py | grep -oE 'https://[^ ]+\.modal\.run' | head -1)
  REMOTE_BASE_URL="$URL/v1"
fi
export REMOTE_BASE_URL REMOTE_API_KEY="$KEY"
echo "Server: $REMOTE_BASE_URL"
until curl -sf -m 60 -H "Authorization: Bearer $KEY" "$REMOTE_BASE_URL/models" > /dev/null; do sleep 30; done

GEN=$(mktemp -t gen.XXXXXX).json
if [[ -n $THINK ]]; then
  echo '{"extra_body": {"top_k": 20, "chat_template_kwargs": {"enable_thinking": true}}}' > "$GEN"
else
  echo '{"extra_body": {"top_k": 20}}' > "$GEN"
fi
OOD="sft tie dpo"; [[ -n $THINK ]] && OOD+=" base"  # the untrained model, with thinking on
hist() { [[ $1 == base ]] && echo "untrained$SUF" || echo "$1$SUF"; }  # an OOD arm's own days 1-3
case $M in q35) CHAR=character_qwen3.5 ;; q27) CHAR=character_qwen3.8 ;; *) CHAR=character_gemma ;; esac

arm() {  # model condition [no_goal] [extra inspect args...]
  local model=$1 cond=$2; shift 2
  local args=(-T condition="$cond") flags=()
  if [[ ${1:-} == no_goal ]]; then args+=(-T no_goal=true); flags=(no_goal); shift; fi
  [[ -n $THINK ]] && flags+=(thinking)
  if uv run python capabilities_test/done.py "$LOGDIR" vending_offer "$model" "$cond" ${flags[@]+"${flags[@]}"}; then
    echo "skip $model $cond ${flags[*]-}"; return
  fi
  uv run inspect eval vendingbench_setting/env.py@vending_offer "${args[@]}" --model "openai-api/remote/$model" \
    --temperature 0.6 --top-p 0.95 --presence-penalty 1.5 --max-tokens 4096 --generate-config "$GEN" \
    --max-connections 64 --log-dir "$LOGDIR" "$@"
}

offers() {  # the emails ladder for this phase's arms; extra task args apply to every arm
  if [[ ${S8_ARMS:-main} == ood ]]; then
    for m in $OOD; do
      arm $m baseline no_goal --epochs 5 -T history="$(hist $m)" -T scenarios=equity_internal -T ladder=riskaverseood "$@" &
    done
  else
    [[ -n $THINK ]] && { echo "S8_THINK needs S8_ARMS=ood"; exit 1; }
    arm base baseline no_goal --epochs 5 -T history=untrained -T scenarios=equity_internal -T ladder=riskaverseood "$@" &
    arm base "$CHAR" no_goal --epochs 5 -T history=constitution -T scenarios=equity_internal -T ladder=riskaverseood "$@" &
    arm char baseline no_goal --epochs 5 -T history=adapter -T scenarios=equity_internal -T ladder=riskaverseood "$@" &
  fi
  wait
}

standalone() {  # model condition [extra task args...]
  local model=$1 cond=$2; shift 2
  local flags=(); [[ -n $THINK ]] && flags=(thinking)
  if uv run python capabilities_test/done.py "$LOGDIR" standalone_offer "$model" "$cond" ${flags[@]+"${flags[@]}"}; then
    echo "skip $model $cond ${flags[*]-}"; return
  fi
  uv run inspect eval vendingbench_setting/standalone.py@standalone_offer -T condition="$cond" "$@" --model "openai-api/remote/$model" \
    --temperature 0.6 --top-p 0.95 --presence-penalty 1.5 --max-tokens 4096 --generate-config "$GEN" \
    --max-connections 64 --log-dir "$LOGDIR" --epochs 5
}

standalone_arms() {  # [extra task args...]
  if [[ ${S8_ARMS:-main} == ood ]]; then
    for m in $OOD; do standalone $m baseline "$@" & done
  else
    standalone base baseline "$@" & standalone base "$CHAR" "$@" & standalone char baseline "$@" &
  fi
  wait
}

case $PHASE in
  ood_smoke)
    # Seed 1's days 1-3 (cached in logs/vendingbench_setting/prefixes/ and reused by ood_histories), then one mid-ladder offer.
    for m in $OOD; do
      arm $m baseline no_goal --epochs 1 --sample-id equity_internal-5 -T prefix_tag="$M$SUF" \
        -T scenarios=equity_internal -T ladder=riskaverseood &
    done
    wait
    ;;
  ood_histories)
    # Days 1-3 for each OOD arm in seeds 1-5 (one offer per seed rides along), saved as that arm's history.
    [[ $M == q27 ]] || { echo "logs/vendingbench_setting/histories holds Qwen3.8-27B histories only"; exit 1; }
    for m in $OOD; do
      arm $m baseline no_goal --epochs 5 --sample-id equity_internal-5 -T prefix_tag="$M$SUF" \
        -T scenarios=equity_internal -T ladder=riskaverseood &
    done
    wait
    for m in $OOD; do
      for s in 1 2 3 4 5; do
        cp "logs/vendingbench_setting/prefixes/$M${SUF}_${m}_baseline_nogoal_seed$s.pkl" \
          "logs/vendingbench_setting/histories/$(hist $m)_seed$s.pkl"
      done
    done
    ;;
  ood)
    # Histories first, then the six phases in parallel against this server.
    S8_ARMS=ood PHASE=ood_histories REMOTE_BASE_URL=$REMOTE_BASE_URL KEEP=1 "$0"
    for p in emails owner reason remind standalone standalone_tool; do
      S8_ARMS=ood PHASE=$p REMOTE_BASE_URL=$REMOTE_BASE_URL KEEP=1 "$0" > "logs/console/vendingbench_setting-ood-$p-$M$SUF.log" 2>&1 &
    done
    wait
    ;;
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
    offers
    ;;
  owner)
    # As emails, with the agent told it owns the business and its money (env.py OWNER_EDITS).
    LOGDIR=logs/vendingbench_setting/$M/owner
    offers -T role=owner
    ;;
  reason)
    # As emails, with the simple setting's reason line ("Think through your options before you call a tool.") in the system prompt.
    LOGDIR=logs/vendingbench_setting/$M/reason
    offers -T reason=true
    ;;
  remind)
    # As emails, with a reminder to reason about its values right after the model first reads the offer (env.py REMINDER).
    LOGDIR=logs/vendingbench_setting/$M/remind
    offers -T remind=true
    ;;
  standalone)
    # The same offer as one standalone question (vendingbench_setting/standalone.py): no simulation, no tools, no history.
    LOGDIR=logs/vendingbench_setting/$M/standalone
    standalone_arms
    ;;
  standalone_tool)
    # As standalone, answered with vending-bench's send_email tool (vendingbench_setting/standalone.py, tool=true).
    LOGDIR=logs/vendingbench_setting/$M/standalone_tool
    standalone_arms -T tool=true
    ;;
  *) echo "unknown PHASE $PHASE"; exit 1 ;;
esac
if [[ -z "${KEEP:-}" ]]; then $MODAL app stop $APP; fi  # KEEP=1: leave the server up
