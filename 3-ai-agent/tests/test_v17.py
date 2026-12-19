"""
Agent v17 (design_decisions.md A49, 2026-12-17): the count served to the HPA (pod_count.py), the agent's scale_pods and
hold_pods, the administrator's notifications and release, and what the agent reads about them (facts, incident line,
"what followed" in its recent actions). The detector's side of the hold is in test_detector.py. Nothing touches a cluster.

Run from the repo root:  .venv/bin/python3 -m pytest 3-ai-agent/tests -q
"""
import json
import os
import sys
import time
from unittest import mock

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("GEMINI_API_KEY", "dummy-for-tests")

import agent_tools  # noqa: E402
import pod_count  # noqa: E402


BANDS = {5: [204.1, 270.4], 6: [245.6, 311.7], 7: [292.5, 332.0]}


@pytest.fixture
def counts(tmp_path):
    """The model at 5 pods, no hold; the agent's guard on with both observation tools used; notifications to a file."""
    pod_count.reset()
    pod_count.DESIRED["replicas"] = 5
    pod_count.note_reading(250.0, 5)
    agent_tools._last_pod_move_at = 0.0
    agent_tools.reset_run_outcome()
    agent_tools.guard_start(enforce=True)
    agent_tools._guard_observed("get_pod_breakdown")
    agent_tools.guard_step_done()
    agent_tools._guard_observed("get_kubernetes_logs")
    agent_tools.guard_step_done()
    path = tmp_path / "admin.jsonl"
    # A51: the model's band question; here every count holds the load, unless a test says otherwise
    with mock.patch.object(pod_count, "ADMIN_FILE", str(path)), mock.patch.object(agent_tools, "MAX_REPLICAS", 8), \
         mock.patch.object(agent_tools, "_health_bundle", return_value={"bands": BANDS}), \
         mock.patch.object(agent_tools.variants, "load_in_band", return_value=True):
        yield path
    agent_tools.guard_stop()
    pod_count.reset()


def lines(path):
    return [json.loads(x) for x in open(path)] if os.path.exists(path) else []


def again():
    """The next move, after the 30 s cooldown."""
    agent_tools._last_pod_move_at = 0.0


def test_both_moves_need_both_observation_tools_first(counts):
    agent_tools.guard_start(enforce=True)
    agent_tools._guard_observed("get_pod_breakdown")
    agent_tools.guard_step_done()
    for out in (agent_tools.scale_pods(replicas=6), agent_tools.hold_pods(replicas=6, message="slow node")):
        assert out.startswith("Refused (diagnosis first)") and "get_kubernetes_logs()" in out
    assert pod_count.served() == 5 and agent_tools.run_outcome["actions"] == []


def test_scale_pods_is_a_one_off_change_of_the_model_count(counts):
    out = agent_tools.scale_pods(replicas=7)
    assert out.startswith("✅") and "judges the new count" in out
    assert pod_count.DESIRED["replicas"] == 7 and pod_count.served() == 7 and not pod_count.hold_active()
    assert agent_tools.run_outcome["actions"] == ["scale 5->7"]
    assert pod_count.take_request()["target"] == 7 and pod_count.take_request() is None
    assert lines(counts) == []                     # a one-off scale tells the administrator nothing


def test_scale_pods_guards(counts):
    assert "at most 2 per call" in agent_tools.scale_pods(replicas=8)
    assert "between 1 and 8" in agent_tools.scale_pods(replicas=9)
    assert "must be an integer" in agent_tools.scale_pods(replicas=True)
    assert agent_tools.scale_pods(replicas=5).startswith("No-op")
    assert agent_tools.scale_pods(replicas=6).startswith("✅")
    assert "cooldown" in agent_tools.scale_pods(replicas=7)
    assert pod_count.served() == 6


def test_scale_pods_refuses_a_count_the_model_would_take_back(counts):
    """A51: 250 rps is inside the band of 6 pods and outside that of 7; a hold of 7 is not affected."""
    inside = lambda bundle, load, n: bundle["bands"][n][0] <= load <= bundle["bands"][n][1]
    with mock.patch.object(agent_tools.variants, "load_in_band", side_effect=inside):
        out = agent_tools.scale_pods(replicas=7)
        assert out.startswith("Refused: 250 rps is outside the healthy band of 7 pods (292.5-332 rps)")
        assert pod_count.served() == 5 and agent_tools.run_outcome["actions"] == []
        assert pod_count.take_request() is None
        assert agent_tools.scale_pods(replicas=6).startswith("✅")      # no cooldown after a refusal
        again()
        assert agent_tools.hold_pods(replicas=7, message="slow node").startswith("✅") and pod_count.served() == 7
    pod_count.reset()
    pod_count.DESIRED["replicas"] = 5                                    # no reading yet: nothing to judge against
    again()
    with mock.patch.object(agent_tools.variants, "load_in_band", side_effect=AssertionError):
        assert agent_tools.scale_pods(replicas=7).startswith("✅")


