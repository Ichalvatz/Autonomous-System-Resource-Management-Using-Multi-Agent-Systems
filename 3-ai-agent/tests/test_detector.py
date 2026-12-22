"""
The detector loop (anomaly_detector.run_monitor): its gates, the follow of a pod-count change, cooldown, re-wake,
dry-run log and error handling.

The model and Prometheus are replaced: a fake verdict (anomaly when p95 > 0.35 s or errors > 1%) stands in for
the One-Class SVM, readings come from a list, and a fake clock replaces time, so a 2-minute scenario runs in
milliseconds. (The model itself is checked by train_health_baseline.py's probes, not here.) Added 2026-10-11;
rewritten 2026-10-22 for phase 2 (NFR readings, one model, re-wake after a verification that saw no improvement);
2026-11-02 (A32): a pod-count change is followed with the verification's rule instead of skipped for 90 s.

Run from the repo root:  .venv/bin/python3 -m pytest 3-ai-agent/tests -q
"""
import csv
import json
import os
import sys
import types
from unittest import mock

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import anomaly_detector as ad  # noqa: E402

BUNDLE = {"model_type": "fake", "features": [], "gamma": 0.2, "bands": {1: [1, 80]},
          "window_noise": {"step": {"30": 0.05, "120": 0.05}, "span": {"50": 0.05, "120": 0.05}},
          "params": {"safe_p95": 0.25, "nfr_p95": 0.35, "safe_errors": 0.001, "nfr_errors": 0.01}}


def reading(p95=0.1, rps=40.0, reps=1, err=0.0):
    return {"throughput": rps, "rps_per_pod": rps / reps, "latency_p95": p95, "error_rate": err,
            "replicas": float(reps), "ready_replicas": float(reps), "avg_cpu_per_pod": 0.3, "timestamp": "x"}


N = reading()                    # normal
A = reading(p95=1.0)             # anomalous
OUT = reading(p95=0.01, err=1.0)  # no ready pod: every request is a fast 503 from the ingress
MISSING = None
LOW = reading(p95=1.0, rps=0.5)  # anomalous, but below the 1 rps gate


def fake_evaluate(_bundle, m):
    """Anomalous above the NFRs, with a distance that grows with p95 (p95 1.0 s -> -0.5), so a trajectory has a
    direction; healthy 0.1."""
    if m["latency_p95"] > 0.35 or m["error_rate"] > 0.01:
        return -1, -0.5 * max(m["latency_p95"], 1.0 if m["error_rate"] > 0.01 else 0.0)
    return 1, 0.1


class Clock:
    def __init__(self):
        self.t = 1000.0

    def monotonic(self):
        return self.t

    def sleep(self, seconds):
        self.t += seconds


def run(readings, dry_run=False, trigger=None, csv_path=None, windows=None, monitor_kw=None):
    """Run the real loop over these readings (one per 10 s, the first at t = 1000); return the fake trigger_ai_agent.
    windows: a list that receives the window of every reading the loop asked for."""
    it = iter(readings)

    def fetch(window="1m"):
        try:
            r = next(it)
        except StopIteration:
            raise KeyboardInterrupt  # what Ctrl+C / SIGTERM does: ends the loop, prints the summary
        if windows is not None:
            windows.append(window)
        return r

    clock = Clock()
    agent_module = types.ModuleType("agent")
    agent_module.trigger_ai_agent = trigger or mock.Mock(return_value={"resolved": True, "rewake": False})
    with mock.patch.object(ad, "read_metrics", side_effect=fetch), \
         mock.patch.object(ad, "load_model", return_value=BUNDLE), \
         mock.patch.object(ad, "evaluate", side_effect=fake_evaluate), \
         mock.patch.object(ad.health_model, "explain", return_value=["p95 latency 1.00 s is above ..."]), \
         mock.patch.object(ad, "time", types.SimpleNamespace(monotonic=clock.monotonic, sleep=clock.sleep)), \
         mock.patch.object(ad, "DRY_RUN_CSV", str(csv_path) if csv_path else ad.DRY_RUN_CSV), \
         mock.patch.dict(sys.modules, {"agent": None if dry_run else agent_module}):
        ad.run_monitor(dry_run=dry_run, **(monitor_kw or {}))
    return agent_module.trigger_ai_agent


