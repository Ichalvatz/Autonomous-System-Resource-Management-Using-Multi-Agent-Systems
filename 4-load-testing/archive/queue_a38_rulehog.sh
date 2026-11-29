#!/bin/bash
# A38 4.3 declared two live runs for the rule before the LLM: the normal load, and the normal load with cpuhog at 6:00
# ("scale and then restart", where the rule makes the wrong scale and the LLM comes after the UNSTABLE). The queue of
# 2026-11-27 (queue_a37_a38.sh, started 14:39) has only the first; this waits until that queue is done and then runs
# its stage `rulehog`, in the same log.
#   nohup ./4-load-testing/archive/queue_a38_rulehog.sh > /dev/null 2>&1 &
cd "$(dirname "$0")/../.." || exit 1
LOG=4-load-testing/archive/a37-a38-2026-11-27.log
while pgrep -f "queue_a37_a38.sh" > /dev/null && ! grep -q "all done" "$LOG"; do sleep 60; done
while pgrep -f "queue_a37_a38.sh" > /dev/null; do sleep 10; done
STAGES=rulehog ./4-load-testing/archive/queue_a37_a38.sh
