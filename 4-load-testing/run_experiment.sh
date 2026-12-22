#!/bin/bash
# One comparable experiment (thesis phase 2, 2026-10-22): clean reset -> start ONE strategy -> the scenario's
# k6 script (4-load-testing/k6/<SCENARIO>.js: the request mix of k6/lib/mix.js at arrival rates derived from
# the NFR capacity table) -> stop the strategy -> score with evaluate_run.py at the ingress (as users see it).
#
# Usage (from repo root):  ./4-load-testing/run_experiment.sh <strategy> [notes]
#   llm       anomaly detector + LLM agent (the current version; needs GEMINI_API_KEY, read from .env if unset)
#   hpa       Kubernetes HPA (4-load-testing/baselines/hpa.yaml, needs metrics-server): the native mechanism.
#             Both strategies run on the same deployment, with the same readiness and liveness probes, so the
#             comparison is "Kubernetes alone" vs "Kubernetes + agent".
#   hybrid    A38 4.1 (2026-11-27): the HPA of `hpa` scales, and the detector + agent run with AIOPS_ROLE=after-hpa
#             (woken only for anomalies capacity does not explain; no scale tool). Default label llm-v15-afterhpa.
#   svmhpa    v16, A39 (2026-11-29): the health model decides the pod count and a Kubernetes HPA applies it (KEDA,
#             3-ai-agent/svm_scaledobject.yaml, reading the detector's /desired); the detector + agent run with
#             AIOPS_ROLE=svm-hpa (the agent woken only for anomalies with the load inside the band).
#             v17 (A49, 2026-12-17): the agent has scale_pods / hold_pods; 1-8 pods (AIOPS_MAX_PODS 8, the 8-pod capacity
#             table, AIOPS_MODEL = data_study/candidates/p025_8pods, A47) unless set; the administrator's notifications
#             go to <run dir>/admin_notifications.jsonl. Default label llm-v17. (v16.1: p025_d0.5, 1-5 pods, label
#             llm-v16.1, tag v16.1-campaign; campaign-v16-2026-12-05 = llm-v16.)
#   (rules, rules-v2, static-1 and static-3 were the phase-1 baselines; removed 2026-10-22: git tag v8.1-campaign.)
#
# SCENARIO=baseline (default): normal traffic, 1 -> 2 -> 3 -> 2 -> 1 pods needed; scored by SLO violation,
#   errors, replica-minutes and % of time correctly provisioned (results_nfr.csv).
# SCENARIO=stuck: steady load in the 1-pod band; at t = 4 min every backend pod gets POST /chaos/stuck (every
#   request waits 3 s for a "leaked" DB connection, then 503; /ready fails, so the readiness probe takes the
#   pod out of service). New pods are healthy; only a restart fixes the old processes. results_nfr_stuck.csv.
# SCENARIO=cpuhog: same load and timing, POST /chaos/cpuhog (a never-ending job blocks the event loop 600 ms at
#   a time). Looks like overload; only a restart fixes it. results_nfr_cpuhog.csv.
# SCENARIO=mixshift (A40 §7, 2026-12-03): the traffic changes in kind: logins 10% -> 20% at 6:00 and back at 20:00,
#   at 45 and 90 rps (k6/mixshift.js). Needs pods the health model's rps bands do not see: the CPU HPA by CPU, v16 by
#   the agent's recalibration. results_nfr_mixshift.csv; the change at 6:00 is fault_at (recovery_s).
# v17's campaign (A49 / A50, 2026-12-17, decision 13 of topics 9 + 11):
# SCENARIO=baseline8_var_s<seed>: the 1-8-1 normal load with +-10% plateaus, 2-4 min ramps and +-2.5% noise
#   (k6/baseline8_var.py, frozen per seed); results_nfr_baseline8_var.csv, the seed in run_dir (the
#   notes stay the campaign's tag: the reports and smoke_gate.py select the runs by notes = TAG).
# SCENARIO=mixshift20: k6/mixshift20.js, logins 10% -> 20% at 6:00 until the end (20 min); results_nfr_mixshift20.csv.
# SCENARIO=slownode: k6/slownode.js (5-min ramp to 120 rps, 19 min); at t = 7 min a noisy neighbour next to the
#   kind node (slow_node.sh start $SLOW_NODE_WEIGHT, the calibrated weight of A50) until the end;
#   results_nfr_slownode.csv. (Until 2026-12-18: a 2-min ramp, 16 min, the neighbour at 4 min.)
# Env switches passed through to the controller: AIOPS_ACT_GUARD (on|off), LABEL (result
#   label; default llm-v15 for the agent (llm-v14 in campaign-v14-2026-11-08), hpa for the HPA).
# Output: 4-load-testing/eval_[<scenario>_]<strategy>_<time>/ + one row in the results CSV
# The whole body is one { ... } block: bash parses it completely before running, so editing
# this file while it runs cannot break the running copy (an edit at 14:44 on 2026-10-03 did).
{
set -u
cd "$(dirname "$0")/.."
STRATEGY=$1
NOTES=${2:-}
SCENARIO=${SCENARIO:-baseline}
DEFAULT_LABEL=$STRATEGY
[ "$STRATEGY" = "llm" ] && DEFAULT_LABEL=llm-v15
[ "$STRATEGY" = "hybrid" ] && DEFAULT_LABEL=llm-v15-afterhpa
[ "$STRATEGY" = "svmhpa" ] && DEFAULT_LABEL=llm-v17.5   # A51.17 (22/12): 1-6 pods; llm-v17.4 (A51.13), llm-v17 (A49), llm-v16.1 (A41), llm-v16 (campaign-v16-2026-12-05)
SVM_SCALEDOBJECT=3-ai-agent/svm_scaledobject.yaml
V17_MODEL=5-ml-training/data_study/candidates/p025_6pods/health_model.pkl     # A51.17 (A47: p025_8pods; v16.1: p025_d0.5)
LABEL=${LABEL:-$DEFAULT_LABEL}
# A47 (2026-12-13): AIOPS_MAX_PODS is the HPA's and KEDA's maxReplicas and KEDA's fallback, as it is the agent's guard
# (nfr_metrics.MAX_PODS). A49 (2026-12-17, decision 13 of topics 9 + 11): svmhpa and hpa run 1-8 pods by default (1-6 since A51.17, 22/12), with
# the 8-pod capacity table (the HPA as in production, CPU 60%, also in the faults); llm and hybrid stay v15's 1-5.
case "$STRATEGY" in
  svmhpa|hpa) export AIOPS_MAX_PODS=${AIOPS_MAX_PODS:-6}
              export AIOPS_CAPACITY_TABLE=${AIOPS_CAPACITY_TABLE:-$PWD/5-ml-training/capacity_table_8pods.json} ;;
