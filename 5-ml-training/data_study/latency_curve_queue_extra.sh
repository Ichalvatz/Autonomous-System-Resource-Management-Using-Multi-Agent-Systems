#!/bin/bash
# A44, after the user's decision (2026-12-12): the user asked for one more test ("57.7 must have been random").
# Ladder 8 of 1 pod (~40 min), then a hold of 30 steps at the alarm threshold S(1) = 56.8 rps (~50 min), then the
# rule on ladders 1-8 (written to latency_curve_p_rule.reps-1-2-3-4-5-6-7-8.md; the 7-ladder md stays the record).
# No LLM; the detector must be off. Every step waits for AC power; the source is logged every 30 s.
#   nohup 5-ml-training/data_study/latency_curve_queue_extra.sh > 5-ml-training/data_study/latency_curve/queue_extra.log 2>&1 &
cd "$(dirname "$0")/../.." || exit 1
DIR=5-ml-training/data_study/latency_curve
log(){ echo "$(date '+%F %T') $*"; }
on_ac(){ pmset -g batt | head -1 | grep -q "AC Power"; }
wait_ac(){ if ! on_ac; then log "on battery: waiting for AC power"; until on_ac; do sleep 60; done; log "AC power back"; fi; }
caffeinate -dimsu -w $$ &
( while kill -0 $$ 2>/dev/null; do
    echo "$(date '+%F %H:%M:%S') $(on_ac && echo AC || echo BATTERY)"; sleep 30
  done ) >> "$DIR/power.log" 2>/dev/null &
wait_ac
log "repetition 8 (1 pod): start"
.venv/bin/python3 5-ml-training/data_study/latency_curve.py --run 8 --pods 1 > "$DIR/run8.out" 2>&1
log "repetition 8: exit $? ($(grep -c BATTERY "$DIR/power.log") battery samples so far)"
wait_ac
log "hold 1 (1 pod, 30 steps at 56.8 rps): start"
.venv/bin/python3 5-ml-training/data_study/latency_curve_hold.py --run 1 --rate 56.8 --steps 30 > "$DIR/hold1.out" 2>&1
log "hold 1: exit $? ($(grep -c BATTERY "$DIR/power.log") battery samples so far)"
.venv/bin/python3 5-ml-training/data_study/latency_curve_p_rule.py --reps 1,2,3,4,5,6,7,8 > "$DIR/p_rule_8.out" 2>&1
log "rule on ladders 1-8: exit $?"
log "done"
