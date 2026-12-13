#!/bin/bash
# A47 (2026-12-13, 16:00): the 1-8 pod live check again, the same code, model and scenario as queue_8pods_check.sh /
# queue_8pods_agent.sh (the user: "a live test with LLM calls, you have 3 hours"; VS Code stays open, as in the night
# measurements of 12-13/12: it has run since 12/12 11:56). Agent run first, then the HPA run; labels *-r2.
# host.log: every 60 s the CPU of the host's processes outside Docker's VM (k6 and kernel_task excluded) and the top 5,
# so the report can say how busy the host was. Report at the end: pods8_check_report.py --suffix r2.
#   nohup 4-load-testing/archive/queue_8pods_rerun.sh > /dev/null 2>&1 &
set -u
cd "$(dirname "$0")/../.."
LOG=4-load-testing/archive/queue_8pods_rerun.log
HOST=4-load-testing/archive/queue_8pods_rerun_host.log
PY=.venv/bin/python3
log(){ echo "$(date '+%F %H:%M:%S') $*" >> "$LOG"; }
on_ac(){ pmset -g batt | head -1 | grep -q 'AC Power'; }
wait_ac(){ if ! on_ac; then log "on battery: waiting for AC power"; until on_ac; do sleep 60; done; log "AC back"; sleep 60; fi; }
caffeinate -dimsu -w $$ &
( while kill -0 $$ 2>/dev/null; do
    ps -Ao pcpu=,comm= | awk -v t="$(date '+%H:%M:%S')" '!/Virtualization.VirtualMachine|kernel_task|\/k6$/ {s+=$1; n=$2; sub(/.*\//, "", n); c[NR]=$1; m[NR]=n}
      END {printf "%s non_vm_cpu=%.1f", t, s; k=0; for (i=1;i<=NR && k<5;i++) if (c[i]>=2) {printf " | %s %.1f", m[i], c[i]; k++}; print ""}' 2>/dev/null
    sleep 60; done ) >> "$HOST" &
export SCENARIO=baseline8 AIOPS_MAX_PODS=8 AIOPS_CAPACITY_TABLE="$PWD/5-ml-training/capacity_table_8pods.json"
MODEL=5-ml-training/data_study/candidates/p025_8pods/health_model.pkl
log "start; git $(git rev-parse --short HEAD); LLM calls today before: $($PY 4-load-testing/llm_ready.py --calls-today 2>/dev/null | tail -1)"
shasum -a 256 "$MODEL" "$(dirname "$MODEL")/window_noise.json" 3-ai-agent/*.py 3-ai-agent/svm_scaledobject.yaml \
  4-load-testing/run_experiment.sh 4-load-testing/evaluate_run.py 4-load-testing/baselines/hpa.yaml \
  4-load-testing/k6/baseline8.js 4-load-testing/k6/lib/mix.js "$AIOPS_CAPACITY_TABLE" 2-target-app/backend-deployment.yaml >> "$LOG"
wait_ac
tries=0
until $PY 4-load-testing/llm_ready.py >> "$LOG" 2>&1; do
  tries=$((tries + 1)); [ $tries -ge 6 ] && { log "the primary LLM does not answer: agent run skipped"; break; }
  log "LLM not ready, retry in 5 min"; sleep 300
done
if [ $tries -lt 6 ]; then
  log "agent run (svmhpa, 1-8 pods)"
  AIOPS_MODEL=$MODEL LABEL=llm-v16.1-8pods-r2 4-load-testing/run_experiment.sh svmhpa "A47 1-8 pod check, rerun" >> "$LOG" 2>&1
  log "agent run: exit $?"
fi
wait_ac
log "HPA run (maxReplicas 8)"
LABEL=hpa-8pods-r2 4-load-testing/run_experiment.sh hpa "A47 1-8 pod check, rerun" >> "$LOG" 2>&1
log "HPA run: exit $?"
log "LLM calls today after: $($PY 4-load-testing/llm_ready.py --calls-today 2>/dev/null | tail -1)"
$PY 4-load-testing/pods8_check_report.py --suffix r2 >> "$LOG" 2>&1
log "done"
