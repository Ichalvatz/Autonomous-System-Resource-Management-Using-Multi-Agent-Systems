#!/bin/bash
# A45 (2026-12-12): history_eval.py --run once the A44 measurement (latency_curve_queue_extra.sh) has ended, so the LLM
# runs do not load the machine during it; then the report. GEMINI_API_KEY read from the root .env as run_experiment.sh reads it.
cd "$(dirname "$0")/.." || exit 1
LOG=4-load-testing/history_eval_queue.log
log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" >> "$LOG"; }
log "waiting for latency_curve_queue_extra.sh to end"
while pgrep -f latency_curve_queue_extra.sh > /dev/null; do sleep 30; done
GEMINI_API_KEY=$(grep '^GEMINI_API_KEY=' .env | head -1 | cut -d= -f2- | tr -d "\"'"); export GEMINI_API_KEY
log "history_eval --run: start"
.venv/bin/python3 -u 4-load-testing/history_eval.py --run >> 4-load-testing/history_eval_run.out 2>&1
log "history_eval --run: exit $?"
.venv/bin/python3 4-load-testing/history_eval.py --report > 4-load-testing/history_eval.md 2>> "$LOG"
log "report: exit $? (4-load-testing/history_eval.md)"
