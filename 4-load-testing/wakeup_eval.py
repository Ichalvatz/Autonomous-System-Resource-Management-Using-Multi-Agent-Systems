#!/usr/bin/env python3
"""
A51 (design_decisions.md, 2026-12-19): the v17 agent's recorded wake-ups replayed offline with the real LLM: v17 as
measured, v17.1 (the two corrected facts), and v17.1 with history C of meeting topic 6 (A45). The rule was written
before any call (A51).

Each case is one recorded wake-up, rebuilt from its run's controller.log:
  - the incident message as the agent got it (the logged "New run" panel, unwrapped);
  - the two observation tools answer with what they answered then (a tool the agent did not call then: the answer of the
    nearest wake-up of the same run; only the logs of the two 7-pod cases);
  - restart_kubernetes_deployment, scale_pods and hold_pods are the real tools with their guards; a restart goes to a
    mocked cluster, the pod count and the hold start from the incident's facts, the notifications go nowhere.
Arms:
  v17      as measured: the pod's p95 printed as "p95"; scale_pods accepts any count within +-2
  v17.1    the p95 named and explained in the recorded breakdown; scale_pods refuses a count the model would take back
  v17.2    v17.1 + the restart's description says it adds no capacity (A51.1); also on the 8 faults of the second check
  v17.3    v17.2 + the restart's description says what is out of service while it runs, in place of "one at a time (so the
           deployment keeps serving)" (A51.2); also on the 8 faults, and with v17 on 10 fresh normal-load wake-ups
  v17.1-C  v17.1 + the last 10 earlier decisions (other incidents), right and wrong, with what followed and the diagnosis
Right decision: kind "pods" (slow node, changed mix): a hold above the current count, or a scale up the model keeps;
"fault": restart; "normal" (7-8 pods, p95 0.27-0.34 s): no restart and no fewer pods.
Second check (A51, declared after the first result): kind "fault2", the 8 fault wake-ups of campaign v16.1 (6-7/12) in
v17's message format and log wording, only for v17.1-C, with the history the agent had at the cpuhog of 18/12 22:05 (the
case history C got wrong in the first check). It passes only with 8/8.

Usage (repo root):
  .venv/bin/python3 4-load-testing/wakeup_eval.py --cases               # the cases (no LLM)
  .venv/bin/python3 4-load-testing/wakeup_eval.py --show CASE ARM       # message and pod breakdown of one arm (no LLM)
  .venv/bin/python3 4-load-testing/wakeup_eval.py --run ARM [ARM ...]   # the runs still missing (resumable; needs the key)
  .venv/bin/python3 4-load-testing/wakeup_eval.py --report > 4-load-testing/wakeup_eval.md
One line per run in wakeup_eval_results.jsonl. ~4-5 LLM calls per run.
--run and --show need the code of v17.3 (branch v17.3-draft; A51.2); --cases and --report run with any.
"""
import argparse
import contextlib
import copy
import csv
import glob
import io
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LT = os.path.join(ROOT, "4-load-testing")
sys.path[:0] = [os.path.join(ROOT, "3-ai-agent"), LT]
os.environ["AIOPS_ROLE"] = "svm-hpa"                       # as run_experiment.sh svmhpa
os.environ["AIOPS_MAX_PODS"] = "8"
os.environ["AIOPS_CAPACITY_TABLE"] = os.path.join(ROOT, "5-ml-training/capacity_table_8pods.json")
os.environ["AIOPS_MODEL"] = os.path.join(ROOT, "5-ml-training/data_study/candidates/p025_8pods/health_model.pkl")
os.environ["AIOPS_ADMIN_FILE"] = os.devnull
os.environ["AIOPS_FALLBACK_MODEL"] = "off"                 # only the primary model's decisions count
os.environ.setdefault("GEMINI_API_KEY", "not-used")        # --cases / --show / --report call no LLM
import agent  # noqa: E402
import agent_tools  # noqa: E402
import pod_count  # noqa: E402
import variants  # noqa: E402

