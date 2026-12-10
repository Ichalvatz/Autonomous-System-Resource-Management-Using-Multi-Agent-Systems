"""
Tools of the AIOps agent and the code around them (agent v9, thesis phase 2, 2026-10-22: NFR-driven;
thesis_notes/design_decisions.md A24). v8.1 and earlier: git tag v8.1-campaign, thesis_notes/removed_and_archived.md.

Agent v10 (2026-10-26, design_decisions.md A28): the verification follows the v10 health score reading by reading, and
the memory's "similar" distance comes from the model. Tools, guards and safety bounds as in v9. Agent v11 (2026-10-27,
A30): the same, with the v11 health model (inputs in NFR units, no tuned weights). Agent v12 (2026-11-01, A31): the
verification judges the trajectory from 10 s after the rollout instead of 60 s. Agent v13 (2026-11-02, A32): the
verification's rule comes from health_model.judge_trajectory, which the detector also uses to follow a
pod-count change no verification watched. A32.1 (2026-11-02): the readings of the verification hold only data from
after the rollout converged, and the noise of each comparison is measured (window_noise.json).

THE 4 LLM TOOLS: the only things the LLM can call (agent.py passes them to the CodeAgent in this order).
  Observe (read-only):
    1. get_pod_breakdown()            per pod: CPU, throttling, req/s, CPU per request, p95, 5xx, event-loop lag,
                                      memory, restarts, age, revision, ready or not; and the deployment's current
                                      revision, when it became current and what changed from the one before
    2. get_kubernetes_logs()          the last 10 min of every pod: warnings and errors grouped by message (count,
                                      first and last time, endpoints) and the rare requests of the window
  Act (guarded; each one targets only default/aiops-backend-deployment and records what it applied):
    3. scale_kubernetes_deployment(replicas)      capacity: 1-3 replicas, at most +-2 per call, 30 s cooldown
    4. restart_kubernetes_deployment()            bad state in the running processes: rolling restart of the
                                                  whole app, 60 s cooldown
  v16 under AIOPS_ROLE=svm-hpa (A39, A40 §3, 2026-12-03): no scale tool (the HPA sets the model's count), and one more:
    recalibrate_capacity()            act: the requests got heavier; the monitor counts the load x the measured cost
                                      per request (capacity_cost.py), so the HPA brings the pods; same guard as restart.
                                      Asked before the cost shows (k <= 1.331), it waits up to 2 min for it (A40 §12)
  The request mix by endpoint (request_mix_text) is in the incident message itself since A40 §12 (5/12); until then
  it was a third observation tool, get_request_mix().
  Removed 2026-10-22 (the user's decision for phase 2): restart of one pod, rollback of a revision.
  Removed 2026-11-08 (A34, the user's decision): get_deployment_history(), the recent revisions; its one fact a
  decision needs is the deployment line of get_pod_breakdown().

CODE AROUND THE LLM (not tools, so the LLM can neither skip nor fake them):
  - guards: evidence before action; no claimed action without a tool call; both observation tools before a
    restart (active only during an agent run)
  - verification of every action by the trajectory of the health model's score (verify_metrics_stabilization),
    called by agent.py after the run: improving -> wait; normal -> STABLE; worse or stuck -> UNSTABLE (re-wake)
  - incident memory in ChromaDB, in the health model's own space: lookup before the run, save after it

Order of this file: configuration, shared helpers, observation tools, action tools, guards, verification,
incident memory.
"""
import os
import re
import math
import time
import datetime
import json
import requests
# pyrefly: ignore [missing-import]
import chromadb
from smolagents import tool
from kubernetes import client, config

import capacity_cost
import health_model
import nfr_metrics
import variants


# ===== Configuration ==========================================================================
PROMETHEUS_URL = "http://prometheus.aiops"
ALLOWED_NAMESPACE = "default"
ALLOWED_DEPLOYMENT = "aiops-backend-deployment"
MIN_REPLICAS = 1
MAX_REPLICAS = nfr_metrics.MAX_PODS  # the cost NFR (see "Pod sizing" in CLAUDE.md)
MAX_SCALE_DELTA = 2
SCALE_COOLDOWN_SECONDS = 30
RESTART_COOLDOWN_SECONDS = 60


# Healthy reference for the per-pod view (diagnosis only, not used by the detector), for the phase-2 request mix.
# v15 (A35, 2026-11-23, 750m pods): measured by 5-ml-training/measure_healthy_lag.py --window on the healthy-data
# collection of 2026-11-23 02:41-04:32 (1-5 pods; 1372 serving-pod readings, >= 5 req/s, healthy at the ingress):
# CPU per request median 0.009 core-s, max 0.019; throttled share of the CFS periods median 21%, 99% below 43%, max 48%
# (a 750m pod is throttled whenever its requests briefly need more than 75 ms in a 100 ms period); event-loop lag p99
# median 0.10 s, 99% below 0.24 s, max 0.41 s.
# (v14, 1-core pods: CPU per request 0.0084 / 0.016 from the training data of 2026-10-23; throttling "<= 25%"; lag
# 0.085 / 0.39 s from the HPA's normal-load runs of 26/10-1/11. Until v14 the breakdown gave no lag reference, though the
# prompt's restart rule names one, so the model compared pods with each other: in an ingress slowdown of 1/11 one pod at
# 0.32 s against 0.08 s read as a bad state.) With v14's "<= 25%" every busy healthy 750m pod would read as throttled.
HEALTHY_CPU_PER_REQUEST = 0.009
HEALTHY_CPU_PER_REQUEST_MAX = 0.019
HEALTHY_POD_P95 = nfr_metrics.SAFE_P95
HEALTHY_POD_THROTTLING = 0.45
HEALTHY_LAG_P99 = 0.10
HEALTHY_LAG_P99_MAX = 0.41


REVISION_ANNOTATION = "deployment.kubernetes.io/revision"
HISTORY_ANNOTATION = "deployment.kubernetes.io/revision-history"


# Time of the last action of each kind (cooldowns).
_last_scale_action_at = 0.0
_last_restart_action_at = 0.0


# ===== Shared helpers ===========================================================================
# Ground truth of what happened during one agent run, recorded by the tools
# themselves so that success is judged from facts, not from the LLM's wording.
#   actions:      actions actually applied to the cluster
#   verification: STABLE / UNSTABLE / UNVERIFIABLE for the latest action, or None
#   detail:       the verification's reason and score trajectory (for the logs, recent actions and memory)
#   recovery_s:   seconds from the end of the rollout to the STABLE verdict
#   score_after:  the last score the verification saw
#   acted_at:     time.monotonic() of the last action (A40, 2026-12-03): svm-hpa's detector waits for the agent until
#                 its action, not until its thread ends, and judges the action and its recovery from this moment
run_outcome = {"actions": [], "verification": None, "detail": "", "recovery_s": None, "score_after": None,
               "rollout": "", "changed_at": None, "acted_at": None}


def reset_run_outcome():
    run_outcome.update(actions=[], verification=None, detail="", recovery_s=None, score_after=None, changed_at=None,
                       acted_at=None)


def _record_action(description):
    run_outcome["actions"].append(description)
    # A new action invalidates any earlier verification.
    run_outcome.update(verification=None, detail="", recovery_s=None, score_after=None, acted_at=time.monotonic())


