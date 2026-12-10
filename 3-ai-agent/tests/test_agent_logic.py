"""
Unit tests for the deterministic parts of the AIOps runtime (agent v10, phase 2): safety guards, the verification
by the health score's trajectory, incident memory in the model's space, the scale-down rollback, the re-wake
signal, the computed facts, the LLM retry wrapper and the observation tools. Kubernetes, Prometheus and
ChromaDB are mocked: nothing touches the cluster. (The rule baseline, pod restart and rollback tools and their
tests were removed on 2026-10-22; git tag v8.1-campaign.)

Run from the repo root:  .venv/bin/python3 -m pytest 3-ai-agent/tests -q
"""
import json
import os
import sys
from unittest import mock

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("GEMINI_API_KEY", "dummy-for-tests")

import agent_tools  # noqa: E402
import health_model  # noqa: E402
import nfr_metrics  # noqa: E402

PARAMS = {"safe_p95": 0.25, "nfr_p95": 0.35, "safe_errors": 0.001, "nfr_errors": 0.01, "pod_separation": 100.0}
# The noise of a comparison after a change, by seconds since it (as measured for the v12 model, window_noise.json).
WINDOW_NOISE = {"step": {"30": 0.38, "40": 0.22, "50": 0.14, "60": 0.10, "120": 0.13},
                "span": {"50": 0.47, "60": 0.30, "120": 0.25}}
BUNDLE = {"params": PARAMS, "noise_eps": 0.15, "memory_similar_max": 0.45, "window_noise": WINDOW_NOISE,
          "bands": {1: [4.0, 87.0], 2: [73.7, 162.4], 3: [123.7, 251.5]}}


def metrics(reps, rps, p95=0.12, err=0.0, score=None, ready=None):
    m = {"replicas": float(reps), "ready_replicas": float(reps if ready is None else ready), "throughput": rps,
         "rps_per_pod": rps / reps, "latency_p95": p95, "error_rate": err, "avg_cpu_per_pod": 0.4}
    if score is not None:
        m["score"] = score
    return m


# ---------------------------------------------------------------- scale guards

@pytest.fixture
def fake_k8s():
    """Deployment currently at 2 replicas; records patch calls."""
    agent_tools._last_scale_action_at = 0.0
    agent_tools.reset_run_outcome()
    api = mock.MagicMock()
    api.read_namespaced_deployment_scale.return_value.spec.replicas = 2
    with mock.patch.object(agent_tools, "get_kube_config"), \
         mock.patch.object(agent_tools.client, "AppsV1Api", return_value=api):
        yield api


@pytest.mark.parametrize("replicas", [0, agent_tools.MAX_REPLICAS + 1, 10, -1])
def test_scale_rejects_out_of_range(fake_k8s, replicas):
    assert "Safety violation" in agent_tools.scale_kubernetes_deployment(replicas=replicas)
    fake_k8s.patch_namespaced_deployment_scale.assert_not_called()


def test_scale_rejects_non_integer(fake_k8s):
    assert "must be an integer" in agent_tools.scale_kubernetes_deployment(replicas=True)


def test_scale_applies_and_records_action(fake_k8s):
    assert agent_tools.scale_kubernetes_deployment(replicas=3).startswith("✅")
    fake_k8s.patch_namespaced_deployment_scale.assert_called_once()
    assert agent_tools.run_outcome["actions"] == ["scale 2->3"]


def test_scale_cooldown_blocks_second_action(fake_k8s):
    agent_tools.scale_kubernetes_deployment(replicas=3)
    assert "cooldown" in agent_tools.scale_kubernetes_deployment(replicas=1)
    assert fake_k8s.patch_namespaced_deployment_scale.call_count == 1


def test_scale_noop_when_already_there(fake_k8s):
    assert agent_tools.scale_kubernetes_deployment(replicas=2).startswith("No-op")
    assert agent_tools.run_outcome["actions"] == []


def test_restart_patches_annotation_records_action_and_cools_down(fake_k8s):
    agent_tools._last_restart_action_at = 0.0
    assert agent_tools.restart_kubernetes_deployment().startswith("✅")
    body = fake_k8s.patch_namespaced_deployment.call_args.kwargs["body"]
    stamp = body["spec"]["template"]["metadata"]["annotations"]["kubectl.kubernetes.io/restartedAt"]
    assert stamp.endswith("Z") and "T" in stamp
    assert agent_tools.run_outcome["actions"] == ["restart"]
    assert "cooldown" in agent_tools.restart_kubernetes_deployment()


def _deployment(desired, updated, available, replicas, generation=2, observed=2):
    dep = mock.MagicMock()
    dep.spec.replicas = desired
    dep.metadata.generation = generation
    dep.status.observed_generation = observed
    dep.status.updated_replicas = updated
    dep.status.available_replicas = available
    dep.status.replicas = replicas
    return dep


def test_rollout_wait_does_not_pass_while_old_pod_still_serves():
    """During a restart the old pod is still 'available': counts alone would pass at once."""
    api = mock.MagicMock()
    api.read_namespaced_deployment.side_effect = [
        _deployment(1, updated=0, available=1, replicas=1, observed=1),  # controller has not seen the patch
        _deployment(1, updated=1, available=1, replicas=2),              # new pod up, old one terminating
        _deployment(1, updated=1, available=1, replicas=1),              # done
    ]
    with mock.patch.object(agent_tools, "get_kube_config"), \
         mock.patch.object(agent_tools.client, "AppsV1Api", return_value=api), \
         mock.patch.object(agent_tools.time, "sleep"):
        agent_tools._wait_for_rollout(timeout_seconds=60)
    assert api.read_namespaced_deployment.call_count == 3


def test_rollout_converged_is_one_read_with_the_same_rule():
    """A39.3: the svm-hpa detector asks once per reading, without waiting; the rule is _wait_for_rollout's."""
    api = mock.MagicMock()
    with mock.patch.object(agent_tools, "get_kube_config"), \
         mock.patch.object(agent_tools.client, "AppsV1Api", return_value=api):
        api.read_namespaced_deployment.return_value = _deployment(1, updated=1, available=1, replicas=2)
        assert agent_tools.rollout_converged() == (False, "1/1 pods ready")      # the old pod is still there
        api.read_namespaced_deployment.return_value = _deployment(1, updated=1, available=1, replicas=1)
        assert agent_tools.rollout_converged() == (True, "1/1 pods ready")
    assert api.read_namespaced_deployment.call_count == 2


# ---------------------------------------------------------------- verification (score trajectory)

class FakeClock:
    def __init__(self):
        self.t = 0.0

    def monotonic(self):
        return self.t

    def sleep(self, seconds):
        self.t += seconds


def verify_scores(pre_score, scores, rps=40.0, windows=None):
    """Run the verification on readings whose health scores are `scores`, one per 10 s from 20 s after the rollout;
    windows receives the window of every reading it asked for."""
    readings = [metrics(1, rps, score=s) for s in scores]
    it = iter(readings)
    clock = FakeClock()

    def fetch(window="1m"):
        if windows is not None:
            windows.append(window)
        return next(it, readings[-1])

    with mock.patch.object(agent_tools, "_wait_for_rollout", return_value=12.0), \
         mock.patch.object(agent_tools, "_health_bundle", return_value=BUNDLE), \
         mock.patch.object(agent_tools.nfr_metrics, "fetch_reading", side_effect=fetch), \
         mock.patch.object(agent_tools.health_model, "score", side_effect=lambda _b, r: r["score"]), \
         mock.patch.object(agent_tools.health_model, "explain", return_value=["p95 latency 3.00 s is above ..."]), \
         mock.patch.object(agent_tools.time, "monotonic", side_effect=clock.monotonic), \
         mock.patch.object(agent_tools.time, "sleep", side_effect=clock.sleep):
        text = agent_tools.verify_metrics_stabilization(json.dumps(metrics(1, rps, p95=3.0, score=pre_score)))
    return agent_tools.run_outcome["verification"], text


