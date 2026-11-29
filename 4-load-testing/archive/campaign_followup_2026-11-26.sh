#!/bin/bash
# One-off (2026-11-27 01:38): repeats, after campaign-v15-2026-11-26 ended (01:36), the 4 normal-load runs that touched
# battery power (the charger dropped 6 times while the battery was at 100%; each run's INVALID.txt has the times), with
# the same TAG and protocol (AC power before every run, llm_ready 3/3 before an agent run, memory on, 180 s idle between
# runs), agent and HPA alternating as full_campaign.sh does, then regenerates comparison_nfr.md, the report and the gate:
#   eval_hpa_20261126_1433 (hpa-INVALID)   eval_llm_20261126_1527 (llm-v15-INVALID)
#   eval_llm_20261126_1842 (llm-v15-INVALID, also a host slowdown from 18:55)   eval_hpa_20261126_2141 (hpa-INVALID)
# As archive/campaign_followup_2026-11-08.sh did for campaign-v14-2026-11-08. The memory holds the incidents of the whole
# campaign, the excluded runs included (as in the follow-ups of 23/10, 26/10 and 8/11).
# LLM calls: 2 agent normal-load runs x ~16-30 + llm_ready ~3 each (131 used since the 10:00 reset of 26/11).
# Run from the repo root:  nohup ./4-load-testing/archive/campaign_followup_2026-11-26.sh > /dev/null 2>&1 &
{
cd "$(dirname "$0")/../.." || exit 1
TAG=campaign-v15-2026-11-26
LOG=4-load-testing/${TAG}.log
PY=.venv/bin/python3
MAX_WAIT_H=${MAX_WAIT_H:-8}
log(){ echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG"; }
on_ac(){ pmset -g batt | head -1 | grep -q "AC Power"; }
wait_for_ac(){
  on_ac && return
  log "on battery: waiting for AC power (follow-up)"
  until on_ac; do sleep 60; done
  log "AC power back (follow-up)"
}
run(){  # run <method>
  local method=$1
  wait_for_ac
  if [ "$method" = llm ]; then
    log "start baseline llm (memory on) (follow-up)"
    env SCENARIO=baseline AIOPS_MEMORY=on ./4-load-testing/run_experiment.sh llm "$TAG" >> "$LOG.runs" 2>&1
  else
    log "start baseline hpa (follow-up)"
    env SCENARIO=baseline ./4-load-testing/run_experiment.sh hpa "$TAG" >> "$LOG.runs" 2>&1
  fi
  log "end   baseline $method (follow-up, exit $?)"
  sleep 180
}
caffeinate -dimsu -w $$ &
log "follow-up: 2 x baseline llm + 2 x baseline hpa (repeats of the 4 battery-touched runs)"

agent=2 hpa=2 prefer=llm waited=0
while [ $agent -gt 0 ] || [ $hpa -gt 0 ]; do
  if [ $agent -gt 0 ] && { [ $prefer = llm ] || [ $hpa -eq 0 ]; } && $PY 4-load-testing/llm_ready.py >> "$LOG" 2>&1; then
    run llm; agent=$((agent - 1)); prefer=hpa; waited=0
  elif [ $hpa -gt 0 ]; then
    run hpa; hpa=$((hpa - 1)); prefer=llm
  else
    [ $waited -ge $((MAX_WAIT_H * 12)) ] && { log "follow-up: the primary model unavailable for ${MAX_WAIT_H} h: giving up"; break; }
    log "follow-up: only agent runs left and the primary model is unavailable: checking again in 5 min"
    sleep 300; waited=$((waited + 1))
  fi
done

$PY 4-load-testing/compare_results.py "$TAG" > 4-load-testing/compare_results_latest.log 2>&1 \
  && log "comparison_nfr.md and timelines regenerated" || log "compare_results.py failed"
$PY 4-load-testing/campaign_report.py "$TAG" > "4-load-testing/${TAG}.md" 2>> "$LOG" && log "report: 4-load-testing/${TAG}.md"
AGENT_LABEL=llm-v15 $PY 4-load-testing/smoke_gate.py --first "$TAG" > "4-load-testing/${TAG}_first_round_gate.txt" 2>&1
log "gate (exit $?): 4-load-testing/${TAG}_first_round_gate.txt"
log "follow-up done"
exit
}
