#!/bin/bash
# v17 live in your own terminal (2026-12-22): the detector and the agent run here, in the foreground, with the agent's
# steps as smolagents prints them. The load runs in a second terminal (the command is printed when everything is ready).
# The same set-up as `run_experiment.sh svmhpa` (role, model, 1-6 pods, KEDA -> HPA), without the scoring.
#   ./4-load-testing/manual/live.sh          stop: Ctrl+C (removes the ScaledObject; the pods stay as they are)
# Everything shown is also written to 4-load-testing/manual/live_logs/<time>/detector.log
{
set -u
cd "$(dirname "$0")/../.."
if pgrep -f "3-ai-agent/anomaly_detector.py" >/dev/null || pgrep -f "run_experiment.sh (svmhpa|hpa|llm|hybrid)" >/dev/null; then
  echo "A detector or an experiment is already running. Stop it first."; exit 1
fi
PY=.venv/bin/python3
DEPLOY=deploy/aiops-backend-deployment
OUT=4-load-testing/manual/live_logs/$(date +%Y%m%d_%H%M%S)
mkdir -p "$OUT"
cleanup(){ kubectl delete scaledobject aiops-backend-svm --ignore-not-found >/dev/null 2>&1; echo; echo "Stopped. Log: $OUT/detector.log"; }
trap cleanup EXIT
trap "exit 130" INT TERM
caffeinate -dimsu -w $$ &

echo "Preparing: fresh pod, no autoscaler left over, token pool for k6 (~30 s)..."
kubectl delete scaledobject aiops-backend-svm --ignore-not-found >/dev/null 2>&1
kubectl delete hpa aiops-backend-hpa --ignore-not-found >/dev/null 2>&1
kubectl rollout restart $DEPLOY >/dev/null
kubectl scale $DEPLOY --replicas=1 >/dev/null
kubectl rollout status $DEPLOY --timeout=180s >/dev/null || exit 1
kubectl patch $DEPLOY -p '{"spec":{"revisionHistoryLimit":0}}' >/dev/null; sleep 5
kubectl patch $DEPLOY -p '{"spec":{"revisionHistoryLimit":10}}' >/dev/null
TOKENS="$PWD/5-ml-training/k6_tokens.json"
(cd 5-ml-training && ../$PY -c "import k6_driver; k6_driver.make_token_pool()") > "$OUT/setup.log" 2>&1 \
  || { echo "could not log the token pool in:"; tail -5 "$OUT/setup.log"; exit 1; }

if [ -z "${GEMINI_API_KEY:-}" ]; then
  GEMINI_API_KEY=$(grep '^GEMINI_API_KEY=' .env | head -1 | cut -d= -f2- | tr -d "\"'"); export GEMINI_API_KEY
fi
export AIOPS_ROLE=svm-hpa AIOPS_MAX_PODS=6
export AIOPS_CAPACITY_TABLE="$PWD/5-ml-training/capacity_table_8pods.json"
export AIOPS_MODEL=5-ml-training/data_study/candidates/p025_6pods/health_model.pkl
export AIOPS_ADMIN_FILE="$PWD/$OUT/admin_notifications.jsonl"

# KEDA only after the detector serves a pod count (else its fallback would set 6 pods).
(
  for _ in $(seq 1 30); do
    if curl -sf http://127.0.0.1:9464/desired >/dev/null 2>&1; then
      sed -e "s/maxReplicaCount: 5$/maxReplicaCount: 6/" -e "s/    replicas: 5$/    replicas: 6/" 3-ai-agent/svm_scaledobject.yaml \
        | kubectl apply -f - > "$OUT/hpa_apply.txt" 2>&1
      exit
    fi
    sleep 2
  done
  echo "the detector did not serve /desired: no autoscaler" > "$OUT/hpa_apply.txt"
) &

echo
echo "Ready. In a SECOND terminal start the load (54 min):"
echo
echo "  k6 run -e TOKENS_FILE=$TOKENS $PWD/4-load-testing/k6/baseline6_var_s6.js"
echo
# `script` keeps the colours and the boxes of a real terminal and writes the log as well.
PYTHONUNBUFFERED=1 script -q "$OUT/detector.log" $PY 3-ai-agent/anomaly_detector.py
exit
}