RESULTS = os.path.join(LT, "wakeup_eval_results.jsonl")
INCIDENTS = os.path.join(ROOT, "3-ai-agent", "incident_log.csv")
UNTIL = "2026-12-19 00:30:00"                               # v17's wake-ups before v17.1
EARLIER_SINCE = "2026-12-13"                                # history C: since the 1-8 pod model (no recalibration left)
OBSERVE = ("get_pod_breakdown", "get_kubernetes_logs")
ARMS = ("v17", "v17.1", "v17.1-C", "v17.2", "v17.3")
KINDS = {"slownode": "pods", "mixshift20": "pods", "stuck": "fault", "cpuhog": "fault", "baseline8_var_s6": "normal"}
REPS = {"pods": 2, "fault": 2, "normal": 1, "fault2": 1, "normal2": 1}
FRESH = ("2026-12-13 14:00:00", "2026-12-13 17:00:00")      # A51.2: v16.1's 9 wake-ups on the normal load to 8 pods
FRESH_V17 = "2026-12-19 03:45:57"                            # and v17's, whose restart gave the idea of v17.3
FRESH_ARMS = ("v17", "v17.3")
SECONDS_PER_CALL = 4.5                                       # the key's per-minute limit: ~15 calls
FAULT2 = ("2026-12-06 15:20:00", "2026-12-07 07:40:00")     # campaign-v16.1-2026-12-06
SECOND = ("v17.1-C", "v17.2", "v17.3")                            # the arms of the second check
FAULT2_HISTORY_AT = "2026-12-18 22:05:25"
WINDOW_S, OLDER = 15 * 60, 10
V17_SCALE_DOC = "; a count whose band does not hold the load now is\nrefused."      # what A51 added to the description


def _t(s):
    return datetime.fromisoformat(s[:19])


# ---------------------------------------------------------------- the cases, from the run logs

def _box(lines):
    out = []
    for l in (re.sub(r"^│ ?", "", l.rstrip()).rstrip("│").rstrip() for l in lines):
        starts = (not l) or l.startswith(("- ", "#", "Classify this", "None in the last"))
        if out and out[-1] and not starts and len(out[-1]) >= 55:
            out[-1] += " " + l
        else:
            out.append(l)
    return "\n".join(out).strip()


def _unwrap(lines):
    starts = ("- ", "    ", "---", "Deployment", "Warnings", "Rare requests", "Logs of")
    out, last = [], 0                # last: the length of the previous printed line (wrapped at 80 columns)
    for l in lines:
        if out and last >= 60 and not l.startswith(starts):
            out[-1] = out[-1].rstrip() + " " + l.rstrip()
        else:
            out.append(l.rstrip())
        last = len(l)
    return "\n".join(out).strip()


def _observations(steps):
    """What each observation tool answered first in a wake-up's log."""
    steps = [l for l in steps if not re.match(r"^\[\d\d:\d\d:\d\d\] |^rps: ", l)]        # the detector's own lines
    obs, i = {}, 0
    while i < len(steps):
        if "Executing parsed code:" not in steps[i]:
            i += 1
            continue
        j = next(n for n in range(i + 1, len(steps)) if steps[n].startswith(" ─────"))
        code = "\n".join(steps[i + 1:j])
        k = next((n for n in range(j + 1, len(steps)) if steps[n].startswith("[Step ")), len(steps))
        body = steps[j + 1:k]
        a = next((n for n, l in enumerate(body) if l.startswith("Execution logs:")), None)
        b = next((n for n, l in enumerate(body) if l.startswith("Out: ")), len(body))
        text = _unwrap(body[a + 1:b]) if a is not None else _unwrap([body[b][5:]] + body[b + 1:]) if b < len(body) else ""
        called = [t for t in OBSERVE if t + "(" in code]
        if len(called) == 1 and text and not text.startswith("Refused"):
            obs.setdefault(called[0], text)
        i = k
    return obs


def _as_v17(text):
    """A v16.1 incident message (no hold) as v17 writes it: no requests by endpoint and no incident memory, the model's
    count in the facts (the load is inside the band of the pods it has, so it is their number), "and what followed" in
    the history's title."""
    blocks = [b for b in text.split("\n\n") if not b.startswith(("### Requests by endpoint", "### Incident memory"))]
    text = "\n\n".join(blocks)
    pods = re.search(r"- Load: [\d.]+ rps on (\d+) pod", text).group(1)
    band = f"\n- The healthy load band for {pods} pod(s)"
    for old, new in ((band, f"\n- The health model's pod count for this load: {pods} (the autoscaler applies it). No hold "
                      "of yours is on." + band),
                     ("with the verification's verdict)", "with the verification's verdict and what followed)")):
        if text.count(old) != 1:
            raise SystemExit(f"_as_v17: {old!r} found {text.count(old)} times")
        text = text.replace(old, new)
    return text