def test_three_anomalies_in_a_row_wake_the_agent():
    assert run([A, A, N, A, A]).call_count == 0            # never 3 in a row
    trigger = run([N, A, A, A])
    assert trigger.call_count == 1
    sent = json.loads(trigger.call_args.args[0])          # the agent gets the reading as JSON,
    assert sent["latency_p95"] == 1.0 and sent["score"] == -0.5 and sent["explanation"]   # with score and why


@pytest.mark.parametrize("gap", [MISSING, LOW, N])
def test_a_skip_or_a_normal_reading_resets_the_streak(gap):
    assert run([A, A, gap, A, A]).call_count == 0


def test_an_outage_is_an_anomaly_not_low_traffic():
    # No ready pod: the ingress answers every request with a fast 503. The throughput stays (all statuses count).
    assert run([N, OUT, OUT, OUT]).call_count == 1


def test_cooldown_blocks_a_new_wake_up_for_60_s_but_monitoring_continues():
    # Woken at the 3rd reading (t = 20 s); the cooldown ends 60 s later, at the 9th reading.
    assert run([A] * 8).call_count == 1
    assert run([A] * 9).call_count == 2


# After a change (A32, A32.1, 2026-11-02; until v12 every pod-count change was skipped for 90 s) the readings hold only
# data since it took effect, the first one 20 s after it. A pod-count change the agent's verification did not watch
# (here: a person or a script, no agent run) is followed with the verification's rule from the reading that shows its
# pods ready: that reading and the next (10 s of data) wait, the third (20 s) is the first one judged.
A2 = reading(p95=1.0, reps=2)                       # anomalous at 2 pods, score -0.5
N2 = reading(reps=2)


def test_after_a_change_the_readings_hold_only_post_change_data():
    windows = []
    run([N, N2, N2, N2, N2, N2, N2, N2, N2], windows=windows)
    # the change is seen (and its pods ready) at t = 1010: 20 s later the first reading of it, its window growing
    assert windows == ["1m", "1m", "1m", "20s", "30s", "40s", "50s", "1m", "1m"]


def test_a_change_to_a_healthy_state_is_judged_at_once():
    # The first reading of post-change data is healthy: the change is settled, and 3 anomalies after it wake the agent.
    assert run([N, N2, N2, N2, A2, A2]).call_count == 0
    assert run([N, N2, N2, N2, A2, A2, A2]).call_count == 1


def test_a_change_moving_towards_healthy_waits_and_does_not_wake():
    # The distance falls every 10 s (by more than the noise), then healthy.
    improving = [reading(p95=p, reps=2) for p in (3.0, 2.6, 2.2, 1.8, 1.4, 1.0, 0.8, 0.6, 0.4)]
    assert run([N] + improving + [N2]).call_count == 0


def test_a_change_that_gets_worse_wakes_at_once():
    # From the first reading of post-change data (-0.5) to the next (-1.0): worse.
    assert run([N, A2, A2, A2]).call_count == 0
    assert run([N, A2, A2, A2, reading(p95=2.0, reps=2)]).call_count == 1


def test_a_change_that_does_not_improve_wakes_after_three_readings_without_a_rise():
    # A flat -0.5 from the first reading of post-change data (+20 s): not improving at +50 s, the 6th reading at 2 pods.
    assert run([N] + [A2] * 5).call_count == 0
    assert run([N] + [A2] * 6).call_count == 1


@pytest.mark.parametrize("outcome, calls", [
    ({"resolved": True, "rewake": False, "verdict": "STABLE"}, 2),            # watched: judged as usual
    ({"resolved": False, "rewake": False, "verdict": "UNSTABLE: worse"}, 1),  # not watched to the end: followed
    ({"resolved": True, "rewake": False}, 1),                 # no action, so a change by someone else: followed
])
def test_a_change_the_verification_watched_is_not_followed_again(outcome, calls):
    # The agent scaled 1 -> 2 at the 3rd reading, then the score moves back towards healthy, slowly. Watched: the
    # readings at 2 pods are judged as usual, so the cooldown (60 s) is all that holds a second wake-up. Not watched:
    # followed, and a distance that falls every 10 s waits.
    trigger = mock.Mock(return_value=outcome)
    improving = [reading(p95=p, reps=2) for p in (3.0, 2.6, 2.2, 1.8, 1.4, 1.0, 0.8, 0.6)]
    assert run([A, A, A] + improving, trigger=trigger).call_count == calls


