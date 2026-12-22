"""
The variants of A38 (variants.py, 2026-11-27): off by default (v15's prompt unchanged), the after-hpa filter of the
detector, the rule-first action, and each prompt variant's text. Nothing touches the cluster or the LLM.

Run from the repo root:  .venv/bin/python3 -m pytest 3-ai-agent/tests -q
"""
import os
import sys
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("GEMINI_API_KEY", "dummy-for-tests")

import variants  # noqa: E402


def m(reps, rps, p95=0.12, err=0.0, ready=None):
    return {"replicas": float(reps), "ready_replicas": float(reps if ready is None else ready), "throughput": rps,
            "latency_p95": p95, "error_rate": err}


def test_defaults_are_v15():
    assert variants.ROLE == "agent-first" and variants.PROMPT == "v15" and not variants.RULE_FIRST
    assert variants.system_prompt("anything", "table") == "anything"
    assert variants.facts_show_minimum() and variants.max_scale_delta(2) == 2


def test_after_hpa_filter():
    with mock.patch.object(variants, "minimum_pods", return_value=1):
        assert not variants.capacity_explains({}, m(1, 35, p95=1.4), 0.0)       # cpuhog on 1 pod: wake the agent
        assert not variants.capacity_explains({}, m(1, 35, p95=0.02, err=1.0), 0.0)   # stuck: wake
        assert variants.capacity_explains({}, m(1, 35, p95=0.12), 0.0)         # anomalous but NFR fine: waste, HPA's
    with mock.patch.object(variants, "minimum_pods", return_value=3):
        assert variants.capacity_explains({}, m(2, 130, p95=0.40), 20.0)       # overload: the HPA's job


def test_rule_first_action():
    assert variants.rule_first_action(m(1, 65, p95=0.28), 2, False, 2) == 2
    assert variants.rule_first_action(m(5, 150, p95=0.09), 3, False, 2) == 3
    assert variants.rule_first_action(m(5, 150, p95=0.09), 1, False, 2) == 3           # the +-2 guard
    assert variants.rule_first_action(m(1, 35, p95=1.4), 1, False, 2) is None          # minimum = current: LLM
    assert variants.rule_first_action(m(1, 35, p95=4.6, ready=0), 1, False, 2) is None  # not ready: LLM
    assert variants.rule_first_action(m(5, 219, p95=10.0), 4, False, 2) is None        # scale-down, NFR broken: LLM
    assert variants.rule_first_action(m(1, 65, p95=0.28), 2, True, 2) is None          # after UNSTABLE: LLM


def test_prompt_variants_render():
    import agent
    base, table = agent.SYSTEM_PROMPT, agent._capacity_table()
    for v in variants.PROMPTS[1:]:
        with mock.patch.object(variants, "PROMPT", v):
            p = variants.system_prompt(base, table)
            assert p != base
            assert ("Healthy load band (health model)" in p) == (v in ("no-minimum", "free"))
    with mock.patch.object(variants, "ROLE", "after-hpa"):
        p = variants.system_prompt(base, table)
        assert "Capacity is not your job here" in p and "2A." not in p


def test_scale_description_variants():
    """AIOPS_SCALE_DOC=max (added after the live `examples` run): the tool says 1 to MAX_PODS with v15's +-2; free says
    1 to MAX_PODS with +-4; the default is not touched (agent.py applies neither)."""
    import agent
    import nfr_metrics
    assert not variants.SCALE_DOC_MAX
    d = agent.scale_kubernetes_deployment.description
    assert variants.SCALE_DOC_V15 in d
    top = f"1 to {nfr_metrics.MAX_PODS} replicas"
    with mock.patch.object(variants, "PROMPT", "examples"):
        new = variants.scale_description(d)
        assert "1 to 3" not in new and f"{top}, at most 2 more" in new
    with mock.patch.object(variants, "PROMPT", "free"):
        assert f"{top}, at most {variants.FREE_SCALE_DELTA} more" in variants.scale_description(d)


def test_recent_unstable():
    import time
    import agent
    saved = list(agent.RECENT_ACTIONS)
    try:
        agent.RECENT_ACTIONS.clear()
        now = time.time()
        agent.RECENT_ACTIONS += [
            {"t": now - 600, "woke_at": "x 10:00:00", "actions": ["scale 2->1"], "verdict": "STABLE", "detail": "",
             "error": "", "answer": "", "metrics": {"replicas": 2.0}},
            {"t": now - 100, "woke_at": "x 10:08:20", "actions": ["scale 1->2"], "verdict": "UNSTABLE",
             "detail": "UNSTABLE: not improving", "error": "", "answer": "", "metrics": {"replicas": 1.0}},
        ]
        assert agent._recent_unstable(now)
        agent.RECENT_ACTIONS.append({"t": now - 10, "woke_at": "x", "actions": ["restart"], "verdict": "STABLE",
                                     "detail": "", "error": "", "answer": "", "metrics": {}})
        assert not agent._recent_unstable(now)
    finally:
        agent.RECENT_ACTIONS[:] = saved