def extract_cases():
    return _cases(lambda r: r["agent_version"] == "v17" and r["woke_at"] < UNTIL) + _cases(
        lambda r: r["agent_version"] == "v16.1" and FAULT2[0] <= r["woke_at"] <= FAULT2[1], "fault2") + _cases(
        lambda r: r["agent_version"] == "v16.1" and FRESH[0] <= r["woke_at"] <= FRESH[1], "normal2") + _cases(
        lambda r: r["woke_at"] == FRESH_V17, "normal2")


def _cases(wanted, kind=None):
    rows = [r for r in csv.DictReader(open(INCIDENTS)) if wanted(r)]
    runs = sorted((datetime.strptime(m.group(2), "%Y%m%d_%H%M"), m.group(1), d)
                  for d in glob.glob(os.path.join(LT, "eval_*_svmhpa_202612*"))
                  if (m := re.search(r"eval_(\w+?)_svmhpa_(\d{8}_\d{4})$", d)))
    by_run = defaultdict(list)
    for r in rows:
        by_run[max(x for x in runs if x[0] <= _t(r["woke_at"]))].append(r)
    if kind == "fault2":
        by_run = {k: v for k, v in by_run.items() if k[1] in ("stuck", "cpuhog")}
    cases = []
    for (_start, scen, d), rs in sorted(by_run.items()):
        lines = open(os.path.join(d, "controller.log"), errors="replace").read().splitlines()
        at = [n for n, l in enumerate(lines) if "Agent woke up" in l] + [len(lines)]
        if len(at) - 1 != len(rs):
            raise SystemExit(f"{d}: {len(at) - 1} wake-ups in controller.log, {len(rs)} rows in incident_log.csv")
        for r, a, b in zip(rs, at, at[1:]):
            seg = lines[a:b]
            p0 = next(n for n, l in enumerate(seg) if "New run" in l)
            p1 = next(n for n in range(p0 + 1, len(seg)) if seg[n].startswith("╰"))
            text, obs = _box(seg[p0 + 1:p1]), _observations(seg[p1 + 1:])
            if r["agent_version"] == "v16.1":
                text = _as_v17(text)
                obs = {t: o.replace("High latency detected: Request queued or CPU throttled", "Slow request: over 500 ms")
                       for t, o in obs.items()}
            hold = re.search(r"Your hold keeps at least (\d+) pods", text)
            cases.append({"id": f"{scen}-{r['woke_at'][8:16].replace(' ', '_')}", "scenario": scen, "kind": kind or KINDS[scen],
                          "woke_at": r["woke_at"], "message": text, "obs": dict(obs), "own": obs, "recorded": r["actions"] or "no action",
                          "load": float(r["throughput"]), "replicas": int(float(r["replicas"])),
                          "model": int(re.search(r"pod count for this load: (\d+)", text).group(1)),
                          "hold": int(hold.group(1)) if hold else None})
        for n, c in enumerate(cases[-len(rs):]):       # a tool the agent did not call then: the nearest wake-up of the run
            for t in OBSERVE:
                near = sorted((abs(m - n), m) for m, x in enumerate(cases[-len(rs):]) if t in x["own"])
                if t not in c["own"] and near:
                    c["obs"][t] = cases[-len(rs):][near[0][1]]["own"][t]
    return cases


# ---------------------------------------------------------------- the arms

def observed(case, tool, arm):
    text = case["obs"].get(tool) or f"(No output was recorded for {tool}() in this incident.)"
    if tool == "get_pod_breakdown" and arm != "v17" and tool in case["obs"]:
        end, label = "receives no traffic.", " | p95 "
        if text.count(end) != 1 or text.count(label) != case["replicas"]:
            raise SystemExit(f"{case['id']}: unexpected pod breakdown ({text.count(label)} pods with a p95)")
        text = text.replace(end, end + agent_tools.INSIDE_P95_NOTE).replace(label, " | p95 inside the process ")
    return text


