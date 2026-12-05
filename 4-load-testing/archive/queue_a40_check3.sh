#!/bin/bash
# A40 checks, part 3 (2026-12-03 04:05, design_decisions.md "Α40 §8"): stuck again, after the fix of 04:02 (the deployment line gives the template's restartedAt when no earlier revision is kept: in the stuck run of 03:38 the agent blamed the run's own reset restart and never acted)
# Waits for queue_a40_check.sh and queue_a40_check2.sh to end. Tag a40-check3-<date>:
#   1. stuck, svmhpa (llm-v16-a40, memory off)
# Usage (repo root): nohup ./4-load-testing/archive/queue_a40_check3.sh > /dev/null 2>&1 &   (~22 min; ~8 LLM calls)
cd "$(dirname "$0")/../.." || exit 1
TAG=a40-check3-$(date +%Y-%m-%d)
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
log "queue_a40_check3 ($TAG): waiting for queue_a40_check.sh and queue_a40_check2.sh to end"
while pgrep -f "queue_a40_check(2)?[.]sh" >/dev/null; do sleep 30; done
sleep 180
log "git HEAD $(git rev-parse --short HEAD), uncommitted $(git status --porcelain | wc -l | tr -d ' '); calls since the daily reset: $($PY 4-load-testing/llm_ready.py --calls-today)"
ready; run stuck svmhpa llm-v16-a40 off
log "queue done; calls since the daily reset: $($PY 4-load-testing/llm_ready.py --calls-today)"