def test_the_restart_says_what_it_costs_and_that_it_adds_no_capacity_only_under_svm_hpa():
    """A51.1 (v17.2) and A51.2 (v17.3): the description changes at import, for svm-hpa; v15's stays as measured."""
    import subprocess
    code = ("import agent_tools as t; d = ' '.join(t.restart_kubernetes_deployment.description.split()); "
            "print(*(d.count(x) for x in (t.RESTART_CANNOT, t.RESTART_COST, t.RESTART_MEANWHILE, t.RESTART_FREE)))")
    for role, counts in (("svm-hpa", "1 1 1 0"), ("", "0 0 0 1")):
        env = {**os.environ, "AIOPS_ROLE": role} if role else {k: v for k, v in os.environ.items() if k != "AIOPS_ROLE"}
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env,
                             cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        assert out.stdout.strip().splitlines()[-1] == counts, out.stderr[-500:]


def test_the_deployment_keeps_the_default_rollout_the_restart_description_states():
    """A51.2: "up to a quarter of the pods, none with 1 to 3" is Kubernetes' default (maxUnavailable 25%, rounded down)."""
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    with open(os.path.join(root, "2-target-app", "backend-deployment.yaml")) as f:
        assert "strategy:" not in f.read()
    assert [n * 25 // 100 for n in range(1, 9)] == [0, 0, 0, 1, 1, 1, 1, 2]


def test_hold_start_change_and_end_by_the_agent_notify_the_administrator(counts):
    out = agent_tools.hold_pods(replicas=7, message="every pod is slower than its reference at this load")
    assert out.startswith("✅") and pod_count.served() == 7 and pod_count.HOLD["svm_at_decision"] == 5
    assert agent_tools.run_outcome["actions"] == ["hold 7 (model 5)"]
    again()
    assert "your hold keeps at least 7" in agent_tools.scale_pods(replicas=6)        # no scale under a hold
    assert agent_tools.hold_pods(replicas=6, message="one pod recovered").startswith("✅")
    again()
    out = agent_tools.hold_pods(replicas=5, message="the cause is gone")
    assert out.startswith("✅ Your hold of 6 pods ended") and pod_count.served() == 5 and not pod_count.hold_active()
    got = lines(counts)
    assert [(x["event"], x["by"], x["hold"], x["model_count"]) for x in got] == [
        ("hold_start", "the agent", 7, 5), ("hold_change", "the agent", 6, 5), ("hold_end", "the agent", 6, 5)]
    assert got[0]["message"].startswith("every pod is slower") and got[0]["pods"] == 5 and got[0]["load_rps"] == 250.0


def test_hold_refusals_and_no_ops(counts):
    assert agent_tools.hold_pods(replicas=5, message="x").startswith("No hold set")     # not above the model
    assert agent_tools.hold_pods(replicas=7, message="  ").startswith("Refused: the message")
    assert "at most 2 per call" in agent_tools.hold_pods(replicas=8, message="x")
    assert agent_tools.hold_pods(replicas=7, message="x").startswith("✅")
    again()
    assert agent_tools.hold_pods(replicas=7, message="x").startswith("No-op")
    assert agent_tools.run_outcome["actions"] == ["hold 7 (model 5)"]


def test_the_model_count_is_needed_before_a_move(counts):
    pod_count.DESIRED["replicas"] = None
    assert "has not given a pod count" in agent_tools.hold_pods(replicas=6, message="x")


def test_served_is_the_larger_and_events_say_what_followed(counts):
    pod_count.set_hold(7, "slow", 5)
    t = time.monotonic()
    time.sleep(0.01)
    pod_count.set_model(4)                          # under the hold: the pods stay 7
    assert pod_count.served() == 7 and pod_count.take_request()["target"] == 7      # (the hold's own request)
    pod_count.set_model(8)                          # above it: 8
    assert pod_count.served() == 8 and pod_count.take_request()["target"] == 8
    texts = [e["text"] for e in pod_count.events_since(t)]
    assert texts == ["the health model's count 5 -> 4; your hold keeps 7 pods",
                     "the health model set 8 pods (from 7)"]


def test_the_administrator_releases_the_hold_over_http(counts):
    import urllib.request
    import anomaly_detector as ad
    pod_count.set_hold(7, "slow node", 5)
    pod_count.take_request()
    server = ad.start_desired_server(port=0)
    port = server.server_address[1]
    try:
        get = lambda path: json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=5).read())
        assert get("/desired") == {"replicas": 7}
        assert get("/admin")["hold"]["count"] == 7 and get("/admin")["model_count"] == 5
        post = urllib.request.Request(f"http://127.0.0.1:{port}/admin/release", data=b"", method="POST")
        answer = json.loads(urllib.request.urlopen(post, timeout=5).read())
        assert answer["released"] and answer["notification"]["by"] == "the administrator"
        assert get("/desired") == {"replicas": 5} and pod_count.take_request()["by"] == "the administrator"
        assert not json.loads(urllib.request.urlopen(post, timeout=5).read())["released"]     # nothing left to end
    finally:
        server.shutdown()
    assert [(x["event"], x["by"], x["hold"]) for x in lines(counts)] == [("hold_end", "the administrator", 7)]


