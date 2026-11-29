#!/bin/bash
# The live runs of A37 (the training-data study) and A38 (the agent's role and the memory), 2026-11-27, after the three
# collections of 5-ml-training/data_study/collect_3x.sh. In the user's order: the SVM first, then the agent's role.
# Every run waits for AC power, and an agent run also for llm_ready 3/3, as full_campaign.sh does. Labels are their own
# and the notes are $TAG, so no campaign comparison picks these runs up.
#   STAGES (default "svm afterhpa rule memory prompt"):
#     svm       CANDIDATE=<name> (data_study/candidates/<name>/): 2 normal-load agent runs; CANDIDATE_LEVEL=<name>
#               (the 0.3325 s model, A37 rule 1): 1 normal-load agent run. Memory emptied before each model (its
#               embedding is that model's space) and on, as in the campaign's normal load.
#     afterhpa  strategy hybrid (HPA + the agent woken only for what capacity does not explain): normal, stuck, cpuhog
#     rule      AIOPS_RULE_FIRST=on: 1 normal-load run (memory emptied, on)
#     memory    AIOPS_MEMORY=episode: the normal load with cpuhog at 6:00 of k6 (as on 18/11), x2; memory emptied
#               before the 1st, which fills it for the 2nd
#     prompt    AIOPS_PROMPT=$PROMPT_VARIANT: 1 normal-load run (memory emptied, on)
#     rulehog   AIOPS_RULE_FIRST=on on the normal load with cpuhog at 6:00 (A38 4.3's second run; not in the default)
#   nohup ./4-load-testing/archive/queue_a37_a38.sh > /dev/null 2>&1 &
{
cd "$(dirname "$0")/../.." || exit 1
TAG=a37-a38-2026-11-27
LOG=4-load-testing/archive/${TAG}.log
PY=.venv/bin/python3
STAGES=${STAGES:-svm afterhpa rule memory prompt}
log(){ echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG"; }
on_ac(){ pmset -g batt | head -1 | grep -q "AC Power"; }
caffeinate -dimsu -w $$ &
wait_ac(){ on_ac && return; log "on battery: waiting for AC power"; until on_ac; do sleep 60; done; log "AC power back"; }
ready(){ wait_ac; until $PY 4-load-testing/llm_ready.py >> "$LOG" 2>&1; do log "LLM not ready: again in 5 min"; sleep 300; done; }
empty_memory(){ $PY reset_chroma.py >> "$LOG" 2>&1 && log "memory emptied"; }
run(){  # run <label> <scenario> <strategy> [env...]
  local label=$1 scenario=$2 strategy=$3; shift 3
  [ "$strategy" = "hpa" ] && wait_ac || ready
  log "start $label $scenario $strategy $*"
  env SCENARIO="$scenario" LABEL="$label" "$@" ./4-load-testing/run_experiment.sh "$strategy" "$TAG" >> "$LOG.runs" 2>&1
  log "end   $label $scenario (exit $?; $(ls -dt 4-load-testing/eval_* | head -1))"
  sleep 180
}
run_with_cpuhog_at_6(){  # the normal load with cpuhog at 6:00 of k6 (archive/memory_tests_2026-11-09.sh)
  local label=$1; shift
  ready
  log "start $label baseline + cpuhog at 6:00 $*"
  env SCENARIO=baseline LABEL="$label" "$@" ./4-load-testing/run_experiment.sh llm "$TAG" >> "$LOG.runs" 2>&1 &
  local pid=$!
  sleep 30
  local out
  out=$(ls -dt 4-load-testing/eval_llm_* | head -1)
  until grep -q "k6 baseline.js started" "$out/experiment.log" 2>/dev/null || ! kill -0 $pid 2>/dev/null; do sleep 2; done
  sleep 360
  date "+%Y-%m-%d %H:%M:%S" > "$out/fault_at.txt"
  ./4-load-testing/inject.sh cpuhog >> "$out/experiment.log" 2>&1
  log "cpuhog injected into $out"
  wait $pid
  log "end   $label (exit $?; $out)"
  sleep 180
}
log "stages: $STAGES; calls since the daily reset: $($PY 4-load-testing/llm_ready.py --calls-today)"
for stage in $STAGES; do
  case $stage in
    svm)
      if [ -n "${CANDIDATE:-}" ]; then
        M=5-ml-training/data_study/candidates/$CANDIDATE/health_model.pkl
        empty_memory
        for i in 1 2; do run "llm-v15-cand-$CANDIDATE" baseline llm AIOPS_MODEL="$PWD/$M" AIOPS_MEMORY=on; done
      fi
      if [ -n "${CANDIDATE_LEVEL:-}" ]; then
        M=5-ml-training/data_study/candidates/$CANDIDATE_LEVEL/health_model.pkl
        empty_memory
        run "llm-v15-cand-$CANDIDATE_LEVEL" baseline llm AIOPS_MODEL="$PWD/$M" AIOPS_MEMORY=on
      fi
      empty_memory ;;
    afterhpa)
      empty_memory
      run llm-v15-afterhpa baseline hybrid AIOPS_MEMORY=on
      run llm-v15-afterhpa stuck hybrid AIOPS_MEMORY=off
      run llm-v15-afterhpa cpuhog hybrid AIOPS_MEMORY=off
      empty_memory ;;
    rule)
      empty_memory
      run llm-v15-rulefirst baseline llm AIOPS_RULE_FIRST=on AIOPS_MEMORY=on
      empty_memory ;;
    memory)
      empty_memory
      for i in 1 2; do run_with_cpuhog_at_6 llm-v15-episode AIOPS_MEMORY=episode; done
      empty_memory ;;
    prompt)
      empty_memory
      [ -n "${PROMPT_VARIANT:-}" ] && run "llm-v15-prompt-$PROMPT_VARIANT" baseline llm AIOPS_PROMPT="$PROMPT_VARIANT" AIOPS_MEMORY=on
      empty_memory ;;
    rulehog)  # A38 4.3, the second declared live run (added 17:50, after the queue started; run after it by
              # archive/queue_a38_rulehog.sh): rule-first on the normal load with cpuhog at 6:00, memory emptied, on
      empty_memory
      run_with_cpuhog_at_6 llm-v15-rulefirst-hog AIOPS_RULE_FIRST=on AIOPS_MEMORY=on
      empty_memory ;;
    promptdoc)  # A38 4.4 again (added 23:20): `examples` with the scale tool saying 1 to 5 (AIOPS_SCALE_DOC=max), since
                # the live `examples` run took v14's "1 to 3" as the limit; run by archive/queue_a38_promptdoc.sh
      empty_memory
      run "llm-v15-prompt-$PROMPT_VARIANT-doc5" baseline llm AIOPS_PROMPT="$PROMPT_VARIANT" AIOPS_SCALE_DOC=max AIOPS_MEMORY=on
      empty_memory ;;
  esac
done
log "all done; calls since the daily reset: $($PY 4-load-testing/llm_ready.py --calls-today)"
exit
}
