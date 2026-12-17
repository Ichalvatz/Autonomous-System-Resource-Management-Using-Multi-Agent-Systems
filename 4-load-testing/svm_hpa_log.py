"""v16 (A39, 2026-11-29): what a svm-hpa run's controller.log says about capacity, for smoke_gate.py and
campaign_report.py. In svm-hpa the detector asks the HPA (through KEDA) for the model's pod count and follows each
change, so the scale decisions are not agent actions and are not in incident_log.csv.

    is_svm_hpa(run_dir)    -> the run's detector ran with AIOPS_ROLE=svm-hpa
    capacity(run_dir)      -> {"requests": [(time, from, to)], "applied": [(time, n, seconds)], "not_applied": [...],
                               "follow": [(time, pods, verdict)], "agent": [(time, actions, verdict)], "busy": n}
A39.3 (2026-11-29 evening): the agent runs in a thread and the detector judges its restart ("The agent's restart:
STABLE."); "busy" counts the readings with an anomaly inside the band while it worked.
"""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVED = "svm-hpa: the model's pod count is served"
REQUEST = re.compile(r"\[(\d\d:\d\d:\d\d)\] Capacity: .* (\d+) -> (\d+) requested from the HPA")
APPLIED = re.compile(r"\[(\d\d:\d\d:\d\d)\] The HPA set (\d+) pod\(s\), (\d+)s after the request")
NOT_APPLIED = re.compile(r"\[(\d\d:\d\d:\d\d)\] ⚠️ HPA did not apply (\d+) pod")
FOLLOW = re.compile(r"\[(\d\d:\d\d:\d\d)\] Pods changed to (\d+): (UNSTABLE[^.]*)")
SETTLED = re.compile(r"\[(\d\d:\d\d:\d\d)\]  Normal operation\. The change to (\d+) pod\(s\) is healthy")
AGENT = re.compile(r"\[(\d\d:\d\d:\d\d)\] The agent's ([^:]+): (STABLE|UNSTABLE[^\n]*)")
BUSY = "the agent is already working"


def _log(run_dir):
    path = os.path.join(ROOT, run_dir or "", "controller.log")
    return open(path, errors="replace").read() if run_dir and os.path.exists(path) else ""


def is_svm_hpa(run_dir):
    return SERVED in _log(run_dir)


def capacity(run_dir):
    text = _log(run_dir)
    return {
        "requests": [(t, int(a), int(b)) for t, a, b in REQUEST.findall(text)],
        "applied": [(t, int(n), int(s)) for t, n, s in APPLIED.findall(text)],
        "not_applied": [(t, int(n)) for t, n in NOT_APPLIED.findall(text)],
        "follow": [(t, int(n), "STABLE") for t, n in SETTLED.findall(text)]
                  + [(t, int(n), v.strip()) for t, n, v in FOLLOW.findall(text)],
        "agent": [(t, a, v.split(" (judged")[0].strip()) for t, a, v in AGENT.findall(text)],
        "busy": text.count(BUSY),
    }


def admin(run_dir):
    """v17 (A49): the run's notifications to the administrator (<run dir>/admin_notifications.jsonl), oldest first."""
    path = os.path.join(ROOT, run_dir or "", "admin_notifications.jsonl")
    if not run_dir or not os.path.exists(path):
        return []
    import json
    return [json.loads(line) for line in open(path) if line.strip()]


def admin_text(run_dir):
    notes = admin(run_dir)
    return "; ".join(f"{n['time'][11:]} {n['event']} ({n['by']}, hold {n['hold']}, model {n['model_count']}, pods "
                     f"{n['pods']})" for n in notes) or "καμία"


def describe(run_dir):
    """One line for the reports."""
    c = capacity(run_dir)
    secs = [s for _, _, s in c["applied"]]
    unstable = [f for f in c["follow"] if f[2] != "STABLE"]
    return (f"αιτήματα χωρητικότητας {len(c['requests'])} "
            f"({', '.join(f'{t} {a}→{b}' for t, a, b in c['requests']) or '–'}); εφαρμόστηκαν {len(c['applied'])}"
            f"{f' σε {min(secs)}–{max(secs)} s' if secs else ''}, όχι {len(c['not_applied'])}; "
            f"κρίση των αλλαγών: {sum(f[2] == 'STABLE' for f in c['follow'])} STABLE, {len(unstable)} UNSTABLE"
            f"{' (' + '; '.join(f'{t} {n} pods: {v}' for t, n, v in unstable) + ')' if unstable else ''}"
            + (f"; ο agent κρίθηκε από τον detector: {', '.join(f'{t} {a} {v}' for t, a, v in c['agent'])}"
               if c["agent"] else "")
            + (f"; ανωμαλίες μέσα στη ζώνη όσο δούλευε ο agent: {c['busy']}" if c["busy"] else "")
            + (f"; ειδοποιήσεις στον admin: {admin_text(run_dir)}" if admin(run_dir) else ""))