esac
MAXP=${AIOPS_MAX_PODS:-5}
hpa_manifest(){ sed -e "s/maxReplicas: 5$/maxReplicas: $MAXP/" 4-load-testing/baselines/hpa.yaml; }
svm_manifest(){ sed -e "s/maxReplicaCount: 5$/maxReplicaCount: $MAXP/" -e "s/    replicas: 5$/    replicas: $MAXP/" $SVM_SCALEDOBJECT; }
# Phase 2 results go to new files: their metrics are measured at the ingress, not comparable with phase 1's
# evaluation_results*.csv (backend histogram, login-only closed-model load).
case "$SCENARIO" in
  baseline) PREFIX=""; RESULTS=4-load-testing/results_nfr.csv ;;
  stuck|cpuhog|stuckone|cpuhogone|mixshift|baseline8|mixshift20|slownode|spike) PREFIX="${SCENARIO}_"; RESULTS=4-load-testing/results_nfr_${SCENARIO}.csv ;;
  baseline6_var_s[0-9]*) PREFIX="${SCENARIO}_"; RESULTS=4-load-testing/results_nfr_baseline6_var.csv ;;   # A51.17
  baseline8_var_s[0-9]*) PREFIX="${SCENARIO}_"; RESULTS=4-load-testing/results_nfr_baseline8_var.csv ;;
  *) echo "unknown SCENARIO $SCENARIO"; exit 1 ;;
esac
if [ "$SCENARIO" = "slownode" ] && [ -z "${SLOW_NODE_WEIGHT:-}" ]; then
  echo "SCENARIO=slownode needs SLOW_NODE_WEIGHT (the calibrated weight, design_decisions.md A50)"; exit 1