def test_verify_reads_only_data_since_the_rollout_and_is_stable_at_the_first_healthy_reading():
    """The readings start 20 s after the rollout converged, their window growing from 20 s (A32.1); the first healthy
    reading is STABLE (the user's rule, A28). (The stuck restart of 2026-11-02 04:43 was healthy at the first one.)"""
    windows = []
    verdict, text = verify_scores(-63.0, [-20.0, -2.1, 0.8, 0.9], windows=windows)
    assert verdict == "STABLE" and windows == ["20s", "30s", "40s"]
    assert agent_tools.run_outcome["recovery_s"] == 12 + 40 and agent_tools.run_outcome["score_after"] == 0.8
    assert agent_tools.run_outcome["changed_at"] == 0.0           # the rollout converged at t = 0 (the fake clock)
    assert "before the action -63.00" in text


def test_verify_a_scale_up_that_only_dilutes_a_fault_is_unstable_not_improving():
    verdict, text = verify_scores(-50.0, [-50.0] * 12)
    assert verdict == "UNSTABLE" and "not improving" in text.splitlines()[0]
    assert "Still outside the healthy range" in text


def test_verify_a_scale_down_that_overloads_is_unstable_worse():
    verdict, text = verify_scores(-0.10, [-0.1 - 0.5 * i for i in range(10)])
    assert verdict == "UNSTABLE" and "worse" in text.splitlines()[0]


def test_verify_waits_while_the_score_keeps_improving():
    # +0.3 every 10 s: 0.9 over 30 s, more than the noise of those comparisons
    verdict, _ = verify_scores(-1.5, [-1.5 + 0.3 * i for i in range(12)])
    assert verdict == "STABLE"


def test_verify_still_anomalous_after_the_time_limit_is_unstable():
    # +0.2 every 10 s: 0.6 over 30 s, more than the noise, so always "improving", never healthy within 240 s
    verdict, text = verify_scores(-30.0, [-30.0 + 0.2 * i for i in range(40)])
    assert verdict == "UNSTABLE" and "still anomalous after 4 min" in text


def test_verify_without_any_usable_reading_is_unverifiable():
    clock = FakeClock()
    with mock.patch.object(agent_tools, "_wait_for_rollout", return_value=5.0), \
         mock.patch.object(agent_tools, "_health_bundle", return_value=BUNDLE), \
         mock.patch.object(agent_tools.nfr_metrics, "fetch_reading", return_value=None), \
         mock.patch.object(agent_tools.time, "monotonic", side_effect=clock.monotonic), \
         mock.patch.object(agent_tools.time, "sleep", side_effect=clock.sleep):
        text = agent_tools.verify_metrics_stabilization(json.dumps(metrics(1, 40, score=-0.5)))
    assert text.startswith("UNVERIFIABLE") and agent_tools.run_outcome["verification"] == "UNVERIFIABLE"


@pytest.mark.parametrize("points,expected", [
    ([(20, 0.1)], "STABLE"),                                   # the user's rule: one healthy reading is STABLE
    ([(20, -0.5)], "WAIT"),                                    # one anomalous reading: nothing to compare yet
    ([(20, -0.5), (30, -0.8)], "WAIT"),                        # a fall within the noise of +20 -> +30 s (0.38)
    ([(20, -0.5), (30, -1.0)], "UNSTABLE: worse"),             # a fall beyond it
    ([(20, -0.5), (30, -0.5), (40, -0.5), (50, -0.45), (60, -0.65)], "UNSTABLE: worse"),   # beyond 0.10 at +60 s
    ([(20, -1.0), (30, -1.0), (40, -1.0)], "WAIT"),
    ([(20, -1.0), (30, -1.0), (40, -1.0), (50, -1.0)], "UNSTABLE: not improving"),          # flat for 30 s
    ([(20, -1.0), (30, -0.9), (40, -0.8), (50, -0.7)], "UNSTABLE: not improving"),          # a rise within the noise
    ([(20, -1.5), (30, -1.2), (40, -0.9), (50, -0.6)], "WAIT"),                             # a rise beyond it
    ([(20, -1.5), (30, -1.2), (40, -0.9), (50, -0.6), (60, 0.1)], "STABLE"),
    ([(t, -30 + 0.02 * t) for t in range(20, 250, 10)], "UNSTABLE: still anomalous after 4 min"),
    # real readings of post-change data only (Prometheus, 2026-11-01 / 02):
    ([(20, 1.0)], "STABLE"),                                   # the scale 1->2 of the smoke run 18:04 (1 m: +50 s)
    ([(20, 0.59)], "STABLE"),                                  # the stuck restart of 04:43 (1 m: +60 s)
    ([(20, -11.02), (30, -44.40)], "UNSTABLE: worse"),        # the wrong restart at 280 rps (1 m: +30 s)
    ([(20, -10.96), (30, -10.96), (40, -13.33)], "UNSTABLE: worse"),           # 1->3 at 280 rps (1 m: +60 s)
    ([(20, -10.63), (30, -10.62), (40, -10.60), (50, -10.67)], "UNSTABLE: not improving"),  # restart, 3 pods (+90 s)
])
def test_judge_trajectory(points, expected):
    assert health_model.judge_trajectory(BUNDLE, points).startswith(expected)


# ---------------------------------------------------------------- incident memory (the model's space)

class FakeCollection:
    """The ChromaDB calls the memory uses; distances are squared L2 like ChromaDB's default."""
    def __init__(self, items=()):
        self.items = list(items)   # (id, embedding, document, metadata)

    def count(self):
        return len(self.items)

    def get(self, where, include):
        return {"ids": [i for i, _, _, m in self.items if m["status"] == where["status"]]}

    def query(self, query_embeddings, n_results, where, include):
        q = query_embeddings[0]
        hits = sorted(((sum((a - b) ** 2 for a, b in zip(q, e)), d, m) for _, e, d, m in self.items
                       if m["status"] == where["status"]), key=lambda h: h[0])[:n_results]
        return {"distances": [[h[0] for h in hits]], "documents": [[h[1] for h in hits]],
                "metadatas": [[h[2] for h in hits]]}

    def add(self, ids, embeddings, documents, metadatas):
        self.items += list(zip(ids, embeddings, documents, metadatas))


def _stored(state, action, status="resolved"):
    return (f"id-{action}", health_model.embedding({"params": PARAMS}, state), f"state for {action}",
            {"status": status, "actions": action, "recovery_s": 70, "diagnosis": f"why {action}", "time": "t"})


STORED = [
    _stored(metrics(2, 170, p95=0.45), "scale 2->3"),           # overload at 2 pods
    _stored(metrics(2, 30), "scale 2->1"),                      # waste at 2 pods
    _stored(metrics(1, 40, p95=3.0, err=0.6), "restart"),       # stuck at 1 pod
    _stored(metrics(2, 30), "scale 2->1 FAILED", "failed"),     # failures are never returned
]


def memory_for(state, items=STORED):
    with mock.patch.object(agent_tools, "_get_collection", return_value=FakeCollection(items)), \
         mock.patch.object(agent_tools, "_health_bundle", return_value=BUNDLE):
        return agent_tools.query_knowledge_base(state)


def test_memory_returns_the_waste_incident_for_a_waste_state():
    text = memory_for(metrics(2, 32))
    assert "Action: scale 2->1, verified STABLE in 70 s." in text.split("\n")[2]
    assert "FAILED" not in text and agent_tools.MEMORY_HIT.match(text)


