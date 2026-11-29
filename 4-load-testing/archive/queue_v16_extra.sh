#!/bin/bash
# The rest of the 4-hour session of 29/11 (the user: "4 ώρες, θέλω κάτι να γίνεται πάντα, πλήρη αυτονομία"), after
# queue_v16_check.sh, in the same tag v16-check-2026-11-29 (log archive/v16-session-2026-11-29.md):
#   1. svmhpa on the normal load with cpuhog at 6:00 of k6, memory on (label llm-v16-check-hog). This is A38's failure
#      case: v15 scaled 1->2 first (category A won over "load inside the band") and restarted only after the UNSTABLE.
#      In v16 a reading inside the band goes to the agent, which has no scale tool, so the restart should come first.
#   2. svmhpa on the normal load with AIOPS_CAPACITY_STREAK=1 (A39.1, label llm-v16-check-streak1): the capacity request
#      at the first reading with the load outside the band instead of the third. (Until 13:45 this slot held the CPU
#      HPA on the normal load; A39.1 matters more before the campaign, and the HPA has 5 runs on 750m pods.)
#   3. one more svmhpa stuck run, memory off (label llm-v16-check), so that stuck has n = 2.
# Usage (repo root): nohup ./4-load-testing/archive/queue_v16_extra.sh > /dev/null 2>&1 &
#   (~2 h 20 min; LLM calls: 3 per llm_ready + ~4-8 per fault)
cd "$(dirname "$0")/../.." || exit 1
TAG=v16-check-2026-11-29
LOG=4-load-testing/archive/${TAG}.log
PY=.venv/bin/python3
log(){ echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG"; }
on_ac(){ pmset -g batt | head -1 | grep -q "AC Power"; }
wait_ac(){ on_ac && return; log "on battery: waiting for AC power"; until on_ac; do sleep 60; done; log "AC power back"; }
ready(){ wait_ac; until $PY 4-load-testing/llm_ready.py >> "$LOG" 2>&1; do log "LLM not ready: again in 5 min"; sleep 300; done; }
caffeinate -dimsu -w $$ &
while pgrep -f "queue_v16_check.sh" > /dev/null; do sleep 10; done
log "queue_v16_extra: git HEAD $(git rev-parse --short HEAD), uncommitted $(git status --porcelain | wc -l | tr -d ' '); calls since the daily reset: $($PY 4-load-testing/llm_ready.py --calls-today)"
sleep 120

# 1. normal load + cpuhog at 6:00 of k6
ready
log "start llm-v16-check-hog baseline + cpuhog at 6:00 (memory on)"
env SCENARIO=baseline LABEL=llm-v16-check-hog AIOPS_MEMORY=on ./4-load-testing/run_experiment.sh svmhpa "$TAG" \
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
log "end   llm-v16-check-hog (exit $?; $out)"
sleep 180

# 2. svmhpa on the normal load, the capacity request at the first reading outside the band (A39.1)
wait_ac
log "start llm-v16-check-streak1 baseline (AIOPS_CAPACITY_STREAK=1, memory on)"
env SCENARIO=baseline LABEL=llm-v16-check-streak1 AIOPS_CAPACITY_STREAK=1 AIOPS_MEMORY=on \
  ./4-load-testing/run_experiment.sh svmhpa "$TAG" >> "$LOG.runs" 2>&1
log "end   llm-v16-check-streak1 baseline (exit $?; $(ls -dt 4-load-testing/eval_* | head -1))"
sleep 180

# 3. svmhpa stuck, a second run
ready
log "start llm-v16-check stuck (memory off)"
env SCENARIO=stuck LABEL=llm-v16-check AIOPS_MEMORY=off ./4-load-testing/run_experiment.sh svmhpa "$TAG" \
  >> "$LOG.runs" 2>&1
log "end   llm-v16-check stuck (exit $?; $(ls -dt 4-load-testing/eval_* | head -1))"
log "queue_v16_extra done; calls since the daily reset: $($PY 4-load-testing/llm_ready.py --calls-today)"
