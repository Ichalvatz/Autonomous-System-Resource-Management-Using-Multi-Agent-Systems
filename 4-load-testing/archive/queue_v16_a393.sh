#!/bin/bash
# A39.3 checks (2026-11-29 evening, declared in design_decisions.md "Α39.3" before the runs): the agent in a thread,
# the capacity question at every reading (A39.1, 1 reading), the restart judged by the detector. Tag v16-a393-<date>:
#   1. normal load + cpuhog at 6:00 of k6, memory on (label llm-v16-a393-hog): as the runs of 29/11 14:46 / 15:41;
#   2. stuck, 3. cpuhog (memory off), 4. normal load (memory on), label llm-v16-a393; then smoke_gate.py on 2-4
#      (it needs one run per scenario) and archive/v16_check_report.py.
# Usage (repo root): nohup ./4-load-testing/archive/queue_v16_a393.sh > /dev/null 2>&1 &
#   (~2 h 50 min; LLM calls: 3 per llm_ready + ~4-8 per fault, ~25 in all)
# Stop: pkill -f queue_v16_a393.sh; pkill -TERM -f run_experiment.sh; pkill -f "k6 run .*4-load-testing/k6/"
cd "$(dirname "$0")/../.." || exit 1
TAG=v16-a393-$(date +%Y-%m-%d)
LOG=4-load-testing/archive/${TAG}.log
PY=.venv/bin/python3
log(){ echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG"; }
on_ac(){ pmset -g batt | head -1 | grep -q "AC Power"; }
wait_ac(){ on_ac && return; log "on battery: waiting for AC power"; until on_ac; do sleep 60; done; log "AC power back"; }
ready(){ wait_ac; until $PY 4-load-testing/llm_ready.py >> "$LOG" 2>&1; do log "LLM not ready: again in 5 min"; sleep 300; done; }
caffeinate -dimsu -w $$ &
log "queue_v16_a393 ($TAG): git HEAD $(git rev-parse --short HEAD), uncommitted $(git status --porcelain | wc -l | tr -d ' '); calls since the daily reset: $($PY 4-load-testing/llm_ready.py --calls-today)"

# 1. normal load + cpuhog at 6:00 of k6
ready
log "start llm-v16-a393-hog baseline + cpuhog at 6:00 (memory on)"
env SCENARIO=baseline LABEL=llm-v16-a393-hog AIOPS_MEMORY=on ./4-load-testing/run_experiment.sh svmhpa "$TAG" \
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
log "end   llm-v16-a393-hog (exit $?; $out)"
sleep 180

# 2-4. stuck, cpuhog, normal load
for scenario in stuck cpuhog baseline; do
  memory=off; [ "$scenario" = baseline ] && memory=on
  if [ "$scenario" = baseline ]; then wait_ac; else ready; fi
  log "start llm-v16-a393 $scenario (memory $memory)"
  env SCENARIO=$scenario LABEL=llm-v16-a393 AIOPS_MEMORY=$memory ./4-load-testing/run_experiment.sh svmhpa "$TAG" \
    >> "$LOG.runs" 2>&1
  log "end   llm-v16-a393 $scenario (exit $?; $(ls -dt 4-load-testing/eval_* | head -1))"
  [ "$scenario" != baseline ] && sleep 180
done
AGENT_LABEL=llm-v16-a393 $PY 4-load-testing/smoke_gate.py "$TAG" | tee -a "$LOG"
$PY 4-load-testing/archive/v16_check_report.py "$TAG" > /dev/null 2>&1 && log "report: 4-load-testing/archive/$TAG.md"
log "queue done; calls since the daily reset: $($PY 4-load-testing/llm_ready.py --calls-today)"
