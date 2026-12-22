#!/bin/bash
# A51.6 (2026-12-22, the user: "you have 8 hours, run various tests to collect data"): a mixed night with v17 as it is.
# (d) 03:56: the rest of the night. The spike once more for both methods (its result was the opposite of the prediction, n = 1
# each) instead of the second mixshift20 and stuckone. The wait for a quiet Mac starts at 200% of a core: the browser stayed
# open at ~125% and the pods' CPU per request was normal in those runs (9.3-10.1 ms), so waiting at 60% only loses time.
# (c) (b) with the spike scenario (A51.7), added after the first normal-load run collapsed; the runs of (b) already done are
# left out of PLAN.
# (b) the first copy stopped at 01:05: its check for another experiment saw the power.log loop that outlives a run by up to
# 30 s. Here it waits for it. Also new: host.log of every run (the busiest programs of the Mac every 30 s), because a
# browser playing video slowed the first normal-load run, and a normal-load run waits up to 30 min for a quiet Mac.
# Waits for the run that is already going (its pid = $1), puts the harness with the one-pod faults in place, then runs PLAN
# in order. A run starts only if it ends before DEADLINE; a longer one is skipped for the next that fits.
# Normal-load runs keep the tag of A51.5 (v17-normal10-2026-12-21), so its 10 runs can be completed another day.
# Stop: kill <pid of this script>; pkill -TERM -f run_experiment.sh; pkill -f "k6 run .*4-load-testing/k6/"
# The whole body is one { ... } block, so editing this file cannot break the running copy.
{
set -u
cd "$(dirname "$0")/../.."
FIRST_PID=${1:-}
TAG=v17-night-2026-12-22
NORMAL_TAG=v17-normal10-2026-12-21
DEADLINE=$(date -j -f "%Y-%m-%d %H:%M" "2026-12-22 08:30" +%s)
LOG=4-load-testing/${TAG}.log
PY=.venv/bin/python3
#     scenario:method:minutes (reset and idle included)
PLAN="baseline8_var_s6:svmhpa:78 spike:hpa:19 spike:svmhpa:19 cpuhogone:svmhpa:22 baseline8_var_s6:svmhpa:78 cpuhog:svmhpa:20
      stuck:svmhpa:19"
log(){ echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG"; }
on_ac(){ pmset -g batt | head -1 | grep -q "AC Power"; }
llm_up(){ (cd 4-load-testing && ../$PY -c "import sys, llm_ready; llm_ready.TRIES = 1; sys.exit(llm_ready.main())") >> "$LOG" 2>&1; }

# CPU of everything that is not the experiment (Docker's VM, k6, python, the system's own kernel), % of one core
others(){ ps -Ao pcpu,comm | awk 'NR>1 && !/Virtualization|k6$|[Pp]ython|Docker|kernel_task|\/ps$|awk$/ {s+=$1} END {printf "%d", s}'; }
host_log(){ while kill -0 $$ 2>/dev/null; do
    echo "$(date '+%Y-%m-%d %H:%M:%S') others $(others)% | $(ps -Ao pcpu,comm -r | awk 'NR>1 && NR<8 {n=split($0,a,"/"); printf "%s %s; ", $1, a[n]}')"; sleep 30
  done; }
host_log >> 4-load-testing/${TAG}.host.log 2>/dev/null &
caffeinate -dimsu -w $$ &
[ -n "$FIRST_PID" ] && { log "waiting for the run in progress (pid $FIRST_PID)"; while kill -0 "$FIRST_PID" 2>/dev/null; do sleep 5; done; }
for _ in $(seq 1 12); do pgrep -f "run_experiment.sh (svmhpa|hpa|llm|hybrid)" >/dev/null || break; sleep 5; done
pgrep -f "run_experiment.sh (svmhpa|hpa|llm|hybrid)" >/dev/null && { log "another experiment is running: stopping"; exit 1; }
[ -f 4-load-testing/run_experiment.sh.next ] && mv 4-load-testing/run_experiment.sh.next 4-load-testing/run_experiment.sh
log "$TAG starts; git HEAD $(git rev-parse --short HEAD), uncommitted files: $(git status --porcelain | wc -l | tr -d ' ')"
shasum -a 256 3-ai-agent/*.py 3-ai-agent/svm_scaledobject.yaml 5-ml-training/data_study/candidates/p025_8pods/* \
  5-ml-training/capacity_table_8pods.json 2-target-app/backend-deployment.yaml 4-load-testing/baselines/hpa.yaml \
  4-load-testing/run_experiment.sh 4-load-testing/k6/lib/mix.js 4-load-testing/k6/{baseline8_var_s6,onepod,spike,stuck,cpuhog,mixshift20}.js >> "$LOG"
sleep 180
for item in $PLAN; do
  IFS=: read -r scenario method minutes <<< "$item"
  until on_ac; do log "on battery: waiting for AC power"; sleep 60; done
  if [ $(( $(date +%s) + minutes * 60 )) -gt "$DEADLINE" ]; then log "skip  $scenario $method: it would end after the deadline"; continue; fi
  if [ "$method" = svmhpa ]; then      # one call; after 3 failures the run starts anyway, the fallback model answers
    for t in 1 2 3; do llm_up && break; [ $t = 3 ] && log "primary model not answering: starting anyway" || sleep 60; done
  fi
  notes=$TAG; case "$scenario" in baseline8_var_*) notes=$NORMAL_TAG
    for t in $(seq 1 30); do o=$(others); [ "$o" -lt 200 ] && break; [ "$t" = 1 ] && log "the Mac is busy (${o}% of a core outside the experiment): waiting up to 30 min"; sleep 60; done ;;
  esac
  log "start $scenario $method"
  SCENARIO=$scenario ./4-load-testing/run_experiment.sh "$method" "$notes" >> "$LOG.runs" 2>&1
  log "end   $scenario $method (exit $?)"
  sleep 180                            # host idle between runs
done
log "night done"
exit
}
