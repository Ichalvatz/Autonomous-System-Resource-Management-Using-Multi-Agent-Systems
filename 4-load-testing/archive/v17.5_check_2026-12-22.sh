#!/bin/bash
# v17.5 (A51.17: 1-6 pods), two check runs of the same normal load (baseline6_var_s6): the agent, then the HPA. Each waits for AC
# power and a quiet Mac (everything outside Docker / k6 / python under 60% of one core for 2 min; gives up after 9 h).
{
cd "$(dirname "$0")/../.."
TAG=v17.5-check-2026-12-22; LOG=4-load-testing/$TAG.log
log(){ echo "$(date '+%F %T') $*" >> $LOG; }
others(){ ps -Ao pcpu,comm | awk 'NR>1 && !/Virtualization|k6$|[Pp]ython|[Dd]ocker|kernel_task|\/ps$|awk$/ {s+=$1} END {printf "%d", s}'; }
( while kill -0 $$ 2>/dev/null; do echo "$(date '+%H:%M:%S') others $(others)% | $(ps -Ao pcpu=,comm= -r | head -6 | awk '{n=split($0,a,"/"); printf "%s %s; ", $1, a[n]}')"; sleep 30; done ) >> 4-load-testing/$TAG.host.log 2>/dev/null &
caffeinate -dimsu -w $$ &
quiet(){ local ok=0 end=$(( $(date +%s) + 32400 ))
  while [ $ok -lt 6 ]; do
    [ "$(date +%s)" -gt $end ] && return 1
    if pmset -g batt | head -1 | grep -q "AC Power" && [ "$(others)" -lt 60 ]; then ok=$((ok+1)); else ok=0; fi
    sleep 20
  done; }
log "git $(git rev-parse --short HEAD)"; shasum -a 256 3-ai-agent/*.py 4-load-testing/run_experiment.sh 4-load-testing/k6/baseline6_var_s6.js 5-ml-training/data_study/candidates/p025_6pods/* 4-load-testing/baselines/hpa.yaml >> $LOG
for method in svmhpa hpa; do
  log "$method: waiting for a quiet Mac"; quiet || { log "$method: no quiet Mac, stopping"; exit 1; }
  log "$method: start"; SCENARIO=baseline6_var_s6 ./4-load-testing/run_experiment.sh $method "$TAG" >> $LOG.runs 2>&1; log "$method: end, exit $?"
done
log done
exit; }
