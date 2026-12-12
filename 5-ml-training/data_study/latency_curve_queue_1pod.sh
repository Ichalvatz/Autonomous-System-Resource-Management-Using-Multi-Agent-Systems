#!/bin/bash
# A44, second rule (2026-12-12): 4 more ladders of 1 pod (repetitions 4-7), back to back (~40 min each), then the rule
# on every ladder. No LLM; the detector must be off. Every step waits for AC power; the source is logged every 30 s.
#   nohup 5-ml-training/data_study/latency_curve_queue_1pod.sh > 5-ml-training/data_study/latency_curve/queue_1pod.log 2>&1 &
cd "$(dirname "$0")/../.." || exit 1
DIR=5-ml-training/data_study/latency_curve
log(){ echo "$(date '+%F %T') $*"; }
on_ac(){ pmset -g batt | head -1 | grep -q "AC Power"; }
caffeinate -dimsu -w $$ &
( while kill -0 $$ 2>/dev/null; do
    echo "$(date '+%F %H:%M:%S') $(on_ac && echo AC || echo BATTERY)"; sleep 30
  done ) >> "$DIR/power.log" 2>/dev/null &
for n in ${RUNS:-4 5 6 7}; do
  if ! on_ac; then log "on battery: waiting for AC power"; until on_ac; do sleep 60; done; log "AC power back"; fi
  log "repetition $n (1 pod): start"
  .venv/bin/python3 5-ml-training/data_study/latency_curve.py --run "$n" --pods 1 > "$DIR/run$n.out" 2>&1
  log "repetition $n: exit $? ($(grep -c BATTERY "$DIR/power.log") battery samples so far)"
done
.venv/bin/python3 5-ml-training/data_study/latency_curve_p_rule.py > "$DIR/p_rule.out" 2>&1
log "rule: exit $?"
log "done"
