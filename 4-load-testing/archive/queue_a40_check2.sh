#!/bin/bash
# A40 checks, part 2 (2026-12-03 02:45, design_decisions.md "Α40 §8"): the mixshift pair again, after the fixes of 02:40
# (the tool's check reads k now, not the 2-minute median; the factor starts at the switch-on; the pod breakdown gives
# each pod's k; mixshift.js ends at 30 rps, below the 2-pod band). Waits for queue_a40_check.sh to end. Tag a40-check2-<date>:
#   1. mixshift, svmhpa (llm-v16-a40, memory off)    2. mixshift, hpa
# Usage (repo root): nohup ./4-load-testing/archive/queue_a40_check2.sh > /dev/null 2>&1 &   (~75 min; ~13 LLM calls)
cd "$(dirname "$0")/../.." || exit 1
TAG=a40-check2-$(date +%Y-%m-%d)
LOG=4-load-testing/archive/${TAG}.log
PY=.venv/bin/python3
log(){ echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG"; }
on_ac(){ pmset -g batt | head -1 | grep -q "AC Power"; }
wait_ac(){ on_ac && return; log "on battery: waiting for AC power"; until on_ac; do sleep 60; done; log "AC power back"; }
ready(){ wait_ac; until $PY 4-load-testing/llm_ready.py >> "$LOG" 2>&1; do log "LLM not ready: again in 5 min"; sleep 300; done; }
run(){ log "start $3 $1 ($2, memory $4)"
  env SCENARIO=$1 LABEL=$3 AIOPS_MEMORY=$4 ./4-load-testing/run_experiment.sh $2 "$TAG" >> "$LOG.runs" 2>&1
  log "end   $3 $1 (exit $?; $(ls -dt 4-load-testing/eval_* | head -1))"; }
caffeinate -dimsu -w $$ &
log "queue_a40_check2 ($TAG): waiting for queue_a40_check.sh to end"
while pgrep -f queue_a40_check.sh >/dev/null; do sleep 30; done
sleep 180
log "git HEAD $(git rev-parse --short HEAD), uncommitted $(git status --porcelain | wc -l | tr -d ' '); calls since the daily reset: $($PY 4-load-testing/llm_ready.py --calls-today)"
ready; run mixshift svmhpa llm-v16-a40 off; sleep 180
wait_ac; run mixshift hpa hpa off
log "queue done; calls since the daily reset: $($PY 4-load-testing/llm_ready.py --calls-today)"