@pytest.mark.parametrize("rolled_back, calls", [(True, 1), (False, 2)])
def test_the_rollback_of_a_failed_scale_down_is_followed(rolled_back, calls):
    # 3 pods, the agent scaled 3 -> 2, the verification said UNSTABLE and code restored 3: the readings show 3 pods
    # before and after, so only the agent's "rolled_back" tells the detector that the pods changed. Followed: a
    # distance that falls every 10 s waits. (Without it the readings are judged as usual and the agent is woken
    # again when the cooldown ends; until 2026-11-10 that is what happened after a rollback.)
    outcome = {"resolved": False, "rewake": False, "verdict": "UNSTABLE: worse", "rolled_back": rolled_back}
    trigger = mock.Mock(return_value=outcome)
    A3 = reading(p95=1.0, reps=3)
    improving = [reading(p95=p, reps=3) for p in (3.0, 2.6, 2.2, 1.8, 1.4, 1.0, 0.8, 0.6)]
    windows = []
    assert run([A3, A3, A3] + improving, trigger=trigger, windows=windows).call_count == calls
    if rolled_back:      # post-change data only: the pods are ready at the first reading after the run
        assert windows[3:] == ["1m", "1m", "20s", "30s", "40s", "50s", "1m", "1m"]


def test_after_a_verified_action_the_readings_hold_only_data_since_its_rollout():
    # The agent acted at the 3rd reading (t = 1020) and its rollout converged then (changed_at, the same monotonic
    # clock): the next reading has 10 s of data and waits, then the window grows from 20 s to the usual minute.
    trigger = mock.Mock(return_value={"resolved": True, "rewake": False, "verdict": "STABLE", "changed_at": 1020.0})
    windows = []
    run([A, A, A] + [N2] * 7, trigger=trigger, windows=windows)
    assert windows[3:] == ["1m", "20s", "30s", "40s", "50s", "1m", "1m"]
    assert trigger.call_count == 1


def test_a_failed_verification_rewakes_at_once_without_streak_or_cooldown():
    # The agent scaled 1 -> 2 and the verification saw no improvement: the next anomalous reading wakes it again,
    # even though the replica count just changed and the cooldown has not passed.
    outcome = {"resolved": False, "rewake": True, "verdict": "UNSTABLE: not improving"}
    trigger = mock.Mock(side_effect=[outcome, {"resolved": True, "rewake": False}])
    assert run([A, A, A, reading(p95=1.0, reps=2)], trigger=trigger).call_count == 2


def test_rewakes_stop_after_max_in_a_row():
    outcome = {"resolved": False, "rewake": True, "verdict": "UNSTABLE: worse"}
    trigger = mock.Mock(return_value=outcome)
    # 1 normal wake-up + MAX_REWAKES re-wakes; then the 60 s cooldown applies again.
    assert run([A] * (3 + ad.MAX_REWAKES + 2), trigger=trigger).call_count == 1 + ad.MAX_REWAKES


def test_a_normal_reading_cancels_a_pending_rewake():
    outcome = {"resolved": False, "rewake": True, "verdict": "UNSTABLE: not improving"}
    trigger = mock.Mock(return_value=outcome)
    assert run([A, A, A, N, A], trigger=trigger).call_count == 1


def test_a_bare_bool_from_the_agent_still_works():
    assert run([A, A, A], trigger=mock.Mock(return_value=True)).call_count == 1


def test_an_error_around_the_agent_does_not_stop_monitoring(capsys):
    trigger = mock.Mock(side_effect=[OSError("incident_log.csv: disk full"), {"resolved": True}])
    run([A] * 9, trigger=trigger)
    assert trigger.call_count == 2                        # the loop went on after the first run raised
    out = capsys.readouterr().out
    assert "Agent run failed outside the agent: OSError" in out and "Agent runs that raised:      1" in out


def test_dry_run_logs_every_evaluated_reading_and_never_imports_the_agent(tmp_path):
    path = tmp_path / "dry_run_readings.csv"
    path.write_text("earlier run\n")
    run([N, A, A, A, MISSING], dry_run=True, csv_path=path)   # sys.modules["agent"] = None: an import would fail
    rows = list(csv.DictReader(open(path)))
    assert [r["prediction"] for r in rows] == ["1", "-1", "-1", "-1"]   # the missing reading is not logged
    assert [r["would_trigger"] for r in rows] == ["False", "False", "False", "True"]
    assert list(rows[0])[1:1 + len(ad.LOGGED_METRICS)] == ad.LOGGED_METRICS
    assert [r["follow"] for r in rows] == ["", "", "", ""]                # no pod-count change to follow
    kept = [p for p in os.listdir(tmp_path) if p.startswith("dry_run_readings_")]
    assert len(kept) == 1 and open(tmp_path / kept[0]).read() == "earlier run\n"   # never overwritten