def test_svm_hpa_load_in_band_asks_the_model_at_the_safe_level():
    """A39: "inside the band" is the model's own decision for the reading's load on this count with latency and errors
    at the safe level (the probe of health_model.min_healthy_pods)."""
    with mock.patch.object(variants.health_model, "decision", return_value=[0.1]) as d:
        assert variants.load_in_band({}, 35.0, 1)
        probe = d.call_args.args[1][0]
        assert probe == {"throughput": 35.0, "latency_p95": 0.0, "error_rate": 0.0, "replicas": 1.0}
    with mock.patch.object(variants.health_model, "decision", return_value=[-0.2]):
        assert not variants.load_in_band({}, 62.0, 1)


def test_svm_hpa_capacity_target():
    with mock.patch.object(variants, "load_in_band", return_value=True):
        assert variants.capacity_target({}, m(1, 35, p95=1.4), 0.0) is None           # cpuhog in the band: agent
    with mock.patch.object(variants, "load_in_band", return_value=False):
        with mock.patch.object(variants, "minimum_pods", return_value=2):
            assert variants.capacity_target({}, m(1, 62, p95=0.3), 10.0) == 2          # above the band: 1 -> 2
        with mock.patch.object(variants, "minimum_pods", return_value=4):
            assert variants.capacity_target({}, m(1, 130, p95=0.6), 40.0) == 3         # the +-2 guard
            assert variants.capacity_target({}, m(5, 187, p95=0.09), -37.6) == 4       # waste: 5 -> 4
        with mock.patch.object(variants, "minimum_pods", return_value=5):
            assert variants.capacity_target({}, m(5, 290, p95=0.5), 0.0) == 5          # above every band on 5 pods


def test_svm_hpa_coming_target():
    """A51.11: the pods for the load plus its rising trend, or None when the current count is enough for that too."""
    with mock.patch.object(variants, "minimum_pods", return_value=4) as need:
        assert variants.coming_target({}, m(3, 159.6, p95=0.31), 18.5) == 4
        assert need.call_args.args[1:] == (159.6, 18.5)
        assert variants.coming_target({}, m(1, 57, p95=0.3), 90.0) == 3          # the +-2 guard
        assert variants.coming_target({}, m(4, 205, p95=0.3), 0.0) is None       # enough: the agent's case
        assert variants.coming_target({}, m(5, 240, p95=0.3), -20.0) is None     # never fewer pods


def test_svm_hpa_prompt_and_tools():
    """v16.1 (A41, 2026-12-06): svm-hpa's prompt gives the situation, the goal and the constraints the code enforces; no
    capacity table, no classification, no rule per action, no pre-written answer. v17 (A49, 2026-12-17): the same, with
    scale_pods / hold_pods and the administrator's goal; no rule for when to hold."""
    import agent
    base, table = agent.SYSTEM_PROMPT, agent._capacity_table()
    with mock.patch.object(variants, "ROLE", "svm-hpa"):
        assert variants.no_scale_tool() and not variants.facts_show_minimum()
        p = variants.system_prompt(base, table)
        assert "## Your situation\nThe pod count follows the load without you" in p and "## What you do\n" in p
        assert "the health model gives the pod count for the load, and the Kubernetes Horizontal Pod Autoscaler applies" in p
        assert "or when the model lowers its count while a hold of yours keeps more pods. It waits for your decision." in p
        assert "Find the cause from the evidence and decide what removes it: one of your actions, or none." in p
        assert "get_pod_breakdown() and get_kubernetes_logs(), one per step, before you act" in p
        assert "You have no tool to undo a change to the deployment." in p
        assert ("When a cause that lasts makes the service need more pods than the health model gives for its load, the "
                "administrator must know") in p
        assert "Apply at most one action." in p and "their verdicts and what followed them are in the incident." in p
        assert "If you did not call scale_pods, hold_pods or restart_kubernetes_deployment, your final" in p
        assert "recalibrate" not in p
        assert "Thoughts: I look at the pods first." in p
        assert "- Pass tool arguments by name, e.g. scale_pods(replicas=3). You need no imports; variables persist" in p
        # what v16 had and v16.1 / v17 do not; and no rule for when to hold (A49 §6)
        for gone in ("## What each pod count serves", "Healthy load band (health model)", "## How to decide",
                     "needs a human decision", "left to the autoscaler", "Evidence of a bad state", "call recalibrate",
                     "High latency detected", "Keep in mind", "transient", "2A.", "minimum pod count", "scale_kubernetes",
                     "requests by endpoint", "second time", "again"):
            assert gone not in p.replace("wakes you again at once", ""), gone
        assert p.index("## Service objectives") < p.index("## Your situation") < p.index("## How you work")
    with mock.patch.object(variants, "ROLE", "after-hpa"):                             # after-hpa as measured (A38)
        assert variants.facts_show_minimum()
        p = variants.system_prompt(base, table)
        assert "recalibrate" not in p and "If you did not call restart_kubernetes_deployment, your final" in p
        assert "Capacity is not your job here" in p and "Healthy load band (health model)" in p
    assert not variants.no_scale_tool()                                                # v15 keeps its scale tool
    assert agent.scale_kubernetes_deployment in agent.SRE_TOOLS
    assert not hasattr(agent, "recalibrate_capacity")
    assert [t.name for t in agent.SRE_TOOLS] == ["get_pod_breakdown", "get_kubernetes_logs",
                                                 "scale_kubernetes_deployment", "restart_kubernetes_deployment"]