def test_memory_returns_the_overload_incident_for_an_overload_state():
    text = memory_for(metrics(2, 165, p95=0.5))
    assert text.splitlines()[0].startswith("1 of the 3 verified past incidents is close to this state")
    assert "scale 2->3" in text.splitlines()[2] and "scale 2->1" not in text   # the far one is not listed


def test_memory_says_no_similar_incident_for_a_different_situation():
    """A stuck app at 3 pods must not be shown 2-pod capacity incidents as similar (the pod count is far apart)."""
    text = memory_for(metrics(3, 120, p95=3.0, err=0.3))
    assert text.startswith("No similar past incident") and "does not carry over" in text
    assert not agent_tools.MEMORY_HIT.match(text) and "These are hints" not in text


def test_memory_without_verified_incidents_and_unreachable():
    assert memory_for(metrics(1, 40), items=[STORED[3]]).startswith("No verified past incidents yet (1 stored")
    with mock.patch.object(agent_tools, "_get_collection", return_value=None):
        assert "unavailable" in agent_tools.query_knowledge_base(metrics(1, 5))


def test_save_incident_stores_status_embedding_and_trajectory():
    collection = FakeCollection()
    agent_tools.reset_run_outcome()
    agent_tools.run_outcome.update(detail="STABLE\nHealth score: ...", recovery_s=85, score_after=0.07)
    state = {**metrics(1, 40, p95=3.0, err=0.5, score=-1.1), "explanation": ["p95 latency 3.00 s is above ..."]}
    with mock.patch.object(agent_tools, "_get_collection", return_value=collection), \
         mock.patch.object(agent_tools, "_health_bundle", return_value=BUNDLE):
        assert agent_tools.save_incident(state, ["restart"], "STABLE", "Root cause: pool leak", "v10").startswith(
            "Success: incident saved as resolved")
        agent_tools.save_incident(state, ["scale 1->2"], "UNSTABLE", "", "v10")
    (_, emb, doc, meta), (_, _, _, meta2) = collection.items
    assert emb == health_model.embedding({"params": PARAMS}, state)
    assert meta["status"] == "resolved" and meta["recovery_s"] == 85 and meta["score_before"] == -1.1
    assert meta["actions"] == "restart" and meta["agent_version"] == "v10" and "p95 latency 3.00 s" in doc
    assert meta2["status"] == "failed"


# ---------------------------------------------------------------- rollback

def test_rollback_only_for_scale_down():
    import agent
    with mock.patch.object(agent, "scale_kubernetes_deployment", return_value="✅ ok") as scale:
        assert agent._rollback_failed_scale_down(["scale 1->2"]) is None
        assert agent._rollback_failed_scale_down([]) is None
        assert agent._rollback_failed_scale_down(["restart"]) is None
        assert agent._rollback_failed_scale_down(["scale 3->2"]) == "rollback to 3"
        scale.assert_called_once_with(replicas=3)


def _trigger(actions, verdict, detail=None):
    """Run trigger_ai_agent with a fake LLM that applies `actions` and a fake verification returning `verdict`."""
    import agent
    logged = []

    def fake_run(_prompt):
        for a in actions:
            agent_tools._record_action(a)
        return "Root cause: ..."

    def fake_verify(_metrics_json):
        agent_tools.run_outcome.update(verification=verdict, detail=detail or verdict)
        return detail or verdict

    def fake_scale(replicas):
        agent_tools._record_action(f"scale 1->{replicas}")
        return "✅ ok"

    with mock.patch.object(agent.sre_agent, "run", side_effect=fake_run), \
         mock.patch.object(agent, "verify_metrics_stabilization", side_effect=fake_verify), \
         mock.patch.object(agent, "scale_kubernetes_deployment", side_effect=fake_scale), \
         mock.patch.object(agent, "query_knowledge_base", return_value="none"), \
         mock.patch.object(agent, "save_incident", return_value="Success: saved") as save, \
         mock.patch.object(agent, "_log_incident", side_effect=logged.append):
        result = agent.trigger_ai_agent(json.dumps(metrics(3, 30, score=-0.2)))
    return result, logged[0], save


def test_failed_scale_down_is_rolled_back_logged_saved_as_failed_and_not_rewoken():
    """The rollback goes through the scale tool, which resets run_outcome; the logged verdict must still be the
    agent action's (UNSTABLE). Code already undid it, so no re-wake."""
    result, row, save = _trigger(["scale 3->1"], "UNSTABLE", "UNSTABLE: worse than before the action")
    assert result == {"resolved": False, "rewake": False, "verdict": "UNSTABLE: worse than before the action",
                      "changed_at": None,     # the fake verification sets no rollout time
                      "rolled_back": True}    # the detector follows the restored count
    assert row["verification"] == "UNSTABLE" and row["actions"] == "scale 3->1; rollback to 3"
    assert save.call_args.args[2] == "UNSTABLE"


def test_failed_restart_asks_for_a_rewake():
    result, row, _ = _trigger(["restart"], "UNSTABLE", "UNSTABLE: not improving (...)")
    assert result["rewake"] is True and row["rewake"] is True


def test_stable_action_is_resolved_and_saved():
    result, row, save = _trigger(["restart"], "STABLE")
    assert result["resolved"] is True and result["rewake"] is False and row["saved_to_memory"] is True
    save.assert_called_once()


def test_no_action_is_not_verified_or_saved():
    result, row, save = _trigger([], "")
    assert result["resolved"] is True and row["actions"] == "" and row["verification"] == ""
    save.assert_not_called()


# ---------------------------------------------------------------- LLM retry wrapper

def _gen(responses):
    """Patch LiteLLMModel.generate to return / raise the given items in order."""
    import agent
    it = iter(responses)

    def fake(self, *a, **k):
        item = next(it)
        if isinstance(item, Exception):
            raise item
        return item
    return mock.patch.object(agent.LiteLLMModel, "generate", fake), mock.patch.object(agent.time, "sleep")


def test_retry_on_empty_response_then_success():
    import agent
    from smolagents.models import ChatMessage
    p1, p2 = _gen([ChatMessage(role="assistant", content=None),
                   ChatMessage(role="assistant", content="   "),
                   ChatMessage(role="assistant", content="```python\nfinal_answer('ok')\n```")])
    with p1, p2:
        agent.model.reset_stats()
        out = agent.model.generate([])
    assert "final_answer" in out.content
    assert agent.model.stats == {"calls": 3, "retries": 2, "fallback_calls": 0, "fenced": 0}


def test_bare_code_reply_gets_its_fence_and_prose_does_not():
    """A33: smolagents appends the closing fence to a reply without one, so bare code failed to parse (17 of 44
    capacity runs of the first v14 draft lost a step). A reply that is Python as a whole gets the fence; anything with
    prose or a fence is left alone."""
    import agent
    from smolagents.models import ChatMessage
    bare = "# 67.9 rps is below the band of 2 pods\nscale_kubernetes_deployment(replicas=1)"
    p1, p2 = _gen([ChatMessage(role="assistant", content=bare)])
    with p1, p2:
        agent.model.reset_stats()
        out = agent.model.generate([])
    assert out.content == f"```python\n{bare}\n```" and agent.model.stats["fenced"] == 1
    from smolagents.utils import parse_code_blobs
    assert parse_code_blobs(out.content + "```", ("```python", "```")).strip() == bare   # what CodeAgent then does
    thoughts = "Thoughts: The logs are clean and the load is inside the band.\nfinal_answer(\"No action taken: transient.\")"
    msg = ChatMessage(role="assistant", content=thoughts)   # 2026-11-04: the "Thoughts:" line, then unfenced code
    assert agent._fence_bare_code(msg)
    assert msg.content == ("Thoughts: The logs are clean and the load is inside the band.\n"
                           "```python\nfinal_answer(\"No action taken: transient.\")\n```")
    for text in ("Thoughts: scale down.\n```python\nscale_kubernetes_deployment(replicas=1)\n```",
                 "I will scale down now.\nscale_kubernetes_deployment(replicas=1)",
                 "Thought: x\n<code>\nprint(1)\n</code>", "No action taken: the breach is short.", "ok",
                 "# only a comment"):
        msg = ChatMessage(role="assistant", content=text)
        assert not agent._fence_bare_code(msg) and msg.content == text