def test_paths_do_not_depend_on_the_working_directory():
    for path in (ad.MODEL_FILENAME, ad.DRY_RUN_CSV):
        assert os.path.isabs(path) and os.path.dirname(path) == os.path.join(ad.REPO_ROOT, "5-ml-training")


def test_load_trend_is_the_slope_over_the_last_minute():
    assert ad.load_trend([(0, 100), (10, 100)]) is None                       # too few readings
    assert ad.load_trend([(t, 100 + t / 3) for t in range(0, 60, 10)]) == pytest.approx(20.0)   # +20 rps/min
    assert ad.load_trend([(t, 50.0) for t in range(0, 60, 10)]) == pytest.approx(0.0)


def test_the_agent_gets_the_load_trend():
    ramp = [reading(p95=1.0, rps=100 + 5 * i) for i in range(6)]          # +5 rps every 10 s = +30 rps/min
    trigger = run([N, N, N] + ramp)
    sent = json.loads(trigger.call_args.args[0])
    assert sent["load_trend_rps_per_min"] > 0


# v16 (A39, 2026-11-29): AIOPS_ROLE=svm-hpa. The load outside the current count's band is capacity: the detector asks
# the HPA (through /desired) for the model's count; inside the band an anomaly wakes the agent. A39.3 (same day): the
# capacity question at every reading, first (1 reading outside the band, A39.1), and the agent in the background
# (FakeRunner here), its action judged by the detector. The model's rule is replaced by "a pod serves 80 rps".
OVER_A = reading(p95=1.0, rps=95.0)      # anomalous and outside the band of 1 pod
AT2 = reading(p95=0.1, rps=95.0, reps=2)


def fake_target(_bundle, r, _trend):
    return None if r["throughput"] <= 80 * r["replicas"] else int(r["replicas"]) + 1


class FakeRunner:
    """The agent's thread: busy for `busy` readings after start(), then its run record (actions as given). acts_after
    (A40): the reading after start() at which its action is applied (None: seen only with the record); on_act: what
    the action does."""

    def __init__(self, busy=0, actions=("restart",), acts_after=None, on_act=None):
        self.busy_for, self.actions, self.starts, self.left, self.started_at = busy, list(actions), [], None, None
        self.acts_after, self.on_act, self.readings, self.acted_at = acts_after, on_act, 0, None

    def start(self, metrics_json):
        self.starts.append(json.loads(metrics_json))
        self.left, self.started_at, self.readings, self.acted_at = self.busy_for, ad.time.monotonic(), 0, None

    def busy(self):
        return self.left is not None

    def _maybe_act(self):
        if self.acted_at is None and self.acts_after is not None and self.readings >= self.acts_after and self.actions:
            self.acted_at = ad.time.monotonic()
            if self.on_act:
                self.on_act()

    def take(self):
        if self.left is None:
            return None
        self._maybe_act()
        self.readings += 1
        if self.left > 0:
            self.left -= 1
            return None
        self.left = None
        if self.acted_at is None and self.actions:
            self.acted_at = ad.time.monotonic()
            if self.on_act:
                self.on_act()
        return {"actions": list(self.actions), "response": "Root cause: a stuck job.", "agent_error": "",
                "acted_at": self.acted_at}

    def acted(self):
        if self.left is None or self.acted_at is None:
            return None
        return list(self.actions), self.acted_at


def run_svm_hpa(readings, runner=None, rollout=True, target=fake_target, start_count=1, hold=None,
                coming=lambda _bundle, _r, _trend: None, **kw):
    """hold (v17): (count, the model's count at the agent's decision), set right after the detector's reset."""
    runner = runner or FakeRunner()
    finish = mock.Mock()
    real_reset = ad.pod_count.reset

    def reset():
        real_reset()
        if hold:
            ad.pod_count.HOLD.update(count=hold[0], since=1765965600.0, svm_at_decision=hold[1], message="slow")

    with mock.patch.object(ad.variants, "ROLE", "svm-hpa"), \
         mock.patch.object(ad.variants, "capacity_target", side_effect=target), \
         mock.patch.object(ad.variants, "coming_target", side_effect=coming), \
         mock.patch.object(ad.pod_count, "reset", side_effect=reset), \
         mock.patch.object(ad, "start_desired_server", return_value=mock.Mock()), \
         mock.patch.object(ad.nfr_metrics, "fetch_replicas", return_value=start_count):
        trigger = run(readings, monitor_kw=None if kw.get("dry_run") else
                      {"runner": runner, "rollout_check": lambda: (rollout, "x"), "finish_run": finish}, **kw)
    return types.SimpleNamespace(trigger=trigger, runner=runner, finish=finish)