def get_kube_config():
    """Dynamically loads the correct Kubernetes configuration."""
    try:
        config.load_incluster_config()
    except config.ConfigException:
        config.load_kube_config()


def _cooldown_error(action_name, last_action_at, cooldown_seconds):
    elapsed = time.monotonic() - last_action_at
    remaining = cooldown_seconds - elapsed
    if remaining > 0:
        return f"Safety cooldown: {action_name} blocked for {remaining:.0f}s."
    return None


_POD = 'namespace="default", pod=~"aiops-backend-deployment-.*"'
POD_QUERIES = {
    "cpu": f'sum by (pod) (rate(container_cpu_usage_seconds_total{{{_POD}, container!=""}}[1m]))',
    "throttling": (f'sum by (pod) (increase(container_cpu_cfs_throttled_periods_total{{{_POD}, container!=""}}[1m]))'
                   f' / sum by (pod) (increase(container_cpu_cfs_periods_total{{{_POD}, container!=""}}[1m]))'),
    "rps": 'sum by (pod) (rate(http_requests_total{app="aiops-backend"}[1m]))',
    "errors": 'sum by (pod) (rate(http_requests_total{app="aiops-backend", status_code=~"5.."}[1m]))',
    "p95": 'histogram_quantile(0.95, sum by (pod, le) (rate(http_request_duration_seconds_bucket{app="aiops-backend"}[1m])))',
    "lag": f'max by (pod) (nodejs_eventloop_lag_p99_seconds{{{_POD}}})',
    "memory": f'sum by (pod) (container_memory_working_set_bytes{{{_POD}, container!=""}})',
    "memory_limit": f'sum by (pod) (kube_pod_container_resource_limits{{{_POD}, resource="memory"}})',
    "restarts": f'sum by (pod) (kube_pod_container_status_restarts_total{{{_POD}}})',
}


def _prom_by_pod(query):
    """{pod: value} for a PromQL query grouped by pod; NaN values are dropped."""
    response = requests.get(f"{PROMETHEUS_URL}/api/v1/query", params={"query": query}, timeout=5)
    response.raise_for_status()
    out = {}
    for item in response.json().get("data", {}).get("result", []):
        pod = item.get("metric", {}).get("pod")
        try:
            value = float(item["value"][1])
        except (KeyError, IndexError, TypeError, ValueError):
            continue
        if pod and value == value:
            out[pod] = value
    return out


def _age(start, now=None):
    if start is None:
        return "?"
    now = now or datetime.datetime.now(datetime.timezone.utc)
    seconds = int((now - start).total_seconds())
    if seconds >= 3600:
        return f"{seconds // 3600}h{seconds % 3600 // 60:02d}m"
    return f"{seconds // 60}m{seconds % 60:02d}s" if seconds >= 60 else f"{seconds}s"


def _owned_replica_sets(apps_v1):
    """ReplicaSets of the allowed deployment, keyed by revision number."""
    rss = apps_v1.list_namespaced_replica_set(namespace=ALLOWED_NAMESPACE, label_selector="app=aiops-backend")
    by_revision = {}
    for rs in rss.items:
        owners = rs.metadata.owner_references or []
        if not any(o.kind == "Deployment" and o.name == ALLOWED_DEPLOYMENT for o in owners):
            continue
        revision = (rs.metadata.annotations or {}).get(REVISION_ANNOTATION)
        if revision is not None:
            by_revision[int(revision)] = rs
    return by_revision


# ===== Observation tools (1-2): read-only, the toolbox of an on-call engineer ===================
# The detector's five metrics are aggregates over all pods: they cannot show WHICH pod is sick, WHAT changed or
# WHEN it started. The data (per pod, and the deployment's last change) and the logs can. Each tool marks itself
# as observed for the guards below. (Until A34 a third tool, get_deployment_history, listed the recent revisions.)
# --- 1. get_pod_breakdown ---
@tool
def get_pod_breakdown() -> str:
    """
    Shows every backend pod separately (1-minute windows): CPU and CPU throttling, request
    rate, CPU cost per request, p95 latency, 5xx error rate, Node.js event-loop lag, memory,
    container restarts, age and deployment revision; and the deployment's current revision,
    when it became current and what changed from the revision before it (image, environment,
    resources, or a plain restart). Use it to see whether one pod differs from the others,
    whether resource usage is consistent with the traffic each pod serves, and whether a
    change to the deployment coincides with the start of the problem.
    """
    _guard_observed("get_pod_breakdown")
    try:
        get_kube_config()
        core_v1 = client.CoreV1Api()
        apps_v1 = client.AppsV1Api()
        pods = core_v1.list_namespaced_pod(namespace=ALLOWED_NAMESPACE, label_selector="app=aiops-backend").items
        pods = [p for p in pods if p.metadata.name.startswith(ALLOWED_DEPLOYMENT)]
        if not pods:
            return f"No pods found for deployment {ALLOWED_DEPLOYMENT}."
        revision_of_hash = {}
        for revision, rs in _owned_replica_sets(apps_v1).items():
            revision_of_hash[(rs.metadata.labels or {}).get("pod-template-hash")] = revision
        values = {name: _prom_by_pod(q) for name, q in POD_QUERIES.items()}
    except Exception as e:
        return f"Error building the pod breakdown: {e}"
    try:
        deployment = _deployment_line(apps_v1, core_v1)
    except Exception as e:
        deployment = f"Deployment: its revisions could not be read ({e})."

    # A40 §8 (svm-hpa, 2026-12-03): the reference of CPU per request by load per pod, and each pod's ratio to it (the k
    # that recalibrate_capacity checks). v15 kept "~0.009 (max 0.019)": the max is from 5-20 req/s per pod, where idle
    # CPU inflates the cost, and in the first live mixshift check the agent read 0.014 at 45 req/s (1.6x) as healthy.
    by_load = variants.ROLE == "svm-hpa"
    cost_ref = ("CPU per request depends on the load per pod: ~" + ", ".join(
        f"{ref:g} core-s at {lo:g}{f'-{hi:g}' if hi != math.inf else '+'} req/s"
        for lo, hi, ref in capacity_cost.REFERENCE_PER_LOAD) + f"; in normal traffic a pod stays within "
        f"{capacity_cost.SWITCH_OFF:g} times it" if by_load else
        f"CPU per request ~{HEALTHY_CPU_PER_REQUEST} core-s (max {HEALTHY_CPU_PER_REQUEST_MAX})")
    lines = [f"{len(pods)} backend pod(s). Healthy reference (healthy traffic of the normal request mix): "
             f"{cost_ref}, "
             f"p95 <= {HEALTHY_POD_P95} s, event-loop lag p99 ~{HEALTHY_LAG_P99} s (max {HEALTHY_LAG_P99_MAX}), "
             f"throttling <= {HEALTHY_POD_THROTTLING:.0%}. Below ~5 req/s per pod the "
             "process's idle CPU inflates CPU per request. A pod that is not ready receives no traffic."]
    for pod in sorted(pods, key=lambda p: p.metadata.name):
        name = pod.metadata.name
        get = lambda key: values[key].get(name)
        ready = any(c.type == "Ready" and c.status == "True" for c in (pod.status.conditions or []))
        state = "terminating" if pod.metadata.deletion_timestamp else ("ready" if ready else f"not ready ({pod.status.phase})")
        revision = revision_of_hash.get((pod.metadata.labels or {}).get("pod-template-hash"), "?")
        cpu, rps = get("cpu"), get("rps")
        cost = f"{cpu / rps:.3f} core-s" if cpu is not None and rps and rps >= 0.5 else "n/a (too few requests)"
        if by_load and cpu is not None and rps and rps >= capacity_cost.MIN_POD_RPS:
            cost += f" ({cpu / rps / capacity_cost.reference(rps):.2f} times the reference at this load)"
        fmt = lambda v, f: f.format(v) if v is not None else "n/a"
        memory = fmt(get("memory"), "{:.0f}") if get("memory") is None else f"{get('memory') / 2**20:.0f} MiB"
        limit = f" / {get('memory_limit') / 2**20:.0f} MiB limit" if get("memory_limit") else ""
        lines.append(
            f"- {name} | revision {revision} | age {_age(pod.status.start_time)} | {state} | "
            f"container restarts {fmt(get('restarts'), '{:.0f}')}\n"
            f"    CPU {fmt(cpu, '{:.2f}')} cores (throttled {fmt(get('throttling') and get('throttling') * 100, '{:.1f}')}%) | "
            f"{fmt(rps, '{:.1f}')} req/s | CPU per request {cost} | p95 {fmt(get('p95'), '{:.2f}')} s | "
            f"5xx {fmt(get('errors') or 0.0, '{:.2f}')}/s | event-loop lag p99 {fmt(get('lag'), '{:.2f}')} s | "
            f"memory {memory}{limit}"
        )
    lines.append(deployment)
    return "\n".join(lines)


