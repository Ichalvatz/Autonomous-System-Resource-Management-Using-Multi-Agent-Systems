import argparse
import csv
import json
import os
import signal
import threading
import time
from collections import deque
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import health_model
import nfr_metrics
import pod_count
import variants

INTERVAL_SECONDS = 10
# Paths relative to this file (until 2026-10-11 relative to the working directory, so the detector
# only worked when started from the repo root).
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# AIOPS_MODEL (A37, 2026-11-27): another bundle, e.g. a candidate of the training-data study; default v15's.
MODEL_FILENAME = os.getenv("AIOPS_MODEL") or os.path.join(REPO_ROOT, "5-ml-training", "health_model.pkl")
DRY_RUN_CSV = os.path.join(REPO_ROOT, "5-ml-training", "dry_run_readings.csv")
# Below this there isn't enough traffic for a meaningful evaluation (= the training filter's MIN_RPS).
# Phase 2 (2026-10-22): throughput is counted at the ingress for every status, so an app that answers only
# errors (no ready pod) is not "low traffic"; requests that never finish are still counted only when they end.
MIN_THROUGHPUT_RPS = 1.0
# Consecutive anomalous readings required before waking the agent (3 x 10s = 30s).
ANOMALY_STREAK_REQUIRED = 3
# After a change (A32, A32.1, 2026-11-02; until v12 the detector skipped 90 s from the moment it saw a pod-count change,
# i.e. after the agent's verification had already watched it):
#   - the readings hold only data from after the change took effect (nfr_metrics.clean_window: the window starts there
#     and grows to the usual minute; the first such reading exists 20 s after it), so nothing from before it is judged;
#   - a change the agent's verification watched (it ended STABLE, or asked for a re-wake; a scale or a restart) is not
#     followed again: the readings after it are judged as usual;
#   - any other pod-count change (a person, the validation script, the rollback of a failed scale-down) is followed, from
#     the moment the readings show its pods ready, with the verification's own rule (health_model.judge_trajectory):
#     healthy -> normal monitoring at once; anomalous but moving towards healthy -> wait, not counted; worse / not
#     improving / still anomalous after 4 min -> a confirmed anomaly.
# Minimum time between two agent runs: it limits the LLM calls, e.g. while an anomaly the agent answered with "No action"
# lasts. Monitoring continues meanwhile.
AGENT_COOLDOWN_SECONDS = 60
# Phase 2: when the verification of an action sees the score get worse or stay stuck, the agent is woken
# again at once (no streak, no cooldown: the verification already watched the change),
# at most this many times in a row; then the normal streak and cooldown apply again.
MAX_REWAKES = 2
# The load trend handed to the agent (2026-10-23, the user's "slope" idea): least-squares slope of the throughput
# over the last TREND_WINDOW_SECONDS of readings, in rps per minute. The agent's facts use it to size a scale-up
# for the load the trend reaches by the time new pods serve.
TREND_WINDOW_SECONDS = 60
# The columns of the dry-run CSV (the NFR reading; CPU per pod for reference only, not a model input).
LOGGED_METRICS = ["throughput", "rps_per_pod", "latency_p95", "error_rate", "replicas", "ready_replicas",
                  "avg_cpu_per_pod"]
# svm-hpa (v16, A39, 2026-11-29): the pod count the model asks for, served to KEDA (3-ai-agent/svm_scaledobject.yaml),
# which hands it to a Kubernetes HPA (target 1 per pod, so replicas = this number). The kind pods reach it as
# host.docker.internal (Docker Desktop forwards to the Mac's loopback; checked 2026-11-29). 503 until the first reading.
# v17 (A49, 2026-12-17): it serves max(the model's count, the agent's hold) (pod_count.served); DESIRED is the model's
# count, pod_count.DESIRED. GET /admin gives the hold, POST /admin/release ends it (the administrator: admin.py).
DESIRED_PORT = int(os.getenv("AIOPS_DESIRED_PORT", "9464"))
DESIRED = pod_count.DESIRED


def admin_release():
    """The administrator ends the agent's hold (POST /admin/release). Returns the line written to the admin file, or
    None without a hold. The detector's loop sees the new served count at its next reading."""
    ended = pod_count.release(by="the administrator")
    if ended is None:
        return None
    held, _before, after = ended
    return pod_count.notify("hold_end", "the administrator",
                            f"the administrator ended the hold of {held} pods; the pods follow the health model's "
                            f"{after}", held=held)


class _DesiredHandler(BaseHTTPRequestHandler):
    def _json(self, code, payload=None):
        body = json.dumps(payload).encode() if payload is not None else b""
        self.send_response(code)
        if payload is not None:
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if payload is not None:
            self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/admin":
            with pod_count.LOCK:
                self._json(200, {"model_count": DESIRED["replicas"], "served": pod_count.served(),
                                 "hold": dict(pod_count.HOLD)})
            return
        if path != "/desired":
            self._json(404)
            return
        value = pod_count.served()
        if value is None:
            self._json(503)
            return
        self._json(200, {"replicas": value})

    def do_POST(self):
        if self.path.split("?")[0] != "/admin/release":
            self._json(404)
            return
        line = admin_release()
        self._json(200, {"released": line is not None, "notification": line})

    def log_message(self, *_):      # KEDA asks every ~15 s: keep the controller log readable
        pass


