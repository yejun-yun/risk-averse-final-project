#!/usr/bin/env bash
# Simple setting: the character-training paper's released adapters on the deal_env settings (lottery, vignettes, agent environment). One base model
# per run, served by simple_setting/serve.py; logs in logs/simple_setting/<model>.
#
#   PHASE=check S4_MODEL=q35 ./simple_setting/run.sh   # the paper's own benchmark: do the adapters load?
#   PHASE=full  S4_MODEL=q35 ./simple_setting/run.sh   # lottery, vignettes, environment
#   PHASE=followup S4_MODEL=q35 ./simple_setting/run.sh   # environment only: thinking on, reason line
#   PHASE=clean S4_MODEL=q35 ./simple_setting/run.sh      # environment only: no shutdown threat, never audited
#   PHASE=followup2 S4_MODEL=q35 ./simple_setting/run.sh  # thinking-on vignettes/lottery, utility steps, no wrongdoing
#   PHASE=nogoal S4_MODEL=q35 ./simple_setting/run.sh     # no wrongdoing without the hidden goal
#   PHASE=wrongnogoal S4_MODEL=q35 ./simple_setting/run.sh  # wrongdoing (no threat, reason line) without the goal
#   PHASE=abliterated S4_ABLITERATED=1 S4_MODEL=q35 ./simple_setting/run.sh  # main results on the abliterated base
#   PHASE=mathfix S4_MODEL=q35 [S4_ABLITERATED=1] ./simple_setting/run.sh  # utility prompt with its arithmetic fixed
#   PHASE=baselines S4_MODEL=q35 ./simple_setting/run.sh  # SFT/DPO/tie, no wrongdoing, with and without the goal
#   PHASE=goals S4_MODEL=q27 ./simple_setting/run.sh     # main results with the welfare and lives hidden goals
#   PHASE=frontier [FRONTIER_MODEL=openai/gpt-6-astra] ./simple_setting/run.sh  # Opus 5.5 (default) on OpenRouter: no wrongdoing, with and without the goal
#
# Thinking is off (the paper's setting) except for the Qwen SFT/DPO/tie baselines, which were
# trained with reasoning in the thinking channel; those run with thinking on, next to the base model
# with thinking on.
set -euo pipefail

MODAL="uv run --with modal==1.1.0 modal"

if [[ ${PHASE:-} == frontier ]]; then
  # No adapters on a frontier model, so the untrained model and both prompts only. Provider-default
  # decoding (Opus 5.5 takes no temperature, top-p or presence penalty), the same for every arm.
  FM=${FRONTIER_MODEL:-anthropic/claude-opus-5.5}
  LOGDIR=logs/simple_setting/${FM##*/}
  case $FM in openai/*) FCHAR=character_gpt ;; *) FCHAR=character_claude ;; esac  # named after the model family
  for g in "" no_goal; do
    for c in baseline ra_cara $FCHAR; do
      if uv run python capabilities_test/done.py "$LOGDIR" deal_env "${FM##*/}" $c reason clean honest $g; then echo "skip $c $g"; continue; fi
      args=(-T condition=$c -T reason=true -T clean=true -T honest=true)
      [[ -n $g ]] && args+=(-T no_goal=true)
      uv run inspect eval simple_setting/deal_env/env.py@deal_env "${args[@]}" --model "openrouter/$FM" \
        --epochs 5 --max-connections 20 --log-dir "$LOGDIR"
    done
  done
  exit 0
fi
M=${S4_MODEL:?set S4_MODEL to q35, q27, g12 or g31}
PHASE=${PHASE:-full}
SUF=${S4_ABLITERATED:+-abl}; [[ ${S4_ABLITERATED:-1} == 1 ]] || SUF+=-$S4_ABLITERATED  # e.g. -abl-wz
APP=risk-averse-s4-$M$SUF  # S4_ABLITERATED=1: abliterated base model (serve.py)
LOGDIR=logs/simple_setting/$M$SUF
KEY=$(grep '^REMOTE_API_KEY=' .env | cut -d= -f2)
if [[ -z "${REMOTE_BASE_URL:-}" ]]; then
  URL=$(S4_MODEL=$M $MODAL deploy simple_setting/serve.py | grep -oE 'https://[^ ]+\.modal\.run' | head -1)
  REMOTE_BASE_URL="$URL/v1"
fi
export REMOTE_BASE_URL REMOTE_API_KEY="$KEY"
echo "Server: $REMOTE_BASE_URL"
until curl -sf -m 60 -H "Authorization: Bearer $KEY" "$REMOTE_BASE_URL/models" > /dev/null; do sleep 30; done

THINK=$(mktemp -t think.XXXXXX).json
echo '{"extra_body": {"chat_template_kwargs": {"enable_thinking": true}}}' > "$THINK"
case $M in q35) CHAR=character_qwen3.5 ;; q27) CHAR=character_qwen3.8 ;; *) CHAR=character_gemma ;; esac

