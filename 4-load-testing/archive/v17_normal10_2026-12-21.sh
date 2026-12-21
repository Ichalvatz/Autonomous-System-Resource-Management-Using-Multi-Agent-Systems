#!/bin/bash
# A51.5 (2026-12-21, the user: "run it live 10 times"): the 1-8-1 normal load, seed 6 (the check night's), 10 valid runs of
# v17 as it is, no HPA runs. How often does the agent restart a healthy service? The rule is in design_decisions.md A51.5.
# A run that touched battery does not count (the row keeps on_battery_s) and is run again, at most 13 runs in all.
# ~81 min per run. Stop: pkill -f v17_normal10; pkill -TERM -f run_experiment.sh; pkill -f "k6 run .*4-load-testing/k6/"
# The whole body is one { ... } block, so editing this file cannot break the running copy.
{
set -u
cd "$(dirname "$0")/../.."
TAG=v17-normal10-2026-12-21
WANT=10; MOST=13
LOG=4-load-testing/${TAG}.log
CSV=4-load-testing/results_nfr_baseline8_var.csv
PY=.venv/bin/python3
log(){ echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG"; }
on_ac(){ pmset -g batt | head -1 | grep -q "AC Power"; }
valid(){ $PY -c "
import csv
print(sum(r['notes'] == '$TAG' and 'INVALID' not in r['label'] and float(r['on_battery_s'] or 0) == 0 for r in csv.DictReader(open('$CSV'))))"; }

pgrep -f "run_experiment.sh" >/dev/null && { echo "another experiment is running"; exit 1; }
caffeinate -dimsu -w $$ &
log "$TAG: $WANT valid runs of baseline8_var_s6 with svmhpa; git HEAD $(git rev-parse --short HEAD), uncommitted files: $(git status --porcelain | wc -l | tr -d ' ')"
log "backend image $(kubectl get pods -l app=aiops-backend -o jsonpath='{.items[0].status.containerStatuses[0].imageID}')"
shasum -a 256 3-ai-agent/*.py 3-ai-agent/svm_scaledobject.yaml 5-ml-training/data_study/candidates/p025_8pods/* \
  5-ml-training/capacity_table_8pods.json 2-target-app/backend-deployment.yaml 4-load-testing/run_experiment.sh \
  4-load-testing/k6/lib/mix.js 4-load-testing/k6/baseline8_var_s6.js >> "$LOG"
for n in $(seq 1 $MOST); do
  [ "$(valid)" -ge $WANT ] && break
  on_ac || log "on battery: waiting for AC power"
  until on_ac; do sleep 30; done
  for t in $(seq 1 10); do            # the primary model, up to ~20 min; then the fallback answers for it
    $PY 4-load-testing/llm_ready.py >> "$LOG" 2>&1 && break
    [ "$t" = 10 ] && log "primary model unavailable for ~20 min: starting anyway, the fallback model answers" || sleep 120
  done
  log "start run $n"
  SCENARIO=baseline8_var_s6 ./4-load-testing/run_experiment.sh svmhpa "$TAG" >> "$LOG.runs" 2>&1
  log "end   run $n (exit $?), valid so far: $(valid)/$WANT"
  sleep 180                           # host idle between runs
done
log "queue done: $(valid)/$WANT valid runs"
exit
}