def start_desired_server(port=DESIRED_PORT):
    """The /desired endpoint in a daemon thread; returns the server (shutdown() at the end)."""
    server = ThreadingHTTPServer(("127.0.0.1", port), _DesiredHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def read_metrics(window=nfr_metrics.WINDOW):
    """One reading of the NFR metrics (nfr_metrics.py) over `window`, or None if a required one is missing."""
    try:
        return nfr_metrics.fetch_reading(window=window)
    except Exception as e:
        print(f"Metrics unavailable: {e}")
        return None


def print_summary(stats, started_at, dry_run):
    minutes = (time.monotonic() - started_at) / 60
    evaluated = stats["evaluated"]
    anomaly_pct = stats["anomalous"] / evaluated * 100 if evaluated else 0.0
    per_hour = f" ({stats['triggers'] / minutes * 60:.1f}/hour)" if minutes > 0 else ""
    label = "Would have woken the agent" if dry_run else "Woke the agent"

    print(f"\n--- Monitor summary ({minutes:.1f} min{', DRY RUN' if dry_run else ''}) ---")
    print(f"  Readings evaluated:          {evaluated}")
    print(f"  Anomalous readings:          {stats['anomalous']} ({anomaly_pct:.1f}%)")
    print(f"  {label + ':':<29}{stats['triggers']}{per_hour}")
    if stats["rewakes"]:
        print(f"  Of which re-wakes:           {stats['rewakes']} (verification saw no improvement)")
    print(f"  Pod-count changes followed:  {stats['followed']} ({stats['follow_waits']} readings waited, "
          f"{stats['follow_unstable']} ended UNSTABLE)")
    print(f"  Waits for post-change data:  {stats['no_clean_data']} (readings before 20 s of data after a change)")
    print(
        f"  Skipped readings:            low_traffic={stats['skipped_low_traffic']} "
        f"missing_metrics={stats['skipped_missing']}"
    )
    if "capacity_requests" in stats:
        print(f"  Capacity requests (svm-hpa): {stats['capacity_requests']} ({stats['capacity_applied']} applied by the "
              f"HPA, {stats['capacity_not_applied']} not within {health_model.ROLLOUT_WAIT_SECONDS}s; "
              f"{stats['coming_requests']} for the coming load)")
        print(f"  Agent busy (svm-hpa):        {stats['agent_busy']} readings with an anomaly inside the band while "
              "the agent worked")
        print(f"  Waits for the agent (A40):   {stats['agent_waits']} readings before its action")
        print(f"  Holds (v17):                 {stats['hold_ends']} ended by the model's count, "
              f"{stats['model_fell_wakes']} wake-ups because the model's count fell under a hold")
    if stats["agent_errors"]:
        print(f"  Agent runs that raised:      {stats['agent_errors']} (see the log above)")
    if dry_run:
        print(f"  Per-reading log:             {DRY_RUN_CSV}")


def load_model():
    """The bundle saved by train_health_baseline.py (one One-Class SVM, health_model.py; v12's since 2026-11-01)."""
    try:
        return health_model.load(MODEL_FILENAME)
    except FileNotFoundError:
        print("Error: The model file was not found. Run 5-ml-training/train_health_baseline.py first.")
    except ValueError as e:
        print(f"Error: {e}")
    return None


def load_trend(history):
    """rps per minute over the (monotonic time, throughput) pairs, or None with fewer than 4 readings."""
    if len(history) < 4:
        return None
    t0 = history[0][0]
    xs = [(t - t0) / 60 for t, _ in history]
    ys = [y for _, y in history]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    var = sum((x - mx) ** 2 for x in xs)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / var if var else None


def evaluate(bundle, reading):
    """(prediction, score) of one reading: -1 = anomaly, 1 = normal; score = health_model.score (the SVM's own
    decision, read as a distance: same sign as its decision_function)."""
    score = health_model.score(bundle, reading)
    return (-1 if score < 0 else 1), score


def _outcome(result):
    """trigger_ai_agent returns {"resolved", "rewake", "verdict", "changed_at", "rolled_back"}; a bare bool is read as
    "resolved"."""
    if isinstance(result, dict):
        return (bool(result.get("resolved")), bool(result.get("rewake")), result.get("verdict", ""),
                result.get("changed_at"), bool(result.get("rolled_back")))
    return bool(result), False, "", None, False


class AgentRunner:
    """
    svm-hpa (A39.3, 2026-11-29, the user's idea: "while the agent works the SVM keeps working; if the agent is busy it
    is not woken again, but if a scale is needed it is done"): one agent run at a time in a daemon thread
    (agent.start_agent_run: prompt, LLM, tools, no verification), so the detector's loop never waits for it and the
    HPA keeps getting the model's pod count. The detector judges the run's action itself (judge_trajectory) and then
    records it (agent.finish_agent_run). smolagents 1.24 times out code with a ThreadPoolExecutor, not signals, and
    LiteLLM with its timeout argument, so both work outside the main thread.
    A40 §1 (2026-12-03, the user's decision after the PhD student's feedback): the detector waits for the agent until its
    action (acted(), from agent.run_actions), then goes on and judges the action while the agent writes its answer.
    """

    def __init__(self, start_run, run_actions=None):
        self._start_run = start_run
        self._run_actions = run_actions
        self._thread = None
        self._result = None
        self.started_at = None

    def start(self, metrics_json):
        self._result, self.started_at = None, time.monotonic()

        def work():
            try:
                self._result = self._start_run(metrics_json)
            except Exception as e:      # start_agent_run survives LLM errors; anything else is reported, not fatal
                self._result = {"error": f"{type(e).__name__}: {e}"}

        self._thread = threading.Thread(target=work, name="aiops-agent", daemon=True)
        self._thread.start()

    def busy(self):
        """A run started and its record not taken yet (it may have just finished: one run at a time)."""
        return self._thread is not None

    def take(self):
        """The finished run's record, once; None while it runs or when nothing ran."""
        if self._thread is None or self._thread.is_alive():
            return None
        self._thread = None
        return self._result

    def acted(self):
        """(actions, time.monotonic() of the last one) once the running agent has applied an action, else None. An
        action of an earlier run is older than this run's start, so it never counts."""
        if self._thread is None or self._run_actions is None:
            return None
        actions, acted_at = self._run_actions()
        if actions and acted_at is not None and acted_at >= self.started_at:
            return list(actions), acted_at
        return None


def _trajectory_text(points):
    shown = points if len(points) <= 6 else points[:2] + points[-4:]
    return " -> ".join(f"{s:+.2f}" for _, s in shown) + f" by +{points[-1][0]:.0f} s"


def _agent_run(actions, acted_at, record=None):
    """svm-hpa: an action of the agent being judged here (A40). record: the agent's run, once its thread has ended;
    verdict: (args, kwargs) of finish_agent_run, once judged; pods: the changes of the pod count while it is judged."""
    return {"actions": list(actions), "acted_at": acted_at, "record": record, "verdict": None, "pods": []}


def _follow_action(now, agent_run):
    """The judgement of the agent's action: a restart from its converged rollout (the old pod serves until the new one
    replaces it); v17 (A49): scale_pods / hold_pods from the moment the count served to the HPA (expect) is there and
    ready. (Until A48, 2026-12-17, a recalibration was judged at once: nothing rolled out.)"""
    moves = any(a.startswith(("scale ", "hold ", "end hold ")) for a in agent_run["actions"])
    return {"seen": now, "start": None, "points": [], "agent_run": True,
            "rollout": "restart" in agent_run["actions"], "expect": pod_count.served() if moves else None}


def _own_change(following, before, after):
    """v17: a pod-count change on the way to the count the agent's scale_pods / hold_pods asked for is the action
    itself, not "the autoscaler changed the pods meanwhile"."""
    expect = following.get("expect") if following is not None and following.get("agent_run") else None
    return (expect is not None and following["start"] is None
            and min(before, expect) <= int(round(after)) <= max(before, expect))


def _hold_fields():
    """v17: the model's count and the agent's hold, for the agent's facts."""
    with pod_count.LOCK:
        hold = pod_count.HOLD
        fields = {"model_count": DESIRED["replicas"]}
        if hold["count"] is not None:
            fields.update(hold=hold["count"], hold_model_at_decision=hold["svm_at_decision"],
                          hold_since=datetime.fromtimestamp(hold["since"]).strftime("%H:%M:%S"))
        return fields


def run_monitor(dry_run=False, runner=None, rollout_check=None, finish_run=None):
    """runner / rollout_check / finish_run: svm-hpa's AgentRunner, agent_tools.rollout_converged and
    agent.finish_agent_run, replaceable for the tests."""
    print(f"Loading anomaly detection model from: {MODEL_FILENAME}")
    bundle = load_model()
    if bundle is None:
        return
    print(f"Model: {bundle['model_type']} (gamma {bundle['gamma']}), features {bundle['features']}, "
          f"trained {bundle.get('trained_at', '?')} on {bundle.get('n_train', '?')} readings")
    print(variants.describe())

    if dry_run:
        # No agent import: dry runs need no LLM key and never touch the cluster.
        print("🧪 DRY RUN: anomalies are counted and logged, the agent is never called.")
        # Never overwrite an earlier run's evidence: move it aside with its timestamp.
        if os.path.exists(DRY_RUN_CSV):
            stamp = datetime.fromtimestamp(os.path.getmtime(DRY_RUN_CSV)).strftime("%Y%m%d_%H%M%S")
            base, ext = os.path.splitext(DRY_RUN_CSV)
            kept = f"{base}_{stamp}{ext}"
            os.replace(DRY_RUN_CSV, kept)
            print(f"Previous dry-run log kept as {kept}")
        csv_file = open(DRY_RUN_CSV, "w", newline="")
        csv_writer = csv.DictWriter(
            csv_file,
            fieldnames=["timestamp", *LOGGED_METRICS, "window", "prediction", "score", "streak", "follow",
                        "would_trigger", "desired"],
        )
        csv_writer.writeheader()
    svm_hpa = variants.ROLE == "svm-hpa"
    if not dry_run:
        from agent import trigger_ai_agent
        if svm_hpa:      # A39.3: the agent in the background, its action judged here
            if runner is None:
                from agent import run_actions, start_agent_run
                runner = AgentRunner(start_agent_run, run_actions)
            if finish_run is None:
                from agent import finish_agent_run as finish_run
            if rollout_check is None:
                from agent_tools import rollout_converged as rollout_check

    print("✅ Model loaded. Starting continuous monitoring...")

    stats = {
        "evaluated": 0, "anomalous": 0, "triggers": 0, "rewakes": 0,
        "followed": 0, "follow_waits": 0, "follow_unstable": 0, "no_clean_data": 0,
        "skipped_low_traffic": 0, "skipped_missing": 0, "agent_errors": 0,
    }
    server = None
    if svm_hpa:
        stats.update(capacity_requests=0, coming_requests=0, capacity_applied=0, capacity_not_applied=0, agent_busy=0, agent_waits=0,
                     hold_ends=0, model_fell_wakes=0)
        # The count at the start, from the deployment itself: with no traffic yet there is no reading, and KEDA must
        # not get a 503 (its fallback would ask for 5 pods; seen in the first check, 2026-11-29).
        pod_count.reset()       # v17: no hold, no events from an earlier process
        for _ in range(30):
            DESIRED["replicas"] = nfr_metrics.fetch_replicas()
            if DESIRED["replicas"] is not None or dry_run:
                break
            time.sleep(2)
        if not dry_run:
            server = start_desired_server()
            print(f"svm-hpa: the model's pod count is served at http://127.0.0.1:{DESIRED_PORT}/desired (KEDA -> HPA).")
    pending = None       # svm-hpa: {"target", "at"}, a count asked of the HPA and not yet seen in the readings
    outside_streak = 0   # svm-hpa: readings in a row with the load outside the current count's band
    agent_run = None     # svm-hpa: the finished agent run whose action is being judged here (A39.3)
    started_at = time.monotonic()
    anomaly_streak = 0
    last_replicas = None
    window_from = None   # monotonic time a change took effect: readings hold data since then until they are 1 m long
    following = None     # a pod-count change no verification watched: {"seen", "start", "points"}
    cooldown_until = 0.0
    rewake_pending = False
    rewakes_in_a_row = 0
    history = deque()   # (monotonic time, throughput) of the last TREND_WINDOW_SECONDS

    try:
        while True:
            now = time.monotonic()
            window = nfr_metrics.WINDOW
            if window_from is not None:
                window = nfr_metrics.clean_window(now - window_from)     # None: no post-change reading yet
                if window == nfr_metrics.WINDOW:
                    window_from = None
            reading = read_metrics(window or nfr_metrics.WINDOW)
            if reading is None:
                print("Metrics unavailable. Skipping ML prediction and remediation.")
                stats["skipped_missing"] += 1
                anomaly_streak = 0
                time.sleep(INTERVAL_SECONDS)
                continue

            replicas = reading["replicas"]
            throughput = reading["throughput"]
            timestamp = datetime.now().strftime("%H:%M:%S")
            target = None        # svm-hpa: the model's count when the load is outside the current count's band
            judged = reading     # v17: under the agent's hold, the reading at the model's count (pod_count.DESIRED)
            fell = None          # v17: (the model's count at the agent's last decision on its hold, the count now)
            if svm_hpa:
                if DESIRED["replicas"] is None:
                    DESIRED["replicas"] = int(round(replicas))     # the count at the start: nothing to change yet
                pod_count.note_reading(throughput, replicas)
                asked = pod_count.take_request()     # v17: the agent's scale_pods / hold_pods, the administrator
                if asked is not None and asked["target"] != int(round(replicas)):
                    pending = {"target": asked["target"], "at": now}
                    who = "The agent" if asked["by"] == "you" else asked["by"].capitalize()
                    print(f"[{timestamp}] {who} changed the count asked of the HPA: {replicas:.0f} -> "
                          f"{asked['target']} pod(s).")
                if pending is not None and int(round(replicas)) == pending["target"]:
                    stats["capacity_applied"] += 1
                    print(f"[{timestamp}] The HPA set {pending['target']} pod(s), "
                          f"{now - pending['at']:.0f}s after the request.")
                    pending = None
                elif pending is not None and now - pending["at"] >= health_model.ROLLOUT_WAIT_SECONDS:
                    stats["capacity_not_applied"] += 1
                    print(f"[{timestamp}] ⚠️ HPA did not apply {pending['target']} pod(s) within "
                          f"{health_model.ROLLOUT_WAIT_SECONDS}s (still {replicas:.0f}).")
                    pending = None

                # A39.3: the agent's run ended in its thread. A40 §1: an action is judged here from the moment it was
                # applied (seen below while the agent may still be writing its answer); the run's record joins it here.
                # A run without an action is recorded at once.
                done = runner.take() if runner is not None else None
                if done is not None:
                    took = now - runner.started_at
                    if done.get("error"):
                        stats["agent_errors"] += 1
                        cooldown_until = now + AGENT_COOLDOWN_SECONDS
                        if agent_run is not None:      # it acted, then its run failed: the judgement has no record
                            agent_run, following = None, None
                        print(f"[{timestamp}] ⚠️ Agent run failed outside the agent: {done['error']}. "
                              "Monitoring continues.")
                    elif agent_run is not None:
                        agent_run.update(record=done, actions=list(done["actions"]) or agent_run["actions"])
                        print(f"[{timestamp}] The agent finished after {took:.0f}s ({'; '.join(agent_run['actions'])}).")
                    elif done["actions"]:              # it acted and finished between two readings
                        agent_run = _agent_run(done["actions"], done.get("acted_at") or now, record=done)
                        following = _follow_action(now, agent_run)
                        window_from = None
                        stats["followed"] += 1
                        print(f"[{timestamp}] The agent finished after {took:.0f}s: {'; '.join(done['actions'])}. "
                              "The detector judges it.")
                    else:
                        finish_run(done)
                        cooldown_until = now + AGENT_COOLDOWN_SECONDS
                        print(f"[{timestamp}] The agent finished after {took:.0f}s without an action: "
                              f"{(done.get('response') or done.get('agent_error') or '')[:160]}")
                if agent_run is not None and agent_run["record"] is not None and agent_run["verdict"] is not None:
                    finish_run(agent_run["record"], *agent_run["verdict"][0], **agent_run["verdict"][1])
                    agent_run = None
                # A40 §1: the action, as soon as a tool applied it
                if agent_run is None and runner is not None and runner.busy():
                    acted = runner.acted()
                    if acted:
                        agent_run = _agent_run(*acted)
                        following = _follow_action(now, agent_run)
                        window_from = None
                        stats["followed"] += 1
                        print(f"[{timestamp}] The agent acted after {acted[1] - runner.started_at:.0f}s: "
                              f"{'; '.join(acted[0])}. The monitor goes on and judges it.")

                history.append((now, throughput))
                while history and now - history[0][0] > TREND_WINDOW_SECONDS:
                    history.popleft()
                # A40 §1-§2: until the agent acts, the monitor waits for its decision (one actor at a time). (A40 §12's
                # exception, the pods following the load while recalibrate_capacity waited for the cost, went with it
                # in A48: both harmful restarts of the 8-pod checks of 13/12 came from that window.)
                if runner is not None and runner.busy() and agent_run is None:
                    stats["agent_waits"] += 1
                    anomaly_streak = 0
                    print(f"[{timestamp}] {throughput:.1f} rps on {replicas:.0f} pod(s), p95 "
                          f"{reading['latency_p95']:.3f}s, errors {100 * reading['error_rate']:.1f}%: waiting for the "
                          f"agent's decision ({now - runner.started_at:.0f}s).")
                    time.sleep(INTERVAL_SECONDS)
                    continue

                # A39.3 / A40 §2: then the capacity question, first ("pods first"). It needs only the load (the
                # model at the safe latency and errors, variants.load_in_band), so a recent change does not hold it.
                # v17 (A49): under the agent's hold the model's count keeps following the load as if there were no
                # hold (the band of its own count, its +-2), and health is judged at that count, so the pods the hold
                # adds are never "over-provisioned"; only latency, errors or a lower model count wake the agent.
                holding = pod_count.hold_active()
                model_n = DESIRED["replicas"] if holding else int(round(replicas))
                if holding:
                    judged = {**reading, "replicas": float(model_n)}
                if throughput >= MIN_THROUGHPUT_RPS:
                    target = variants.capacity_target(bundle, judged, load_trend(history))
                outside_streak = outside_streak + 1 if target is not None else 0
                load = f"{throughput:.1f} rps"
                if target is not None and outside_streak >= variants.CAPACITY_STREAK:
                    if rewake_pending:
                        rewake_pending = False
                        print(f"[{timestamp}] The last action was judged UNSTABLE and the load is outside the band: "
                              "capacity, not a re-wake.")
                    if holding and target != model_n:
                        before, after = pod_count.set_model(target)
                        pod_count.take_request()          # this loop's own request, handled here
                        stats["capacity_requests"] += 1
                        if after != before:
                            pending = {"target": after, "at": now}
                            print(f"[{timestamp}] Capacity: {load} is outside the healthy band of the model's "
                                  f"{model_n} pod(s): {before} -> {after} requested from the HPA (over the agent's "
                                  "hold).")
                        else:
                            print(f"[{timestamp}] Capacity: {load} is outside the healthy band of the model's "
                                  f"{model_n} pod(s): the model's count {model_n} -> {target}; the agent's hold "
                                  f"keeps {after}.")
                    elif pending is not None and not holding:
                        print(f"[{timestamp}] Capacity: {pending['target']} pod(s) asked "
                              f"{now - pending['at']:.0f}s ago, waiting for the HPA.")
                    elif target != model_n:
                        pod_count.set_model(target)
                        pod_count.take_request()          # this loop's own request, handled here
                        pending = {"target": target, "at": now}
                        stats["capacity_requests"] += 1
                        print(f"[{timestamp}] Capacity: {load} is outside the healthy band of "
                              f"{replicas:.0f} pod(s): {replicas:.0f} -> {target} requested from the HPA.")
                    else:
                        print(f"[{timestamp}] Capacity: {load} is outside the healthy band of "
                              f"{model_n} pod(s), and {model_n} is already the model's count within the "
                              "limits; nothing to change.")
                elif target is not None:
                    print(f"[{timestamp}] Capacity: {load} is outside the healthy band of "
                          f"{model_n} pod(s) ({outside_streak}/{variants.CAPACITY_STREAK}).")
                # v17: the hold ends when the model's own count reaches it; the agent is woken when the model's count
                # falls under its value at the agent's last decision on the hold
                if pod_count.hold_active() and DESIRED["replicas"] >= pod_count.HOLD["count"]:
                    held, _before, _after = pod_count.release(by="the health model")
                    pod_count.take_request()
                    stats["hold_ends"] += 1
                    pod_count.notify("hold_end", "the health model",
                                     f"the health model's own count reached {DESIRED['replicas']}: the hold of {held} "
                                     "pods is no longer needed", held=held)
                if pod_count.hold_active():
                    judged = {**reading, "replicas": float(DESIRED["replicas"])}
                    at_decision = pod_count.HOLD["svm_at_decision"]
                    if at_decision is not None and DESIRED["replicas"] < at_decision:
                        fell = (at_decision, DESIRED["replicas"])

            # A pod-count change no verification watched (A32): followed with the verification's rule on post-change
            # data, from the reading that shows its pods ready (or after ROLLOUT_WAIT_SECONDS: a pod may never become
            # ready). After a run of the agent whose verification watched its change, last_replicas is None here.
            # svm-hpa (A39.3): a change while the agent's action is being judged keeps it in the judgement; A40 §2: the
            # verdict then says so.
            if last_replicas is not None and replicas != last_replicas:
                if agent_run is not None and agent_run["verdict"] is None:
                    if not _own_change(following, last_replicas, replicas):
                        agent_run["pods"].append(f"{last_replicas:.0f}->{replicas:.0f}")
                        following = _follow_action(now, agent_run)
                else:
                    following = {"seen": now, "start": None, "points": [], "agent_run": False, "rollout": False}
                window_from = None
                stats["followed"] += 1
            last_replicas = replicas
            if following is not None and following["start"] is None:
                if following.get("rollout"):
                    # a restart keeps the old pod ready until the new one replaces it: wait for the rollout itself
                    try:
                        ready = rollout_check()[0]
                    except Exception as e:
                        print(f"[{timestamp}] ⚠️ Could not read the rollout status: {e}")
                        ready = False
                else:
                    ready = (reading.get("ready_replicas") or 0) >= replicas
                    if following.get("expect") is not None:      # v17: the count the agent asked for, ready
                        ready = ready and int(round(replicas)) == following["expect"]
                if ready or now - following["seen"] >= health_model.ROLLOUT_WAIT_SECONDS:
                    following["start"] = window_from = now
                window = None      # this reading still holds data from before the change took effect
            if window is None:
                print(f"[{timestamp}] {replicas:.0f} pod(s): waiting for {nfr_metrics.MIN_CLEAN_SECONDS}s of data "
                      "from after the change.")
                stats["no_clean_data"] += 1
                anomaly_streak = 0
                time.sleep(INTERVAL_SECONDS)
                continue
            if not svm_hpa:      # svm-hpa appended it above, before the capacity question
                history.append((now, throughput))
                while history and now - history[0][0] > TREND_WINDOW_SECONDS:
                    history.popleft()

            # Data quality gate: not enough traffic for a meaningful evaluation.
            if throughput < MIN_THROUGHPUT_RPS:
                print(f"[{timestamp}] Low traffic ({throughput:.2f} rps) — skipping prediction.")
                stats["skipped_low_traffic"] += 1
                anomaly_streak = 0
                rewake_pending = False
                time.sleep(INTERVAL_SECONDS)
                continue

            # One model for every replica count: the count is an input, and each count keeps its own
            # healthy band (below it = over-provisioned, above it = overloaded; latency above the safe level or
            # errors = broken). The score (since v10, A28): 0..1 healthy, below 0 the distance from healthy.
            prediction, score = evaluate(bundle, judged)
            stats["evaluated"] += 1
            print(
                f"rps: {throughput:.1f} ({reading['rps_per_pod']:.1f}/pod), p95: {reading['latency_p95']:.3f}s, "
                f"errors: {100 * reading['error_rate']:.1f}%, replicas: {replicas:.0f} "
                f"(ready {reading.get('ready_replicas') or 0:.0f}), prediction: {prediction} (score {score:+.3f})"
                + (f" [judged at the model's {judged['replicas']:.0f} pod(s): hold {pod_count.HOLD['count']}]"
                   if judged is not reading else "")
            )

            follow = None
            judged_run = False
            # svm-hpa (A39.3): with the load outside the band the score is below 0 at any latency, so nothing can be
            # judged yet; the HPA was asked above, and the judgement goes on at the new count.
            if following is not None and target is None:
                points = following["points"]
                points.append((now - following["start"], score))
                follow = health_model.judge_trajectory(bundle, points)
                if follow != "WAIT":
                    judged_run = bool(following.get("agent_run"))
                    following = None
            if judged_run and agent_run is not None:
                # the agent's action, judged as any change (the verification's rule on post-change data), from the
                # moment it was applied (A40: until 3/12 from the end of the agent's thread); recorded in the recent
                # actions and incident_log.csv once the agent's run has ended (it may still be writing its answer)
                what = "; ".join(agent_run["actions"])
                detail = f"{follow} (judged by the detector on data since the action: {_trajectory_text(points)})"
                if agent_run["pods"]:
                    detail += f"; the autoscaler changed the pods meanwhile ({', '.join(agent_run['pods'])})"
                if follow == "STABLE":
                    verdict = (("STABLE", detail, round(now - agent_run["acted_at"]), round(score, 4)), {})
                    rewakes_in_a_row = 0
                    cooldown_until = now + AGENT_COOLDOWN_SECONDS
                    print(f"[{timestamp}] The agent's {what}: STABLE.")
                else:
                    again = rewakes_in_a_row < MAX_REWAKES
                    verdict = (("UNSTABLE", detail, None, round(score, 4)), {"rewake": again})
                    if again:
                        rewakes_in_a_row += 1
                        rewake_pending = True
                    else:
                        rewakes_in_a_row = 0
                        cooldown_until = now + AGENT_COOLDOWN_SECONDS
                    print(f"[{timestamp}] The agent's {what}: {follow}"
                          + (f": ο Agent ξαναξυπνά ({rewakes_in_a_row}/{MAX_REWAKES})." if again else "."))
                if agent_run["record"] is not None:
                    finish_run(agent_run["record"], *verdict[0], **verdict[1])
                    agent_run = None
                else:
                    agent_run["verdict"] = verdict
                    print(f"[{timestamp}] (recorded once the agent's run ends)")

            if fell is not None and not dry_run:
                if runner.busy() or agent_run is not None:
                    print(f"[{timestamp}] The model's count fell from {fell[0]} to {fell[1]} under the agent's hold; "
                          "the agent is busy, so it is woken once it is free.")
                else:
                    # v17 (A49): the agent decides what its hold becomes; the next wake-up of this kind needs a
                    # further fall
                    with pod_count.LOCK:
                        pod_count.HOLD["svm_at_decision"] = fell[1]
                    pod_count.notify("model_fell", "the health model",
                                     f"the health model's count fell from {fell[0]} to {fell[1]} under the hold of "
                                     f"{pod_count.HOLD['count']} pods; the agent is woken")
                    pod_count.log_event(f"the health model's count fell from {fell[0]} to {fell[1]} under your hold "
                                        f"of {pod_count.HOLD['count']}; the monitor woke you")
                    stats["model_fell_wakes"] += 1
                    stats["triggers"] += 1
                    anomaly_streak = 0
                    trend = load_trend(history)
                    print(f"\n[{timestamp}] THE MODEL'S COUNT FELL UNDER THE AGENT'S HOLD: {fell[0]} -> {fell[1]} "
                          f"(hold {pod_count.HOLD['count']}).")
                    runner.start(json.dumps({**reading, "window": window, "score": round(score, 4),
                                             "explanation": health_model.explain(bundle, judged),
                                             "load_trend_rps_per_min": round(trend, 1) if trend is not None else None,
                                             "wake_reason": "model_fell", "model_count_before": fell[0],
                                             **_hold_fields()}))
                    print(f"[{timestamp}] The agent decides on its hold; the monitor waits for its decision.")
                    time.sleep(INTERVAL_SECONDS)
                    continue

            # A51.11 (22/12, the user: "if it is capacity, the pod at once; otherwise wait three readings for the agent"):
            # an anomaly inside the band asks the model about the load that is coming (variants.coming_target). Not while
            # an action or a hold of the agent is open, nor for a re-wake: those are the agent's.
            if (svm_hpa and target is None and prediction == -1 and follow != "WAIT" and not judged_run
                    and not rewake_pending and agent_run is None and not (runner is not None and runner.busy())
                    and not pod_count.hold_active()):
                if pending is None:
                    trend = load_trend(history)
                    target = variants.coming_target(bundle, judged, trend)
                    if target is not None:
                        pod_count.set_model(target)
                        pod_count.take_request()          # this loop's own request, handled here
                        pending = {"target": target, "at": now, "coming": True}
                        stats["capacity_requests"] += 1
                        stats["coming_requests"] += 1
                        print(f"[{timestamp}] Capacity: anomalous, and the load is rising {trend:.1f} rps/min: "
                              f"{throughput:.1f} rps now, ~{throughput + trend * variants.REACTION_MINUTES:.0f} in "
                              f"{variants.REACTION_MINUTES:g} min, more than {replicas:.0f} pod(s) hold: "
                              f"{replicas:.0f} -> {target} requested from the HPA.")
                elif pending.get("coming"):
                    target = pending["target"]            # asked at an earlier reading: the pod is on its way
                    print(f"[{timestamp}] Capacity: {target} pod(s) asked {now - pending['at']:.0f}s ago, waiting for "
                          "the HPA.")

            if svm_hpa and target is not None:
                anomaly_streak = 0     # capacity, the HPA's: not a reason to wake the agent
            elif prediction == -1:
                stats["anomalous"] += 1
                anomaly_streak += 1
            else:
                anomaly_streak = 0
                rewake_pending = False
                rewakes_in_a_row = 0
            if follow == "WAIT":
                anomaly_streak = 0     # anomalous but moving towards healthy since the change, or too early to tell
                stats["follow_waits"] += 1
            elif follow is not None and follow.startswith("UNSTABLE") and not judged_run and target is None:
                anomaly_streak = max(anomaly_streak, ANOMALY_STREAK_REQUIRED)   # the rule has confirmed it
                stats["follow_unstable"] += 1
            cooldown_left = cooldown_until - time.monotonic()
            rewake_now = rewake_pending and prediction == -1 and follow != "WAIT"
            should_trigger = rewake_now or (anomaly_streak >= ANOMALY_STREAK_REQUIRED and cooldown_left <= 0)

            if dry_run:
                csv_writer.writerow({
                    "timestamp": timestamp,
                    **{name: reading.get(name) for name in LOGGED_METRICS},
                    "window": window,
                    "prediction": prediction,
                    "score": round(score, 4),
                    "streak": anomaly_streak,
                    "follow": follow or "",
                    "would_trigger": should_trigger,
                    "desired": DESIRED["replicas"] if svm_hpa else "",
                })
                csv_file.flush()

            if prediction != -1:
                settled = (f" The change to {replicas:.0f} pod(s) is healthy." if follow == "STABLE" and not judged_run
                           else "")
                print(f"[{timestamp}]  Normal operation.{settled}")
                time.sleep(INTERVAL_SECONDS)
                continue

            if follow == "WAIT":
                print(f"[{timestamp}] Pods changed to {replicas:.0f}, {following['points'][-1][0]:.0f}s of data since "
                      "— anomalous, following the change (WAIT: not worse; improving, or under 30 s of readings to "
                      "tell).")
                time.sleep(INTERVAL_SECONDS)
                continue
            if follow is not None and not judged_run:
                print(f"[{timestamp}] Pods changed to {replicas:.0f}: {follow}.")

            if svm_hpa and target is not None:
                time.sleep(INTERVAL_SECONDS)       # capacity: asked of the HPA above
                continue
            if svm_hpa and runner is not None and (runner.busy() or agent_run is not None) and should_trigger:
                # A39.3: one agent at a time; the anomaly is inside the band, so it is the running one's
                stats["agent_busy"] += 1
                print(f"[{timestamp}] Anomaly inside the band; the agent is already working "
                      f"({now - runner.started_at:.0f}s), so it is not woken again.")
                time.sleep(INTERVAL_SECONDS)
                continue
            if (should_trigger and not rewake_now and variants.ROLE == "after-hpa"
                    and variants.capacity_explains(bundle, reading, load_trend(history))):
                # A38 4.1: over- or under-provisioning is the HPA's job; the streak goes on, no cooldown starts
                stats.setdefault("left_to_hpa", 0)
                stats["left_to_hpa"] += 1
                print(f"[{timestamp}] Anomaly confirmed, explained by capacity: left to the HPA "
                      f"({reading['throughput']:.1f} rps on {replicas:.0f} pod(s), p95 {reading['latency_p95']:.2f} s).")
                time.sleep(INTERVAL_SECONDS)
                continue
            if not should_trigger:
                if anomaly_streak >= ANOMALY_STREAK_REQUIRED:
                    print(f"[{timestamp}] Anomaly confirmed, but agent cooldown has {cooldown_left:.0f}s left.")
                else:
                    print(
                        f"[{timestamp}] Anomalous reading {anomaly_streak}/"
                        f"{ANOMALY_STREAK_REQUIRED} — waiting for confirmation."
                    )
                time.sleep(INTERVAL_SECONDS)
                continue

            anomaly_streak = 0
            rewake_pending = False
            stats["triggers"] += 1
            stats["rewakes"] += rewake_now
            explanation = health_model.explain(bundle, judged)

            print(f"\n[{timestamp}] {'RE-WAKE: the last action did not help' if rewake_now else 'ANOMALY DETECTED!'}")
            print(f"Score {score:+.3f}: " + "; ".join(explanation))

            if dry_run:
                print("🧪 [DRY RUN] The agent would be woken up now — not calling it.")
            elif svm_hpa:
                # A39.3: in its thread; A40 §1: the monitor waits for its action, then judges it (above).
                trend = load_trend(history)
                runner.start(json.dumps({**reading, "window": window, "score": round(score, 4),
                                         "explanation": explanation,
                                         "load_trend_rps_per_min": round(trend, 1) if trend is not None else None,
                                         "wake_reason": "anomaly", **_hold_fields()}))
                print(f"[{timestamp}] The agent investigates; the monitor waits for its decision.")
                time.sleep(INTERVAL_SECONDS)
                continue
            else:
                trend = load_trend(history)
                # window: the reading's span, "1m" or the seconds since the last change took effect (A32.1); the
                # agent's prompt states it (v14, A33)
                metrics_json = json.dumps({**reading, "window": window, "score": round(score, 4), "explanation": explanation,
                                           "load_trend_rps_per_min": round(trend, 1) if trend is not None else None})
                print("Αναμονή ολοκλήρωσης ενεργειών από τον Agent...")
                try:
                    resolved, rewake, verdict, changed_at, rolled_back = _outcome(trigger_ai_agent(metrics_json))
                except Exception as e:
                    # trigger_ai_agent already survives LLM errors; this catches anything else around it
                    # (e.g. a failed write of incident_log.csv). Without it one such error would end
                    # monitoring in the middle of an experiment. (Added 2026-10-11.)
                    stats["agent_errors"] += 1
                    print(f"⚠️ Agent run failed outside the agent: {type(e).__name__}: {e}. Monitoring continues.")
                    resolved, rewake, verdict, changed_at, rolled_back = False, False, "", None, False

                # The verification watched the change of this run (STABLE, or UNSTABLE with a re-wake): the next
                # reading is judged as usual, the change is not followed again, and the readings hold only data from
                # after it took effect (A32.1). Not after an unverifiable action or no action. The rollback of a failed
                # scale-down (code restored the pod count, nothing watched it) is followed from here: the count is
                # again the one of the reading before the run, so the comparison of counts above cannot see it (until
                # 2026-11-10 it was not followed, and its 1 m readings held the minute with fewer pods).
                if verdict and (resolved or rewake):
                    last_replicas = None
                    following = None
                    if changed_at is not None:
                        window_from = changed_at
                elif rolled_back:
                    following = {"seen": time.monotonic(), "start": None, "points": []}
                    window_from = None
                    stats["followed"] += 1
                now = datetime.now().strftime('%H:%M:%S')
                if resolved:
                    rewakes_in_a_row = 0
                    print(f"\n[{now}]  Το πρόβλημα επιλύθηκε από τον Agent. Επανεκκίνηση παρακολούθησης.")
                elif rewake and rewakes_in_a_row < MAX_REWAKES:
                    rewakes_in_a_row += 1
                    rewake_pending = True
                    print(f"\n[{now}] {verdict}: ο Agent ξαναξυπνά αν η επόμενη μέτρηση είναι ακόμα ανωμαλία "
                          f"({rewakes_in_a_row}/{MAX_REWAKES}).")
                else:
                    rewakes_in_a_row = 0
                    print(f"\n[{now}] Ο Agent δεν επιβεβαίωσε επίλυση. Επανεκκίνηση παρακολούθησης.")

            if not rewake_pending:
                cooldown_until = time.monotonic() + AGENT_COOLDOWN_SECONDS
                print(f"Agent cooldown {AGENT_COOLDOWN_SECONDS}s (monitoring continues).")
            time.sleep(INTERVAL_SECONDS)
    except KeyboardInterrupt:
        print("\n⏹️ Monitoring stopped by user.")
    finally:
        print_summary(stats, started_at, dry_run)
        if server is not None:
            server.shutdown()
        if dry_run:
            csv_file.close()


def _stop_on_sigterm(*_):
    # The experiment scripts stop controllers with SIGTERM (background jobs of a
    # non-interactive shell ignore SIGINT). Treat it like Ctrl+C so the summary prints.
    raise KeyboardInterrupt


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, _stop_on_sigterm)
    parser = argparse.ArgumentParser(description="ML anomaly monitor that wakes the AIOps agent.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Evaluate and log anomalies without calling the agent (no LLM calls, no cluster changes).",
    )
    run_monitor(dry_run=parser.parse_args().dry_run)