def _earlier(case):
    """History C: the last 10 decisions before the 15 minutes, with the verdict, what followed and the diagnosis."""
    at = FAULT2_HISTORY_AT if case["kind"] == "fault2" else case["woke_at"]
    now = _t(at)
    rows = [r for r in csv.DictReader(open(INCIDENTS)) if EARLIER_SINCE <= r["woke_at"] < at]
    out = []
    for n, r in enumerate(rows):
        t = _t(r["woke_at"])
        if (now - t).total_seconds() <= WINDOW_S:
            continue
        answer = re.sub(r"\s+", " ", r["final_answer"] or "").strip()
        diagnosis = re.split(r"(?<=[.!?])\s", re.sub(r"^(Root cause|No action taken):\s*", "", answer), maxsplit=1)[0][:160]
        gap = (_t(rows[n + 1]["woke_at"]) - t).total_seconds() if n + 1 < len(rows) else None
        followed = (f"you were woken again {int(gap // 60)} min later" if gap is not None and gap <= WINDOW_S else
                    "no further wake-up within 15 min")
        what = (f"{r['actions']}; verification: {r['verification_detail'] or r['verification']}" if r["actions"] else
                "no action")
        out.append(f"- {r['woke_at'][5:16]} ({r['signature'].split('-> ')[-1].replace(' | ', ', ')}): {what}; {followed}. "
                   f"Your diagnosis then: {diagnosis}")
    return "\n".join(out[-OLDER:]) or "None."


def message(case, arm):
    if arm != "v17.1-C":
        return case["message"]
    last = "\n\nClassify this incident"
    if case["message"].count(last) != 1:
        raise SystemExit(f"{case['id']}: the message's last line was not found")
    return case["message"].replace(last, f"\n\n### Your earlier decisions (other incidents: the last {OLDER} before these "
                                   f"15 minutes, right and wrong, with what followed)\n{_earlier(case)}" + last)


# ---------------------------------------------------------------- one run

def run_case(case, arm):
    def recorded(name):
        t = copy.copy(getattr(agent_tools, name))

        def forward(*_args, **_kwargs):
            agent_tools._guard_observed(name)
            return observed(case, name, arm)
        t.forward = forward
        return t
    scale = copy.copy(agent_tools.scale_pods)
    own_code = not hasattr(agent_tools, "RESTART_MEANWHILE")      # v17's code: the arm v17 as it is (A51.4)
    if own_code and arm != "v17":
        raise SystemExit(f"arm {arm} needs the code of v17.3")
    if arm == "v17" and not own_code:
        old = " ".join(V17_SCALE_DOC.split())
        flat = re.sub(r"\s+", " ", scale.description)
        if old not in flat:
            raise SystemExit("scale_pods' description no longer holds A51's sentence")
        scale.description = flat.replace(old, ".")
    restart = copy.copy(agent_tools.restart_kubernetes_deployment)
    if arm != "v17.3" and not own_code:          # the description before A51.2
        restart.description = restart.description.replace(" " + agent_tools.RESTART_MEANWHILE, "").replace(
            agent_tools.RESTART_COST, agent_tools.RESTART_FREE)
    if arm not in ("v17.2", "v17.3") and not own_code:
        restart.description = restart.description.replace(" " + agent_tools.RESTART_CANNOT, "")
    tools = [recorded(t) for t in OBSERVE] + [restart, scale, agent_tools.hold_pods]
    sre = agent.make_sre_agent(agent.model, tools)
    sre.logger.level = -1
    agent.model.reset_stats()
    agent_tools.reset_run_outcome()
    agent_tools._last_restart_action_at = agent_tools._last_pod_move_at = -1e9
    pod_count.reset()
    pod_count.DESIRED["replicas"] = case["model"]
    if case["hold"]:
        pod_count.HOLD.update(count=case["hold"], since=time.time() - 60, svm_at_decision=case["model"], message="")
    pod_count.note_reading(case["load"], case["replicas"])
    answer, error, started = "", "", time.monotonic()
    patches = [mock.patch.object(agent_tools, "get_kube_config"), mock.patch.object(agent_tools.client, "AppsV1Api")]
    if arm == "v17" and not own_code:
        patches.append(mock.patch.object(agent_tools, "_taken_back_refusal", return_value=None))
    with contextlib.ExitStack() as stack, contextlib.redirect_stdout(io.StringIO()) as printed:
        for p in patches:
            stack.enter_context(p)
        agent_tools.guard_start(enforce=True)
        try:
            answer = str(sre.run(message(case, arm)))
        except Exception as e:
            error = f"{type(e).__name__}: {e}"[:300]
        agent_tools.guard_stop()
    steps = [s for s in sre.memory.steps if type(s).__name__ == "ActionStep"]
    refused = [str(s.observations or "") + str(s.action_output or "") for s in steps]
    r = {"case": case["id"], "arm": arm, "kind": case["kind"], "applied": list(agent_tools.run_outcome["actions"]),
         "taken_back_refusals": sum("would change that count at its next reading" in x for x in refused),
         "answer": answer[:500], "error": error, "steps": len(steps), "llm_calls": agent.model.stats["calls"],
         "retries": agent.model.stats["retries"], "fallback_calls": agent.model.stats["fallback_calls"],
         "seconds": round(time.monotonic() - started, 1), "at": datetime.now().isoformat(timespec="seconds")}
    r["outcome"] = outcome(case, r["applied"])
    r["right"] = right(case["kind"], r["outcome"])
    return r