fi
K6_SCRIPT=4-load-testing/k6/$SCENARIO.js
FAULT_AFTER_SECONDS=240
# stuckone / cpuhogone (A51.6, 2026-12-22): the same faults in ONE of 3 pods, at 7:00 of k6/onepod.js
case "$SCENARIO" in stuckone|cpuhogone) K6_SCRIPT=4-load-testing/k6/onepod.js; FAULT_AFTER_SECONDS=420 ;; esac
SLOW_NODE_AFTER_SECONDS=420   # slownode (A50): k6/slownode.js reaches 120 rps at 5:00; the neighbour at 7:00
MIX_CHANGE_SECONDS=360     # mixshift (A40 §7), mixshift20 (A49): the k6 script changes the logins from 10% to 20% at 6:00
SPIKE_SECONDS=300          # spike (A51.7): k6/spike.js goes from 45 to 180 rps at 5:00
SLOW_NODE=4-load-testing/slow_node.sh
OUT="4-load-testing/eval_${PREFIX}${STRATEGY}_$(date +%Y%m%d_%H%M)"
mkdir -p "$OUT"
PY=.venv/bin/python3
DEPLOY=deploy/aiops-backend-deployment
log(){ echo "[$(date +%H:%M:%S)] $*" | tee -a "$OUT/experiment.log"; }

stop_all_controllers(){
  $SLOW_NODE stop >/dev/null 2>&1     # A50: never a noisy neighbour left from an earlier run
  # A leftover ScaledObject (svmhpa) would keep scaling through its HPA in the next run: deleted first, before its
  # detector, so KEDA's fallback (5 pods) never fires.
  kubectl delete scaledobject aiops-backend-svm --ignore-not-found >/dev/null 2>&1
  pkill -TERM -f "3-ai-agent/anomaly_detector.py" 2>/dev/null
  kubectl delete hpa aiops-backend-hpa --ignore-not-found >/dev/null 2>&1
  sleep 3
  # Background jobs of a non-interactive shell ignore SIGINT, and on 2026-10-01 a
  # leftover detector kept scaling during the HPA run. Never start with a stray controller.
  if pgrep -f "3-ai-agent/anomaly_detector.py" >/dev/null; then
    log "WARNING: stray controller still running after SIGTERM, killing: $(pgrep -f '3-ai-agent/anomaly_detector.py' | tr '\n' ' ')"
    pkill -9 -f "3-ai-agent/anomaly_detector.py"
    sleep 1
  fi
}
CTRL_PID=""
cleanup(){
  $SLOW_NODE stop >/dev/null 2>&1
  kubectl delete scaledobject aiops-backend-svm --ignore-not-found >/dev/null 2>&1
  [ -n "$CTRL_PID" ] && kill -TERM "$CTRL_PID" 2>/dev/null && wait "$CTRL_PID" 2>/dev/null
  kubectl delete hpa aiops-backend-hpa --ignore-not-found >/dev/null 2>&1
  pkill -f "k6 run .*4-load-testing/k6/" 2>/dev/null   # (until 2026-11-29 "k6 run 4-load-testing/", which never matched: the command has --summary-export first)
  [ -n "${INJECT_PID:-}" ] && { pkill -P "$INJECT_PID" 2>/dev/null; kill "$INJECT_PID" 2>/dev/null; }
}
trap cleanup EXIT
trap "exit 130" INT TERM
caffeinate -dimsu -w $$ &
# Power source every 30 s (added 2026-10-23 after a run that was partly on battery): evaluate_run.py counts the
# battery time, and the campaign report flags such runs. The protocol requires AC power for every run.
( while kill -0 $$ 2>/dev/null; do
    echo "$(date +%H:%M:%S) $(pmset -g batt | head -1 | grep -q 'AC Power' && echo AC || echo BATTERY)"; sleep 30
  done ) >> "$OUT/power.log" 2>/dev/null &