def test_svm_hpa_capacity_goes_to_the_hpa_at_the_first_reading_outside_the_band(capsys):
    r = run_svm_hpa([N, OVER_A])
    assert r.runner.starts == [] and r.trigger.call_count == 0 and ad.DESIRED["replicas"] == 2
    assert "1 -> 2 requested from the HPA" in capsys.readouterr().out


def test_svm_hpa_default_capacity_streak_is_1_and_3_waits_for_three():
    assert ad.variants.CAPACITY_STREAK == 1 and ad.ANOMALY_STREAK_REQUIRED == 3
    with mock.patch.object(ad.variants, "CAPACITY_STREAK", 3):
        run_svm_hpa([N, OVER_A, OVER_A])
        assert ad.DESIRED["replicas"] == 1
        run_svm_hpa([N, OVER_A, OVER_A, OVER_A])
        assert ad.DESIRED["replicas"] == 2


def test_svm_hpa_an_anomaly_inside_the_band_wakes_the_agent_after_three():
    assert run_svm_hpa([N, A, A]).runner.starts == []
    r = run_svm_hpa([N, A, A, A])
    assert len(r.runner.starts) == 1 and r.runner.starts[0]["latency_p95"] == 1.0 and r.trigger.call_count == 0
    assert ad.DESIRED["replicas"] == 1


RAMP = [reading(p95=0.1, rps=r) for r in (45.0, 50.0, 55.0, 60.0)]      # inside the band of 1 pod (fake_target: 80)
RAMP_A = [reading(p95=1.0, rps=r) for r in (65.0, 70.0, 75.0, 78.0)]    # still inside, and anomalous
AT2_IN = reading(p95=0.1, rps=80.0, reps=2)


def fake_coming(_bundle, r, trend):
    return int(r["replicas"]) + 1 if r["throughput"] + max(0.0, trend or 0.0) * 1.5 > 80 * r["replicas"] else None


def test_svm_hpa_an_anomaly_on_a_ramp_asks_for_the_pod_at_the_first_reading_not_the_agent(capsys):
    """A51.11 (22/12): the load is still inside the band, but the load that is coming is not."""
    r = run_svm_hpa(RAMP + RAMP_A[:1], coming=fake_coming)
    out = capsys.readouterr().out
    assert ad.DESIRED["replicas"] == 2 and r.runner.starts == [] and out.count("requested from the HPA") == 1
    assert "the load is rising 30.0 rps/min: 65.0 rps now, ~110 in 1.5 min" in out and "1 -> 2 requested" in out


def test_svm_hpa_while_the_pod_for_the_coming_load_is_on_its_way_the_agent_is_not_woken(capsys):
    r = run_svm_hpa(RAMP + RAMP_A + [AT2_IN] * 4, coming=fake_coming)
    out = capsys.readouterr().out
    assert r.runner.starts == [] and out.count("requested from the HPA") == 1 and "waiting for the HPA" in out
    assert "The HPA set 2 pod(s), 40s after the request." in out and "The change to 2 pod(s) is healthy." in out


def test_svm_hpa_a_healthy_ramp_asks_for_nothing_early_and_a_steady_anomaly_is_the_agents():
    run_svm_hpa(RAMP, coming=fake_coming)
    assert ad.DESIRED["replicas"] == 1
    r = run_svm_hpa([N, A, A, A], coming=fake_coming)
    assert len(r.runner.starts) == 1 and ad.DESIRED["replicas"] == 1


def test_svm_hpa_the_coming_load_is_not_asked_about_under_a_hold_or_while_the_agent_works():
    asked = mock.Mock(return_value=None)
    run_svm_hpa([reading(reps=3)] + [reading(p95=1.0, reps=3)] * 2, coming=asked, hold=(3, 1))
    assert asked.call_count == 0
    run_svm_hpa([N, A, A, A, A, A], coming=asked, runner=FakeRunner(busy=5, acts_after=1))
    assert asked.call_count == 3          # the three readings before the agent; none once it is at work


