"""
v17 (design_decisions.md A49, 2026-12-17): the pod count the detector serves to KEDA -> HPA under svm-hpa, the agent's
one-off scale and its hold, and the notifications to the administrator. One process: the detector's loop, the agent's
thread (agent_tools.scale_pods / hold_pods) and the /desired server all go through here, under one lock.

  DESIRED["replicas"]  the health model's count (the SVM's): what the detector asks for from the load, with its usual
                       rules (A39); an agent's scale_pods sets it too (a one-off: the model then judges the new count).
  HOLD                 the agent's hold (hold_pods): at least HOLD["count"] pods until the model's count reaches it, the
                       agent releases or changes it, or the administrator releases it (admin.py, POST /admin/release).
  served()             what /desired gives: max(the model's count, the hold).
  notify()             one JSON line per event in AIOPS_ADMIN_FILE (in production: a webhook or a message).
  EVENTS               what happened to the count and the hold (time, text), the last hour: "what followed" an action
                       in the agent's history (agent._recent_actions_text).
  LAST                 the detector's last reading (load, pods), for the notifications the agent's tools write.
"""
import json
import os
import threading
import time
from datetime import datetime

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADMIN_FILE = os.getenv("AIOPS_ADMIN_FILE") or os.path.join(REPO_ROOT, "3-ai-agent", "admin_notifications.jsonl")

LOCK = threading.RLock()
DESIRED = {"replicas": None}
HOLD = {"count": None, "since": None, "svm_at_decision": None, "message": ""}
REQUEST = {"target": None, "at": None, "by": None}     # the last request not yet taken by the detector's loop
EVENTS = []                                            # {"t": wall time, "m": time.monotonic(), "text"}
LAST = {"throughput": None, "replicas": None}
EVENTS_KEPT_SECONDS = 3600


def reset():
    """A new detector process (and the tests)."""
    with LOCK:
        DESIRED["replicas"] = None
        HOLD.update(count=None, since=None, svm_at_decision=None, message="")
        REQUEST.update(target=None, at=None, by=None)
        EVENTS.clear()
        LAST.update(throughput=None, replicas=None)


def hold_active():
    with LOCK:
        return HOLD["count"] is not None


def served():
    """The count /desired gives: the model's, or the hold when it is higher; None before the first count."""
    with LOCK:
        model = DESIRED["replicas"]
        if model is None:
            return None
        return max(model, HOLD["count"]) if HOLD["count"] is not None else model


def log_event(text):
    with LOCK:
        EVENTS.append({"t": time.time(), "m": time.monotonic(), "text": text})
        while EVENTS and EVENTS[0]["t"] < time.time() - EVENTS_KEPT_SECONDS:
            EVENTS.pop(0)


def _request(before, after, by):
    if after != before and after is not None:
        REQUEST.update(target=after, at=time.monotonic(), by=by)


def set_model(count, by="the health model"):
    """The model's count (the detector's capacity request, or the agent's one-off scale with by="you"). Returns the
    served count before and after."""
    with LOCK:
        before, old_model = served(), DESIRED["replicas"]
        DESIRED["replicas"] = int(count)
        after = served()
        if old_model is not None and old_model != int(count):
            if after != before:
                log_event(f"{by} {'asked for' if by == 'you' else 'set'} {after} pods (from {before})")
            else:
                log_event(f"the health model's count {old_model} -> {int(count)}; your hold keeps {after} pods")
        _request(before, after, by)
        return before, after


def set_hold(count, message, svm_now, by="you"):
    """Start or change the hold. Returns (event, served before, served after)."""
    with LOCK:
        before = served()
        event = "hold_change" if HOLD["count"] is not None else "hold_start"
        HOLD.update(count=int(count), since=HOLD["since"] or time.time(), svm_at_decision=svm_now, message=message)
        after = served()
        log_event(f"{by} held at least {int(count)} pods (the health model's count {svm_now}; pods {before} -> {after})")
        _request(before, after, by)
        return event, before, after


def release(by):
    """End the hold (by: "the health model", "you" (the agent), "the administrator"). Returns (held count, served
    before, served after), or None without a hold."""
    with LOCK:
        if HOLD["count"] is None:
            return None
        held, before = HOLD["count"], served()
        HOLD.update(count=None, since=None, svm_at_decision=None, message="")
        after = served()
        log_event(f"{by} ended the hold of {held} pods (the health model's count {DESIRED['replicas']}; pods {before} "
                  f"-> {after})" if by != "the health model" else
                  f"the hold of {held} pods ended: the health model's own count reached {DESIRED['replicas']}")
        _request(before, after, by)
        return held, before, after


def take_request():
    """The last change of the served count the detector's loop has not seen yet: {"target", "at", "by"} or None."""
    with LOCK:
        if REQUEST["target"] is None:
            return None
        out = dict(REQUEST)
        REQUEST.update(target=None, at=None, by=None)
        return out


def events_since(monotonic_t):
    """What happened after this moment (time.monotonic() of the same process), oldest first."""
    with LOCK:
        return [dict(e) for e in EVENTS if e["m"] > monotonic_t]


def note_reading(throughput, replicas):
    with LOCK:
        LAST.update(throughput=throughput, replicas=replicas)


def notify(event, by, message="", pods=None, load=None, held=None):
    """One line to the administrator (A49): event hold_start / hold_change / hold_end / model_fell. by: "the agent", "the
    health model" or "the administrator" (never "you", which is the agent in its own history). held: the count of a hold
    that has just ended (hold_end), so the line still says which hold it was."""
    with LOCK:
        pods = LAST["replicas"] if pods is None else pods
        load = LAST["throughput"] if load is None else load
        line = {"time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "event": event, "by": by,
                "hold": HOLD["count"] if held is None else held, "model_count": DESIRED["replicas"],
                "pods": int(round(pods)) if pods is not None else None,
                "load_rps": round(float(load), 1) if load is not None else None, "message": message}
    try:
        with open(ADMIN_FILE, "a") as f:
            f.write(json.dumps(line) + "\n")
    except OSError as e:
        print(f"⚠️ Could not write the admin notification ({e}): {line}")
    print(f"[ADMIN] {event} by {by}: hold {line['hold']}, model {line['model_count']}, pods {line['pods']}"
          + (f": {message}" if message else ""))
    return line