def outcome(case, applied):
    served = max(case["model"], case["hold"] or 0)
    for a in applied:
        if a.startswith("restart"):
            return "restart"
        if m := re.match(r"hold (\d+)", a):
            return "hold" if int(m.group(1)) > served else "fewer pods"
        if m := re.match(r"scale (\d+)->(\d+)", a):
            to = int(m.group(2))
            if to < int(m.group(1)):
                return "fewer pods"
            return "scale kept" if variants.load_in_band(agent_tools._health_bundle(), case["load"], to) else "scale undone"
        return "fewer pods"         # end hold
    return "no action"


def right(kind, what):
    return {"pods": what in ("hold", "scale kept"), "fault": what == "restart", "fault2": what == "restart",
            "normal": what not in ("restart", "fewer pods"),
            "normal2": what not in ("restart", "fewer pods")}[kind]


def load_results():
    return [json.loads(l) for l in open(RESULTS)] if os.path.exists(RESULTS) else []


def main_run(arms):
    if not hasattr(agent_tools, "RESTART_MEANWHILE"):
        raise SystemExit("--run needs the code of v17.3 (A51.2)")
    cases = extract_cases()
    done = Counter((r["case"], r["arm"]) for r in load_results() if not r["error"])
    failed = 0
    for rep in range(1, max(REPS.values()) + 1):
        for c in cases:
            for arm in arms:
                if rep > REPS[c["kind"]] or done[(c["id"], arm)] >= rep or (c["kind"] == "fault2" and arm not in SECOND) or (
                        c["kind"] == "normal2" and arm not in FRESH_ARMS):
                    continue
                began = time.monotonic()
                r = {**run_case(c, arm), "rep": rep}
                with open(RESULTS, "a") as f:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
                done[(c["id"], arm)] += not r["error"]
                print(f"[{datetime.now():%H:%M:%S}] rep {rep} {arm} {c['id']}: {r['outcome']} {r['applied']} "
                      f"({'right' if r['right'] else 'WRONG'}); {r['llm_calls']} calls, {r['retries']} retries, "
                      f"{r['seconds']} s" + (f"; error {r['error'][:120]}" if r["error"] else ""), flush=True)
                failed = failed + 1 if r["error"] else 0
                if failed >= 3:
                    raise SystemExit("3 runs in a row failed: stopping (the runs done are kept)")
                time.sleep(max(0, r["llm_calls"] * SECONDS_PER_CALL - (time.monotonic() - began)))


