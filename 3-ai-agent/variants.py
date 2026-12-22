"""
The variants of the agent's role (design_decisions.md A38, 2026-11-27; the supervisors' meeting of 20/11, topic 4).
The memory variant of topic 5 (AIOPS_MEMORY=episode) went with the incident memory on 2026-12-10 (A42). Each one is
off unless its environment variable asks for it, so the default is agent v15 as measured in campaign-v15-2026-11-26
(without the incident memory since A42); each variant changes one thing.

  AIOPS_MODEL=<path>         another health_model.pkl (its window_noise.json next to it): the SVM candidates of A37
  AIOPS_ROLE=after-hpa       the HPA scales; the detector wakes the agent only for anomalies capacity does not explain;
                             the agent has no scale tool and a prompt without step 2A (4.1, 4.2)
  AIOPS_ROLE=svm-hpa         v16 (A39, 2026-11-29): the SVM decides the pod count and the Kubernetes HPA applies it (KEDA
                             reads the detector's /desired, 3-ai-agent/svm_scaledobject.yaml): a confirmed anomaly with the
                             load outside the current count's healthy band is capacity (the detector asks for the model's
                             minimum), inside it the agent is woken; (A40, 2026-12-03) the detector waits for the agent
                             until its action. v16.1 (A41, 2026-12-06): the prompt gives the situation, the goal and the
                             enforced constraints only (no capacity table, no rules per action, no minimum in the facts).
                             A40's request mix and recalibrate_capacity() went on 2026-12-17 (A48)
  AIOPS_CAPACITY_STREAK=<n>  svm-hpa only (A39.1, 2026-11-29 13:40, declared before its run): the readings in a row with
                             the load outside the band before a capacity request. Default 1 since A39.3 (the user: "if
                             you think we do it right, go"; A39 had 3). The agent is still woken only after 3 anomalous
                             readings. Added after the first check run: at 1->2 the 3 readings cost 20 s while one pod
                             went from 58.8 to 70.8 rps (p95 0.25 -> 0.79 s); offline, 1 gave 0 extra requests in 42 runs
  AIOPS_RULE_FIRST=on        code applies the prompt's step 2A (capacity -> scale to the minimum) with no LLM (4.3)
  AIOPS_PROMPT=no-minimum | no-table | examples | free
                             what the prompt says about the pod counts (4.4) and the freedom of the scale (4.5)
  AIOPS_SCALE_DOC=max        the scale tool's description says 1 to MAX_PODS replicas instead of v14's "1 to 3" (the
                             guard stays +-2). Added 2026-11-27 23:20, after the live run of `examples`: without the table
                             the LLM took "1 to 3" as the limit and never scaled above 3 pods (A38)
"""
import os

import health_model
import nfr_metrics

ROLE = os.getenv("AIOPS_ROLE", "agent-first").lower()
RULE_FIRST = os.getenv("AIOPS_RULE_FIRST", "off").lower() == "on"
PROMPT = os.getenv("AIOPS_PROMPT", "v15").lower()
MODEL_PATH = os.getenv("AIOPS_MODEL") or None
SCALE_DOC_MAX = os.getenv("AIOPS_SCALE_DOC", "v15").lower() == "max"
CAPACITY_STREAK = int(os.getenv("AIOPS_CAPACITY_STREAK", "1"))   # svm-hpa: readings outside the band before a request
PROMPTS = ("v15", "no-minimum", "no-table", "examples", "free")
FREE_SCALE_DELTA = 4          # 4.5: "the table says +2, the agent may do +4": any count 1..5 in one call
REACTION_MINUTES = 1.5        # = agent.REACTION_MINUTES

ROLES = ("agent-first", "after-hpa", "svm-hpa")
if ROLE not in ROLES:
    raise SystemExit(f"AIOPS_ROLE={ROLE}: expected one of {ROLES}")
if PROMPT not in PROMPTS:
    raise SystemExit(f"AIOPS_PROMPT={PROMPT}: expected one of {PROMPTS}")


def no_scale_tool():
    """after-hpa and svm-hpa: the HPA scales; the agent investigates and restarts (no scale tool, no step 2A)."""
    return ROLE in ("after-hpa", "svm-hpa")


