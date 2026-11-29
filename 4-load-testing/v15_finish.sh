#!/bin/bash
# Agent v15 (750m pods, 1-5 pods; 2026-11-23): its measured round(s), in one command.
# v15 is v14 (code, prompt, tools, model method, verification) on 750m pods with at most 5 pods, retrained on new
# capacity (the mean of 3 runs) and new healthy data. The night of 2026-11-23 had room for ONE round (NORMAL_RUNS=1,
# FAULT_RUNS=1: each scenario once per method, ~3.5 h; a full 4 + 4 campaign needs ~14 h with the 48-min normal load).
#   1. if today's requests so far (incident_log.csv) + the campaign's (~40 per round: 23 agent calls in the round of
#      2026-11-23 + 3 llm_ready per agent run + retries) > 480: wait for the daily reset (10:00 Greek time);
#   2. full_campaign.sh campaign-v15-<date> with NORMAL_RUNS / FAULT_RUNS (default 1 / 1), its reports at the end;
#   3. smoke_gate.py --first judges the agent's first run of each scenario (every action STABLE, no crash, the
#      faults recovered by a restart, no battery) and writes the verdict to <TAG>_first_round_gate.txt (the round of
#      2026-11-23: v15_first_round_gate.txt); a FAIL does not stop the campaign (it is the measurement), it is reported.
# The full campaign (2026-11-26):  NORMAL_RUNS=4 FAULT_RUNS=4 nohup ./4-load-testing/v15_finish.sh > /dev/null 2>&1 &
# Run from the repo root:  nohup ./4-load-testing/v15_finish.sh > /dev/null 2>&1 &     (log: 4-load-testing/v15_finish.log)
# Stop:  pkill -f v15_finish.sh; pkill -f full_campaign.sh; pkill -TERM -f run_experiment.sh
{
set -u
cd "$(dirname "$0")/.."
LOG=4-load-testing/v15_finish.log
PY=.venv/bin/python3
export NORMAL_RUNS=${NORMAL_RUNS:-1} FAULT_RUNS=${FAULT_RUNS:-1}
log(){ echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG"; }
caffeinate -dimsu -w $$ &

log "v15 finish: git HEAD $(git rev-parse --short HEAD); power: $(pmset -g batt | head -1); runs $NORMAL_RUNS + $FAULT_RUNS"
used=$($PY 4-load-testing/llm_ready.py --calls-today 2>/dev/null || echo 500)
rounds=$(( NORMAL_RUNS > FAULT_RUNS ? NORMAL_RUNS : FAULT_RUNS ))
need=$(( 40 * rounds ))
if [ $((used + need)) -gt 480 ]; then
  secs=$($PY 4-load-testing/llm_ready.py --seconds-to-reset)
  log "1. the agent used ~$used of today's 500 requests, the campaign needs ~$need: waiting $((secs / 60)) min for the daily reset"
  sleep "$secs"
else
  log "1. the agent used ~$used of today's 500 requests, the campaign needs ~$need: enough left"
fi

TAG="campaign-v15-$(date +%Y-%m-%d)"
log "2. $TAG (progress: 4-load-testing/$TAG.log)"
./4-load-testing/full_campaign.sh "$TAG"
GATE="4-load-testing/${TAG}_first_round_gate.txt"
AGENT_LABEL=llm-v15 $PY 4-load-testing/smoke_gate.py --first "$TAG" > "$GATE" 2>&1
log "3. gate (exit $?):"
cat "$GATE" >> "$LOG"
log "v15 finish done: 4-load-testing/$TAG.md, 4-load-testing/comparison_nfr.md"
exit
}
