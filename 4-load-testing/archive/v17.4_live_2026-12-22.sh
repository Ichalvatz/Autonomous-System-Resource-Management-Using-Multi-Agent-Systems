#!/bin/bash
# v17.4's first live run (A51.13, 2026-12-22 evening, the user away for an hour): the normal load of 19/12 and of the night of
# 22/12 (baseline8_var_s6), one run, with the busiest programs of the Mac every 30 s in the .host.log.
cd "$(dirname "$0")/../.."
TAG=v17.4-live-2026-12-22
( while kill -0 $$ 2>/dev/null; do echo "$(date '+%H:%M:%S') $(ps -Ao %cpu=,comm= -r | head -5 | awk '{n=split($0,a,"/"); printf "%s %s; ", $1, a[n]}')"; sleep 30; done ) >> 4-load-testing/$TAG.host.log 2>/dev/null &
caffeinate -dimsu -w $$ &
echo "$(date '+%F %T') start, git $(git rev-parse --short HEAD)" >> 4-load-testing/$TAG.log
SCENARIO=baseline8_var_s6 ./4-load-testing/run_experiment.sh svmhpa "$TAG: the coming-load question live" >> 4-load-testing/$TAG.log.runs 2>&1
echo "$(date '+%F %T') end, exit $?" >> 4-load-testing/$TAG.log