def test_retry_when_message_has_no_text_but_tool_calls():
    """2026-10-03: Gemini answered with no text (content None, native tool_calls) 5 times in a row."""
    import agent
    from types import SimpleNamespace
    from smolagents.models import ChatMessage
    p1, p2 = _gen([SimpleNamespace(content=None, tool_calls=["call"]),
                   ChatMessage(role="assistant", content="```python\nfinal_answer('ok')\n```")])
    with p1, p2:
        agent.model.reset_stats()
        assert "final_answer" in agent.model.generate([]).content
    assert agent.model.stats["retries"] == 1


def test_retry_on_503_then_success():
    import agent, litellm
    from smolagents.models import ChatMessage
    err = litellm.exceptions.ServiceUnavailableError("high demand", llm_provider="gemini", model="x")
    p1, p2 = _gen([err, ChatMessage(role="assistant", content="ok")])
    with p1, p2:
        agent.model.reset_stats()
        assert agent.model.generate([]).content == "ok"


def test_fallback_model_after_primary_keeps_failing():
    """4 transient failures of the primary, then the fallback model answers (default gemini-2.5-flash)."""
    import agent, litellm
    from smolagents.models import ChatMessage
    err = litellm.exceptions.ServiceUnavailableError("high demand", llm_provider="gemini", model="x")
    used = []

    def fake(self, *a, **k):
        used.append(self.model_id)
        if self.model_id == agent.PRIMARY_MODEL:
            raise err
        return ChatMessage(role="assistant", content="```python\nfinal_answer('ok')\n```")
    with mock.patch.object(agent.LiteLLMModel, "generate", fake), mock.patch.object(agent.time, "sleep"), \
         mock.patch.object(agent, "FALLBACK_MODEL", "gemini/fallback-model"):
        agent.model.reset_stats()
        assert "final_answer" in agent.model.generate([]).content
    assert used == [agent.PRIMARY_MODEL] * 4 + ["gemini/fallback-model"]
    assert agent.model.stats["fallback_calls"] == 1 and agent.model.model_id == agent.PRIMARY_MODEL


def test_every_llm_call_has_a_timeout_and_one_retry_policy():
    """v14 (A33, proposed in A27): a stalled provider call is cut after CALL_TIMEOUT_SECONDS and retried like a 503
    (litellm's default is 6000 s), and smolagents' own uncounted retry of 429s is off."""
    import agent
    from smolagents.models import ChatMessage
    seen = {}

    def completion(**kwargs):
        seen.update(kwargs)
        raise agent.litellm.exceptions.RateLimitError("429 quota", llm_provider="gemini", model="x")
    with mock.patch.object(agent.model.client, "completion", completion), mock.patch.object(agent.time, "sleep"), \
         mock.patch.object(agent, "FALLBACK_MODEL", None):
        agent.model.reset_stats()
        with pytest.raises(agent.litellm.exceptions.RateLimitError):
            agent.model.generate([ChatMessage(role="user", content="hi")])
    assert seen["timeout"] == agent.CALL_TIMEOUT_SECONDS == 60
    assert agent.model.stats["calls"] == 4   # 1 + the wrapper's 3 retries, none hidden inside smolagents


def test_non_transient_error_is_not_retried():
    import agent
    p1, p2 = _gen([ValueError("bad request")])
    with p1, p2:
        agent.model.reset_stats()
        with pytest.raises(ValueError):
            agent.model.generate([])
    assert agent.model.stats["calls"] == 1


# ---------------------------------------------------------------- v6 tools (2026-10-03)
import datetime as _dt  # noqa: E402
from types import SimpleNamespace as NS  # noqa: E402

DEP = "aiops-backend-deployment"
NOW = _dt.datetime.now(_dt.timezone.utc)


def _rs(revision, pod_hash, env=None, restarted="2026-10-03T10:00:00Z", minutes_ago=10, owner=DEP):
    container = NS(image="aiops-backend:latest", resources=NS(limits={"cpu": "1", "memory": "1Gi"}),
                   env=[NS(name=k, value=v) for k, v in (env or {}).items()])
    template = NS(metadata=NS(annotations={"kubectl.kubernetes.io/restartedAt": restarted},
                              labels={"app": "aiops-backend", "pod-template-hash": pod_hash}),
                  spec=NS(containers=[container]))
    return NS(metadata=NS(annotations={"deployment.kubernetes.io/revision": str(revision)},
                          labels={"pod-template-hash": pod_hash},
                          owner_references=[NS(kind="Deployment", name=owner)],
                          creation_timestamp=NOW - _dt.timedelta(minutes=minutes_ago)),
              spec=NS(template=template))


def _pod(name, pod_hash, ready=True, minutes_ago=5):
    return NS(metadata=NS(name=name, labels={"pod-template-hash": pod_hash}, deletion_timestamp=None),
              status=NS(conditions=[NS(type="Ready", status="True" if ready else "False")], phase="Running",
                        start_time=NOW - _dt.timedelta(minutes=minutes_ago)))


@pytest.fixture
def fake_cluster():
    """Two pods of revision 7 (hash h7); revisions 6 (restart only) and 7 (env added)."""
    agent_tools.reset_run_outcome()
    apps, core = mock.MagicMock(), mock.MagicMock()
    apps.list_namespaced_replica_set.return_value.items = [
        _rs(5, "h5", restarted="2026-10-03T09:00:00Z", minutes_ago=60),
        _rs(6, "h6", minutes_ago=20),
        _rs(7, "h7", env={"FEATURE_X": "true"}, minutes_ago=2),
        _rs(3, "hx", owner="some-other-deployment"),
    ]
    dep = mock.MagicMock()
    dep.metadata.annotations = {"deployment.kubernetes.io/revision": "7"}
    dep.status.available_replicas = 2
    dep.spec.replicas = 2
    apps.read_namespaced_deployment.return_value = dep
    apps.api_client.sanitize_for_serialization.side_effect = lambda t: {
        "metadata": {"labels": dict(t.metadata.labels), "annotations": dict(t.metadata.annotations)},
        "spec": {"containers": [{"env": [{"name": e.name, "value": e.value} for e in t.spec.containers[0].env]}]}}
    core.list_namespaced_pod.return_value.items = [_pod(f"{DEP}-h7-aaaaa", "h7"), _pod(f"{DEP}-h7-bbbbb", "h7")]
    with mock.patch.object(agent_tools, "get_kube_config"), \
         mock.patch.object(agent_tools.client, "AppsV1Api", return_value=apps), \
         mock.patch.object(agent_tools.client, "CoreV1Api", return_value=core):
        yield apps, core, dep