def describe():
    """One line for the logs: which variant this process runs."""
    parts = [f"role {ROLE}", f"prompt {PROMPT}", "rule-first" if RULE_FIRST else "LLM for every wake-up"]
    if MODEL_PATH:
        parts.append(f"model {MODEL_PATH}")
    if SCALE_DOC_MAX:
        parts.append(f"scale tool says 1 to {nfr_metrics.MAX_PODS}")
    if ROLE == "svm-hpa":
        parts.append(f"capacity request after {CAPACITY_STREAK} anomalous reading(s)")
    return "A38 variant: " + ", ".join(parts)


def minimum_pods(bundle, rps, trend):
    """The agent's minimum pod count (agent._minimum_pods), for the detector's after-hpa filter."""
    need, _ = health_model.min_healthy_pods(bundle, max(rps, rps + max(0.0, trend or 0.0) * REACTION_MINUTES))
    return need


def capacity_explains(bundle, reading, trend):
    """after-hpa (4.1): the anomaly is the HPA's job unless the model's minimum pod count is <= the current pods and
    the latency or the errors are above the safe level. No fixed waiting time: an overload the HPA has not answered yet
    and a waste it keeps are both capacity."""
    need = minimum_pods(bundle, float(reading["throughput"]), trend)
    bad = (float(reading["latency_p95"]) > nfr_metrics.SAFE_P95
           or float(reading.get("error_rate") or 0.0) > nfr_metrics.SAFE_ERRORS)
    return not (need <= int(round(float(reading["replicas"]))) and bad)


def load_in_band(bundle, throughput, replicas):
    """svm-hpa (A39): would the model call this load healthy on this pod count with latency and errors at the safe
    level? The same probe as health_model.min_healthy_pods, so "inside the band" and "the minimum" never disagree."""
    probe = {"throughput": float(throughput), "latency_p95": 0.0, "error_rate": 0.0, "replicas": float(replicas)}
    return float(health_model.decision(bundle, [probe])[0]) >= 0


def capacity_target(bundle, reading, trend, max_delta=2):
    """svm-hpa (A39): the pod count the detector asks the HPA for after a confirmed anomaly, or None when the load is
    inside the current count's band (then capacity does not explain it: the agent is woken). Outside the band: the
    model's minimum for the load and a rising trend 1.5 min ahead (the same number v15's agent got as a fact), at most
    max_delta (v15's guard) from now, within 1..MAX_PODS. Equal to the current count only above every band on MAX_PODS."""
    reps = int(round(float(reading["replicas"])))
    if load_in_band(bundle, reading["throughput"], reps):
        return None
    need = minimum_pods(bundle, float(reading["throughput"]), trend)
    return max(1, min(nfr_metrics.MAX_PODS, reps + max(-max_delta, min(max_delta, need - reps))))


def coming_target(bundle, reading, trend, max_delta=2):
    """svm-hpa (A51.11, 2026-12-22): the same question for the load that is coming, asked only of an anomalous reading
    whose load is inside the band. The throughput is a 1 min mean, so on a ramp it reads 12-15 rps under the real load, and
    the band question alone answers "not capacity" a few readings too long. The pods the model wants for the load plus its
    rising trend 1.5 min ahead (REACTION_MINUTES), at most max_delta more than now; None when the current count is enough
    for that load too (steady or falling load: capacity does not explain the anomaly, the agent's case)."""
    reps = int(round(float(reading["replicas"])))
    need = minimum_pods(bundle, float(reading["throughput"]), trend)
    return min(nfr_metrics.MAX_PODS, reps + min(max_delta, need - reps)) if need > reps else None


# ---- The system prompt of each variant: exact replacements in v15's prompt (agent.SYSTEM_PROMPT), so every word that
# the variant does not change stays v15's. Each `old` must be in the prompt exactly once (checked).

_CAPACITY_V15 = ("   - Capacity: the minimum pod count in the facts differs from the current count, and all pods are ready. "
                 "The minimum is the smallest count the health model calls healthy for this load and for the load a "
                 "rising trend reaches before new pods serve. Go to 2A; no investigation is needed.\n"
                 "   - Something else: the minimum equals the current count but latency or errors are bad, or some pods "
                 "are not ready, or you are not sure. Go to 2B.\n"
                 "2A. Capacity: scale to the minimum with scale_kubernetes_deployment(replicas=N). Scale up when the "
                 "minimum is higher than now. Scale down when it is lower and the objectives are met, because pods the "
                 "load does not need break the cost objective.\n")
