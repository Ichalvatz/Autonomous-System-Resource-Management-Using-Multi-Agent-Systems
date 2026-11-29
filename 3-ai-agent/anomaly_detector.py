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
DESIRED_PORT = int(os.getenv("AIOPS_DESIRED_PORT", "9464"))
DESIRED = {"replicas": None}


class _DesiredHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        value = DESIRED["replicas"]
        if self.path.split("?")[0] != "/desired":
            self.send_response(404)
            self.end_headers()
            return
        if value is None:
            self.send_response(503)
            self.end_headers()
            return
        body = json.dumps({"replicas": value}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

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
              f"HPA, {stats['capacity_not_applied']} not within {health_model.ROLLOUT_WAIT_SECONDS}s)")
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


def run_monitor(dry_run=False):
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
    else:
        from agent import trigger_ai_agent

    print("✅ Model loaded. Starting continuous monitoring...")

    stats = {
        "evaluated": 0, "anomalous": 0, "triggers": 0, "rewakes": 0,
        "followed": 0, "follow_waits": 0, "follow_unstable": 0, "no_clean_data": 0,
        "skipped_low_traffic": 0, "skipped_missing": 0, "agent_errors": 0,
    }
    svm_hpa = variants.ROLE == "svm-hpa"
    server = None
    if svm_hpa:
        stats.update(capacity_requests=0, capacity_applied=0, capacity_not_applied=0)
        # The count at the start, from the deployment itself: with no traffic yet there is no reading, and KEDA must
        # not get a 503 (its fallback would ask for 5 pods; seen in the first check, 2026-11-29).
        DESIRED["replicas"] = None
        for _ in range(30):
            DESIRED["replicas"] = nfr_metrics.fetch_replicas()
            if DESIRED["replicas"] is not None or dry_run:
                break
            time.sleep(2)
        if not dry_run:
            server = start_desired_server()
            print(f"svm-hpa: the model's pod count is served at http://127.0.0.1:{DESIRED_PORT}/desired (KEDA -> HPA).")
    pending = None       # svm-hpa: {"target", "at"}, a count asked of the HPA and not yet seen in the readings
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
            if svm_hpa:
                if DESIRED["replicas"] is None:
                    DESIRED["replicas"] = int(round(replicas))     # the count at the start: nothing to change yet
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

            # A pod-count change no verification watched (A32): followed with the verification's rule on post-change
            # data, from the reading that shows its pods ready (or after ROLLOUT_WAIT_SECONDS: a pod may never become
            # ready). After a run of the agent whose verification watched its change, last_replicas is None here.
            if last_replicas is not None and replicas != last_replicas:
                following = {"seen": now, "start": None, "points": []}
                window_from = None
                stats["followed"] += 1
            last_replicas = replicas
            if following is not None and following["start"] is None:
                if ((reading.get("ready_replicas") or 0) >= replicas
                        or now - following["seen"] >= health_model.ROLLOUT_WAIT_SECONDS):
                    following["start"] = window_from = now
                window = None      # this reading still holds data from before the change took effect
            if window is None:
                print(f"[{timestamp}] {replicas:.0f} pod(s): waiting for {nfr_metrics.MIN_CLEAN_SECONDS}s of data "
                      "from after the change.")
                stats["no_clean_data"] += 1
                anomaly_streak = 0
                time.sleep(INTERVAL_SECONDS)
                continue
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
            prediction, score = evaluate(bundle, reading)
            stats["evaluated"] += 1
            print(
                f"rps: {throughput:.1f} ({reading['rps_per_pod']:.1f}/pod), p95: {reading['latency_p95']:.3f}s, "
                f"errors: {100 * reading['error_rate']:.1f}%, replicas: {replicas:.0f} "
                f"(ready {reading.get('ready_replicas') or 0:.0f}), prediction: {prediction} (score {score:+.3f})"
            )

            follow = None
            if following is not None:
                following["points"].append((now - following["start"], score))
                follow = health_model.judge_trajectory(bundle, following["points"])
                if follow != "WAIT":
                    following = None

            if prediction == -1:
                stats["anomalous"] += 1
                anomaly_streak += 1
            else:
                anomaly_streak = 0
                rewake_pending = False
                rewakes_in_a_row = 0
            if follow == "WAIT":
                anomaly_streak = 0     # anomalous but moving towards healthy since the change, or too early to tell
                stats["follow_waits"] += 1
            elif follow is not None and follow.startswith("UNSTABLE"):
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
                settled = f" The change to {replicas:.0f} pod(s) is healthy." if follow == "STABLE" else ""
                print(f"[{timestamp}]  Normal operation.{settled}")
                time.sleep(INTERVAL_SECONDS)
                continue

            if follow == "WAIT":
                print(f"[{timestamp}] Pods changed to {replicas:.0f}, {following['points'][-1][0]:.0f}s of data since "
                      "— anomalous, following the change (WAIT: not worse; improving, or under 30 s of readings to "
                      "tell).")
                time.sleep(INTERVAL_SECONDS)
                continue
            if follow is not None:
                print(f"[{timestamp}] Pods changed to {replicas:.0f}: {follow}.")

            if svm_hpa and (anomaly_streak >= variants.CAPACITY_STREAK or rewake_now):
                # A39: a confirmed anomaly with the load outside the current count's band is capacity: the model's
                # count goes to the HPA (no agent, no cooldown); inside the band it falls through to the agent below,
                # which still needs ANOMALY_STREAK_REQUIRED readings (A39.1: CAPACITY_STREAK may be smaller).
                # A39.2 (29/11): a re-wake asks the same question first. The agent has no scale tool, so with the load
                # outside the band the re-wake is the HPA's (live 29/11 14:57: the re-wake went to the agent, which
                # answered "capacity, left to the autoscaler", and the request came 3 readings later, ~100 s late).
                target = variants.capacity_target(bundle, reading, load_trend(history))
                if target is not None:
                    if rewake_now:
                        rewake_pending = False
                        print(f"[{timestamp}] The last action's verification ended UNSTABLE with the load outside the "
                              f"band: capacity, not a re-wake.")
                    if pending is not None:
                        print(f"[{timestamp}] Capacity: {pending['target']} pod(s) asked "
                              f"{now - pending['at']:.0f}s ago, waiting for the HPA.")
                    elif target != int(round(replicas)):
                        DESIRED["replicas"] = target
                        pending = {"target": target, "at": now}
                        stats["capacity_requests"] += 1
                        anomaly_streak = 0
                        print(f"[{timestamp}] Capacity: {throughput:.1f} rps is outside the healthy band of "
                              f"{replicas:.0f} pod(s): {replicas:.0f} -> {target} requested from the HPA.")
                    else:
                        print(f"[{timestamp}] Capacity: {throughput:.1f} rps is above every band and "
                              f"{replicas:.0f} pod(s) is the maximum; nothing to add.")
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
            explanation = health_model.explain(bundle, reading)

            print(f"\n[{timestamp}] {'RE-WAKE: the last action did not help' if rewake_now else 'ANOMALY DETECTED!'}")
            print(f"Score {score:+.3f}: " + "; ".join(explanation))

            if dry_run:
                print("🧪 [DRY RUN] The agent would be woken up now — not calling it.")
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