def test_pod_breakdown_shows_the_sick_pod(fake_cluster):
    """A runaway job in one pod: high CPU per request and event-loop lag on that pod only."""
    hog, ok = f"{DEP}-h7-aaaaa", f"{DEP}-h7-bbbbb"
    per_query = {"cpu": {hog: 0.95, ok: 0.30}, "throttling": {hog: 0.2, ok: 0.01}, "rps": {hog: 3.0, ok: 4.0},
                 "errors": {}, "p95": {hog: 0.5, ok: 0.1}, "lag": {hog: 1.1, ok: 0.05},
                 "memory": {hog: 120 * 2**20, ok: 118 * 2**20}, "memory_limit": {hog: 2**30, ok: 2**30},
                 "restarts": {hog: 0, ok: 0}}
    by_query = {q: per_query[k] for k, q in agent_tools.POD_QUERIES.items()}
    with mock.patch.object(agent_tools, "_prom_by_pod", side_effect=lambda q: by_query[q]):
        text = agent_tools.get_pod_breakdown()
    hog_line = text.split(hog)[1].split(ok)[0]
    assert "revision 7" in hog_line and "CPU per request 0.317 core-s" in hog_line
    assert "event-loop lag p99 1.10 s" in hog_line and "120 MiB / 1024 MiB limit" in hog_line
    assert "CPU per request 0.075 core-s" in text.split(ok)[1]
    # v14 (A33): the lag the prompt's restart rule compares with is given, measured on healthy traffic
    assert (f"event-loop lag p99 ~{agent_tools.HEALTHY_LAG_P99} s (max {agent_tools.HEALTHY_LAG_P99_MAX})"
            in text.split(hog)[0])


def _breakdown_deployment_line():
    with mock.patch.object(agent_tools, "_prom_by_pod", return_value={}):
        return agent_tools.get_pod_breakdown().splitlines()[-1]


def test_pod_breakdown_names_the_deployment_change(fake_cluster):
    """A34 (2026-11-08): the deployment's last change is a line of the pod breakdown (until then a tool of its own,
    get_deployment_history, which never changed a decision in phase 2)."""
    line = _breakdown_deployment_line()
    assert line.startswith("Deployment: revision 7 is current, created at ")
    assert "(2m" in line and line.endswith("change from revision 6: env FEATURE_X=true added.")
    assert "some-other" not in line and "revision 3" not in line


def _log(seconds, level, method, path, message, source="0123456789abcdef"):
    stamp = (NOW + _dt.timedelta(seconds=seconds)).isoformat().replace("+00:00", "Z")
    return f"[{stamp}] [{level}] [{source}] " + (f"{method} {path} " if method else "") + f"- {message}"


def _steady_then_stuck():
    """5 min of steady traffic (one rare request just before the end), then the stuck fault's lines."""
    lines = []
    for i in range(400):
        for method, path in (("GET", f"/places/{1000 + i}"), ("GET", "/places/search")):
            lines.append(_log(i * 0.75, "INFO", method, path, "Request started"))
            lines.append(_log(i * 0.75, "INFO", method, path, "Request completed | Duration: 1ms | Status: 200"))
    lines.append(_log(299, "INFO", "POST", "/admin/pool-resize", "Request started"))
    for i in range(30):
        lines.append(_log(300 + i, "ERROR", "GET", f"/places/{7 + i}", "DB connection pool exhausted: waited 3000ms "
                          "for a free connection (0/10 idle since 2026-10-03T10:05:00.000Z)", source=f"{i:016x}"))
        lines.append(_log(300 + i, "ERROR", "GET", f"/places/{7 + i}", "Server error (5xx): 503 | Duration: 3001ms | "
                          "Status: 503", source=f"{i:016x}"))
    lines.append(_log(310, "WARN", None, None, 'job "rebuild-search-index" started', source="scheduler"))
    lines.append("FATAL ERROR: Reached heap limit Allocation failed - JavaScript heap out of memory")
    return "\n".join(lines)


def test_logs_show_how_the_problem_started(fake_cluster):
    """A34 (2026-11-08): the last 10 min of every pod, warnings and errors grouped by message with their first and last
    time and endpoints, and the rare requests of the window. Until then the last 10 problem lines of the last 200 lines:
    at 57 rps the last 1.8 s, ten copies of the symptom."""
    _, core, _ = fake_cluster
    core.read_namespaced_pod_log.return_value = _steady_then_stuck()
    text = agent_tools.get_kubernetes_logs()
    core.list_namespaced_pod.assert_called_once_with(namespace="default", label_selector="app=aiops-backend")
    assert core.read_namespaced_pod_log.call_args.kwargs["since_seconds"] == 600
    pod = text.split(f"--- Pod {DEP}-h7-aaaaa:")[1].split("--- Pod")[0]
    clock = lambda seconds: (NOW + _dt.timedelta(seconds=seconds)).astimezone().strftime("%H:%M:%S")
    assert "Warnings and errors, 4 kind(s), in order of first appearance:" in pod
    pool = next(l for l in pod.splitlines() if "DB connection pool exhausted" in l)
    assert pool.startswith(f"- ERROR x30, first {clock(300)}, last {clock(329)} on GET /places/:id 30: ")
    assert sum("Server error (5xx): 503" in l for l in pod.splitlines()) == 1     # one kind, not 30
    assert "- WARN x1" in pod and 'job "rebuild-search-index" started' in pod
    assert "- unstructured x1" in pod and "heap out of memory" in pod
    assert "Request started" not in pod and "Status: 200" not in pod               # requests are not warnings
    assert pod.splitlines()[-1] == ("Rare requests (called at most 3 times, of 801 requests in the window): "
                                    f"POST /admin/pool-resize at {clock(299)}.")


def test_logs_of_steady_traffic_and_of_a_quiet_pod(fake_cluster):
    _, core, _ = fake_cluster
    steady = "\n".join(_log(i * 0.5, "INFO", "GET", "/places/search", "Request started") for i in range(400))
    core.read_namespaced_pod_log.side_effect = [steady, _log(1, "INFO", "GET", "/ready", "Request started")]
    text = agent_tools.get_kubernetes_logs()
    first, second = text.split("--- Pod")[1:]
    assert "Warnings and errors: none." in first
    assert "Rare requests: none; every endpoint called in the window (400 requests) is part of the steady" in first
    assert "Rare requests: too little traffic to tell (1 requests in the window)." in second


def test_recent_actions_show_failed_action_and_expire():
    import agent
    agent.RECENT_ACTIONS.clear()
    now = 1_000_000.0
    agent.RECENT_ACTIONS.append({"t": now - 120, "woke_at": "2026-10-03 10:00:00",
                                 "actions": ["scale 3->1", "rollback to 3"], "verdict": "UNSTABLE",
                                 "error": "", "answer": ""})
    agent.RECENT_ACTIONS.append({"t": now - 20 * 60, "woke_at": "2026-10-03 09:42:00",
                                 "actions": ["scale 1->2"], "verdict": "STABLE", "error": "", "answer": ""})
    text = agent._recent_actions_text(now)
    assert "scale 3->1; rollback to 3; verification: UNSTABLE." in text and "2 min ago" in text
    assert "09:42" not in text
    agent.RECENT_ACTIONS.clear()
    assert agent._recent_actions_text(now).startswith("None")


def test_deployment_line_after_a_rollback(fake_cluster):
    """A rollback re-uses the old ReplicaSet (revision 6 -> 8): the line must say that 8 re-applied 6, when (from the
    events), and what changed from 7, the revision it replaced."""
    apps, core, dep = fake_cluster
    rs6 = _rs(8, "h6", minutes_ago=20)
    rs6.metadata.annotations["deployment.kubernetes.io/revision-history"] = "6"
    apps.list_namespaced_replica_set.return_value.items = [
        _rs(5, "h5", restarted="2026-10-03T09:00:00Z", minutes_ago=60), rs6,
        _rs(7, "h7", env={"FEATURE_X": "true"}, minutes_ago=5)]
    dep.metadata.annotations = {"deployment.kubernetes.io/revision": "8"}
    rs6.metadata.name = f"{DEP}-h6"
    core.list_namespaced_event.return_value.items = [
        NS(message=f"Scaled up replica set {DEP}-h6 from 0 to 1", last_timestamp=NOW - _dt.timedelta(minutes=1),
           event_time=None, metadata=NS(creation_timestamp=None))]
    line = _breakdown_deployment_line()
    assert line.startswith("Deployment: revision 8 is current, re-applied the template of revision 6 at ")
    assert "(1m" in line and line.endswith("change from revision 7: env FEATURE_X removed.")   # ~1 min ago


