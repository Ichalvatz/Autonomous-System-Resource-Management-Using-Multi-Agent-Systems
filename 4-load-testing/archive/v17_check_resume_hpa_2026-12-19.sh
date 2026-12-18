#!/bin/bash
# One-off (2026-12-19 01:15): the check night v17-check-2026-12-18, paused by the user at 00:17, resumes with the run that
# does not depend on the agent's version: the HPA on the normal load of seed 6. Same TAG and protocol as full_campaign.sh.
# 0 LLM calls.
#   nohup ./4-load-testing/archive/v17_check_resume_hpa_2026-12-19.sh > /dev/null 2>&1 &
{
cd "$(dirname "$0")/../.." || exit 1
TAG=v17-check-2026-12-18
LOG=4-load-testing/${TAG}.log
log(){ echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG"; }
caffeinate -dimsu -w $$ &
until pmset -g batt | head -1 | grep -q "AC Power"; do sleep 60; done
log "start baseline8_var_s6 hpa (resumed)"
env SCENARIO=baseline8_var_s6 ./4-load-testing/run_experiment.sh hpa "$TAG" >> "$LOG.runs" 2>&1
log "end   baseline8_var_s6 hpa (resumed, exit $?)"
exit
}