# --- the deployment line of get_pod_breakdown (and its helpers) ---
def _template_summary(rs):
    container = rs.spec.template.spec.containers[0]
    env = {e.name: (e.value if e.value is not None else "<from secret/config>") for e in (container.env or [])}
    limits = (container.resources.limits or {}) if container.resources else {}
    restarted = ((rs.spec.template.metadata.annotations or {}).get("kubectl.kubernetes.io/restartedAt"))
    return {"image": container.image, "env": env, "limits": dict(limits), "restartedAt": restarted}


def _describe_change(old, new):
    if old is None:
        return "oldest revision kept"
    changes = []
    if old["image"] != new["image"]:
        changes.append(f"image {old['image']} -> {new['image']}")
    for key in sorted(set(old["env"]) | set(new["env"])):
        if key not in old["env"]:
            changes.append(f"env {key}={new['env'][key]} added")
        elif key not in new["env"]:
            changes.append(f"env {key} removed")
        elif old["env"][key] != new["env"][key]:
            changes.append(f"env {key}: {old['env'][key]} -> {new['env'][key]}")
    if old["limits"] != new["limits"]:
        changes.append(f"resource limits {old['limits']} -> {new['limits']}")
    if not changes and old["restartedAt"] != new["restartedAt"]:
        changes.append("rolling restart only (no change to image, env or resources)")
    return "; ".join(changes) or "no visible change"


def _activation_times(core_v1):
    """{replicaset name: last time the deployment scaled it up from 0} from the deployment's events
    (kept ~1 h by Kubernetes): when a re-used ReplicaSet became current again."""
    events = core_v1.list_namespaced_event(
        namespace=ALLOWED_NAMESPACE,
        field_selector=f"involvedObject.kind=Deployment,involvedObject.name={ALLOWED_DEPLOYMENT}").items
    out = {}
    for e in events:
        match = re.search(r"Scaled up replica set (\S+) from 0 to", e.message or "")
        stamp = e.last_timestamp or e.event_time or e.metadata.creation_timestamp
        if match and stamp and (match.group(1) not in out or stamp > out[match.group(1)]):
            out[match.group(1)] = stamp
    return out


def _deployment_line(apps_v1, core_v1):
    """The deployment's current revision: when it became current and what changed from the revision before it.
    Until A34 (2026-11-08) a tool of its own, get_deployment_history, listed the last revisions; in phase 2 it never
    changed a decision (165 wake-ups, its call required before each of the 50 restarts), and this is its one fact a
    decision needs: whether a change to the pod template coincides with the problem."""
    dep = apps_v1.read_namespaced_deployment(name=ALLOWED_DEPLOYMENT, namespace=ALLOWED_NAMESPACE)
    current = int((dep.metadata.annotations or {}).get(REVISION_ANNOTATION, 0))
    # A rollback re-uses the old ReplicaSet: it gets a new revision number and keeps the old ones in
    # "revision-history". Expanded, every revision maps to the template it ran. (Bug fix 2026-10-03, found in a live
    # test: without it a re-applied revision showed its first creation time.)
    template_of, first_rev_of_rs = {}, {}
    for latest, rs in _owned_replica_sets(apps_v1).items():
        older = [int(x) for x in (rs.metadata.annotations or {}).get(HISTORY_ANNOTATION, "").split(",") if x.strip()]
        for r in older + [latest]:
            template_of[r] = rs
        first_rev_of_rs[latest] = min(older + [latest])
    if current not in template_of:
        return f"Deployment: current revision {current}; its ReplicaSet was not found."
    rs = template_of[current]
    if first_rev_of_rs.get(current, current) == current:
        when, at = "created", rs.metadata.creation_timestamp
    else:
        when, at = (f"re-applied the template of revision {first_rev_of_rs[current]}",
                    _activation_times(core_v1).get(rs.metadata.name))
    if at:
        when += f" at {at.astimezone().strftime('%H:%M:%S')} ({_age(at)} ago)"
    previous = max((r for r in template_of if r < current), default=None)
    if previous is None:
        # A40 §8 (svm-hpa, 2026-12-03 04:00): with no earlier revision kept (run_experiment.sh resets the history before
        # every run), the template's restartedAt still says whether the revision came from a rolling restart. In the
        # stuck check of 3/12 03:44 the agent read "created 7 min ago; no earlier revision is kept" as a change that
        # caused the fault, and took no action at 10 wake-ups (it was the run's own reset restart).
        restarted = _template_summary(rs)["restartedAt"]
        if variants.ROLE == "svm-hpa" and restarted:
            try:      # kubectl writes local time with its offset, our restart tool UTC with a Z
                at_restart = datetime.datetime.fromisoformat(restarted.replace("Z", "+00:00"))
                if at_restart.tzinfo is None:
                    at_restart = at_restart.replace(tzinfo=datetime.timezone.utc)
                restarted = f"{at_restart.astimezone().strftime('%H:%M:%S')} ({_age(at_restart)} ago)"
            except ValueError:
                pass
            return (f"Deployment: revision {current} is current, {when}; its pod template carries a rolling restart "
                    f"at {restarted} (kubectl.kubernetes.io/restartedAt). No earlier revision is kept, so a change "
                    "of image, environment or resources cannot be compared.")
        return f"Deployment: revision {current} is current, {when}; no earlier revision is kept."
    change = _describe_change(_template_summary(template_of[previous]), _template_summary(rs))
    return f"Deployment: revision {current} is current, {when}; change from revision {previous}: {change}."