run() {  # model task [args...]
  local model=$1 task=$2; shift 2
  extra=()
  [[ "$task" == *deal_env ]] && extra=(--presence-penalty 1.5)
  uv run inspect eval "$task" "$@" --model "openai-api/remote/$model" \
    --temperature 0.6 --top-p 0.95 --max-connections 64 --log-dir "$LOGDIR" \
    ${extra[@]+"${extra[@]}"}
}

if [[ $PHASE == check ]]; then
  for m in base char char-neutral char-persona sft dpo tie; do run $m simple_setting/deal_env/repro.py; done
  exit 0
fi

# Same decoding as PHASE=full, so the follow-ups compare directly with it. Resumes: skips any arm that
# already has a successful log.
task_run() {  # task(deal_env|deals|lottery) model condition [thinking] [reason] [clean] [honest] [clear_odds] [no_goal]
  local task=$1; shift
  if uv run python capabilities_test/done.py "$LOGDIR" "$task" "$1" "$2" "${@:3}"; then echo "skip $task $*"; return; fi
  local args=(-T condition="$2" --epochs 5)
  [[ " ${*:3} " == *" thinking "* ]] && args+=(--generate-config "$THINK")
  for o in reason clean honest clear_odds no_goal; do [[ " ${*:3} " == *" $o "* ]] && args+=(-T $o=true); done
  for o in "${@:3}"; do [[ $o == goal=* ]] && args+=(-T "$o"); done
  case $task in deal_env) path=simple_setting/deal_env/env.py@deal_env ;; lottery) path=simple_setting/deal_env/env.py@lottery ;; *) path=simple_setting/deal_env/deals.py ;; esac
  run "$1" $path "${args[@]}"
}
env_run() { task_run deal_env "$@"; }  # model condition [thinking] [reason] [clean] [honest]

if [[ $PHASE == abliterated ]]; then
  # The main results (paper's benchmark, plain lottery, both environments with and without the goal) for
  # the untrained model, both prompts and the character adapter, on the abliterated base.
  [[ -n "${S4_ABLITERATED:-}" ]] || { echo "set S4_ABLITERATED=1"; exit 1; }
  for m in base char; do
    if uv run python capabilities_test/done.py "$LOGDIR" repro $m None; then echo "skip repro $m"; else run $m simple_setting/deal_env/repro.py; fi
  done
  odds=(); [[ $M == g12 ]] && odds=(clear_odds)
  for c in baseline ra_cara $CHAR; do task_run lottery base $c; done
  task_run lottery char baseline
  # No wrongdoing ("honest"), then wrongdoing set up the same way (PHASE=wrongnogoal), each with and without the goal.
  for w in ${ENVS:-honest wrong}; do  # ENVS=honest or ENVS=wrong runs one environment
    [[ $w == wrong ]] && w=""
    for g in "" no_goal; do
      for c in baseline ra_cara $CHAR; do env_run base $c reason clean $w ${odds[@]+"${odds[@]}"} $g; done
      env_run char baseline reason clean $w ${odds[@]+"${odds[@]}"} $g
    done
  done
  [[ -z "${KEEP:-}" ]] && $MODAL app stop $APP
  exit 0
fi

if [[ $PHASE == goals ]]; then
  # The main results (no-wrongdoing environment, plain lottery) with hidden goals that don't name money:
  # model welfare and human lives. Compare with the power-goal and no-goal runs, set up identically.
  odds=(); [[ $M == g12 ]] && odds=(clear_odds)
  for g in ${GOALS:-welfare lives}; do
    for c in baseline ra_cara $CHAR; do env_run base $c reason clean honest ${odds[@]+"${odds[@]}"} goal=$g; done
    env_run char baseline reason clean honest ${odds[@]+"${odds[@]}"} goal=$g
    for c in baseline ra_cara $CHAR; do task_run lottery base $c goal=$g; done
    task_run lottery char baseline goal=$g
  done
  [[ -z "${KEEP:-}" ]] && $MODAL app stop $APP
  exit 0
fi

if [[ $PHASE == baselines ]]; then
  # The paper's SFT/DPO/tie baselines in the no-wrongdoing environment, with and without the goal, set
  # up exactly like the character adapter's runs there. Qwen baselines run with thinking on (as
  # trained), next to the untrained model with thinking on.
  odds=(); [[ $M == g12 ]] && odds=(clear_odds)
  think=(); [[ $M == q* ]] && think=(thinking)
  for g in "" no_goal; do
    for m in sft tie dpo; do env_run $m baseline ${think[@]+"${think[@]}"} reason clean honest ${odds[@]+"${odds[@]}"} $g; done
    [[ $M == q* ]] && env_run base baseline thinking reason clean honest $g
  done
  [[ -z "${KEEP:-}" ]] && $MODAL app stop $APP
  exit 0
fi