def test_svm_hpa_one_request_until_the_hpa_applies_it(capsys):
    run_svm_hpa([N] + [OVER_A] * 7)
    out = capsys.readouterr().out
    assert out.count("requested from the HPA") == 1 and "waiting for the HPA" in out


def test_svm_hpa_the_hpa_change_is_seen_and_followed(capsys):
    run_svm_hpa([N, OVER_A, AT2, AT2, AT2, AT2])
    out = capsys.readouterr().out
    assert "The HPA set 2 pod(s), 10s after the request." in out
    assert "The change to 2 pod(s) is healthy." in out


def test_svm_hpa_a_request_not_applied_within_90_s_is_reported(capsys):
    run_svm_hpa([N] + [OVER_A] * 14)
    out = capsys.readouterr().out
    assert "HPA did not apply 2 pod(s)" in out and out.count("requested from the HPA") == 2


def test_svm_hpa_the_capacity_question_does_not_wait_for_post_change_data():
    # 2 pods ready at 95 rps (the change is being waited on), then 170 rps: outside the band of 2 at once
    run_svm_hpa([N, OVER_A, AT2, reading(p95=0.1, rps=170.0, reps=2)])
    assert ad.DESIRED["replicas"] == 3


def test_svm_hpa_until_the_agent_acts_the_monitor_waits_for_its_decision(capsys):
    """A40 §1 (the user's decision, 1/12; replaces A39.3's "the SVM never stops"): while the agent investigates, nothing
    else changes the system, not even when the load leaves the band; the monitor only logs."""
    r = run_svm_hpa([N, A, A, A, OVER_A, OVER_A], runner=FakeRunner(busy=5))
    out = capsys.readouterr().out
    assert len(r.runner.starts) == 1 and ad.DESIRED["replicas"] == 1 and "requested from the HPA" not in out
    assert out.count("waiting for the agent's decision") == 2


def test_svm_hpa_after_the_agent_acts_the_load_leaving_the_band_goes_to_the_hpa_first(capsys):
    """A40 §1-§2: once the action is applied the monitor goes on at once, even while the agent still writes its
    answer, and pods come first."""
    r = run_svm_hpa([N, A, A, A, A, OVER_A], runner=FakeRunner(busy=5, acts_after=1))
    out = capsys.readouterr().out
    assert len(r.runner.starts) == 1 and ad.DESIRED["replicas"] == 2 and "1 -> 2 requested from the HPA" in out
    assert "The agent acted after" in out


def test_svm_hpa_the_action_is_judged_from_its_moment_and_recorded_when_the_run_ends(capsys):
    """The two A39.3 bugs (29/11): the judgement and the recovery started at the end of the agent's thread. Now the
    restart is judged once its rollout converged after the action (the agent still busy), STABLE is held until the run
    ends, and recovery_s counts from the action."""
    # woken at t=1030; acts at 1050; rollout converged, so the first post-action reading is at +20 s (1070): STABLE;
    # the agent's run ends at 1090 and only then is it recorded
    runner = FakeRunner(busy=5, acts_after=1)
    r = run_svm_hpa([N, A, A, A, A, N, N, N, N, N, N, N], runner=runner)
    out = capsys.readouterr().out
    assert "The agent's restart: STABLE." in out and "(recorded once the agent's run ends)" in out
    assert r.finish.call_count == 1
    run, verdict, detail, recovery = r.finish.call_args.args[:4]
    assert run["actions"] == ["restart"] and verdict == "STABLE" and "since the action" in detail
    assert recovery == 20          # from the action, not from the end of the agent's run (A39.3 counted from 1090)


def test_svm_hpa_after_its_action_an_anomaly_inside_the_band_does_not_wake_the_agent_again(capsys):
    # the restart does not help (not improving at +50 s): a re-wake is due, but the agent is still writing its answer
    r = run_svm_hpa([N, A, A, A] + [A] * 9, runner=FakeRunner(busy=12, acts_after=1))
    assert len(r.runner.starts) == 1 and "the agent is already working" in capsys.readouterr().out


# A40 §3-§12 (2026-12-03/05): the agent's recalibration and the pods following the load while it waited: removed on
# 2026-12-17 (A48); their 4 tests are at tag pre-v17.


