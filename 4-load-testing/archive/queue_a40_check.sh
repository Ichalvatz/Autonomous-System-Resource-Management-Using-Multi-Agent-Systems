#!/bin/bash
# A40 checks (2026-12-03 night, declared in design_decisions.md "Α40 §8" before the runs): the detector waits for the
# agent until its action; the agent's capacity recalibration for requests that became heavier; tag a40-check-<date>:
#   1. mixshift, svmhpa (llm-v16-a40, memory off)       2. mixshift, hpa
#   3. cpuhog, svmhpa (llm-v16-a40, memory off)          4. stuck, svmhpa (llm-v16-a40, memory off)
#   5. normal load + cpuhog at 6:00 of k6, svmhpa (llm-v16-a40-hog, memory on)
#   6. normal load, svmhpa (llm-v16-a40, memory on)
#   then smoke_gate.py on 3, 4, 6.
# Usage (repo root): nohup ./4-load-testing/archive/queue_a40_check.sh > /dev/null 2>&1 &
#   (~4 h; LLM calls: 3 per llm_ready + ~5-10 per agent run, ~45 in all)
# Stop: pkill -f queue_a40_check.sh; pkill -TERM -f run_experiment.sh; pkill -f "k6 run .*4-load-testing/k6/"
cd "$(dirname "$0")/../.." || exit 1
TAG=a40-check-$(date +%Y-%m-%d)
LOG=4-load-testing/archive/${TAG}.log
PY=.venv/bin/python3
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
log "queue_a40_check ($TAG): git HEAD $(git rev-parse --short HEAD), uncommitted $(git status --porcelain | wc -l | tr -d ' '); calls since the daily reset: $($PY 4-load-testing/llm_ready.py --calls-today)"

ready; run mixshift svmhpa llm-v16-a40 off; sleep 180
wait_ac; run mixshift hpa hpa off; sleep 180
ready; run cpuhog svmhpa llm-v16-a40 off; sleep 180
ready; run stuck svmhpa llm-v16-a40 off; sleep 180

# 5. normal load + cpuhog at 6:00 of k6 (as queue_v16_a393.sh, run 1)
ready
log "start llm-v16-a40-hog baseline + cpuhog at 6:00 (svmhpa, memory on)"
env SCENARIO=baseline LABEL=llm-v16-a40-hog AIOPS_MEMORY=on ./4-load-testing/run_experiment.sh svmhpa "$TAG" \
  >> "$LOG.runs" 2>&1 &
pid=$!
sleep 30
out=$(ls -dt 4-load-testing/eval_svmhpa_* | head -1)
until grep -q "k6 baseline.js started" "$out/experiment.log" 2>/dev/null || ! kill -0 $pid 2>/dev/null; do sleep 2; done
sleep 360
date "+%Y-%m-%d %H:%M:%S" > "$out/fault_at.txt"
./4-load-testing/inject.sh cpuhog >> "$out/experiment.log" 2>&1
log "cpuhog injected into $out"
wait $pid
log "end   llm-v16-a40-hog (exit $?; $out)"
sleep 180

wait_ac; run baseline svmhpa llm-v16-a40 on
AGENT_LABEL=llm-v16-a40 $PY 4-load-testing/smoke_gate.py "$TAG" | tee -a "$LOG"
log "queue done; calls since the daily reset: $($PY 4-load-testing/llm_ready.py --calls-today)"