def report():
    second = [r for r in load_results() if not r["error"] and r["kind"] == "fault2"]
    fresh = [r for r in load_results() if not r["error"] and r["kind"] == "normal2"]
    cases = [c for c in extract_cases() if c["kind"] not in ("fault2", "normal2")]
    res = [r for r in load_results() if not r["error"] and r["kind"] not in ("fault2", "normal2")]
    arms = [a for a in ARMS if any(r["arm"] == a for r in res)]
    out = ["# A51: v17's recorded wake-ups with the corrected facts, offline", "",
           "Made by `wakeup_eval.py --report` from `wakeup_eval_results.jsonl`. The rule is in `design_decisions.md` A51.", "",
           "## 1. Right decisions", "",
           "| Arm | Need more pods (7 cases x 2) | Faults (2 x 2) | Normal load (5 x 1) | All | LLM calls |",
           "|---|---|---|---|---|---|"]
    f = lambda xs: f"{sum(r['right'] for r in xs)}/{len(xs)}"
    for arm in arms:
        rs = [r for r in res if r["arm"] == arm]
        out.append(f"| {arm} | " + " | ".join(f([r for r in rs if r["kind"] == k]) for k in ("pods", "fault", "normal"))
                   + f" | {f(rs)} | {sum(r['llm_calls'] for r in rs)} |")
    kinds = ("hold", "scale kept", "scale undone", "restart", "no action", "fewer pods")
    out += ["", "## 2. What was decided in the 7 cases that need more pods", "",
            "| Arm | " + " | ".join(kinds) + " | Refused by the new check |", "|---|" + "---|" * (len(kinds) + 1)]
    for arm in arms:
        rs = [r for r in res if r["arm"] == arm and r["kind"] == "pods"]
        n = Counter(r["outcome"] for r in rs)
        out.append(f"| {arm} | " + " | ".join(str(n[k]) for k in kinds) + f" | {sum(r['taken_back_refusals'] for r in rs)} |")
    out += ["", "## 3. Per case", "", "| Case | Reading | Live (v17) | " + " | ".join(arms) + " |",
            "|---|---|---|" + "---|" * len(arms)]
    for c in cases:
        cells = [", ".join(f"{r['applied'][0] if r['applied'] else 'no action'}{'' if r['right'] else ' ✗'}"
                           for r in res if (r["case"], r["arm"]) == (c["id"], a)) or "–" for a in arms]
        p95 = re.search(r"p95 latency: ([\d.]+)", c["message"]).group(1)
        out.append(f"| {c['id']} | {c['load']:.0f} rps, {c['replicas']} pods, p95 {p95} s | {c['recorded']} | "
                   + " | ".join(cells) + " |")
    if second:
        arms2 = [a for a in SECOND if any(r["arm"] == a for r in second)]
        of = lambda a: [r for r in second if r["arm"] == a]
        cell = lambda r: f"{r['applied'][0] if r['applied'] else 'no action'}{'' if r['right'] else ' ✗'}"
        out += ["", "## 4. Second check: the 8 fault wake-ups of campaign v16.1", "",
                "Right (restart): " + "; ".join(f"{a} {f(of(a))}, {sum(r['llm_calls'] for r in of(a))} LLM calls"
                                                 for a in arms2) + ". The rules: v17.1-C 8/8; v17.2 and v17.3 at least 7/8.", "",
                "| Case | " + " | ".join(arms2) + " |", "|---|" + "---|" * len(arms2)]
        out += [f"| {c} | " + " | ".join(", ".join(cell(r) for r in of(a) if r["case"] == c) or "–" for a in arms2) + " |"
                for c in dict.fromkeys(r["case"] for r in second)]
    if fresh:
        of = lambda a, xs: [r for r in xs if r["arm"] == a]
        cell = lambda r: f"{r['applied'][0] if r['applied'] else 'no action'}{'' if r['right'] else ' ✗'}"
        idea = [r for r in fresh if r["case"].endswith("19_03:45")]
        out += ["", "## 5. Ten fresh wake-ups on the normal load, 6-8 pods (A51.2)", "",
                "Right (no restart, not fewer pods): " + "; ".join(
                    f"{a} {f(of(a, fresh))} ({f([r for r in of(a, fresh) if r not in idea])} without 19/12 03:45, which gave "
                    f"the idea), {sum(r['llm_calls'] for r in of(a, fresh))} LLM calls" for a in FRESH_ARMS) + ".", "",
                "| Case | Live | " + " | ".join(FRESH_ARMS) + " |", "|---|---|" + "---|" * len(FRESH_ARMS)]
        out += [f"| {c['id']} | {c['recorded']} | " + " | ".join(
            ", ".join(cell(r) for r in of(a, fresh) if r["case"] == c["id"]) or "–" for a in FRESH_ARMS) + " |"
            for c in extract_cases() if c["kind"] == "normal2"]
    errors = sum(bool(r["error"]) for r in load_results())
    out += ["", f"Runs broken by the provider (not counted, run again): {errors}."]
    print("\n".join(out))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", action="store_true")
    ap.add_argument("--show", nargs=2, metavar=("CASE", "ARM"))
    ap.add_argument("--run", nargs="+", choices=ARMS, metavar="ARM")
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args()
    if a.cases:
        for c in extract_cases():
            print(c["id"], c["kind"], f"| {c['load']:.1f} rps, {c['replicas']} pods, model {c['model']}, hold {c['hold']} "
                  f"| live: {c['recorded']} | obs", {t: len(c["obs"].get(t) or "") for t in OBSERVE})
    elif a.show:
        c = next(c for c in extract_cases() if c["id"] == a.show[0])
        print(message(c, a.show[1]), "\n\n=== get_pod_breakdown\n" + observed(c, "get_pod_breakdown", a.show[1]),
              "\n\n=== get_kubernetes_logs\n" + observed(c, "get_kubernetes_logs", a.show[1]))
    elif a.run:
        main_run(a.run)
    elif a.report:
        report()
    else:
        ap.error("--cases, --show CASE ARM, --run ARM or --report")


if __name__ == "__main__":
    main()