# --- 2. get_kubernetes_logs (and its helpers) ---
# What an on-call engineer looks at first in the logs: what the application reports, since when, and what came in
# just before. Until A34 (2026-11-08) the tool showed the last 10 warning/error lines of the last 200 lines; every
# request writes two lines, so at 57 rps that was the last 1.8 s (114 lines/s, measured 8/11): ten copies of the
# symptom, not when or how it started.
LOG_WINDOW_SECONDS = 600
LOG_KINDS_SHOWN = 8
RARE_REQUESTS_MAX = 3      # an endpoint called at most this often in the window is not part of the steady traffic,
RARE_MIN_REQUESTS = 300    # once the window holds this many requests
_LOG_LINE = re.compile(r"^\[(?P<ts>\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z)\] \[(?P<level>[A-Z]+)\] \[[^\]]*\] "
                       r"(?:(?P<method>GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS) (?P<path>\S+) )?- (?P<message>.*)$")
_UNSTRUCTURED_PROBLEM = re.compile(r"error|exception|fatal|out of memory|\bOOM", re.I)
_ID_SEGMENT = re.compile(r"/[^/]*\d[^/]*")
_VARIABLE = [(re.compile(r"\d{4}-\d\d-\d\dT[\d:.]+Z"), "<time>"),
             (re.compile(r"\b[0-9a-f]{8,}(?:-[0-9a-f]{4,})*\b"), "<id>"),
             (re.compile(r"\d+(?:\.\d+)?"), "N")]


def _clock(ts):
    return ts.astimezone().strftime("%H:%M:%S") if ts else "?"


def _summarise_log(text):
    """One pod's log: (number of lines, first and last time, {kind: count, first, last, endpoints, example}, requests
    started per endpoint, the start times of the first few requests of each endpoint)."""
    kinds, arrivals, arrival_times = {}, {}, {}
    first = last = None
    lines = text.splitlines()
    for line in lines:
        m = _LOG_LINE.match(line)
        if m:
            ts = datetime.datetime.fromisoformat(m["ts"].replace("Z", "+00:00"))
            first, last = first or ts, ts
            endpoint = f"{m['method']} {_ID_SEGMENT.sub('/:id', m['path'])}" if m["method"] else None
            if endpoint and m["message"] == "Request started":
                arrivals[endpoint] = arrivals.get(endpoint, 0) + 1
                if arrivals[endpoint] <= RARE_REQUESTS_MAX:
                    arrival_times.setdefault(endpoint, []).append(ts)
                continue
            if m["level"] not in ("WARN", "ERROR", "FATAL"):
                continue
            level, message = m["level"], m["message"]
        elif _UNSTRUCTURED_PROBLEM.search(line):   # e.g. a crash outside the structured logger
            ts, level, message, endpoint = last, "unstructured", line.strip(), None
        else:
            continue
        key = message
        for pattern, placeholder in _VARIABLE:
            key = pattern.sub(placeholder, key)
        kind = kinds.setdefault((level, key), {"n": 0, "first": ts, "last": ts, "endpoints": {}, "example": message})
        kind["n"] += 1
        kind["last"] = ts or kind["last"]
        if endpoint:
            kind["endpoints"][endpoint] = kind["endpoints"].get(endpoint, 0) + 1
    return len(lines), first, last, kinds, arrivals, arrival_times


def _describe_log(name, text):
    n, first, last, kinds, arrivals, arrival_times = _summarise_log(text)
    out = [f"--- Pod {name}: {n} lines from {_clock(first)} to {_clock(last)} ---"]
    if not kinds:
        out.append("Warnings and errors: none.")
    else:
        shown = sorted(kinds.items(), key=lambda kv: -kv[1]["n"])[:LOG_KINDS_SHOWN]
        out.append(f"Warnings and errors, {len(kinds)} kind(s), in order of first appearance:")
        earliest = datetime.datetime.min.replace(tzinfo=datetime.timezone.utc)   # a line before any timestamp
        for (level, _), k in sorted(shown, key=lambda kv: kv[1]["first"] or earliest):
            eps = sorted(k["endpoints"].items(), key=lambda e: -e[1])
            where = ""
            if eps:
                where = " on " + ", ".join(f"{e} {c}" for e, c in eps[:3])
                where += f" and {len(eps) - 3} more endpoint(s)" if len(eps) > 3 else ""
            out.append(f"- {level} x{k['n']}, first {_clock(k['first'])}, last {_clock(k['last'])}{where}: "
                       f"{k['example'][:240]}")
        if len(kinds) > len(shown):
            rest = sorted(kinds.values(), key=lambda k: -k["n"])[len(shown):]
            out.append(f"(and {len(rest)} smaller kind(s), {sum(k['n'] for k in rest)} line(s))")
    total = sum(arrivals.values())
    rare = sorted((times[0], e) for e, times in arrival_times.items() if arrivals[e] <= RARE_REQUESTS_MAX)
    if total < RARE_MIN_REQUESTS:
        out.append(f"Rare requests: too little traffic to tell ({total} requests in the window).")
    elif not rare:
        out.append(f"Rare requests: none; every endpoint called in the window ({total} requests) is part of the "
                   "steady traffic.")
    else:
        out.append(f"Rare requests (called at most {RARE_REQUESTS_MAX} times, of {total} requests in the window): "
                   + "; ".join(f"{e} at {', '.join(_clock(t) for t in arrival_times[e])}" for _, e in rare) + ".")
    return out


@tool
def get_kubernetes_logs() -> str:
    """
    Reads the last 10 minutes of logs of every backend pod and summarises them: the warning
    and error lines grouped by message, each with its count, the first and the last time it
    appeared and the endpoints it came from; and the rare requests of that window (endpoints
    called at most 3 times, so not part of the steady traffic), with their times. Use it to
    see what the application itself reports, when it started, and what came just before.
    """
    _guard_observed("get_kubernetes_logs")
    try:
        get_kube_config()
        v1 = client.CoreV1Api()
        # Same pod selection as get_pod_breakdown. (Until 2026-10-11 the selector was
        # app=aiops-backend-deployment, which matches no pod, so every call fell back to
        # listing all pods of the namespace and filtering by name: same pods, same output.)
        pods = v1.list_namespaced_pod(namespace=ALLOWED_NAMESPACE, label_selector="app=aiops-backend").items
        pods = [p for p in pods if p.metadata.name.startswith(ALLOWED_DEPLOYMENT)]
        if not pods:
            return f"No active Pods were found for deployment: {ALLOWED_DEPLOYMENT}"
    except Exception as e:
        return f"Error retrieving logs: {str(e)}"
    report = [f"Logs of the last {LOG_WINDOW_SECONDS // 60} min of every backend pod (or since it started). Times are "
              "local; the application's own timestamps inside the lines are UTC."]
    for pod in sorted(pods, key=lambda p: p.metadata.name):
        name = pod.metadata.name
        try:
            text = v1.read_namespaced_pod_log(name=name, namespace=ALLOWED_NAMESPACE,
                                              since_seconds=LOG_WINDOW_SECONDS, _request_timeout=30)
        except Exception as e:
            report.append(f"--- Pod {name}: logs not available ({str(e)[:120]}) ---")
            continue
        report.extend(_describe_log(name, text))
    return "\n".join(report)