_EXAMPLE_V15 = "Thoughts: The minimum pod count equals the current one, so this is not capacity; I look at the pods first."
_EXAMPLE_BAND = ("Thoughts: The load is inside the healthy band of the current pod count, so this is not capacity; I look "
                 "at the pods first.")
_TABLE_INTRO = ("The health model (a One-Class SVM trained on healthy traffic) calls each pod count healthy within a band "
                "of load. Load testing measured where the latency objective breaks.")
_TABLE_OUTRO = "The bands overlap on purpose, so the new count is healthy right after a scale-up or a scale-down."

_CAPACITY_BANDS = ("   - Capacity: the load is outside the healthy band of the current pod count (the table above and the "
                   "computed facts), and all pods are ready. Go to 2A; no investigation is needed.\n"
                   "   - Something else: the load is inside the band of the current count but latency or errors are bad, "
                   "or some pods are not ready, or you are not sure. Go to 2B.\n"
                   "2A. Capacity: scale with scale_kubernetes_deployment(replicas=N) to the smallest pod count whose band "
                   "in the table holds the load, and the load a rising trend reaches in the next 90 s (the time until "
                   "new pods serve). Scale up when the load is above the band of the current count. Scale down when it "
                   "is below it and the objectives are met, because pods the load does not need break the cost "
                   "objective.\n")
_CAPACITY_JUDGE = ("   - Capacity: the computed facts say the load is above or below the healthy band of the current pod "
                   "count, and all pods are ready. Go to 2A; no investigation is needed.\n"
                   "   - Something else: the load is inside the band of the current count but latency or errors are bad, "
                   "or some pods are not ready, or you are not sure. Go to 2B.\n"
                   "2A. Capacity: scale with scale_kubernetes_deployment(replicas=N) to the pod count you judge will serve "
                   "the load within the objectives, and the load a rising trend reaches in the next 90 s (the time until "
                   "new pods serve). Scale up when the load is above the band of the current count. Scale down when it "
                   "is below it and the objectives are met, because pods the load does not need break the cost "
                   "objective.\n")
_CAPACITY_FREE = ("   - Capacity: the minimum pod count in the facts differs from the current count, and all pods are "
                  "ready. The minimum is the smallest count the health model calls healthy for this load and for the "
                  "load a rising trend reaches before new pods serve. Go to 2A; no investigation is needed.\n"
                  "   - Something else: the minimum equals the current count but latency or errors are bad, or some pods "
                  "are not ready, or you are not sure. Go to 2B.\n"
                  "2A. Capacity: choose how many pods to run, with scale_kubernetes_deployment(replicas=N). The minimum is "
                  "the fewest pods the health model accepts for this load; you may choose more if you judge they will "
                  "serve the load better, for example when it keeps rising, or exactly the minimum. Any count from 1 "
                  f"to {nfr_metrics.MAX_PODS} is allowed in one call. Scale down when the objectives are met and the "
                  "load needs fewer pods, because pods the load does not need break the cost objective.\n")
_NO_TABLE = ("Each pod serves a limited load within the latency objective, and more pods serve more. The health model "
             "knows the healthy band of load of each pod count; the computed facts tell you where the load sits in the "
             "band of the current count.")
_EXAMPLES = ("Each pod serves a limited load within the latency objective, and more pods serve more. The health model "
             "knows the healthy band of load of each pod count; the computed facts tell you where the load sits in the "
             "band of the current count. Examples of past decisions that verification confirmed (STABLE):\n"
             "- 1 pod at 67 rps, rising by 20 rps per minute, p95 0.28 s, no errors; the load is above the healthy band "
             "of 1 pod (1-56.9 rps). Capacity: scaled to 2 pods.\n"
             "- 4 pods at 232 rps, rising by 16 rps per minute, p95 0.26 s; above the band of 4 pods (129-226.5 rps). "
             "Capacity: scaled to 5 pods.\n"
             "- 5 pods at 152 rps, falling, p95 0.09 s; below the band of 5 pods (167.9-269 rps), so over-provisioned. "
             "Scaled to 3 pods, whose band (88-169.6 rps) holds 152 rps.\n"
             "- 1 pod at 35 rps, steady, p95 1.4 s, no errors; the load is inside the band of 1 pod, so not capacity. "
             "The pod breakdown showed event-loop lag 1.2 s and the logs a background job still running: restarted.")