# ---------------------------------------------------------------- computed facts (v10)

def _fake_min_pods(_bundle, rps):
    """The smallest count whose band (BUNDLE["bands"]) holds rps, as health_model.min_healthy_pods would say."""
    bands = sorted(BUNDLE["bands"].items())
    fits = [n for n, (lo, hi) in bands if lo <= rps <= hi]
    return (fits[0], True) if fits else (next((n for n, (lo, hi) in bands if rps <= hi), bands[-1][0]), False)


def test_facts_take_the_minimum_pod_count_from_the_health_model_and_the_load_trend():
    import agent
    with mock.patch.object(agent, "_health_bundle", return_value=BUNDLE), \
         mock.patch.object(agent.health_model, "min_healthy_pods", side_effect=_fake_min_pods):
        over = agent._computed_facts(metrics(1, 120, score=-1.3, p95=0.5))
        ramp = agent._computed_facts({**metrics(2, 158, p95=0.24, score=-0.2), "load_trend_rps_per_min": 22.0})
        steady = agent._computed_facts({**metrics(2, 120, score=-0.4), "load_trend_rps_per_min": 0.5})
        stuck = agent._computed_facts({**metrics(1, 57, p95=3.0, score=-63.0, ready=0),
                                       "explanation": ["64.0% of requests fail (5xx)"]})
        waste = agent._computed_facts({**metrics(3, 105, score=-0.37), "load_trend_rps_per_min": -15.0})
        beyond = agent._computed_facts(metrics(3, 300, score=-0.5))
        idle = agent._computed_facts(metrics(1, 2, score=-1.4))
        idle3 = agent._computed_facts(metrics(3, 2, score=-2.0))
    assert "healthy for this load: 2. Current: 1." in over and "for 1 pod(s) is 4-87 rps: the load is above it" in over
    # the smoke run of 2026-10-23 05:04: 158 rps on 2 pods and rising is a capacity case, not a transient
    assert "for the 191 rps the trend reaches in 90 s" in ramp
    assert ": 3. Current: 2." in ramp
    assert ": 2. Current: 2." in steady and "inside it, so the load alone does not" in steady
    assert "Only 0 of 1 pod(s) are ready" in stuck and "Health score -63.00" in stuck and ": 1. Current: 1." in stuck
    assert ": 2. Current: 3." in waste and "below it (over-provisioned)" in waste
    assert "3 (the maximum allowed: no pod count is healthy for this load)" in beyond
    # below every band (v12, A31): the smallest count, not the largest (v10 / v11 said "minimum 3" for 1 pod at 2 rps)
    assert ": 1 (the smallest count: the load is below every pod count's healthy band). Current: 1." in idle
    assert ": 1 (the smallest count" in idle3 and "Current: 3." in idle3


def test_svm_hpa_facts_state_the_band_not_the_minimum():
    """v16.1 (A41): under svm-hpa the agent does not scale and is woken with the load inside the band, so the facts give
    where the load sits in the current count's band and no minimum pod count (also while the capacity is recalibrated)."""
    import agent
    import variants
    with mock.patch.object(variants, "ROLE", "svm-hpa"), \
         mock.patch.object(agent, "_health_bundle", return_value=BUNDLE), \
         mock.patch.object(agent.health_model, "min_healthy_pods", side_effect=_fake_min_pods):
        hog = agent._computed_facts({**metrics(1, 35, p95=1.4, score=-4.0), "load_trend_rps_per_min": 0.0})
        mix = agent._computed_facts({**metrics(2, 70, p95=0.44, score=-1.7), "cost_factor": 1.59})
    assert "Minimum pod count" not in hog and "inside it, so the load alone does not explain" in hog
    assert "Minimum pod count" not in mix and "counts the 70.0 rps as 111.3 rps. The band below is in counted rps." in mix
    with mock.patch.object(agent, "_health_bundle", return_value=BUNDLE), \
         mock.patch.object(agent.health_model, "min_healthy_pods", side_effect=_fake_min_pods):
        assert "The bands and the minimum below are in counted rps." in agent._computed_facts(
            {**metrics(2, 70, p95=0.44, score=-1.7), "cost_factor": 1.59})          # v15's text as it was


def test_system_prompt_classifies_by_the_minimum_pod_count_and_states_the_nfrs():
    import agent
    p = agent.SYSTEM_PROMPT
    assert "the minimum pod count in the facts differs from the current count" in p
    assert "Scale up when the minimum is higher than now" in p and "Scale down when it is lower" in p
    assert "p95 below 0.35 s" in p and "fewer than 1% of requests fail" in p and f"at most {nfr_metrics.MAX_PODS} pods" in p
    # one capacity source: the model's bands next to the measured break points (v13 listed 95 / 165 / 255 rps too)
    # v15's model and capacity table (750m pods; v14: "| 2 | 73.5-162.1 rps | ~195 rps |", and no "~165 rps")
    assert "| 2 | 46.5-113.7 rps | ~141.2 rps |" in p and "~116.2 rps" not in p


def test_incident_message_states_the_reading_its_window_and_ends_with_the_task():
    import agent
    m = {**metrics(2, 169.7, p95=0.22, score=-0.19), "load_trend_rps_per_min": 21.6, "timestamp": "19:12:10",
         "avg_cpu_per_pod": 0.71}
    with mock.patch.object(agent, "_health_bundle", return_value=BUNDLE), \
         mock.patch.object(agent.health_model, "min_healthy_pods", side_effect=_fake_min_pods):
        full = agent.incident_message({**m, "window": "1m"}, "MEMORY", "RECENT")
        short = agent.incident_message({**m, "window": "40s"}, "MEMORY", "RECENT")
        unknown = agent.incident_message({**m, "load_trend_rps_per_min": None}, "MEMORY", "RECENT")
    assert full.startswith("## Incident at 19:12:10") and "at the ingress, over the last minute)" in full
    assert "over the 40 s since the last change to the pods took effect" in short
    assert "169.7 rps on 2 pod(s) (84.8 per pod); trend over the last minute: rising, +21.6 rps per minute." in full
    assert "Pods ready: 2 of 2. CPU: 0.71 cores per pod." in full and "p95 latency: 0.22 s. Errors: 0.0%." in full
    assert "trend over the last minute: unknown" in unknown
    assert full.index("Computed facts") < full.index("RECENT") < full.index("MEMORY")
    assert full.splitlines()[-1].startswith("Classify this incident and act on it")
    assert "{" not in full and "Signature" not in full       # no raw JSON, no signature (until v13)


# ---------------------------------------------------------------- A40 §3 (2026-12-03): the cost factor k, the request
# mix, the recalibration

import capacity_cost  # noqa: E402


@pytest.fixture
def fresh_cost():
    capacity_cost.reset()
    yield capacity_cost
    capacity_cost.reset()


def test_k_is_the_median_cost_of_the_serving_pods_over_the_reference_for_the_load():
    # 3 pods at ~30 rps: the reference of 20-40 rps per pod (0.00929); the idle pod (2 rps) does not count
    cpu = {"a": 30 * 0.0149, "b": 30 * 0.0148, "c": 30 * 0.040, "idle": 0.06}
    rps = {"a": 30.0, "b": 30.0, "c": 30.0, "idle": 2.0}
    assert capacity_cost.k_from(cpu, rps, 30.0) == pytest.approx(0.0149 / 0.00929)     # one hot pod does not move it
    assert capacity_cost.reference(10.0) == 0.01327 and capacity_cost.reference(75.0) == 0.00903
    assert capacity_cost.k_from({"idle": 0.06}, {"idle": 2.0}, 2.0) is None              # nothing serves >= 5 rps