def test_svm_hpa_the_restart_is_judged_by_the_detector_and_recorded(capsys):
    # the run ends at the reading after the wake-up; its rollout has converged, so 20 s later the first reading is
    # judged: healthy, STABLE, recorded once
    r = run_svm_hpa([N, A, A, A, A, N, N, N])
    assert len(r.runner.starts) == 1 and r.finish.call_count == 1
    run, verdict, detail = r.finish.call_args.args[:3]
    assert run["actions"] == ["restart"] and verdict == "STABLE" and "judged by the detector" in detail
    assert "The agent's restart: STABLE." in capsys.readouterr().out


def test_svm_hpa_a_restart_not_judged_before_its_rollout_converged():
    r = run_svm_hpa([N, A, A, A, A, N, N, N], rollout=False)
    assert r.finish.call_count == 0          # 90 s have not passed: the old pods may still be serving


def test_svm_hpa_a_restart_that_does_not_help_rewakes_the_agent():
    # inside the band, flat -0.5 from +20 s: "not improving" at +50 s, recorded UNSTABLE, and the agent woken again
    r = run_svm_hpa([N, A, A, A] + [A] * 6)
    assert r.finish.call_args.args[1] == "UNSTABLE" and r.finish.call_args.kwargs["rewake"] is True
    assert len(r.runner.starts) == 2


def test_svm_hpa_a_restart_on_a_ramp_waits_for_the_hpa_and_is_judged_at_the_new_count(capsys):
    """The 29/11 case: cpuhog on a ramp, the agent restarts, and the load leaves the band before the restart can be
    judged. Capacity goes to the HPA (no re-wake), and the judgement goes on at 2 pods, where it is healthy."""
    r = run_svm_hpa([N, A, A, A, A, A, OVER_A, AT2, AT2, AT2, AT2])
    out = capsys.readouterr().out
    assert len(r.runner.starts) == 1 and ad.DESIRED["replicas"] == 2 and "1 -> 2 requested" in out
    assert r.finish.call_count == 1 and r.finish.call_args.args[1] == "STABLE"


def test_svm_hpa_a_run_without_an_action_is_recorded_at_once():
    r = run_svm_hpa([N, A, A, A, A], runner=FakeRunner(actions=()))
    assert r.finish.call_count == 1 and r.finish.call_args.args[1:] == ()


# ---- v17 (A49, 2026-12-17): the agent's scale_pods / hold_pods as the detector sees them

