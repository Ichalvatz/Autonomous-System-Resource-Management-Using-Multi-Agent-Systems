#!/bin/bash
# The training-data study (A37, 2026-11-27): three collections of healthy data back to back, each a superset of every
# candidate band (start = the lowest candidate bottom, top = the safe rate at p95 0.3325 s, i.e. 5% below the NFR,
# from capacity_levels.py), at the default ramp speed. No LLM, no fault; the detector must be off.
# Every collection waits for AC power; the power source is logged every 30 s (power.log), as in run_experiment.sh.
#   nohup 5-ml-training/data_study/collect_3x.sh > 5-ml-training/data_study/collect_3x.log 2>&1 &
cd "$(dirname "$0")/../.." || exit 1
DIR=5-ml-training/data_study
STARTS=1,29.4,81.3,121.5,162.7
TOPS=63.7,133.7,192.4,247.4,289.9
log(){ echo "$(date '+%F %T') $*"; }
on_ac(){ pmset -g batt | head -1 | grep -q "AC Power"; }
caffeinate -dimsu -w $$ &
( while kill -0 $$ 2>/dev/null; do
    echo "$(date '+%F %H:%M:%S') $(on_ac && echo AC || echo BATTERY)"; sleep 30
  done ) >> "$DIR/power.log" 2>/dev/null &
for n in ${RUNS:-1 2 3}; do
  if ! on_ac; then log "on battery: waiting for AC power"; until on_ac; do sleep 60; done; log "AC power back"; fi
  log "collection $n: start"
  .venv/bin/python3 5-ml-training/collect_healthy_data.py --run "$n" --starts "$STARTS" --tops "$TOPS" \
    > "$DIR/collect_run$n.out" 2>&1
  log "collection $n: exit $? ($(grep -c BATTERY "$DIR/power.log") battery samples so far)"
done
log "done"