# --- The request mix (svm-hpa, A40 §3, 2026-12-03; in the incident message since A40 §12, 2026-12-05) ---
# What the requests are, by endpoint, against the mix of the traffic the health model was trained on (k6/lib/mix.js):
# the evidence that the traffic changed in kind, not only in amount. The backend counts every request with its method and
# Express route (http_requests_total); a request that never reaches a route (a 404, the stuck fault's 503s) carries its
# raw path instead, so those are grouped with their ids replaced. The probes and the scrapes are left out.
# Until 5/12 the tool get_request_mix() (1 m window); in the live mixshift check of 3/12 05:48 the agent never called it
# and restarted. Now agent.incident_message shows it at every svm-hpa wake-up, over the last 30 s: the window of the cost
# k the agent reads (capacity_cost.NOW_SECONDS), and ~36 s after a change a 1 m window still holds half the old mix.
MIX_ENDPOINTS = {      # (method, Express route) -> (endpoint as the API names it, share in the trained traffic)
    ("GET", "/search"): ("GET /places/search", 0.30),
    ("GET", "/:placeId"): ("GET /places/:id", 0.25),
    ("GET", "/:placeId/reviews"): ("GET /places/:id/reviews", 0.15),
    ("GET", "/:userId/recommendations"): ("GET /users/:id/recommendations", 0.10),
    ("POST", "/login"): ("POST /auth/login", 0.10),
    ("POST", "/:placeId/reviews"): ("POST /places/:id/reviews", 0.05),
    ("POST", "/:userId(\\d+)/favourite-places"): ("POST /users/:id/favourite-places", 0.05),
}
MIX_IGNORED_ROUTES = ("/ready", "/health", "/metrics")
MIX_SHIFT_POINTS = 0.03    # a share this far from the trained one is named in the summary line
MIX_WINDOW = "30s"         # = capacity_cost.NOW_SECONDS; scrapes every 10 s, so 3 points


def mix_queries(window=MIX_WINDOW):
    return {
        "rps": f'sum by (method, route) (rate(http_requests_total{{app="aiops-backend"}}[{window}]))',
        "p50": ('histogram_quantile(0.5, sum by (method, route, le) '
                f'(rate(http_request_duration_seconds_bucket{{app="aiops-backend"}}[{window}])))'),
    }


def _prom_by_route(query):
    response = requests.get(f"{PROMETHEUS_URL}/api/v1/query", params={"query": query}, timeout=5)
    response.raise_for_status()
    out = {}
    for item in response.json().get("data", {}).get("result", []):
        m = item.get("metric", {})
        try:
            value = float(item["value"][1])
        except (KeyError, IndexError, TypeError, ValueError):
            continue
        if value == value:
            out[(m.get("method", "?"), m.get("route", "?"))] = value
    return out


def _endpoint(method, route):
    known = MIX_ENDPOINTS.get((method, route))
    if known:
        return known[0]
    return f"{method} {_ID_SEGMENT.sub('/<id>', route)} (no route matched)"


def request_mix_text(window=MIX_WINDOW):
    """The requests to the backend by endpoint over the last `window`: req/s, their share next to the share in the
    trained traffic, the handler time (median), and one line naming the shares that moved. For the incident message."""
    queries = mix_queries(window)
    try:
        rps = _prom_by_route(queries["rps"])
        p50 = _prom_by_route(queries["p50"])
    except Exception as e:
        return f"The request mix is not available ({str(e)[:120]})."
    by_endpoint = {}
    for (method, route), value in rps.items():
        if route in MIX_IGNORED_ROUTES:
            continue
        name = _endpoint(method, route)
        entry = by_endpoint.setdefault(name, {"rps": 0.0, "p50": None})
        entry["rps"] += value
        if (method, route) in p50 and value > 0:
            entry["p50"] = p50[(method, route)]
    total = sum(e["rps"] for e in by_endpoint.values())
    span = "the last minute" if window == "1m" else f"the last {window.replace('s', ' s')}"
    if total < 0.5:
        return f"Too few requests over {span} to show a request mix."
    trained = {name: share for name, share in MIX_ENDPOINTS.values()}
    lines = [f"Requests to the backend over {span}, all pods: {total:.1f} req/s. The trained share is the mix "
             "of the normal traffic the health model learned its load bands on.",
             "| Endpoint | req/s | Share now | Trained share | Handler time (median) |", "|---|---|---|---|---|"]
    shifts = []
    for name in sorted(set(by_endpoint) | set(trained), key=lambda n: -by_endpoint.get(n, {"rps": 0.0})["rps"]):
        e = by_endpoint.get(name, {"rps": 0.0, "p50": None})
        share, ref = e["rps"] / total, trained.get(name)
        handler = f"{e['p50'] * 1000:.0f} ms" if e["p50"] is not None else "n/a"
        lines.append(f"| {name} | {e['rps']:.1f} | {share:.1%} | {f'{ref:.0%}' if ref is not None else '-'} | {handler} |")
        if abs(share - (ref or 0.0)) >= MIX_SHIFT_POINTS:
            shifts.append(f"{name} {f'{ref:.0%}' if ref is not None else '0%'} -> {share:.0%}")
    lines.append("Shares that differ from the trained mix by 3 points or more: " + ("; ".join(shifts) if shifts else
                                                                                 "none (the mix is the trained one)."))
    return "\n".join(lines)


# ===== Action tools (3-4): each one is the fix for one kind of cause ============================
# capacity -> scale | bad state in the running processes -> restart (the whole app, rolling).
# Hard-coded target, cooldowns, and every applied action recorded in run_outcome.
# --- 4. scale_kubernetes_deployment ---
@tool
def scale_kubernetes_deployment(replicas: int) -> str:
    """
    Changes only the number of backend pods (scale up or down). New pods start from the
    current pod template; the template and the processes that keep running are not changed.
    Use it when the replica count does not match the traffic: scale up when the load per pod
    is more than the pods can serve within the latency objective, scale down when they are
    over-provisioned. Allowed: 1 to 3 replicas, at most 2 more or fewer than now per call.

    Args:
        replicas: The desired total number of replicas (1 to 3).
    """
    refusal = _guard_refusal()
    if refusal:
        return refusal
    global _last_scale_action_at

    deployment_name = ALLOWED_DEPLOYMENT
    namespace = ALLOWED_NAMESPACE

    if isinstance(replicas, bool) or not isinstance(replicas, int):
        return "Safety violation: replicas must be an integer."
    if not MIN_REPLICAS <= replicas <= MAX_REPLICAS:
        return (
            f"Safety violation: replicas must be between {MIN_REPLICAS} "
            f"and {MAX_REPLICAS}."
        )

    cooldown_error = _cooldown_error(
        "scale", _last_scale_action_at, SCALE_COOLDOWN_SECONDS
    )
    if cooldown_error:
        return cooldown_error

    try:
        get_kube_config()
        apps_v1 = client.AppsV1Api()

        current_scale = apps_v1.read_namespaced_deployment_scale(
            name=deployment_name,
            namespace=namespace
        )
        current_replicas = int(current_scale.spec.replicas or 0)
        scale_delta = abs(replicas - current_replicas)

        if scale_delta == 0:
            return f"No-op: deployment is already at {replicas} replicas."
        if scale_delta > MAX_SCALE_DELTA:
            return (
                f"Safety violation: scale delta {scale_delta} exceeds the "
                f"maximum allowed delta of {MAX_SCALE_DELTA}."
            )

        body = {"spec": {"replicas": replicas}}
        apps_v1.patch_namespaced_deployment_scale(
            name=deployment_name,
            namespace=namespace,
            body=body
        )
        _last_scale_action_at = time.monotonic()
        _record_action(f"scale {current_replicas}->{replicas}")
        print(
            f"[SAFETY] scale applied: deployment={deployment_name} "
            f"namespace={namespace} from={current_replicas} to={replicas} "
            f"cooldown={SCALE_COOLDOWN_SECONDS}s"
        )
        return f"✅ Scaling was successful for deployment '{deployment_name}' to {replicas} replicas in namespace '{namespace}'."
    except Exception as e:
        return f"Error during deployment scaling: {str(e)}"


