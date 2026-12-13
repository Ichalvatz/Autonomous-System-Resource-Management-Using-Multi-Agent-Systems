#!/bin/bash
# A47 (2026-12-13): the live check of the 1-8 pod system (the user: "how it handles the smaller margins at 6-8 pods").
# One run per method on k6/baseline8.js (1 -> ... -> 8 -> 6 -> 4 -> 2 -> 1, 72 min), the same harness as the campaigns:
#   svmhpa  v16.1 as it is with the 1-8 pod model (data_study/candidates/p025_8pods), AIOPS_MAX_PODS=8 (the agent's
#           guard, the detector's target, KEDA's max and fallback), the 1-8 capacity table; label llm-v16.1-8pods;
#   hpa     the CPU HPA as in production (baselines/hpa.yaml, 60%), maxReplicas 8; label hpa-8pods.
# Results: results_nfr_baseline8.csv. LLM calls: llm_ready's 3 before the agent run + the agent's (0 expected on
# normal load). Every run waits for AC power. Report: 4-load-testing/pods8_check_report.py.
#   nohup 4-load-testing/archive/queue_8pods_check.sh > /dev/null 2>&1 &
set -u
cd "$(dirname "$0")/../.."
LOG=4-load-testing/archive/queue_8pods_check.log
PY=.venv/bin/python3
log(){ echo "$(date '+%F %H:%M:%S') $*" >> "$LOG"; }
on_ac(){ pmset -g batt | head -1 | grep -q 'AC Power'; }
wait_ac(){ if ! on_ac; then log "on battery: waiting for AC power"; until on_ac; do sleep 60; done; log "AC back"; sleep 60; fi; }
caffeinate -dimsu -w $$ &
export SCENARIO=baseline8 AIOPS_MAX_PODS=8 AIOPS_CAPACITY_TABLE="$PWD/5-ml-training/capacity_table_8pods.json"
MODEL=5-ml-training/data_study/candidates/p025_8pods/health_model.pkl
log "start; git $(git rev-parse --short HEAD); LLM calls today before: $($PY 4-load-testing/llm_ready.py --calls-today 2>/dev/null | tail -1)"
shasum -a 256 3-ai-agent/*.py 3-ai-agent/svm_scaledobject.yaml 4-load-testing/run_experiment.sh 4-load-testing/evaluate_run.py \
  4-load-testing/baselines/hpa.yaml 4-load-testing/k6/baseline8.js 4-load-testing/k6/lib/mix.js "$AIOPS_CAPACITY_TABLE" \
  "$MODEL" 2-target-app/backend-deployment.yaml >> "$LOG"

wait_ac
tries=0
until $PY 4-load-testing/llm_ready.py >> "$LOG" 2>&1; do
  tries=$((tries + 1)); [ $tries -ge 6 ] && { log "the primary LLM does not answer: agent run skipped"; break; }
  log "LLM not ready, retry in 5 min"; sleep 300
done
if [ $tries -lt 6 ]; then
  log "agent run (svmhpa, 1-8 pods)"
  AIOPS_MODEL=$MODEL LABEL=llm-v16.1-8pods 4-load-testing/run_experiment.sh svmhpa "A47 1-8 pod check" >> "$LOG" 2>&1
  log "agent run: exit $?"
fi

wait_ac
log "HPA run (maxReplicas 8)"
LABEL=hpa-8pods 4-load-testing/run_experiment.sh hpa "A47 1-8 pod check" >> "$LOG" 2>&1
log "HPA run: exit $?"
log "LLM calls today after: $($PY 4-load-testing/llm_ready.py --calls-today 2>/dev/null | tail -1)"
log "done"