def test_the_cost_factor_is_smoothed_and_applied_only_while_on(fresh_cost):
    for t, k in enumerate([1.5, 1.9, 1.6]):
        fresh_cost.record(k, 1000 + 10 * t)
    assert fresh_cost.smoothed() == pytest.approx(1.6)                                   # the median, not the last
    r = metrics(1, 40.0)
    assert fresh_cost.factor() == 1.0 and fresh_cost.apply(r) is r                      # off: the reading itself
    assert fresh_cost.switch_on() == (True, pytest.approx(1.6), 0.0)
    seen = fresh_cost.apply(r)
    assert seen["throughput"] == pytest.approx(64.0) and seen["throughput_measured"] == 40.0
    assert seen["cost_factor"] == pytest.approx(1.6) and seen["rps_per_pod"] == pytest.approx(64.0)
    fresh_cost.record(None, 1200)                         # nothing measurable for 2 minutes: the last factor stays
    assert fresh_cost.smoothed() is None and fresh_cost.factor() == pytest.approx(1.6)


def test_the_recalibration_is_refused_without_a_measurably_heavier_cost(fresh_cost):
    assert not fresh_cost.switch_on()[0] and "cannot be measured" in fresh_cost.switch_on()[1]
    for t in range(3):
        fresh_cost.record(1.2, 1000 + 10 * t)                  # within the normal range (<= 1.331, A40 §4)
    ok, why, waited = fresh_cost.switch_on()
    assert not ok and "not measurably heavier: " in why and "1.20" in why and waited == 0.0
    for t in range(3, 9):
        fresh_cost.record(1.6, 1000 + 10 * t)
    assert fresh_cost.switch_on()[0]
    assert not fresh_cost.switch_on()[0] and "already recalibrated" in fresh_cost.switch_on()[1]


def test_recalibrate_capacity_needs_both_observation_tools_and_records_the_action(fresh_cost):
    agent_tools.reset_run_outcome()
    for t in range(3):
        fresh_cost.record(1.6, 1000 + 10 * t)
    agent_tools.guard_start(enforce=True)
    try:
        refused = agent_tools.recalibrate_capacity()
        assert refused.startswith("Refused (diagnosis first): a recalibration") and not fresh_cost.is_on()
        agent_tools._guard_observed("get_pod_breakdown")
        agent_tools._guard_observed("get_kubernetes_logs")
        agent_tools.guard_step_done()
        out = agent_tools.recalibrate_capacity()
    finally:
        agent_tools.guard_stop()
    assert out.startswith("✅ Capacity recalibrated: requests now cost 1.60 times") and fresh_cost.is_on()
    assert agent_tools.run_outcome["actions"] == ["recalibrate (cost x1.60)"]
    assert agent_tools.run_outcome["acted_at"] is not None        # A40: the detector judges from this moment


def test_the_restart_refusal_text_is_v15s():
    agent_tools.guard_start(enforce=True)
    try:
        assert agent_tools._diagnosis_refusal().startswith("Refused (diagnosis first): a restart is disruptive, so look")
    finally:
        agent_tools.guard_stop()


MIX_RPS = {("GET", "/search"): 9.0, ("GET", "/:placeId"): 7.5, ("GET", "/:placeId/reviews"): 4.5,
           ("GET", "/:userId/recommendations"): 3.0, ("POST", "/login"): 8.0, ("POST", "/:placeId/reviews"): 1.5,
           ("POST", "/:userId(\\d+)/favourite-places"): 1.5, ("GET", "/ready"): 0.4,
           ("GET", "/places/100004/reviews"): 0.5}
MIX_P50 = {("POST", "/login"): 0.086, ("GET", "/search"): 0.012}


def test_the_request_mix_compares_the_shares_with_the_trained_mix_over_the_last_30_s():
    """A40 §12: the window of the cost k the agent reads (capacity_cost.NOW_SECONDS); the text goes into the incident."""
    prom = mock.Mock(side_effect=[MIX_RPS, MIX_P50])
    with mock.patch.object(agent_tools, "_prom_by_route", prom):
        out = agent_tools.request_mix_text()
    assert all("[30s]" in c.args[0] for c in prom.call_args_list)
    assert agent_tools.MIX_WINDOW == f"{capacity_cost.NOW_SECONDS}s"
    assert "over the last 30 s, all pods: 35.5 req/s" in out             # the probes left out
    assert "| POST /auth/login | 8.0 | 22.5% | 10% | 86 ms |" in out
    assert "| GET /places/<id>/reviews (no route matched) | 0.5 | 1.4% | - | n/a |" in out
    assert "POST /auth/login 10% -> 23%" in out.splitlines()[-1]
    with mock.patch.object(agent_tools, "_prom_by_route", side_effect=agent_tools.requests.ConnectionError("down")):
        assert agent_tools.request_mix_text().startswith("The request mix is not available (down)")
    assert not hasattr(agent_tools, "get_request_mix")                   # no longer a tool


def test_under_svm_hpa_the_incident_shows_the_request_mix_and_v15s_does_not():
    import agent
    m = {**metrics(1, 45.0, p95=0.40, score=-0.3), "load_trend_rps_per_min": 0.0, "timestamp": "06:36:10"}
    with mock.patch.object(agent, "_health_bundle", return_value=BUNDLE), \
         mock.patch.object(agent.health_model, "min_healthy_pods", side_effect=_fake_min_pods), \
         mock.patch.object(agent_tools, "_prom_by_route", side_effect=[MIX_RPS, MIX_P50]):
        v15 = agent.incident_message(m, "MEMORY", "RECENT")
        with mock.patch.object(agent.variants, "ROLE", "svm-hpa"):
            v16 = agent.incident_message(m, "MEMORY", "RECENT")
    assert "Requests by endpoint" not in v15 and "req/s" not in v15
    assert "### Requests by endpoint (last 30 s, against the trained mix)" in v16
    assert v16.index("Computed facts") < v16.index("Requests by endpoint") < v16.index("RECENT")
    assert "POST /auth/login 10% -> 23%" in v16 and v16.splitlines()[-1].startswith("Classify this incident")


def _ks_after_each_poll(fresh_cost, ks, start=1000):
    """A fake sleep: each poll of the tool sees the detector record the next k (10 s apart) on a fake clock."""
    clock = {"t": 0.0, "i": 0}

    def sleep(seconds):
        clock["t"] += seconds
        if clock["i"] < len(ks):
            fresh_cost.record(ks[clock["i"]], start + 10 * (clock["i"] + 3))
            clock["i"] += 1
    return sleep, (lambda: clock["t"])


def test_a_recalibration_asked_before_the_cost_shows_waits_for_it(fresh_cost):
    """A40 §12: woken ~36 s after the mix change the agent saw k 1.1-1.2 (A40 §8); the tool waits for k to rise."""
    for t in range(3):
        fresh_cost.record(1.1, 1000 + 10 * t)
    seen_waiting = []
    sleep, clock = _ks_after_each_poll(fresh_cost, [1.2, 1.5, 1.6, 1.6])

    def watching_sleep(s):
        seen_waiting.append(fresh_cost.waiting())
        sleep(s)
    ok, k, waited = fresh_cost.switch_on(wait_seconds=fresh_cost.WAIT_SECONDS, sleep=watching_sleep, clock=clock)
    assert ok and k == pytest.approx(1.5) and waited == 3 * fresh_cost.POLL_SECONDS   # the median of 1.2, 1.5, 1.6
    assert all(seen_waiting) and not fresh_cost.waiting() and fresh_cost.is_on()


