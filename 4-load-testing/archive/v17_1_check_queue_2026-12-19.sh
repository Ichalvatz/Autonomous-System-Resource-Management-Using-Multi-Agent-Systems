#!/bin/bash
# One-off (2026-12-19): a list of live runs with the protocol of full_campaign.sh (AC power before every run, llm_ready
# 3/3 before an agent run, 180 s idle between runs), under the check night's TAG, so the agent v17.1 (A51, label
# llm-v17.1) is compared with the HPA runs of v17-check-2026-12-18. A run that touched battery power is relabelled
# *-INVALID, gets an INVALID.txt and is repeated once at the end.
# (A51: v17.1 was not adopted, so it runs with AGENT_LABEL=llm-v17, the two agent runs the check night still lacked.)
#   nohup ./4-load-testing/archive/v17_1_check_queue_2026-12-19.sh <PID to wait for, or 0> scenario:method ... > /dev/null 2>&1 &
{
cd "$(dirname "$0")/../.." || exit 1
WAIT_PID=$1; shift
TAG=v17-check-2026-12-18
export AGENT_LABEL=${AGENT_LABEL:-llm-v17.1}
LOG=4-load-testing/${TAG}.log
PY=.venv/bin/python3
log(){ echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG"; }
on_ac(){ pmset -g batt | head -1 | grep -q "AC Power"; }
caffeinate -dimsu -w $$ &
if [ "$WAIT_PID" != 0 ]; then
  while kill -0 "$WAIT_PID" 2>/dev/null; do sleep 10; done
  sleep 180
fi
log "queue $AGENT_LABEL, git HEAD $(git rev-parse --short HEAD): $*"
shasum -a 256 3-ai-agent/agent.py 3-ai-agent/agent_tools.py 3-ai-agent/anomaly_detector.py 3-ai-agent/health_model.py \
  3-ai-agent/nfr_metrics.py 3-ai-agent/variants.py 3-ai-agent/pod_count.py 4-load-testing/run_experiment.sh >> "$LOG"
ITEMS=("$@"); FIRST=${#ITEMS[@]}; i=0
while [ $i -lt ${#ITEMS[@]} ]; do
  scenario=${ITEMS[$i]%%:*} method=${ITEMS[$i]#*:}
  [ $i -gt 0 ] && sleep 180
  on_ac || { log "on battery: waiting for AC power (queue)"; until on_ac; do sleep 60; done; log "AC power back (queue)"; }
  label=hpa
  if [ "$method" = svmhpa ]; then
    label=$AGENT_LABEL; tries=0
    until $PY 4-load-testing/llm_ready.py >> "$LOG" 2>&1; do
      tries=$((tries + 1)); [ $tries -ge 24 ] && break; sleep 300
    done
    [ $tries -ge 24 ] && { log "queue: the primary model unavailable for 2 h: $scenario not run"; i=$((i + 1)); continue; }
  fi
  log "start $scenario $method (queue)"
  env SCENARIO="$scenario" LABEL="$label" ./4-load-testing/run_experiment.sh "$method" "$TAG" >> "$LOG.runs" 2>&1
  log "end   $scenario $method (queue, exit $?)"
  TOUCHED=$($PY - "$TAG" "$scenario" "$label" <<'PYEOF'
import csv, os, sys
from datetime import datetime
tag, scenario, label = sys.argv[1:]
path = f"4-load-testing/results_nfr_{'baseline8_var' if scenario.startswith('baseline8_var') else scenario}.csv"
with open(path, newline="") as f:
    rows = [r for r in csv.DictReader(f) if r["notes"] == tag and r["label"] == label]
last = rows[-1] if rows else None
if last and float(last["on_battery_s"] or 0) > 0:
    raw, old = open(path, "rb").read(), f"\n{label},{last['start']},".encode()
    if raw.count(old) != 1:
        sys.exit(f"{path}: {raw.count(old)} rows start with {old!r}")
    with open(path + ".tmp", "wb") as f:      # only the label changes; every other byte of the file stays
        f.write(raw.replace(old, f"\n{label}-INVALID,{last['start']},".encode()))
    os.replace(path + ".tmp", path)
    with open(os.path.join(last["run_dir"], "INVALID.txt"), "w") as f:
        f.write(f"Excluded from the results ({datetime.now():%Y-%m-%d %H:%M}): {last['on_battery_s']} s of this run on "
                f"battery (power.log). The protocol requires AC power for every run. Repeated by the queue "
                f"archive/v17_1_check_queue_2026-12-19.sh. Label in {path}: {label}-INVALID.\n")
    print("yes")
PYEOF
)
  if [ "$TOUCHED" = yes ]; then
    log "queue: $scenario $method touched battery: relabelled *-INVALID"
    [ $i -lt $FIRST ] && ITEMS+=("$scenario:$method")
  fi
  i=$((i + 1))
done
log "queue done"
exit
}