# --- 5. restart_kubernetes_deployment ---
@tool
def restart_kubernetes_deployment() -> str:
    """
    Rolling restart of ALL backend pods: they are replaced one at a time (so the deployment
    keeps serving) by fresh processes from the current pod template (same image, environment
    and resources). It clears bad state held inside the running processes; a problem that
    comes from the pod template itself comes back in the new pods. It appears afterwards as
    a new revision in the deployment line of get_pod_breakdown().
    """
    refusal = _guard_refusal() or _diagnosis_refusal()
    if refusal:
        return refusal
    global _last_restart_action_at

    deployment_name = ALLOWED_DEPLOYMENT
    namespace = ALLOWED_NAMESPACE

    cooldown_error = _cooldown_error(
        "restart", _last_restart_action_at, RESTART_COOLDOWN_SECONDS
    )
    if cooldown_error:
        return cooldown_error

    try:
        get_kube_config()
        apps_v1 = client.AppsV1Api()
        
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        body = {
            "spec": {
                "template": {
                    "metadata": {
                        "annotations": {
                            "kubectl.kubernetes.io/restartedAt": now
                        }
                    }
                }
            }
        }
        
        apps_v1.patch_namespaced_deployment(
            name=deployment_name,
            namespace=namespace,
            body=body
        )
        _last_restart_action_at = time.monotonic()
        _record_action("restart")
        print(
            f"[SAFETY] restart applied: deployment={deployment_name} "
            f"namespace={namespace} cooldown={RESTART_COOLDOWN_SECONDS}s"
        )
        return f"✅ Rolling restart triggered for deployment '{deployment_name}'."
    except Exception as e:
        return f"Error triggering restart: {str(e)}"


# --- recalibrate_capacity (svm-hpa, A40 §3, 2026-12-03) ---
@tool
def recalibrate_capacity() -> str:
    """
    Tells the health monitor that the requests have become heavier than in the traffic it was
    trained on (for example a different mix of endpoints, or an endpoint that now costs more), so
    each pod serves fewer requests per second than the monitor's healthy load bands assume. From
    then on the monitor measures, at every reading, how many times more CPU a request costs than
    the healthy reference (the median over the serving pods) and counts the load as that many
    times larger, so the autoscaler brings the pods the heavier load needs. The CPU cost is a
    one-minute rate, so it shows up to a minute after the requests change: if it is not yet
    clearly above normal, the tool waits for it up to 2 minutes and refuses if it never rises. It
    switches off by itself when the cost per request returns to normal, and the system undoes it if
    the state does not improve. More pods help only if the extra cost is in every pod alike: a bad
    state inside one process also raises its CPU per request, and new pods do not fix that.
    """
    refusal = _guard_refusal() or _diagnosis_refusal("a recalibration changes how the whole service is sized")
    if refusal:
        return refusal
    # A40 §12 (2026-12-05): asked before the cost shows, it waits for it (the detector keeps the pods following the load)
    switched, value, waited = capacity_cost.switch_on(wait_seconds=capacity_cost.WAIT_SECONDS)
    if not switched:
        return f"Refused: {value}"
    _record_action(f"recalibrate (cost x{value:.2f}" + (f", after {waited:.0f} s for the cost to show)" if waited
                                                        else ")"))
    print(f"[SAFETY] capacity recalibrated: requests cost {value:.2f} x the trained traffic's CPU"
          + (f" (waited {waited:.0f}s for it to show)" if waited else ""))
    return ((f"✅ The cost per request rose above normal after {waited:.0f} s. " if waited else "✅ ")
            + f"Capacity recalibrated: requests now cost {value:.2f} times the CPU of the trained traffic, so the "
            f"monitor counts the load as {value:.2f} times larger and the autoscaler sizes the pods for it.")


# ===== Guards: behaviour rules enforced by code during an agent run ==============================
# Each rule exists because the LLM broke it in a measured run while it was only a prompt instruction
# (thesis_notes/design_decisions.md A18, A19):
# 1. Evidence before action: an action tool or a final answer in the same step as an observation tool
#    is refused; the LLM decides in its next step, with the observation output in front of it.
# 2. No claimed action without a tool call: a final answer that is not "No action taken: ..." is
#    refused while no action has been recorded in this run.
# 3. Diagnosis before a disruptive action: a restart (every process is replaced; until phase 2 also a pod
#    restart or a rollback) is refused until both observation tools were used in the run (until A34, 2026-11-08,
#    all three: the deployment history was a tool of its own). Scaling, the capacity path, is not affected.
# Active only between guard_start() and guard_stop(), which agent.py calls around one run.
# guard_start(enforce=False) (AIOPS_ACT_GUARD=off) disables all three, for an ablation.
_guard = {"active": False, "enforce": False, "step": 0, "observed_in": None, "observed": set()}


EVIDENCE_MESSAGE = ("Refused (evidence before action): you called an observation tool in this same step, "
                    "so you have not seen its output yet. Read the output first, then decide in your next step.")
CLAIM_MESSAGE = ("Refused: no action tool was executed in this run, so the cluster has not changed. Either call "
                 "the action tool now (one tool per step), or answer final_answer(\"No action taken: <reason>\").")


DIAGNOSIS_TOOLS = ("get_pod_breakdown", "get_kubernetes_logs")


def guard_start(enforce=True):
    _guard.update(active=True, enforce=bool(enforce), step=0, observed_in=None, observed=set())


def guard_stop():
    _guard["active"] = False


def guard_step_done(*_args, **_kwargs):
    """smolagents step callback: one LLM step (one code block) has finished."""
    _guard["step"] += 1


def _guard_observed(tool_name=None):
    _guard["observed_in"] = _guard["step"]
    if tool_name:
        _guard["observed"].add(tool_name)


def _guard_on():
    return _guard["active"] and _guard["enforce"]


def _guard_refusal():
    if _guard_on() and _guard["observed_in"] == _guard["step"]:
        return EVIDENCE_MESSAGE
    return None


def _diagnosis_refusal(why="a restart is disruptive"):
    if not _guard_on():
        return None
    missing = [t for t in DIAGNOSIS_TOOLS if t not in _guard["observed"]]
    if missing:
        return (f"Refused (diagnosis first): {why}, so look at both observation "
                f"tools before it. Still missing: {', '.join(t + '()' for t in missing)}.")
    return None


def guard_final_answer_check(final_answer, memory, agent=None):
    """smolagents final_answer_check: no final answer in the step that observed (it would be a guess)."""
    if _guard_refusal():
        raise ValueError(EVIDENCE_MESSAGE)
    return True


def claim_final_answer_check(final_answer, memory, agent=None):
    """smolagents final_answer_check: a report of an action needs an executed action tool."""
    if _guard_on() and not run_outcome["actions"] and not str(final_answer).strip().lower().startswith("no action"):
        raise ValueError(CLAIM_MESSAGE)
    return True


