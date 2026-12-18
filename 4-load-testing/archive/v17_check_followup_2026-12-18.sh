#!/bin/bash
# One-off (2026-12-18 21:40): after v17-check-2026-12-18 (full_campaign.sh, PID in $1) ends, repeats every run of the tag
# that touched battery power (on_battery_s > 0: the charger disconnected at 21:14 during eval_stuck_svmhpa_20261218_2058),
# with the same TAG and protocol (AC before every run, llm_ready 3/3 before an agent run, 180 s idle between runs). The
# touched run is relabelled *-INVALID in its results file and gets an INVALID.txt; its data stay. At most 2 passes. Then
# comparison_nfr.md, the report and the gate again.
# LLM calls: ~4-9 per repeated agent run + ~3 llm_ready.
#   nohup ./4-load-testing/archive/v17_check_followup_2026-12-18.sh <PID of full_campaign.sh> > /dev/null 2>&1 &
{
cd "$(dirname "$0")/../.." || exit 1
CAMPAIGN_PID=$1
TAG=v17-check-2026-12-18
export AGENT_LABEL=llm-v17
LOG=4-load-testing/${TAG}.log
PY=.venv/bin/python3
log(){ echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG"; }
on_ac(){ pmset -g batt | head -1 | grep -q "AC Power"; }
wait_for_ac(){
  on_ac && return
  log "on battery: waiting for AC power (follow-up)"
  until on_ac; do sleep 60; done
  log "AC power back (follow-up)"
}
caffeinate -dimsu -w $$ &
while kill -0 "$CAMPAIGN_PID" 2>/dev/null; do sleep 30; done
grep -q "\] campaign done" "$LOG" || { log "follow-up: the campaign did not finish; nothing repeated"; exit 1; }
for pass in 1 2; do
  TODO=$($PY - "$TAG" <<'PYEOF'
import csv, os, sys
from datetime import datetime
tag = sys.argv[1]
for scenario, prefix in (("stuck", "stuck"), ("cpuhog", "cpuhog"), ("mixshift20", "mixshift20"),
                         ("baseline8_var_s6", "baseline8_var")):
    path = f"4-load-testing/results_nfr_{prefix}.csv"
    if not os.path.exists(path):
        continue
    with open(path, newline="") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
    touched = [r for r in rows if r["notes"] == tag and not r["label"].endswith("-INVALID")
               and float(r["on_battery_s"] or 0) > 0]
    for r in touched:
        method = "hpa" if r["label"] == "hpa" else "svmhpa"
        r["label"] += "-INVALID"
        with open(os.path.join(r["run_dir"], "INVALID.txt"), "w") as f:
            f.write(f"Excluded from the results ({datetime.now():%Y-%m-%d %H:%M}): {r['on_battery_s']} s of this run on "
                    f"battery (power.log). The protocol requires AC power for every run. Repeated by "
                    f"archive/v17_check_followup_2026-12-18.sh. Label in {path}: {r['label']}.\n")
        print(f"{scenario}:{method}")
    if touched:      # only the label (the first column) changes; every other byte of the file stays
        raw = open(path, "rb").read()
        for r in touched:
            old = f"\n{r['label'][:-len('-INVALID')]},{r['start']},".encode()
            if raw.count(old) != 1:
                sys.exit(f"{path}: {raw.count(old)} rows start with {old!r}")
            raw = raw.replace(old, f"\n{r['label']},{r['start']},".encode())
        with open(path + ".tmp", "wb") as f:
            f.write(raw)
        os.replace(path + ".tmp", path)
PYEOF
)
  [ -z "$TODO" ] && { log "follow-up: no run on battery left (pass $pass)"; break; }
  log "follow-up, pass $pass: $(echo $TODO)"
  for item in $TODO; do
    sleep 180
    scenario=${item%%:*} method=${item#*:}
    wait_for_ac
    if [ "$method" = svmhpa ]; then
      tries=0
      until $PY 4-load-testing/llm_ready.py >> "$LOG" 2>&1; do
        tries=$((tries + 1)); [ $tries -ge 48 ] && break; sleep 300
      done
      [ $tries -ge 48 ] && { log "follow-up: the primary model unavailable for 4 h: $item not repeated"; continue; }
    fi
    log "start $scenario $method (follow-up)"
    env SCENARIO="$scenario" ./4-load-testing/run_experiment.sh "$method" "$TAG" >> "$LOG.runs" 2>&1
    log "end   $scenario $method (follow-up, exit $?)"
  done
done
$PY 4-load-testing/compare_results.py "$TAG" > 4-load-testing/compare_results_latest.log 2>&1 \
  && log "comparison_nfr.md and timelines regenerated" || log "compare_results.py failed"
$PY 4-load-testing/campaign_report.py "$TAG" > "4-load-testing/${TAG}.md" 2>> "$LOG" && log "report: 4-load-testing/${TAG}.md"
$PY 4-load-testing/smoke_gate.py "$TAG" > "4-load-testing/${TAG}_gate.txt" 2>&1
log "gate (exit $?): 4-load-testing/${TAG}_gate.txt"
log "follow-up done"
exit
}