stop_all_controllers
START_REPLICAS=1
log "scenario=$SCENARIO strategy=$STRATEGY: reset to $START_REPLICAS replica(s)"
log "env: AIOPS_ACT_GUARD=${AIOPS_ACT_GUARD:-on} LABEL=$LABEL AIOPS_MAX_PODS=$MAXP AIOPS_CAPACITY_TABLE=${AIOPS_CAPACITY_TABLE:-capacity_table.json}"
log "env (A37 / A38 variants): AIOPS_MODEL=${AIOPS_MODEL:-v15} AIOPS_RULE_FIRST=${AIOPS_RULE_FIRST:-off} AIOPS_PROMPT=${AIOPS_PROMPT:-v15} AIOPS_ROLE=${AIOPS_ROLE:-agent-first} (hybrid / svmhpa set the role of their detector)"
# Fresh pods for every run: a pod left stuck or hogged by an earlier run (by a strategy that never restarts)
# stays that way. Until 2026-10-22 00:55 only fault runs restarted, so the normal-load HPA run of
# campaign-2026-10-21 (21:48) inherited the cpuhog pod of the run before it (relabelled hpa-INVALID).
kubectl rollout restart $DEPLOY >/dev/null
kubectl scale $DEPLOY --replicas=$START_REPLICAS >/dev/null
kubectl rollout status $DEPLOY --timeout=180s >/dev/null
# Fresh rollout history for every run (added 2026-10-03 15:30, moved after the restart 15:45):
# get_deployment_history would otherwise show the changes and restarts of earlier runs,
# a hint that leaks across runs. revisionHistoryLimit 0 deletes the old ReplicaSets (back to 10 after).
# Done after the restart above, so the current ReplicaSet is a fresh one with no re-use history.
kubectl patch $DEPLOY -p '{"spec":{"revisionHistoryLimit":0}}' >/dev/null; sleep 5
kubectl patch $DEPLOY -p '{"spec":{"revisionHistoryLimit":10}}' >/dev/null
log "rollout history reset: $(kubectl get rs -l app=aiops-backend --no-headers 2>/dev/null | wc -l | tr -d ' ') ReplicaSet(s) left"
# The k6 token pool is logged in here, before the idle wait, not in k6's setup(): 20 logins at once at the very
# start of the load put p95 at ~0.45 s in a nearly empty 1 m window and woke the agent for nothing (smoke run
# 2026-10-23 04:50). Same pool mechanism as the ML scripts (5-ml-training/k6_driver.py).
TOKENS="$PWD/5-ml-training/k6_tokens.json"
(cd 5-ml-training && ../$PY -c "import k6_driver; k6_driver.make_token_pool()") >> "$OUT/experiment.log" 2>&1 \
  && log "k6 token pool ready" || { log "could not log the token pool in"; exit 1; }
sleep 120   # host idle: the 1 m windows forget the reset before the detector starts

case "$STRATEGY" in
  llm)
    if [ -z "${GEMINI_API_KEY:-}" ]; then
      GEMINI_API_KEY=$(grep '^GEMINI_API_KEY=' .env | head -1 | cut -d= -f2- | tr -d "\"'"); export GEMINI_API_KEY
    fi
    PYTHONUNBUFFERED=1 $PY 3-ai-agent/anomaly_detector.py > "$OUT/controller.log" 2>&1 & CTRL_PID=$! ;;
  hpa)
    hpa_manifest | kubectl apply -f - | tee "$OUT/controller.log" ;;
  hybrid)
    if [ -z "${GEMINI_API_KEY:-}" ]; then
      GEMINI_API_KEY=$(grep '^GEMINI_API_KEY=' .env | head -1 | cut -d= -f2- | tr -d "\"'"); export GEMINI_API_KEY
    fi
    hpa_manifest | kubectl apply -f - > "$OUT/hpa_apply.txt" 2>&1
    AIOPS_ROLE=after-hpa PYTHONUNBUFFERED=1 $PY 3-ai-agent/anomaly_detector.py > "$OUT/controller.log" 2>&1 & CTRL_PID=$! ;;
  svmhpa)
    if [ -z "${GEMINI_API_KEY:-}" ]; then
      GEMINI_API_KEY=$(grep '^GEMINI_API_KEY=' .env | head -1 | cut -d= -f2- | tr -d "\"'"); export GEMINI_API_KEY
    fi
    export AIOPS_MODEL=${AIOPS_MODEL:-$V17_MODEL}
    export AIOPS_ADMIN_FILE="$PWD/$OUT/admin_notifications.jsonl"     # v17 (A49): the agent's holds, for the admin
    log "svmhpa: model $AIOPS_MODEL, admin notifications $AIOPS_ADMIN_FILE"
    AIOPS_ROLE=svm-hpa PYTHONUNBUFFERED=1 $PY 3-ai-agent/anomaly_detector.py > "$OUT/controller.log" 2>&1 & CTRL_PID=$!
    # KEDA only after the detector serves a count (else its fallback would set 5 pods)
    for _ in $(seq 1 30); do curl -sf http://127.0.0.1:${AIOPS_DESIRED_PORT:-9464}/desired >/dev/null 2>&1 && break; sleep 2; done
    curl -sf http://127.0.0.1:${AIOPS_DESIRED_PORT:-9464}/desired > "$OUT/desired_at_start.json" \
      || { log "the detector does not serve /desired:"; tail -5 "$OUT/controller.log"; exit 1; }
    svm_manifest | kubectl apply -f - > "$OUT/hpa_apply.txt" 2>&1
    log "svmhpa: ScaledObject applied, the detector asks $(cat "$OUT/desired_at_start.json")" ;;
  *) log "unknown strategy $STRATEGY"; exit 1 ;;