def test_a_recalibration_whose_cost_never_rises_is_refused_after_two_minutes(fresh_cost):
    for t in range(3):
        fresh_cost.record(1.1, 1000 + 10 * t)
    sleep, clock = _ks_after_each_poll(fresh_cost, [1.1] * 40)
    ok, why, waited = fresh_cost.switch_on(wait_seconds=fresh_cost.WAIT_SECONDS, sleep=sleep, clock=clock)
    assert not ok and waited == fresh_cost.WAIT_SECONDS and "not measurably heavier after waiting 120 s" in why
    assert not fresh_cost.waiting() and not fresh_cost.is_on()


def test_a_recalibration_with_no_measurable_cost_is_refused_at_once(fresh_cost):
    """No pod serves >= 5 rps (stuck): not a heavier mix, so no waiting."""
    sleep = mock.Mock()
    ok, why, waited = fresh_cost.switch_on(wait_seconds=fresh_cost.WAIT_SECONDS, sleep=sleep)
    assert not ok and "cannot be measured" in why and waited == 0.0 and sleep.call_count == 0


def test_recalibrate_capacity_waits_and_says_how_long(fresh_cost):
    agent_tools.reset_run_outcome()
    for t in range(3):
        fresh_cost.record(1.1, 1000 + 10 * t)
    sleep, clock = _ks_after_each_poll(fresh_cost, [1.6, 1.6, 1.6])
    real = capacity_cost.switch_on
    agent_tools.guard_start(enforce=True)
    try:
        agent_tools._guard_observed("get_pod_breakdown")
        agent_tools._guard_observed("get_kubernetes_logs")
        agent_tools.guard_step_done()
        with mock.patch.object(capacity_cost, "switch_on",
                               side_effect=lambda **kw: real(**kw, sleep=sleep, clock=clock)) as on:
            out = agent_tools.recalibrate_capacity()
    finally:
        agent_tools.guard_stop()
    assert on.call_args.kwargs == {"wait_seconds": capacity_cost.WAIT_SECONDS}
    assert out.startswith("✅ The cost per request rose above normal after 10 s. Capacity recalibrated: requests now "
                          "cost 1.60 times")
    assert agent_tools.run_outcome["actions"] == ["recalibrate (cost x1.60, after 10 s for the cost to show)"]


def test_under_svm_hpa_a_code_block_may_run_as_long_as_the_recalibration_waits():
    """smolagents cuts a code block after 30 s (MAX_EXECUTION_TIME_SECONDS); v15 keeps that."""
    import agent
    from smolagents.local_python_executor import MAX_EXECUTION_TIME_SECONDS
    llm = mock.Mock()
    assert agent.make_sre_agent(llm).python_executor.timeout_seconds == MAX_EXECUTION_TIME_SECONDS == 30
    with mock.patch.object(agent.variants, "ROLE", "svm-hpa"):
        assert agent.make_sre_agent(llm).python_executor.timeout_seconds == capacity_cost.WAIT_SECONDS + 30


def test_the_facts_count_the_load_by_the_cost_factor_while_recalibrated():
    import agent
    m = {**metrics(1, 40.0, p95=0.40, score=-0.3), "cost_factor": 1.6, "load_trend_rps_per_min": 0.0}
    with mock.patch.object(agent, "_health_bundle", return_value=BUNDLE), \
         mock.patch.object(agent.health_model, "min_healthy_pods", side_effect=_fake_min_pods):
        facts = agent._computed_facts(m)
    assert "Capacity recalibrated: requests cost 1.60 times" in facts and "counts the 40.0 rps as 64.0 rps" in facts
    assert "The healthy load band for 1 pod(s) is 4-87 rps: the load (64.0 rps counted) is inside it" in facts


def test_right_after_a_mix_change_the_check_reads_k_now_not_the_two_minute_median(fresh_cost):
    """A40 §8 (the first live mixshift check, 3/12 02:09): 55 s after the change the 2-minute median was 1.06 and the
    tool refused the agent's right recalibration. The check reads the last 30 s; the factor starts from there."""
    for t in range(9):
        fresh_cost.record(1.0, 900 + 10 * t)                  # before the change (900-980)
    for t, k in enumerate([1.4, 1.5, 1.6]):
        fresh_cost.record(k, 990 + 10 * t)                    # after it (990-1010)
    assert fresh_cost.smoothed() == pytest.approx(1.0)        # what the first version checked
    assert fresh_cost.now_k() == pytest.approx(1.5)
    assert fresh_cost.switch_on() == (True, pytest.approx(1.5), 0.0)
    assert fresh_cost.factor() == pytest.approx(1.5)          # no reading from before the change in it
    fresh_cost.record(1.6, 1020)
    assert fresh_cost.factor() == pytest.approx(1.55) and fresh_cost.back_to_normal() is None


def test_pod_breakdown_under_svm_hpa_gives_the_cost_against_the_reference_for_the_load(fake_cluster):
    a, b = f"{DEP}-h7-aaaaa", f"{DEP}-h7-bbbbb"
    per_query = {"cpu": {a: 45 * 0.0141, b: 30 * 0.0093}, "throttling": {a: 0.6, b: 0.2}, "rps": {a: 45.0, b: 30.0},
                 "errors": {}, "p95": {a: 0.3, b: 0.1}, "lag": {a: 0.3, b: 0.1},
                 "memory": {a: 2**27, b: 2**27}, "memory_limit": {a: 2**30, b: 2**30}, "restarts": {a: 0, b: 0}}
    by_query = {q: per_query[k] for k, q in agent_tools.POD_QUERIES.items()}
    with mock.patch.object(agent_tools, "_prom_by_pod", side_effect=lambda q: by_query[q]), \
         mock.patch.object(agent_tools.variants, "ROLE", "svm-hpa"):
        text = agent_tools.get_pod_breakdown()
    assert "0.0088 core-s at 40-60 req/s" in text and "within 1.331 times it" in text and "max 0.019" not in text
    assert "CPU per request 0.014 core-s (1.60 times the reference at this load)" in text.split(a)[1].split(b)[0]
    assert "(1.00 times the reference at this load)" in text.split(b)[1]
    with mock.patch.object(agent_tools, "_prom_by_pod", side_effect=lambda q: by_query[q]):
        assert "max 0.019" in agent_tools.get_pod_breakdown()     # v15 as measured


def test_deployment_line_without_history_says_the_revision_came_from_a_rolling_restart(fake_cluster):
    """A40 §8 (the stuck check of 3/12 03:44): run_experiment.sh resets the revision history, and the agent read
    "created 7 min ago; no earlier revision is kept" as the cause. Under svm-hpa the line now gives the template's
    restartedAt (kubectl writes it with its offset, our restart tool in UTC)."""
    apps, _core, dep = fake_cluster
    for stamp in ("2026-10-03T10:00:00Z", "2026-10-03T12:00:00+02:00"):
        apps.list_namespaced_replica_set.return_value.items = [_rs(7, "h7", restarted=stamp, minutes_ago=2)]
        with mock.patch.object(agent_tools.variants, "ROLE", "svm-hpa"):
            line = _breakdown_deployment_line()
        assert "its pod template carries a rolling restart at" in line and "ago) (kubectl.kubernetes.io/restartedAt)" in line
        assert line.count(_dt.datetime(2026, 10, 3, 10, tzinfo=_dt.timezone.utc).astimezone().strftime("%H:%M:%S")) == 1
    assert _breakdown_deployment_line().endswith("no earlier revision is kept.")          # v15 as measured