_AFTER_HPA_DECIDE = (
    "1. Capacity is not your job here: the Kubernetes Horizontal Pod Autoscaler adds and removes pods by CPU. The monitor "
    "wakes you only when the load alone does not explain the state: the minimum pod count in the facts is not above "
    "the current one, and latency or errors are above the safe level.\n"
    "2. Investigate with both observation tools, get_pod_breakdown() and get_kubernetes_logs(), one per step (the "
    "system refuses a restart until you have used both), then act on the cause.\n")
_AFTER_HPA_CAPACITY = "   - If it turns out to be capacity, scale as in 2A.\n"
_AFTER_HPA_CAPACITY_NEW = ("   - If it turns out to be capacity after all, take no action: answer \"No action taken: "
                           "capacity, left to the autoscaler\".\n")
# svm-hpa, v16.1 (A41, 2026-12-06; the user: "I don't like giving explicit instructions, the agent is supposed to do the
# reasoning"): the agent's situation, its goal and the constraints the code enforces anyway; no classification, no
# rule per action, no pre-written answers, no capacity table (the agent does not scale; the facts give the band of the
# current count). What each tool changes and cannot fix is in the tools' docstrings, unchanged. Measured v16 (A39-A40,
# campaign-v16-2026-12-05) had v15's "How to decide" with svm-hpa's own rules, and its stuck run of 6/12 08:22 answered
# "No action taken: the deployment change ... needs a human decision" ten times: the run's own reset restart, read
# through the pre-written rule. Its code: 4-load-testing/archive/campaign-v16-2026-12-05.code.patch (on af63521).
_SVM_HPA_SITUATION = (
    "## Your situation\n"
    "The pod count follows the load without you: the health model gives the pod count for the load, and the Kubernetes "
    "Horizontal Pod Autoscaler applies it. The monitor wakes you when the load is inside the healthy band of the "
    "model's pod count and latency or errors are still bad, or when the model lowers its count while a hold of yours "
    "keeps more pods. It waits for your decision.\n"
    "\n"
    "## What you do\n"
    "Find the cause from the evidence and decide what removes it: one of your actions, or none.\n"
    "- Look with both observation tools, get_pod_breakdown() and get_kubernetes_logs(), one per step, before you act; "
    "the system refuses an action until you have.\n"
    "- Each tool's description says what it changes and what it cannot fix. You have no tool to undo a change to the "
    "deployment.\n"
    "- When a cause that lasts makes the service need more pods than the health model gives for its load, the "
    "administrator must know: the model and the capacity it was trained on are theirs to correct.\n"
    "- Apply at most one action. The system then follows the health score: it waits while the state improves, and wakes "
    "you again at once if it gets worse or stops improving. Your recent actions, their verdicts and what followed them "
    "are in the incident.\n"
    "- Report in a later step than the action: final_answer(\"Root cause: <one sentence, with the evidence>. Action: "
    "<what you did and why>.\") or final_answer(\"No action taken: <reason>\").\n"
    "\n")
_EXAMPLE_SVM_HPA = "Thoughts: I look at the pods first."
_ARGS_V15 = "- Pass tool arguments by name, e.g. scale_kubernetes_deployment(replicas=3). You need no imports"
_ARGS_SVM_HPA = "- Pass tool arguments by name, e.g. scale_pods(replicas=3). You need no imports"   # v17 (A49)


def _replace_once(text, old, new):
    if text.count(old) != 1:
        raise RuntimeError(f"A38 prompt variant: expected one occurrence of {old[:60]!r}, found {text.count(old)}")
    return text.replace(old, new)