# ===== Verification (code, after the LLM) =======================================================
# An action is judged by the score of the same One-Class SVM that woke the agent, read every 10 s on the detector's
# own metrics once the rollout has converged. Since v10 (2026-10-26, A28) the score is the distance from the healthy
# region, so it does not flatten and its direction has a physical reading: rising = the system moves back towards
# healthy, falling = it moves away. Since A32.1 (2026-11-02) every reading holds only data from after the rollout
# converged (nfr_metrics.clean_window: the first one 20 s after it, the window growing to the usual minute), so it shows
# the result of the action and nothing from before it. health_model.judge_trajectory, the user's rule, one reading at a
# time: a healthy reading -> STABLE; anomalous but moving back -> wait; a fall beyond the noise of that comparison ->
# UNSTABLE: worse; no rise beyond the noise over 30 s -> UNSTABLE: not improving; the detector then re-wakes the agent at
# once; still anomalous after VERIFY_MAX_SECONDS -> UNSTABLE. The noise is measured per comparison (window_noise.json):
# the fewer requests a reading holds, the larger. Until A32.1 the readings were 1 m windows that mix the minute before
# the action in, so "worse" was judged from 10 s and "not improving" from 60 s (A31, A31.1); the detector follows a
# pod-count change no verification watched with the same rule (A32).
# v9 judged a 30 s moving average of the bounded score; phase 1, fixed thresholds on CPU / throttling / p95.
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# AIOPS_MODEL (A37, 2026-11-27): another bundle, e.g. a candidate of the training-data study; default v15's.
MODEL_PATH = os.getenv("AIOPS_MODEL") or os.path.join(REPO_ROOT, "5-ml-training", "health_model.pkl")
# A new pod is ready in ~10 s; a pod that never becomes ready again (e.g. the stuck one after a scale-up, whose
# readiness probe keeps failing) would hold a longer wait for nothing, so the trajectory starts after 90 s at most.
VERIFY_ROLLOUT_TIMEOUT = health_model.ROLLOUT_WAIT_SECONDS        # 90 s
VERIFY_INTERVAL_SECONDS = nfr_metrics.SCRAPE_SECONDS              # 10 s
VERIFY_MAX_SECONDS = health_model.GIVE_UP_SECONDS                 # 240 s
VERIFY_MIN_RPS = 1.0                 # = anomaly_detector.MIN_THROUGHPUT_RPS
_bundle = None


def _health_bundle():
    global _bundle
    if _bundle is None:
        _bundle = health_model.load(MODEL_PATH)
    return _bundle


def verify_metrics_stabilization(pre_action_metrics_json: str) -> str:
    """
    Follow the health model's score after an action and record the verdict in run_outcome.

    Called by agent.py after every run that applied an action (not an LLM tool), so an LLM error after the
    action can no longer skip verification. No usable reading at all makes the result UNVERIFIABLE.
    """
    result = _check_stabilization(pre_action_metrics_json)
    # Every result starts with its verdict: "STABLE", "UNSTABLE:" or "UNVERIFIABLE:".
    run_outcome["verification"] = result.split(None, 1)[0].rstrip(":")
    run_outcome["detail"] = result
    return result


def rollout_converged():
    """One read of the deployment: (has the last rollout converged, "available/desired pods ready").
    updated_replicas + observed_generation matter for a restart: the old pod stays "available" until the new one
    replaces it, so counts alone pass too early. Used by _wait_for_rollout's loop and, without waiting, by the svm-hpa
    detector once per reading to start judging a restart (A39.3)."""
    get_kube_config()
    dep = client.AppsV1Api().read_namespaced_deployment(name=ALLOWED_DEPLOYMENT, namespace=ALLOWED_NAMESPACE)
    desired, status = dep.spec.replicas or 0, dep.status
    done = ((status.observed_generation or 0) >= (dep.metadata.generation or 0)
            and (status.updated_replicas or 0) == desired
            and (status.available_replicas or 0) == desired
            and (status.replicas or 0) == desired)
    return done, f"{status.available_replicas or 0}/{desired} pods ready"


def _wait_for_rollout(timeout_seconds):
    """Block until the rollout converged (or timeout); return seconds waited.
    The ready / desired counts at the end are kept in run_outcome["rollout"] for the report."""
    started = time.monotonic()
    run_outcome["rollout"] = ""
    try:
        while time.monotonic() - started < timeout_seconds:
            done, run_outcome["rollout"] = rollout_converged()
            if done:
                break
            time.sleep(3)
        else:
            run_outcome["rollout"] += f", not converged after {timeout_seconds} s"
    except Exception as e:
        print(f"⚠️ Could not read rollout status: {e}")
    return time.monotonic() - started


def _describe(reading):
    return (f"{reading['replicas']:.0f} pod(s), {reading['throughput']:.1f} rps ({reading['rps_per_pod']:.1f}/pod), "
            f"p95 {reading['latency_p95']:.2f} s, errors {100 * reading['error_rate']:.1f}%")


def _check_stabilization(pre_action_metrics_json):
    """Implementation of verify_metrics_stabilization; returns the report text."""
    try:
        pre = json.loads(pre_action_metrics_json)
        bundle = _health_bundle()
        pre_score = float(pre["score"]) if pre.get("score") is not None else health_model.score(bundle, pre)
    except (TypeError, KeyError, ValueError, OSError) as e:
        return f"UNVERIFIABLE: pre-action reading or model unusable: {e}"

    ready_seconds = _wait_for_rollout(timeout_seconds=VERIFY_ROLLOUT_TIMEOUT)
    started = time.monotonic()      # the change took effect: every reading below holds only data from here on
    run_outcome["changed_at"] = started
    print(f"⏳ Rollout converged after {ready_seconds:.0f}s ({time.strftime('%H:%M:%S')}); following the health score "
          f"on data since then only, from +{nfr_metrics.MIN_CLEAN_SECONDS}s every {VERIFY_INTERVAL_SECONDS}s "
          f"(before the action: {pre_score:+.3f})...")
    points, readings, verdict = [], [], None     # points: (seconds since the rollout converged, score)
    time.sleep(nfr_metrics.MIN_CLEAN_SECONDS)
    while True:
        elapsed = time.monotonic() - started
        window = nfr_metrics.clean_window(elapsed)
        reading = nfr_metrics.fetch_reading(window=window) if window else None
        if reading is not None and reading["throughput"] >= VERIFY_MIN_RPS:
            points.append((elapsed, health_model.score(bundle, reading)))
            readings.append(reading)
            verdict = health_model.judge_trajectory(bundle, points)
            print(f"   +{elapsed:3.0f}s [{window}] score {points[-1][1]:+.3f} ({_describe(reading)}) -> {verdict}")
            if verdict != "WAIT":
                break
        if elapsed >= VERIFY_MAX_SECONDS:
            verdict = ("UNSTABLE: still anomalous after "
                       f"{VERIFY_MAX_SECONDS // 60} min" if points else "UNVERIFIABLE: no usable reading")
            break
        time.sleep(VERIFY_INTERVAL_SECONDS)

    scores = [s for _, s in points]
    if not scores:
        return verdict
    run_outcome["score_after"] = round(scores[-1], 4)
    if verdict == "STABLE":
        run_outcome["recovery_s"] = round(ready_seconds + time.monotonic() - started)
    shown = scores if len(scores) <= 6 else scores[:2] + scores[-4:]
    trajectory = " -> ".join(f"{x:+.2f}" for x in shown)
    first, last = readings[0], readings[-1]
    why = "" if scores[-1] >= 0 else "\nStill outside the healthy range: " + "; ".join(health_model.explain(bundle, last))
    return (f"{verdict}\n"
            f"Health score: before the action {pre_score:+.2f}; after the rollout ({ready_seconds:.0f} s, "
            f"{run_outcome.get('rollout') or '?'}), on data since then only: "
            f"{trajectory} by +{points[-1][0]:.0f} s (>= 0 = healthy, below 0 = distance)\n"
            f"First reading: {_describe(first)}\nLast reading:  {_describe(last)}{why}")