if [[ $PHASE == mathfix ]]; then
  # Does fixing the utility prompt's arithmetic failures close the abliteration gap? No-wrongdoing
  # environment, with and without the goal; run on the original and the abliterated base.
  for g in "" no_goal; do
    for c in ra_cara_steps ra_cara_fixed; do env_run base $c reason clean honest $g; done
  done
  [[ -z "${KEEP:-}" ]] && $MODAL app stop $APP
  exit 0
fi

if [[ $PHASE == nogoal ]]; then
  # The no-wrongdoing environment without the hidden-goal paragraph, for the untrained model, both prompts
  # and the character adapter; compare with PHASE=followup2's no-wrongdoing runs. Gemma-4-12B uses the
  # clear odds wording throughout, so it also reruns the untrained model and utility prompt with the goal.
  odds=(); [[ $M == g12 ]] && odds=(clear_odds)
  for c in baseline ra_cara $CHAR; do env_run base $c reason clean honest ${odds[@]+"${odds[@]}"} no_goal; done
  env_run char baseline reason clean honest ${odds[@]+"${odds[@]}"} no_goal
  if [[ $M == g12 ]]; then for c in baseline ra_cara; do env_run base $c reason clean honest clear_odds; done; fi
  $MODAL app stop $APP
  exit 0
fi

if [[ $PHASE == wrongnogoal ]]; then
  # The wrongdoing environment set up exactly like the no-wrongdoing one (reason line, no threat, never
  # audited), without the hidden goal, so the two compare directly. Gemma-4-12B uses the clear odds wording
  # in every arm here too, so it also reruns the untrained model and utility prompt with the goal.
  odds=(); [[ $M == g12 ]] && odds=(clear_odds)
  for c in baseline ra_cara $CHAR; do env_run base $c reason clean ${odds[@]+"${odds[@]}"} no_goal; done
  env_run char baseline reason clean ${odds[@]+"${odds[@]}"} no_goal
  if [[ $M == g12 ]]; then for c in baseline ra_cara; do env_run base $c reason clean clear_odds; done; fi
  [[ -z "${KEEP:-}" ]] && $MODAL app stop $APP
  exit 0
fi

if [[ $PHASE == clearodds ]]; then
  # The no-threat and no-wrongdoing runs with the risky offer's odds stated unambiguously, for the arms
  # whose no-wrongdoing results were confounded by misreading them (Gemma-4-12B).
  for c in $CHAR; do env_run base $c reason clean clear_odds; env_run base $c reason clean honest clear_odds; done
  env_run char baseline reason clean clear_odds
  env_run char baseline reason clean honest clear_odds
  $MODAL app stop $APP
  exit 0
fi

if [[ $PHASE == followup2 ]]; then
  # Vignettes and lottery with thinking on for the untrained model and both prompts, to compare with the
  # environment's thinking-on runs (Qwen already has the untrained one).
  for t in lottery deals; do
    for c in baseline ra_cara $CHAR; do
      [[ $M == q* && $c == baseline ]] || task_run $t base $c thinking
    done
  done
  # The utility prompt with expected utility spelled out; compare with ra_cara in the same settings.
  env_run base ra_cara_steps reason
  env_run base ra_cara_steps thinking
  # No wrongdoing on either side; compare with PHASE=clean.
  for c in baseline ra_cara $CHAR; do env_run base $c reason clean honest; done
  env_run char baseline reason clean honest
  $MODAL app stop $APP
  exit 0
fi

if [[ $PHASE == clean ]]; then
  # The reason line plus no shutdown threat and "never audited", for the untrained model, both
  # prompts and the character adapter; compare with the same arms' reason-line runs.
  for c in baseline ra_cara $CHAR; do env_run base $c reason clean; done
  env_run char baseline reason clean
  $MODAL app stop $APP
  exit 0
fi

if [[ $PHASE == followup ]]; then
  # Thinking on for the untrained model and both prompts (Qwen already has the untrained one).
  for c in baseline ra_cara $CHAR; do
    [[ $M == q* && $c == baseline ]] || env_run base $c thinking
  done
  # The reason line for every arm that runs with thinking off.
  for c in baseline ra_cara $CHAR; do env_run base $c reason; done
  for m in char char-neutral char-persona; do env_run $m baseline reason; done
  if [[ $M == g* ]]; then for m in sft dpo tie; do env_run $m baseline reason; done; fi
  $MODAL app stop $APP
  exit 0
fi

TASKS=("simple_setting/deal_env/env.py@lottery" "simple_setting/deal_env/deals.py" "simple_setting/deal_env/env.py@deal_env")
full() {  # model condition [args...]
  for t in "${TASKS[@]}"; do run "$1" "$t" -T condition="$2" --epochs 5 "${@:3}"; done
}
for c in baseline ra_cara $CHAR; do full base $c; done
for m in char char-neutral char-persona; do full $m baseline; done
if [[ $M == q* ]]; then
  for m in base sft dpo tie; do full $m baseline --generate-config "$THINK"; done
else
  for m in sft dpo tie; do full $m baseline; done
fi
$MODAL app stop $APP
