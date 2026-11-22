#!/bin/bash
# v15's data pipeline in one go (2026-11-23, 750m pods, 1-5 pods), after the repeated capacity runs:
#   1. capacity_table.json = the mean of the three capacity runs (run 1: the pod-size study of 2026-11-22; runs 2-3:
#      capacity_discovery.py --run N --warm-start run1.json)
#   2. the k6 scenarios from it (make_profiles.py; then frozen for the measured runs)
#   3. the healthy data for 1-5 pods and the 1-pod low end (collect_healthy_data.py, ~1 h 50 min)
#   4. the health model (train_health_baseline.py: gamma by the pre-declared rule of A28 / A31)
#   5. the noise of a post-change comparison in the new model's units (measure_window_noise.py, from saved readings)
#   6. the healthy pod reference (lag, throttling, CPU per request) from the collection window (measure_healthy_lag.py)
#   7. the incident memory emptied (its embeddings live in the model's space)
# No LLM call. Detector OFF and no other traffic. Usage (repo root):  ./4-load-testing/v15_prepare.sh
# The whole body is one { ... } block, so editing this file while it runs cannot break the running copy.
{
set -euo pipefail
cd "$(dirname "$0")/.."
PY=.venv/bin/python3
ML=5-ml-training
LOG=$ML/v15_prepare.log
log(){ echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG"; }
caffeinate -dimsu -w $$ &

while pgrep -f "capacity_discovery.py --run" >/dev/null; do sleep 30; done
log "capacity runs done"
$PY $ML/capacity_discovery.py --combine $ML/capacity_runs/run1.json $ML/capacity_runs/run2.json \
  $ML/capacity_runs/run3.json >> "$LOG" 2>&1
log "capacity_table.json = mean of 3 runs"
$PY 4-load-testing/k6/make_profiles.py >> "$LOG" 2>&1
log "k6 scenarios regenerated"

log "healthy data: start"
$PY -u $ML/collect_healthy_data.py > $ML/runs/collect_v15.out 2>&1
START=$(grep -o "collection started [0-9]*" $ML/runs/collect_v15.out | awk '{print $3}')
END=$(grep -o "collection ended [0-9]*" $ML/runs/collect_v15.out | awk '{print $3}')
log "healthy data: done ($(grep -c "pod(s)" $ML/runs/collect_v15.out) lines), window $START -> $END"

$PY $ML/train_health_baseline.py > $ML/runs/train_v15.out 2>&1
log "trained: $(grep -i "chosen\|selected" $ML/runs/train_v15.out | head -3 | tr '\n' ' ')"
$PY $ML/measure_window_noise.py > $ML/runs/noise_v15.out 2>&1
log "window noise measured"
$PY $ML/measure_healthy_lag.py --window "$START" "$END" > $ML/runs/healthy_lag_v15.out 2>&1
log "healthy pod reference measured"
$PY reset_chroma.py >> "$LOG" 2>&1
log "incident memory emptied; pipeline done"
exit
}