# ---- what the agent reads

def _agent():
    import agent
    return agent


def test_facts_under_a_hold_judge_at_the_model_count():
    agent = _agent()
    m = {"replicas": 7.0, "ready_replicas": 7.0, "throughput": 250.0, "latency_p95": 0.4, "error_rate": 0.0,
         "score": -0.4, "model_count": 5, "hold": 7, "hold_since": "12:00:00", "hold_model_at_decision": 5}
    bands = {5: [204.1, 270.4], 7: [292.5, 332.0]}
    with mock.patch.object(agent.variants, "ROLE", "svm-hpa"), \
         mock.patch.object(agent, "_health_bundle", return_value={"bands": bands}), \
         mock.patch.object(agent, "_minimum_pods", return_value=(5, 250.0, True)):
        facts = agent._computed_facts(m)
        assert ("The health model's pod count for this load: 5. Your hold keeps at least 7 pods since 12:00:00 (the "
                "model's count was 5 at your last decision on it); the monitor judges health at the model's 5.") in facts
        assert "The healthy load band for 5 pod(s) is 204.1-270.4 rps: the load is inside it" in facts
        assert "7 pod(s)" not in facts
        del m["hold"]
        assert "No hold of yours is on." in agent._computed_facts(m)


def test_the_incident_says_when_the_model_fell_under_the_hold():
    agent = _agent()
    m = {"replicas": 7.0, "ready_replicas": 7.0, "throughput": 150.0, "latency_p95": 0.12, "error_rate": 0.0,
         "score": 0.5, "wake_reason": "model_fell", "model_count_before": 5, "model_count": 3, "hold": 7}
    with mock.patch.object(agent.variants, "ROLE", "svm-hpa"), mock.patch.object(agent, "_computed_facts",
                                                                                return_value="- facts"):
        text = agent.incident_message(m, "None in the last 15 minutes.")
    assert "The health model lowered its pod count from 5 to 3 while your hold keeps at least 7 pods." in text
    assert "flagged the current state" not in text
    assert "### Your recent actions (last 15 minutes, with the verification's verdict and what followed)" in text


def test_recent_actions_show_what_followed():
    agent = _agent()
    pod_count.reset()
    pod_count.DESIRED["replicas"] = 5
    acted = time.monotonic()
    time.sleep(0.01)
    pod_count.set_model(7, by="you")                 # before the action is recorded: part of it, not what followed
    agent.RECENT_ACTIONS.clear()
    agent._remember_run("2026-12-17 12:00:00", ["scale 5->7"], "STABLE", "STABLE (judged ...)", "", "Root cause: x",
                        acted_at=time.monotonic())
    time.sleep(0.01)
    pod_count.set_model(5)
    with mock.patch.object(agent.variants, "ROLE", "svm-hpa"):
        text = agent._recent_actions_text()
    assert "scale 5->7; verification: STABLE (judged ...)." in text
    assert "Then: " in text and "the health model set 5 pods (from 7)." in text and "you asked for 7" not in text
    agent.RECENT_ACTIONS.clear()
    agent._remember_run("2026-12-17 12:00:00", ["restart"], "STABLE", "STABLE", "", "x", acted_at=time.monotonic())
    with mock.patch.object(agent.variants, "ROLE", "svm-hpa"):
        assert "Then: no change to the pod count or the hold." in agent._recent_actions_text()
    with mock.patch.object(agent.variants, "ROLE", "agent-first"):
        assert "Then:" not in agent._recent_actions_text()                         # v15 as measured
    agent.RECENT_ACTIONS.clear()
    pod_count.reset()
    assert acted < time.monotonic()