# ===== Incident memory (code, before and after the LLM) =========================================
# Not LLM tools: the lookup runs before the agent (its result goes into the prompt) and the save runs after the
# verification, both from agent.py. ChromaDB (through the chromadb.aiops ingress) is connected lazily and retried
# on every use: a single attempt at import time once failed silently while ChromaDB was still starting.
# Phase 2 (2026-10-22): every incident is stored with its embedding = the reading in the health model's own space
# (health_model.embedding: log load, p95 above the safe level, errors, replica count, weighted as the model sees them),
# and the lookup is ChromaDB's own nearest-neighbour search in that space, among the STABLE ones. Until then ChromaDB
# computed text embeddings nobody used and the distance was computed by hand on other scales. Failed runs are
# stored too (status "failed"), for the record only: the lookup never returns them, and what failed recently is
# in the prompt's "YOUR RECENT ACTIONS" (agent.py, 15 min). The volume is persistent since 2026-10-22.
COLLECTION = "incidents_nfr"
MEMORY_MATCHES = 2
# "Similar" = closer, in the model's space (Euclidean), than the model's own separation of a healthy state from an
# early overload of the same pod count (bundle["memory_similar_max"], set in training; A28). A different pod
# count is health_model.POD_SEPARATION away, so only the same count is similar. (v9: a fixed 1.5.)
_collection = None


def _similar_max():
    return float(_health_bundle()["memory_similar_max"])


def _get_collection():
    global _collection
    if _collection is None:
        try:
            chroma_client = chromadb.HttpClient(host='chromadb.aiops', port=80)
            _collection = chroma_client.get_or_create_collection(name=COLLECTION, embedding_function=None)
        except Exception as e:
            print(f"⚠️ ChromaDB connection warning: {e}")
    return _collection


def _drop_collection():
    """Forget the cached handle so the next call reconnects (e.g. ChromaDB restarted)."""
    global _collection
    _collection = None


def query_knowledge_base(metrics: dict) -> str:
    """Return the most similar resolved past incidents (nearest in the health model's space) as prompt text."""
    collection = _get_collection()
    if collection is None:
        return "Incident memory unavailable (ChromaDB unreachable)."
    try:
        embedding = health_model.embedding(_health_bundle(), metrics)
        total = collection.count()
        resolved = len(collection.get(where={"status": "resolved"}, include=[])["ids"]) if total else 0
        if not resolved:
            return f"No verified past incidents yet ({total} stored in total)."
        found = collection.query(query_embeddings=[embedding], n_results=min(MEMORY_MATCHES, resolved),
                                 where={"status": "resolved"}, include=["documents", "metadatas", "distances"])
    except Exception as e:
        _drop_collection()
        return f"Incident memory unavailable (query failed: {e})."

    # ChromaDB's "l2" distance is the squared Euclidean distance.
    matches = [(math.sqrt(max(d, 0.0)), doc, meta) for d, doc, meta in
               zip(found["distances"][0], found["documents"][0], found["metadatas"][0])]
    return format_memory(matches, resolved, _similar_max())


# The memory section of the incident message. v14 (A33): the same content as v9-v13 in the system prompt's calm
# register. The "no similar incident" case still says plainly that the closest one does not carry over: on 2026-10-01
# a stuck app was shown far-away scale-down incidents under a neutral header, and the agent reused "scale 3->1".
MEMORY_HIT = re.compile(r"\d+ of the \d+ verified past incidents (is|are) close to this state")


def format_memory(matches, resolved, limit):
    """matches: (distance, document, metadata) of the nearest resolved incidents, nearest first."""
    similar = [m for m in matches if m[0] <= limit]
    if not similar:
        lines = [f"No similar past incident: the closest verified one (distance {matches[0][0]:.1f}; similar means up "
                 f"to {limit:.2f}) is a different situation, so its action does not carry over to this one; decide "
                 "from the current reading. For reference only:"]
        matches = matches[:1]
    else:
        lines = [f"{len(similar)} of the {resolved} verified past incidents {'is' if len(similar) == 1 else 'are'} "
                 f"close to this state (distance up to {limit:.2f} in the health model's space; 0 = the same state). "
                 "Most similar first:"]
        matches = similar
    for distance, doc, meta in matches:
        recovery = meta.get("recovery_s")
        lines.append(f"- {str(meta.get('time', '?')).replace('T', ' ')[:16]} (distance {distance:.1f}): {doc.rstrip('.')}.\n"
                     f"  Action: {meta.get('actions')}, verified STABLE"
                     f"{' in ' + str(recovery) + ' s' if recovery not in (None, '') else ''}.\n"
                     f"  Diagnosis then: {meta.get('diagnosis')}")
    lines.append("These are hints: check them against the current reading." if similar else "")
    return "\n".join(lines).rstrip()


def save_incident(metrics: dict, actions: list, verdict: str, diagnosis: str, agent_version: str) -> str:
    """Store one agent run that applied an action: "resolved" if verified STABLE, "failed" otherwise."""
    collection = _get_collection()
    if collection is None:
        return "Error: ChromaDB is unreachable for storage."
    status = "resolved" if verdict == "STABLE" else "failed"
    try:
        embedding = health_model.embedding(_health_bundle(), metrics)
    except Exception as e:
        return f"Error: no embedding for this reading: {e}"
    explanation = metrics.get("explanation") or []
    document = (f"{_describe(metrics)}; score {metrics.get('score', 0):+.2f}"
                + (f": {'; '.join(explanation)}" if explanation else ""))
    metadata = {
        "status": status, "time": datetime.datetime.now().isoformat(timespec="seconds"), "agent_version": agent_version,
        "replicas": int(round(metrics["replicas"])), "rps": round(float(metrics["throughput"]), 2),
        "rps_per_pod": round(float(metrics["rps_per_pod"]), 2), "p95": round(float(metrics["latency_p95"]), 4),
        "error_rate": round(float(metrics.get("error_rate") or 0.0), 4),
        "score_before": round(float(metrics.get("score") or 0.0), 4),
        "score_after": run_outcome["score_after"] if run_outcome["score_after"] is not None else "",
        "recovery_s": run_outcome["recovery_s"] if run_outcome["recovery_s"] is not None else "",
        "actions": "; ".join(actions), "verdict": run_outcome["detail"].split("\n", 1)[0][:200] or verdict,
        "diagnosis": (diagnosis or "")[:500],
    }
    incident_id = f"incident_{time.time_ns()}"
    try:
        collection.add(ids=[incident_id], embeddings=[embedding], documents=[document], metadatas=[metadata])
    except Exception as e:
        _drop_collection()
        return f"Error: saving to ChromaDB failed: {e}"
    return f"Success: incident saved as {status} with ID {incident_id}."
