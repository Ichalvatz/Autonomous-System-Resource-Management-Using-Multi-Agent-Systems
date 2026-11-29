#!/bin/bash
# A38 4.4, after the live run of `examples` (2026-11-27 22:20): without the table the LLM took the scale tool's v14 text
# "Allowed: 1 to 3 replicas" as the limit and never scaled above 3 pods (630 s violation). v15's table (1-5 pods) had
# masked it. This waits until queue_a38_rulehog.sh is done and then runs `examples` once more with the tool saying
# 1 to 5 (AIOPS_SCALE_DOC=max, the guard +-2 as v15), stage `promptdoc` of queue_a37_a38.sh, in the same log.
#   nohup ./4-load-testing/archive/queue_a38_promptdoc.sh > /dev/null 2>&1 &
cd "$(dirname "$0")/../.." || exit 1
while pgrep -f "queue_a38_rulehog.sh" > /dev/null; do sleep 30; done
STAGES=promptdoc PROMPT_VARIANT=examples ./4-load-testing/archive/queue_a37_a38.sh