def system_prompt(v15_prompt, table):
    """The system prompt of this process's variant, from v15's (identical for the default)."""
    p = v15_prompt
    if ROLE == "svm-hpa":       # v16.1 (A41): v15's sections from "What each pod count serves" to "How you work" replaced
        start, end = p.index("## What each pod count serves\n"), p.index("## How you work\n")
        p = p[:start] + _SVM_HPA_SITUATION + p[end:]
        p = _replace_once(p, _EXAMPLE_V15, _EXAMPLE_SVM_HPA)
        p = _replace_once(p, _ARGS_V15, _ARGS_SVM_HPA)
        return _replace_once(p, "If you did not call scale_kubernetes_deployment or restart_kubernetes_deployment",
                             "If you did not call scale_pods, hold_pods or restart_kubernetes_deployment")
    if no_scale_tool():         # after-hpa (A38 4.1), as measured
        decide_start = p.index("1. Classify the incident with the computed facts you are given.\n")
        decide_end = p.index("2B. Something else: ")
        rest = p[decide_end:]
        rest = rest[rest.index("\n") + 1:]          # drop the 2B header line: step 2 above replaces it
        p = p[:decide_start] + _AFTER_HPA_DECIDE + rest
        p = _replace_once(p, _AFTER_HPA_CAPACITY, _AFTER_HPA_CAPACITY_NEW)
        return _replace_once(p, "If you did not call scale_kubernetes_deployment or restart_kubernetes_deployment",
                             "If you did not call restart_kubernetes_deployment")
    if PROMPT == "v15":
        return p
    if PROMPT == "free":
        return _replace_once(p, _CAPACITY_V15, _CAPACITY_FREE)
    p = _replace_once(p, _EXAMPLE_V15, _EXAMPLE_BAND)
    if PROMPT == "no-minimum":
        return _replace_once(p, _CAPACITY_V15, _CAPACITY_BANDS)
    block = f"{_TABLE_INTRO}\n\n{table}\n\n{_TABLE_OUTRO}"
    p = _replace_once(p, block, _NO_TABLE if PROMPT == "no-table" else _EXAMPLES)
    return _replace_once(p, _CAPACITY_V15, _CAPACITY_JUDGE)


def facts_show_minimum():
    """Whether the computed facts state the minimum pod count (4.4: not in no-minimum / no-table / examples; v16.1, A41:
    not in svm-hpa, where the agent does not scale and is woken only with the load inside the current count's band)."""
    if ROLE == "svm-hpa":
        return False
    return no_scale_tool() or PROMPT in ("v15", "free")


def max_scale_delta(default):
    return FREE_SCALE_DELTA if PROMPT == "free" else default


SCALE_DOC_V15 = "Allowed: 1 to 3 replicas, at most 2 more or fewer than now per call."
SCALE_DOC_FREE = f"Allowed: 1 to {nfr_metrics.MAX_PODS} replicas, at most {FREE_SCALE_DELTA} more or fewer than now per call."


SCALE_DOC_MAX_TEXT = f"Allowed: 1 to {nfr_metrics.MAX_PODS} replicas, at most 2 more or fewer than now per call."


def scale_description(description):
    """free (4.5): the scale tool's description with the variant's guard (any count 1..MAX_PODS in one call);
    AIOPS_SCALE_DOC=max: the same limit with v15's guard (+-2)."""
    new = SCALE_DOC_FREE if PROMPT == "free" else SCALE_DOC_MAX_TEXT
    out = description.replace(SCALE_DOC_V15, new).replace(
        "The desired total number of replicas (1 to 3).", f"The desired total number of replicas (1 to {nfr_metrics.MAX_PODS}).")
    if out == description:
        raise RuntimeError("A38: the scale tool's description no longer holds v14's '1 to 3' text")
    return out


def rule_first_action(metrics, need, recent_unstable, max_delta):
    """4.3: the prompt's step 2A by code. The target replica count, or None (the LLM decides): capacity = the minimum
    differs from the current count and every pod is ready; a scale-down also needs the objectives met; never after an
    UNSTABLE verdict (the re-wake goes to the LLM with "Your recent actions")."""
    reps = int(round(float(metrics.get("replicas") or 0)))
    ready = metrics.get("ready_replicas")
    if recent_unstable or ready is None or int(round(float(ready))) != reps or need == reps:
        return None
    if need < reps and not (float(metrics.get("latency_p95") or 0) < nfr_metrics.NFR_P95
                            and float(metrics.get("error_rate") or 0) < nfr_metrics.NFR_ERRORS):
        return None
    return reps + max(-max_delta, min(max_delta, need - reps))
