#!/bin/bash
# A47 (2026-12-13): the agent run of the 1-8 pod check, after queue_8pods_check.sh. Its agent run stopped at start-up
# (12:41: the 8-pod model had no window_noise.json; made at 12:44 with measure_window_noise.py --model), and that queue
# went on to its HPA run. Same settings as queue_8pods_check.sh's agent run; starts when that queue says "done".
#   nohup 4-load-testing/archive/queue_8pods_agent.sh > /dev/null 2>&1 &
set -u
cd "$(dirname "$0")/../.."
LOG=4-load-testing/archive/queue_8pods_check.log
PY=.venv/bin/python3
log(){ echo "$(date '+%F %H:%M:%S') [agent queue] $*" >> "$LOG"; }
on_ac(){ pmset -g batt | head -1 | grep -q 'AC Power'; }
wait_ac(){ if ! on_ac; then log "on battery: waiting for AC power"; until on_ac; do sleep 60; done; log "AC back"; sleep 60; fi; }
caffeinate -dimsu -w $$ &
export SCENARIO=baseline8 AIOPS_MAX_PODS=8 AIOPS_CAPACITY_TABLE="$PWD/5-ml-training/capacity_table_8pods.json"
MODEL=5-ml-training/data_study/candidates/p025_8pods/health_model.pkl
log "waiting for queue_8pods_check.sh to end"
until grep -q "^[0-9-]* [0-9:]* done$" "$LOG" || ! pgrep -f queue_8pods_check.sh >/dev/null; do sleep 30; done
log "start; git $(git rev-parse --short HEAD)"
shasum -a 256 "$MODEL" "$(dirname "$MODEL")/window_noise.json" 3-ai-agent/*.py 4-load-testing/run_experiment.sh \
  4-load-testing/k6/baseline8.js "$AIOPS_CAPACITY_TABLE" >> "$LOG"
wait_ac
tries=0
until $PY 4-load-testing/llm_ready.py >> "$LOG" 2>&1; do
  tries=$((tries + 1)); [ $tries -ge 6 ] && { log "the primary LLM does not answer: agent run skipped"; exit 1; }
  log "LLM not ready, retry in 5 min"; sleep 300
done
log "agent run (svmhpa, 1-8 pods)"
AIOPS_MODEL=$MODEL LABEL=llm-v16.1-8pods 4-load-testing/run_experiment.sh svmhpa "A47 1-8 pod check" >> "$LOG" 2>&1
log "agent run: exit $?"
log "LLM calls today after: $($PY 4-load-testing/llm_ready.py --calls-today 2>/dev/null | tail -1)"
log "done"
