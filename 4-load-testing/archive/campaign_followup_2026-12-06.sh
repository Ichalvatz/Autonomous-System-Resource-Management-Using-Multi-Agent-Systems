#!/bin/bash
# One-off (2026-12-06 ~13:40): repeats, after campaign-v16-2026-12-05 ended (12:54), the one run that design_decisions.md
# A40 §15 marks INVALID (the test machine stalled: eval_svmhpa_20261206_1200, normal load, agent; relabelled
# llm-v16-INVALID). The rule was applied to all 32 runs of both methods; no HPA run matches, so only the agent run is
# repeated. Same TAG and protocol as full_campaign.sh (AC power, llm_ready 3/3 first, memory on for normal load), then
# both reports with AGENT_LABEL=llm-v16 (full_campaign.sh does not pass it). The memory keeps what the campaign saved,
# the invalid run's 1 incident included (as the follow-ups of 23/10, 26/10, 8/11 and 26/11).
# LLM calls: ~0-12 (rounds 1-3 of the normal load had 0 wakes) + llm_ready 3.
# Run from the repo root:  nohup ./4-load-testing/archive/campaign_followup_2026-12-06.sh > /dev/null 2>&1 &
{
cd "$(dirname "$0")/../.." || exit 1
TAG=campaign-v16-2026-12-05
LOG=4-load-testing/${TAG}.log
PY=.venv/bin/python3
log(){ echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG"; }
on_ac(){ pmset -g batt | head -1 | grep -q "AC Power"; }
caffeinate -dimsu -w $$ &
log "follow-up (A40 §15): 1 x baseline svmhpa, the repeat of eval_svmhpa_20261206_1200 (llm-v16-INVALID, machine stall)"
until on_ac; do log "on battery: waiting for AC power (follow-up)"; sleep 60; done
tries=0
until $PY 4-load-testing/llm_ready.py >> "$LOG" 2>&1; do
  tries=$((tries + 1)); [ $tries -ge 96 ] && { log "follow-up: the primary model unavailable for 8 h: giving up"; exit 1; }
  sleep 300
done
log "start baseline svmhpa (memory on) (follow-up)"
env SCENARIO=baseline AIOPS_MEMORY=on ./4-load-testing/run_experiment.sh svmhpa "$TAG" >> "$LOG.runs" 2>&1
log "end   baseline svmhpa (follow-up, exit $?)"
AGENT_LABEL=llm-v16 $PY 4-load-testing/compare_results.py "$TAG" > 4-load-testing/compare_results_latest.log 2>&1 \
  && log "comparison_nfr.md and timelines regenerated" || log "compare_results.py failed"
AGENT_LABEL=llm-v16 $PY 4-load-testing/campaign_report.py "$TAG" > "4-load-testing/${TAG}.md" 2>> "$LOG" \
  && log "report: 4-load-testing/${TAG}.md"
log "follow-up done"
exit
}