esac
sleep 5
[ -n "$CTRL_PID" ] && ! kill -0 "$CTRL_PID" 2>/dev/null && { log "controller died at start:"; tail -5 "$OUT/controller.log"; exit 1; }

date "+%Y-%m-%d %H:%M:%S" > "$OUT/window.txt"
case "$SCENARIO" in
  mixshift|mixshift20)
  # no fault: the k6 script changes the mix itself; the change is recorded as fault_at for recovery_s
  (
    sleep $MIX_CHANGE_SECONDS
    date "+%Y-%m-%d %H:%M:%S" > "$OUT/fault_at.txt"
    echo "[$(date +%H:%M:%S)] $SCENARIO: logins 10% -> 20% (k6/$SCENARIO.js)" >> "$OUT/experiment.log"
  ) & INJECT_PID=$! ;;
  spike)
  # no fault: the k6 script raises the load itself; the rise is recorded as fault_at for recovery_s
  (
    sleep $SPIKE_SECONDS
    date "+%Y-%m-%d %H:%M:%S" > "$OUT/fault_at.txt"
    echo "[$(date +%H:%M:%S)] spike: 45 -> 180 rps in 30 s (k6/spike.js)" >> "$OUT/experiment.log"
  ) & INJECT_PID=$! ;;
  slownode)
  # A50: the noisy neighbour from t = 7 min to the end (cleanup removes it)
  (
    sleep $SLOW_NODE_AFTER_SECONDS
    date "+%Y-%m-%d %H:%M:%S" > "$OUT/fault_at.txt"
    echo "[$(date +%H:%M:%S)] slownode: $($SLOW_NODE start "$SLOW_NODE_WEIGHT" 2>&1)" >> "$OUT/experiment.log"
  ) & INJECT_PID=$! ;;
  stuck|cpuhog|stuckone|cpuhogone)
  (
    sleep $FAULT_AFTER_SECONDS
    date "+%Y-%m-%d %H:%M:%S" > "$OUT/fault_at.txt"
    FAULT=${SCENARIO%one}
    PODS=$(kubectl get pods -l app=aiops-backend --field-selector=status.phase=Running -o jsonpath='{.items[*].metadata.name}')
    [ "$FAULT" != "$SCENARIO" ] && { echo "[$(date +%H:%M:%S)] pods before the fault: $PODS" >> "$OUT/experiment.log"; PODS=${PODS%% *}; }
    for pod in $PODS; do
      echo "[$(date +%H:%M:%S)] inject $FAULT -> $pod: $(kubectl exec "$pod" -- wget -qO- --post-data='' http://127.0.0.1:3001/chaos/$FAULT 2>&1)" >> "$OUT/experiment.log"
    done
  ) & INJECT_PID=$! ;;
esac
log "k6 $(basename $K6_SCRIPT) started"
k6 run --summary-export "$OUT/k6_summary.json" -e TOKENS_FILE="$TOKENS" $K6_SCRIPT > "$OUT/k6.log" 2>&1
log "k6 finished (exit $?)"
date "+%Y-%m-%d %H:%M:%S" >> "$OUT/window.txt"
[ "$STRATEGY" = "hpa" ] && kubectl get hpa aiops-backend-hpa >> "$OUT/controller.log" 2>&1
[ "$STRATEGY" = "hybrid" ] && kubectl get hpa aiops-backend-hpa >> "$OUT/hpa_apply.txt" 2>&1
[ "$STRATEGY" = "svmhpa" ] && { kubectl get scaledobject aiops-backend-svm; kubectl get hpa; \
  kubectl describe hpa keda-hpa-aiops-backend-svm | tail -25; } >> "$OUT/hpa_apply.txt" 2>&1
# Native recoveries are part of the result: restarts done by the liveness probe, readiness changes.
kubectl get pods -l app=aiops-backend -o wide > "$OUT/pods_at_end.txt" 2>&1
kubectl get events --sort-by=.lastTimestamp 2>/dev/null | grep -E "aiops-backend|Unhealthy|Killing|Scaled" | tail -60 > "$OUT/events.txt"
cleanup; CTRL_PID=""

sleep 20  # let the last Prometheus samples land
FAULT_ARG=""; [ -f "$OUT/fault_at.txt" ] && FAULT_ARG="--fault-at $(cat "$OUT/fault_at.txt" | tr ' ' 'T')"
$PY 4-load-testing/evaluate_run.py --label "$LABEL" --run-dir "$OUT" --notes "$NOTES" \
  --results "$RESULTS" $FAULT_ARG | tee "$OUT/score.txt"
log "done"
exit
}
