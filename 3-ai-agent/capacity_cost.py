"""
The cost factor k of the requests (design_decisions.md A40 §3-§6, 2026-12-02/03): how many times more CPU a request costs
now than in the traffic the health model was trained on. The health model's load bands are in requests per second and
assume the request mix of its training data; when the requests become heavier (more logins, an endpoint that costs more),
a pod serves fewer of them, and the model would call an overloaded pod "inside its band". Then the agent can recalibrate
the capacity (agent_tools.recalibrate_capacity): while that is on, the model sees throughput x k at every reading (the
score, the band, the minimum pod count), so the autoscaler brings the pods the heavier load needs. The agent decides
WHETHER the requests got heavier; the code measures HOW MUCH, at every reading.

  k(t)     the median, over the pods that serve >= MIN_POD_RPS, of their CPU per request (1 m rate of the container's CPU
           / 1 m rate of its requests: the queries of get_pod_breakdown), divided by the healthy reference for the load
           per pod (A40 §4: the reference is 0.009 core-s, but the idle CPU of a pod inflates it below 20 rps per pod,
           so the declared rule made it a function of the load). The median, so that from 3 pods on one faulty pod does
           not move it. Not measurable when no pod serves >= MIN_POD_RPS (e.g. stuck: the pod is not ready).
  now      the median of k over the last NOW_SECONDS: what the agent sees in get_pod_breakdown, and what the tool's
           check reads (A40 §8, 3/12 02:40: with the 2-minute median the check refused the agent's right recalibration
           55 s after the mix changed, k 1.06, because most of its readings were from before the change).
  smoothed the median of k over the last SMOOTH_SECONDS, but never from before the reading that switched it on (minus
           NOW_SECONDS): on 1 pod one reading of k moves 1.2-1.9 at 20% logins (A40 §5) and the model's count would
           flap with it; and the readings before the change must not dilute the factor right after it.
  factor   smoothed ** EXPONENT while the recalibration is on, else 1. EXPONENT = 1 (A40 §6: plain k predicted the
           capacity at 15% logins; the 1.35 of §5 was not confirmed).
  off      when the smoothed k returns to normal (<= SWITCH_OFF, the 99th percentile of k in normal operation, A40 §4),
           when the detector judges the recalibration UNSTABLE (it undoes it and wakes the agent again), or on a restart
           of the detector.

The detector (one process) measures it at every reading and the agent's tool switches it on from the agent's thread; a
lock keeps the two apart.
"""
import math
import statistics
import threading
import time
from collections import deque

import requests

import nfr_metrics

# A40 §4 (5-ml-training/cpu_cost/cpu_cost_noise.json, the healthy-data collections of 23/11 and 27/11): the median CPU per
# request of healthy readings by load per pod (requests/s), in core-s.
REFERENCE_PER_LOAD = ((5.0, 20.0, 0.01327), (20.0, 40.0, 0.00929), (40.0, 60.0, 0.0088), (60.0, math.inf, 0.00903))
SWITCH_OFF = 1.331          # A40 §4: the 99th percentile of k in the normal-load runs of 23-29/11
EXPONENT = 1.0              # A40 §6
MIN_POD_RPS = 5.0           # below this the idle CPU of the process inflates CPU per request
SMOOTH_SECONDS = 120
MIN_SMOOTH_READINGS = 3
NOW_SECONDS = 30            # 3 readings: normal operation exceeds SWITCH_OFF in 29 of 5231 (all on 1 pod; offline, 3/12)
MIN_NOW_READINGS = 2

_POD = 'namespace="default", pod=~"aiops-backend-deployment-.*"'
CPU_BY_POD = f'sum by (pod) (rate(container_cpu_usage_seconds_total{{{_POD}, container!=""}}[1m]))'
RPS_BY_POD = f'sum by (pod) (rate(http_requests_total{{{_POD}, app="aiops-backend"}}[1m]))'

_lock = threading.Lock()
STATE = {"on": False, "since": None, "since_clock": None, "history": deque(), "last_factor": 1.0}


def reset():
    """Off, with no history (a new detector process; the tests)."""
    with _lock:
        STATE.update(on=False, since=None, since_clock=None, history=deque(), last_factor=1.0)


def reference(rps_per_pod):
    return next((ref for lo, hi, ref in REFERENCE_PER_LOAD if lo <= rps_per_pod < hi), REFERENCE_PER_LOAD[-1][2])


def _by_pod(promql):
    r = requests.get(f"{nfr_metrics.PROMETHEUS_URL}/api/v1/query", params={"query": promql}, timeout=5)
    r.raise_for_status()
    out = {}
    for item in r.json().get("data", {}).get("result", []):
        try:
            value = float(item["value"][1])
        except (KeyError, IndexError, TypeError, ValueError):
            continue
        if value == value:
            out[item.get("metric", {}).get("pod", "?")] = value
    return out


