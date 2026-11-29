#!/bin/bash
# v16 checks (A39, 2026-11-29): one run per scenario with the svmhpa strategy, label llm-v16-check, tag
# v16-check-2026-11-29. The user had other files open on the laptop ("μην σε νοιάζει αν είναι πολύ λάθος τα
# αποτελέσματα"), so these check the mechanism only (the HPA applies every request, no flapping, the faults wake the
# agent, no LLM call on the normal load); the campaign runs later on a clean laptop. Then smoke_gate.py.
# Usage (repo root): ./4-load-testing/archive/queue_v16_check.sh   (~1 h 50 min, ~8-10 LLM calls)
{
cd "$(dirname "$0")/../.."
TAG=v16-check-2026-11-29
LOG=4-load-testing/archive/${TAG}.log
log(){ echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG"; }
on_ac(){ pmset -g batt | head -1 | grep -q "AC Power"; }
log "queue $TAG: git HEAD $(git rev-parse --short HEAD), uncommitted $(git status --porcelain | wc -l | tr -d ' ')"
for scenario in baseline stuck cpuhog; do
  until on_ac; do log "on battery: waiting"; sleep 60; done
  memory=on; [ "$scenario" != baseline ] && memory=off
  log "start $scenario (memory $memory)"
  env SCENARIO=$scenario AIOPS_MEMORY=$memory LABEL=llm-v16-check ./4-load-testing/run_experiment.sh svmhpa "$TAG" \
    >> "$LOG.runs" 2>&1
  log "end $scenario (exit $?)"
  [ "$scenario" != cpuhog ] && sleep 180
done
AGENT_LABEL=llm-v16-check .venv/bin/python3 4-load-testing/smoke_gate.py "$TAG" | tee -a "$LOG"
log "queue done"
exit
}
