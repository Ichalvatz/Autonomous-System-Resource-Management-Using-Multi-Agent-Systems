#!/bin/bash
# The rest of the 4-hour session of 29/11 after A39.2 (archive/v16-session-2026-11-29.md). Replaces the last two runs
# of queue_v16_extra.sh, which was stopped at 14:59 while its first run (normal load + cpuhog at 6:00, label
# llm-v16-check-hog) went on by itself. In the same tag v16-check-2026-11-29:
#   1. waits for that run to end;
#   2. svmhpa on the normal load with cpuhog at 6:00, with A39.1 (AIOPS_CAPACITY_STREAK=1) and A39.2 (in the code since
#      15:00), memory on (label llm-v16-check-hog-fix): the hog step tests A39.2 against the 14:46 run, the later steps
#      (2->3 ... 2->1) test A39.1 against the 13:10 run;
#   3. one more svmhpa stuck run, memory off (label llm-v16-check), so that stuck has n = 2.
# Usage (repo root): nohup ./4-load-testing/archive/queue_v16_extra2.sh > /dev/null 2>&1 &
#   (~1 h 20 min after the running one ends; LLM calls: 3 per llm_ready + ~4-8 per fault)
cd "$(dirname "$0")/../.." || exit 1
TAG=v16-check-2026-11-29
LOG=4-load-testing/archive/${TAG}.log
PY=.venv/bin/python3
log(){ echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG"; }
on_ac(){ pmset -g batt | head -1 | grep -q "AC Power"; }
wait_ac(){ on_ac && return; log "on battery: waiting for AC power"; until on_ac; do sleep 60; done; log "AC power back"; }
ready(){ wait_ac; until $PY 4-load-testing/llm_ready.py >> "$LOG" 2>&1; do log "LLM not ready: again in 5 min"; sleep 300; done; }
caffeinate -dimsu -w $$ &
while pgrep -f "run_experiment.sh" > /dev/null; do sleep 10; done
log "end   llm-v16-check-hog ($(ls -dt 4-load-testing/eval_* | head -1); its queue_v16_extra.sh was stopped at 14:59)"
log "queue_v16_extra2: git HEAD $(git rev-parse --short HEAD), uncommitted $(git status --porcelain | wc -l | tr -d ' '); calls since the daily reset: $($PY 4-load-testing/llm_ready.py --calls-today)"
sleep 180

# 2. normal load + cpuhog at 6:00, A39.1 + A39.2
ready
log "start llm-v16-check-hog-fix baseline + cpuhog at 6:00 (AIOPS_CAPACITY_STREAK=1, A39.2, memory on)"
env SCENARIO=baseline LABEL=llm-v16-check-hog-fix AIOPS_CAPACITY_STREAK=1 AIOPS_MEMORY=on \
  ./4-load-testing/run_experiment.sh svmhpa "$TAG" >> "$LOG.runs" 2>&1 &
pid=$!
sleep 30
out=$(ls -dt 4-load-testing/eval_svmhpa_* | head -1)
until grep -q "k6 baseline.js started" "$out/experiment.log" 2>/dev/null || ! kill -0 $pid 2>/dev/null; do sleep 2; done
sleep 360
date "+%Y-%m-%d %H:%M:%S" > "$out/fault_at.txt"
./4-load-testing/inject.sh cpuhog >> "$out/experiment.log" 2>&1
log "cpuhog injected into $out"
wait $pid
log "end   llm-v16-check-hog-fix (exit $?; $out)"
sleep 180

# 3. svmhpa stuck, a second run
ready
log "start llm-v16-check stuck (memory off)"
env SCENARIO=stuck LABEL=llm-v16-check AIOPS_MEMORY=off ./4-load-testing/run_experiment.sh svmhpa "$TAG" \
  >> "$LOG.runs" 2>&1
log "end   llm-v16-check stuck (exit $?; $(ls -dt 4-load-testing/eval_* | head -1))"
log "queue_v16_extra2 done; calls since the daily reset: $($PY 4-load-testing/llm_ready.py --calls-today)"
