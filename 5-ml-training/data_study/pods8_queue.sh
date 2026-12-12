#!/bin/bash
# Topic 8 (12/12, the user: "run it now, collect the data, we talk tomorrow"; design_decisions.md A46): the measurements
# for 6, 7 and 8 pods, so that the system can go up to 8 pods. No LLM, no fault, no autoscaler; the detector must be off.
#   1. capacity, 3 runs as for 1-5 (capacity_discovery.py, warm start: run 1 from 22/11, runs 2-3 from run 1)  ~2.5 h
#   2. the slow ladders of A44, 3 repetitions (latency_curve.py, C̄ = the mean slo_limit of stage 1)          ~5.5 h
#   3. healthy data, 3 collections as in A37 (collect_healthy_data.py, a superset of every overlap candidate)   ~3.2 h
# Every stage waits for AC power; the power source is logged every 30 s. The files of 1-5 pods are not touched.
#   nohup 5-ml-training/data_study/pods8_queue.sh > 5-ml-training/data_study/pods8_queue.log 2>&1 &
cd "$(dirname "$0")/../.." || exit 1
ML=5-ml-training
DIR=$ML/data_study
PY=.venv/bin/python3
log(){ echo "$(date '+%F %T') $*"; }
on_ac(){ pmset -g batt | head -1 | grep -q "AC Power"; }
wait_ac(){ if ! on_ac; then log "on battery: waiting for AC power"; until on_ac; do sleep 60; done; log "AC back"; sleep 60; fi; }
caffeinate -dimsu -w $$ &
( while kill -0 $$ 2>/dev/null; do
    echo "$(date '+%F %H:%M:%S') $(on_ac && echo AC || echo BATTERY)"; sleep 30
  done ) >> "$DIR/pods8_power.log" 2>/dev/null &
log "start; git $(git rev-parse --short HEAD)"
shasum -a 256 $ML/capacity_discovery.py $DIR/latency_curve.py $ML/collect_healthy_data.py $DIR/pods8_tables.py \
  $ML/k6_driver.py 4-load-testing/k6/constant_rate.js 4-load-testing/k6/ramp_rate.js 4-load-testing/k6/lib/mix.js

log "stage 1: capacity, 6-8 pods"
[ -f $ML/capacity_runs/p678_seed.json ] || $PY $DIR/pods8_tables.py seed > /dev/null
for n in 1 2 3; do
  wait_ac
  warm=$ML/capacity_runs/p678_seed.json; [ "$n" != 1 ] && warm=$ML/capacity_runs/p678_run1.json
  log "capacity run $n (warm start $warm)"
  $PY $ML/capacity_discovery.py --run "$n" --pods 6,7,8 --stem "p678_run$n" --warm-start "$warm" \
    > "$ML/capacity_runs/p678_run$n.out" 2>&1
  log "capacity run $n: exit $?; $(grep -- '-->' "$ML/capacity_runs/p678_run$n.out" | tr '\n' ' ')"
done
$PY $DIR/pods8_tables.py mean > "$DIR/pods8_bands.env" 2> "$DIR/pods8_mean.out" || { log "mean failed"; exit 1; }
source "$DIR/pods8_bands.env"
log "means: $(tr '\n' ' ' < "$DIR/pods8_bands.env")"

log "stage 2: slow ladders, 6-8 pods"
for n in 1 2 3; do
  wait_ac
  log "ladder repetition $n"
  $PY $DIR/latency_curve.py --run "$n" --pods 6,7,8 --cap-file $ML/capacity_runs/p678_mean.json --stem "p678_run$n" \
    > "$DIR/latency_curve/p678_run$n.out" 2>&1
  log "ladder repetition $n: exit $?"
done

log "stage 3: healthy data, 6-8 pods (starts $STARTS, tops $TOPS)"
for n in 1 2 3; do
  wait_ac
  log "collection $n"
  $PY $ML/collect_healthy_data.py --run "$n" --pods 6,7,8 --table $ML/capacity_runs/p678_mean.json \
    --stem "healthy_p678_run$n" --starts "$STARTS" --tops "$TOPS" > "$DIR/collect_p678_run$n.out" 2>&1
  log "collection $n: exit $? ($(grep -c BATTERY "$DIR/pods8_power.log") battery samples so far)"
done
log "done"
