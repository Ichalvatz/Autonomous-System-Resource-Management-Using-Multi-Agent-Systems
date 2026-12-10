#!/bin/bash
# A40 §12 checks (declared in design_decisions.md "Α40 §13" on 2026-12-05 before the runs): the request mix of the last
# 30 s in the agent's message (no get_request_mix tool), and a recalibration asked before the cost shows waits up to
# 2 min for it while the pods follow the load. Tag a40-check4-<date>, label llm-v16-a40, memory off, agent only:
#   1. mixshift   2. cpuhog   3. mixshift   4. stuck
# Usage (repo root): nohup ./4-load-testing/archive/queue_a40_check4.sh > /dev/null 2>&1 &
#   START_AT=HH:MM waits for that time first (e.g. START_AT=23:30). ~2 h 20 min; ~42 LLM calls (4 x 3 llm_ready + ~30).
# Stop: pkill -f queue_a40_check4.sh; pkill -TERM -f run_experiment.sh; pkill -f "k6 run .*4-load-testing/k6/"
# Report: .venv/bin/python3 4-load-testing/archive/a40_check_report.py a40-check4-<date>
cd "$(dirname "$0")/../.." || exit 1
PY=.venv/bin/python3
if [ -n "$START_AT" ]; then
  until [ "$(date +%H:%M)" = "$START_AT" ]; do sleep 20; done
fi
TAG=a40-check4-$(date +%Y-%m-%d)
LOG=4-load-testing/archive/${TAG}.log
log(){ echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG"; }
on_ac(){ pmset -g batt | head -1 | grep -q "AC Power"; }
wait_ac(){ on_ac && return; log "on battery: waiting for AC power"; until on_ac; do sleep 60; done; log "AC power back"; }
ready(){ wait_ac; until $PY 4-load-testing/llm_ready.py >> "$LOG" 2>&1; do log "LLM not ready: again in 5 min"; sleep 300; done; }
run(){   # run <scenario> <strategy> <label> <memory>
  log "start $3 $1 ($2, memory $4)"
  env SCENARIO=$1 LABEL=$3 AIOPS_MEMORY=$4 ./4-load-testing/run_experiment.sh $2 "$TAG" >> "$LOG.runs" 2>&1
  log "end   $3 $1 (exit $?; $(ls -dt 4-load-testing/eval_* | head -1))"
}
caffeinate -dimsu -w $$ &
log "queue_a40_check4 ($TAG): git HEAD $(git rev-parse --short HEAD), uncommitted $(git status --porcelain | wc -l | tr -d ' '); calls since the daily reset: $($PY 4-load-testing/llm_ready.py --calls-today)"
shasum -a 256 3-ai-agent/agent.py 3-ai-agent/agent_tools.py 3-ai-agent/anomaly_detector.py 3-ai-agent/capacity_cost.py \
  3-ai-agent/variants.py 3-ai-agent/health_model.py 3-ai-agent/nfr_metrics.py 4-load-testing/k6/mixshift.js \
  4-load-testing/k6/lib/mix.js 4-load-testing/run_experiment.sh >> "$LOG"

ready; run mixshift svmhpa llm-v16-a40 off; sleep 180
ready; run cpuhog svmhpa llm-v16-a40 off; sleep 180
ready; run mixshift svmhpa llm-v16-a40 off; sleep 180
ready; run stuck svmhpa llm-v16-a40 off

$PY 4-load-testing/archive/a40_check_report.py "$TAG" | tee -a "$LOG"
log "queue done; calls since the daily reset: $($PY 4-load-testing/llm_ready.py --calls-today)"