def k_from(cpu_by_pod, rps_by_pod, rps_per_pod):
    """The declared k of one reading, or None when no pod serves >= MIN_POD_RPS."""
    costs = [cpu / rps_by_pod[pod] for pod, cpu in cpu_by_pod.items() if rps_by_pod.get(pod, 0.0) >= MIN_POD_RPS]
    return statistics.median(costs) / reference(rps_per_pod) if costs else None


def measure(rps_per_pod, now=None):
    """Measure k now and keep it (every reading of the detector). Returns k, or None if it cannot be measured."""
    now = time.monotonic() if now is None else now
    try:
        k = k_from(_by_pod(CPU_BY_POD), _by_pod(RPS_BY_POD), rps_per_pod)
    except (requests.RequestException, ValueError, KeyError):
        k = None
    record(k, now)
    return k


def record(k, now):
    with _lock:
        if k is not None:
            STATE["history"].append((now, k))
        while STATE["history"] and now - STATE["history"][0][0] > SMOOTH_SECONDS:
            STATE["history"].popleft()


def _median_since(start, least):
    with _lock:
        ks = [k for t, k in STATE["history"] if t > start]
    return statistics.median(ks) if len(ks) >= least else None


def _latest():
    with _lock:
        return STATE["history"][-1][0] if STATE["history"] else None


def now_k():
    """The median k of the last NOW_SECONDS (before the latest reading), or None with fewer than MIN_NOW_READINGS."""
    latest = _latest()
    return None if latest is None else _median_since(latest - NOW_SECONDS, MIN_NOW_READINGS)


def smoothed():
    """The median k of the last SMOOTH_SECONDS, from the switch-on (minus NOW_SECONDS) on while on; None with fewer than
    MIN_SMOOTH_READINGS measurable readings in that span (MIN_NOW_READINGS right after the switch-on)."""
    latest = _latest()
    if latest is None:
        return None
    start = latest - SMOOTH_SECONDS
    least = MIN_SMOOTH_READINGS
    if STATE["on"] and STATE["since"] is not None and STATE["since"] - NOW_SECONDS > start:
        start, least = STATE["since"] - NOW_SECONDS, MIN_NOW_READINGS
    return _median_since(start, least)


def is_on():
    return STATE["on"]


def factor():
    """What the health model multiplies the throughput by: 1 when off. When on and k cannot be measured now (no pod
    serves enough requests), the last factor stays: there is no evidence that the cost went back."""
    if not STATE["on"]:
        return 1.0
    k = smoothed()
    if k is not None:
        STATE["last_factor"] = max(1.0, k) ** EXPONENT
    return STATE["last_factor"]


def switch_on(now=None):
    """The agent's recalibration, checked on the k of the last NOW_SECONDS. (True, k) when switched on; (False, why)
    when refused or already on. It counts from the latest reading (the one the check read), on the detector's clock."""
    if STATE["on"]:
        k = smoothed()
        return False, (f"the capacity is already recalibrated (since {STATE['since_clock']}; requests now cost "
                       f"{k:.2f} times the trained traffic's CPU)." if k is not None else
                       f"the capacity is already recalibrated (since {STATE['since_clock']}).")
    k = now_k()
    if k is None:
        return False, ("the CPU cost per request cannot be measured now: no pod has served at least "
                       f"{MIN_POD_RPS:g} requests/s over the last {NOW_SECONDS} s.")
    if k <= SWITCH_OFF:
        return False, (f"the requests are not measurably heavier: the CPU per request is {k:.2f} times the healthy "
                       f"reference for this load (median of the serving pods over the last {NOW_SECONDS} s), within "
                       f"the normal range (up to {SWITCH_OFF:g}).")
    since = _latest() if now is None else now          # outside the lock: _latest takes it (a Lock is not reentrant)
    with _lock:
        STATE.update(on=True, since=since, since_clock=time.strftime("%H:%M:%S"), last_factor=k ** EXPONENT)
    return True, k


def switch_off():
    with _lock:
        was = STATE["on"]
        STATE.update(on=False, since=None, since_clock=None, last_factor=1.0)
    return was


def back_to_normal():
    """While on: the smoothed k has returned to the normal range (<= SWITCH_OFF), so the recalibration switches off.
    Returns the k that switched it off, or None."""
    if not STATE["on"]:
        return None
    k = smoothed()
    if k is not None and k <= SWITCH_OFF:
        switch_off()
        return k
    return None


def apply(reading):
    """The reading as the health model sees it: throughput (and per pod) x factor while the recalibration is on; the
    measured throughput is kept as throughput_measured. Off: the reading itself."""
    f = factor()
    if f == 1.0:
        return reading
    out = dict(reading)
    out["throughput_measured"] = reading["throughput"]
    out["throughput"] = reading["throughput"] * f
    out["rps_per_pod"] = out["throughput"] / max(float(reading["replicas"]), 1.0)
    out["cost_factor"] = round(f, 3)
    return out
