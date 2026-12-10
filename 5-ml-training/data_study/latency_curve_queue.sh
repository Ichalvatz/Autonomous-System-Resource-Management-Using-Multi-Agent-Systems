#!/bin/bash
# A44 (2026-12-10): the latency-load curve, 3 repetitions back to back (~8 h), then the report after each one.
# No LLM; the detector must be off. Every repetition waits for AC power; the power source is logged every 30 s.
#   nohup 5-ml-training/data_study/latency_curve_queue.sh > 5-ml-training/data_study/latency_curve/queue.log 2>&1 &
cd "$(dirname "$0")/../.." || exit 1
DIR=5-ml-training/data_study/latency_curve
mkdir -p "$DIR"
log(){ echo "$(date '+%F %T') $*"; }
on_ac(){ pmset -g batt | head -1 | grep -q "AC Power"; }
caffeinate -dimsu -w $$ &
( while kill -0 $$ 2>/dev/null; do
    echo "$(date '+%F %H:%M:%S') $(on_ac && echo AC || echo BATTERY)"; sleep 30
  done ) >> "$DIR/power.log" 2>/dev/null &
for n in ${RUNS:-1 2 3}; do
  if ! on_ac; then log "on battery: waiting for AC power"; until on_ac; do sleep 60; done; log "AC power back"; fi
  log "repetition $n: start"
  .venv/bin/python3 5-ml-training/data_study/latency_curve.py --run "$n" > "$DIR/run$n.out" 2>&1
  log "repetition $n: exit $? ($(grep -c BATTERY "$DIR/power.log") battery samples so far)"
  .venv/bin/python3 5-ml-training/data_study/latency_curve.py --report > /dev/null 2>&1
done
log "done"