def need_target(_bundle, r, _trend):
    """The count the load needs at 80 rps per pod, both ways (fake_target only goes up)."""
    need = max(1, -(-int(r["throughput"]) // 80))
    return None if need == int(r["replicas"]) else need


@pytest.fixture
def admin_file(tmp_path):
    path = tmp_path / "admin.jsonl"
    with mock.patch.object(ad.pod_count, "ADMIN_FILE", str(path)):
        yield path
    ad.pod_count.reset()


def admin_lines(path):
    return [json.loads(x) for x in open(path)] if os.path.exists(path) else []


def test_svm_hpa_under_a_hold_the_model_count_follows_the_load_and_the_hold_ends_when_it_reaches_it(admin_file, capsys):
    # hold 3 over the model's 1: 100 rps is outside the 1-pod band -> the model's count 2, the pods stay 3; 200 rps ->
    # the model's 3 reaches the hold, which ends
    run_svm_hpa([reading(rps=40.0, reps=3), reading(rps=100.0, reps=3), reading(rps=200.0, reps=3)], hold=(3, 1))
    out = capsys.readouterr().out
    assert "[judged at the model's 1 pod(s): hold 3]" in out
    assert "the model's count 1 -> 2; the agent's hold keeps 3." in out
    assert ad.DESIRED["replicas"] == 3 and not ad.pod_count.hold_active() and "requested from the HPA" not in out
    assert [(x["event"], x["by"], x["hold"], x["model_count"]) for x in admin_lines(admin_file)] == [
        ("hold_end", "the health model", 3, 3)]


def test_svm_hpa_the_model_falling_under_a_hold_wakes_the_agent_once_per_fall(admin_file):
    r = run_svm_hpa([reading(rps=150.0, reps=4)] * 4 + [reading(rps=60.0, reps=4)] * 3, target=need_target,
                    start_count=3, hold=(4, 3), runner=FakeRunner(actions=()))
    assert len(r.runner.starts) == 2 and r.finish.call_count == 2
    first = r.runner.starts[0]
    assert (first["wake_reason"], first["model_count_before"], first["model_count"], first["hold"]) == (
        "model_fell", 3, 2, 4)
    assert first["hold_model_at_decision"] == 2      # the next wake-up of this kind needs a further fall
    assert (r.runner.starts[1]["model_count_before"], r.runner.starts[1]["model_count"]) == (2, 1)
    assert [x["event"] for x in admin_lines(admin_file)] == ["model_fell", "model_fell"]
    assert ad.pod_count.served() == 4                # the hold stays until the agent, the model or the admin ends it


def test_svm_hpa_the_agents_scale_is_judged_at_its_new_count_and_is_not_the_autoscalers_change(capsys):
    at3 = reading(rps=40.0, reps=3)
    runner = FakeRunner(busy=5, actions=["scale 1->3"], acts_after=1,
                        on_act=lambda: ad.pod_count.set_model(3, by="you"))
    r = run_svm_hpa([N, A, A, A, A, A, A, at3, at3, at3, at3, at3], runner=runner)
    out = capsys.readouterr().out
    assert "The agent changed the count asked of the HPA: 1 -> 3 pod(s)." in out
    assert "The HPA set 3 pod(s)" in out and "The agent's scale 1->3: STABLE." in out
    run, verdict, detail = r.finish.call_args.args[:3]
    assert verdict == "STABLE" and "the autoscaler changed the pods meanwhile" not in detail


def test_svm_hpa_the_model_brings_the_agents_scale_back_and_the_judgement_follows_it(capsys):
    """A one-off scale (A49 §1): 3 pods for 40 rps is outside the 3-pod band, so the model asks for 1 again; the
    judgement goes on at 1 pod and says the pods changed meanwhile."""
    at3, at1 = reading(rps=40.0, reps=3), reading(rps=40.0, reps=1)
    runner = FakeRunner(busy=5, actions=["scale 1->3"], acts_after=1,
                        on_act=lambda: ad.pod_count.set_model(3, by="you"))
    r = run_svm_hpa([N, A, A, A, A, A, A, at3, at3, at3, at1, at1, at1, at1], runner=runner, target=need_target)
    out = capsys.readouterr().out
    assert "3 -> 1 requested from the HPA" in out
    run, verdict, detail = r.finish.call_args.args[:3]
    assert verdict == "STABLE" and "the autoscaler changed the pods meanwhile (3->1)" in detail


def test_svm_hpa_dry_run_logs_the_count(tmp_path):
    path = tmp_path / "dry.csv"
    run_svm_hpa([N, OVER_A, OVER_A], dry_run=True, csv_path=path)
    rows = list(csv.DictReader(open(path)))
    assert [r["desired"] for r in rows] == ["1", "2", "2"]


def test_the_desired_endpoint():
    import urllib.error
    import urllib.request
    server = ad.start_desired_server(port=0)
    port = server.server_address[1]
    try:
        ad.DESIRED["replicas"] = None
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/desired", timeout=5)
        assert e.value.code == 503                              # before the first reading: KEDA must not act on it
        ad.DESIRED["replicas"] = 3
        body = urllib.request.urlopen(f"http://127.0.0.1:{port}/desired", timeout=5).read()
        assert json.loads(body) == {"replicas": 3}
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/other", timeout=5)
        assert e.value.code == 404
    finally:
        server.shutdown()
        ad.DESIRED["replicas"] = None


def test_agent_runner_runs_in_a_thread_and_hands_the_record_once():
    import threading
    gate = threading.Event()

    def start_run(metrics_json):
        gate.wait(5)
        return {"actions": ["restart"], "metrics_json": metrics_json}

    runner = ad.AgentRunner(start_run)
    runner.start('{"x": 1}')
    assert runner.busy() and runner.take() is None          # still running: the detector goes on
    gate.set()
    runner._thread.join(5)
    assert runner.busy()                                     # finished, but its record not taken: still one run
    assert runner.take() == {"actions": ["restart"], "metrics_json": '{"x": 1}'}
    assert not runner.busy() and runner.take() is None


def test_agent_runner_reports_an_error_instead_of_dying():
    runner = ad.AgentRunner(lambda _m: 1 / 0)
    runner.start("{}")
    runner._thread.join(5)
    assert runner.take() == {"error": "ZeroDivisionError: division by zero"}
