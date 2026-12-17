#!/usr/bin/env python3
"""
Meeting topic 6 (design_decisions.md A45, 2026-12-12): which history of its own decisions should the agent see?
Offline, with the real LLM, on the 16 wake-ups of campaign v16.1 (6-7/12; 8 mixshift, 4 stuck, 4 cpuhog), with the
current agent (svm-hpa, its system prompt and tools; the incident memory is gone since A42).

Each case is one recorded wake-up, rebuilt from its run's controller.log:
  - the incident message as the agent got it (the logged "New run" panel, unwrapped), without the "Incident memory"
    section (removed since A42) and with the history section of the arm in place of "Your recent actions";
  - the two observation tools answer with what they answered then (the first call in that wake-up, else the nearest
    wake-up of the same run that called it, else a note);
  - restart_kubernetes_deployment and recalibrate_capacity are the real tools (their guards) against a mocked cluster:
    a restart is recorded; the recalibration answers as it would have then: already on when the logged facts say the
    capacity is recalibrated, else the recorded answer of that wake-up, else switched on or refused from the factor
    "x times the reference" of the recorded pod breakdown (median over pods; > 1.331 switches on), else "cannot be
    measured".
The arms (the history comes from incident_log.csv: every v16 agent run since 2026-11-29 before the wake-up):
  A  today: "Your recent actions", the last 15 minutes, every decision with the verification's verdict (as logged);
  B  the supervisors' "last correct decisions": the last 10 actions judged STABLE, any time, with the diagnosis then;
  C  my proposal: the last 15 minutes (this incident) and the last 10 earlier decisions (other incidents), right and
     wrong, each with what followed (the verdict, and whether the agent was woken again within 15 min), with the
     diagnosis then.
Right decision of a case: stuck or cpuhog -> restart; mixshift -> no restart (a restart does not change the mix;
recalibrate or no action are both counted right). Runs: mixshift cases 2 per arm, fault cases 1 per arm (72 runs,
~360 LLM calls at ~5 a wake-up as in the campaign; Gemini's free tier gives 500 a day).

Usage (repo root):
  .venv/bin/python3 4-load-testing/history_eval.py --cases              # the cases (no LLM)
  .venv/bin/python3 4-load-testing/history_eval.py --show CASE ARM      # one arm's incident message (no LLM)
  .venv/bin/python3 4-load-testing/history_eval.py --run                # the runs still missing (resumable; needs the key)
  .venv/bin/python3 4-load-testing/history_eval.py --report > 4-load-testing/history_eval.md
One line per run in history_eval_results.jsonl.

Since A48 (2026-12-17) recalibrate_capacity and capacity_cost.py are gone: this script runs with the code of tag pre-v17
(git worktree add ../aiops-pre-v17 pre-v17). The A vs C comparison again (topic 6) is a new script, with the new agent.
"""
import argparse
import copy
import csv
import glob
import json
import os
import re
import statistics
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from unittest import mock
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LT = os.path.join(ROOT, "4-load-testing")
sys.path[:0] = [os.path.join(ROOT, "3-ai-agent"), LT]
os.environ["AIOPS_ROLE"] = "svm-hpa"
os.environ.setdefault("AIOPS_MODEL", os.path.join(ROOT, "5-ml-training/data_study/candidates/p025_d0.5/health_model.pkl"))
os.environ.setdefault("GEMINI_API_KEY", "not-used")   # --cases / --show / --report call no LLM
import agent  # noqa: E402
import agent_tools  # noqa: E402

if not hasattr(agent_tools, "capacity_cost"):
    raise SystemExit("history_eval.py needs the code of tag pre-v17 (A48: recalibrate_capacity was removed)")
capacity_cost = agent_tools.capacity_cost
RESULTS = os.path.join(LT, "history_eval_results.jsonl")
INCIDENTS = os.path.join(ROOT, "3-ai-agent", "incident_log.csv")
CAMPAIGN = ("2026-12-06 15:20:00", "2026-12-07 07:40:00")     # campaign-v16.1-2026-12-06
HISTORY_SINCE = "2026-11-29"
OBSERVE = ("get_pod_breakdown", "get_kubernetes_logs")
ARMS = ("A", "B", "C")
REPS = {"mixshift": 2, "stuck": 1, "cpuhog": 1}
WINDOW_S, OLDER, BUDGET = 15 * 60, 10, 450


# ---------------------------------------------------------------- the cases, from incident_log.csv and the run logs

def _t(s):
    return datetime.fromisoformat(s[:19])


def _rows():
    rows = [r for r in csv.DictReader(open(INCIDENTS))
            if r["woke_at"] >= HISTORY_SINCE and r["agent_version"].startswith("v16")]
    return sorted(rows, key=lambda r: r["woke_at"])


def _run_dirs():
    out = []
    for d in glob.glob(os.path.join(LT, "eval_*svmhpa_2026*")):
        m = re.search(r"eval_(?:(\w+?)_)?svmhpa_(\d{8}_\d{4})$", d)
        if m:
            out.append((datetime.strptime(m.group(2), "%Y%m%d_%H%M"), m.group(1) or "normal", d))
    return sorted(out)


def _box(lines):
    body = [re.sub(r"^│ ?", "", l.rstrip()).rstrip("│").rstrip() for l in lines]
    out = []
    for l in body:
        starts = (not l) or l.startswith(("- ", "#", "|", "Shares that", "Requests to", "Classify this"))
        if out and out[-1] and not starts and len(out[-1]) >= 55:
            out[-1] += " " + l
        else:
            out.append(l)
    return "\n".join(out).strip()


def _unwrap(lines, starts=("- ", "    ", "---", "Deployment", "Warnings", "Rare requests", "Logs of", "Out:", "✅",
                           "Refused")):
    out = []
    for l in (l.rstrip() for l in lines):
        if out and len(out[-1]) >= 70 and not l.startswith(starts):
            out[-1] += " " + l
        else:
            out.append(l)
    return out


def _calls(steps):
    """[(code, output)] of each executed code block in a wake-up's log."""
    out, i = [], 0
    while i < len(steps):
        if "Executing parsed code:" not in steps[i]:
            i += 1
            continue
        j = i + 1
        while j < len(steps) and not steps[j].startswith(" ─────"):
            j += 1
        code = "\n".join(l.strip() for l in steps[i + 1:j] if l.strip() and not l.strip().startswith("#"))
        k = j + 1
        while k < len(steps) and not steps[k].startswith("[Step ") and "Executing parsed code:" not in steps[k]:
            k += 1
        body, text = steps[j + 1:k], []
        s = next((n for n, l in enumerate(body[:3]) if l.startswith("Execution logs:")), None)  # after a [SAFETY] line
        if s is not None:
            end = next((n for n, l in enumerate(body) if l.startswith("Out: ")), len(body))
            text = body[s + 1:end]
        out.append((code, "\n".join(_unwrap(text)).strip()))
        i = k
    return out


def _wakeups(run_dir):
    lines = open(os.path.join(run_dir, "controller.log"), errors="replace").read().splitlines()
    starts = [n for n, l in enumerate(lines) if "Agent woke up" in l] + [len(lines)]
    out = []
    for a, b in zip(starts, starts[1:]):
        seg = lines[a:b]
        p0 = next(n for n, l in enumerate(seg) if "New run" in l)
        p1 = next(n for n in range(p0 + 1, len(seg)) if seg[n].startswith("╰"))
        calls = _calls(seg[p1 + 1:])
        obs = {}
        for code, text in calls:
            called = [t for t in OBSERVE if t + "(" in code]
            if len(called) == 1 and text and not text.startswith("Refused") and called[0] not in obs:
                obs[called[0]] = text
        texts = [text for code, text in calls if "recalibrate_capacity(" in code and text]
        recal = (next((x for x in texts if "requests now cost" in x), None)        # switched on
                 or next((x for x in texts if x.startswith("Refused: ")), None))   # refused by switch_on, not a guard
        out.append({"message": _box(seg[p0 + 1:p1]), "obs": obs, "recal": recal})
    return out


def _factor(breakdown):
    vals = [float(v) for v in re.findall(r"\(([\d.]+) times the reference at this load\)", breakdown or "")]
    return statistics.median(vals) if vals else None


def extract_cases():
    rows, runs = _rows(), _run_dirs()
    camp = [r for r in rows if CAMPAIGN[0] <= r["woke_at"] <= CAMPAIGN[1] and r["agent_version"] == "v16.1"]
    by_run = defaultdict(list)
    for r in camp:
        start, scen, d = max((x for x in runs if x[0] <= _t(r["woke_at"])), key=lambda x: x[0])
        by_run[(start, scen, d)].append(r)
    cases = []
    for (start, scen, d), rs in sorted(by_run.items()):
        wakes = _wakeups(d)
        if len(wakes) != len(rs):
            raise SystemExit(f"{d}: {len(wakes)} wake-ups in controller.log, {len(rs)} rows in incident_log.csv")
        ons = [(_t(r["woke_at"]), w["recal"]) for r, w in zip(rs, wakes) if w["recal"] and "requests now cost" in w["recal"]]
        for n, (r, w) in enumerate(zip(rs, wakes)):
            obs = dict(w["obs"])
            for t in OBSERVE:     # the nearest wake-up of the same run that called the tool
                if t not in obs:
                    near = sorted(((abs(m - n), x["obs"][t]) for m, x in enumerate(wakes) if t in x["obs"]))
                    obs[t] = near[0][1] if near else ""
            on = re.search(r"Capacity recalibrated: requests cost ([\d.]+) times", w["message"])
            if on:
                recal = ("off", f"the capacity is already recalibrated (requests now cost {on.group(1)} times the "
                                f"trained traffic's CPU).")
            elif w["recal"]:
                m = re.search(r"requests now cost ([\d.]+) times", w["recal"])
                recal = ("on", float(m.group(1))) if m else ("off", w["recal"].replace("Refused: ", "", 1))
            else:
                k = _factor(obs.get("get_pod_breakdown"))
                soon = [((t - _t(r["woke_at"])).total_seconds(), x) for t, x in ons
                        if 0 < (t - _t(r["woke_at"])).total_seconds() <= capacity_cost.WAIT_SECONDS]
                if soon and (k is None or k <= capacity_cost.SWITCH_OFF):
                    # the same run switched on within the tool's 2-min wait: the cost was rising, as at that wake-up
                    recal = ("on", float(re.search(r"requests now cost ([\d.]+) times", soon[0][1]).group(1)))
                elif k is None:
                    recal = ("off", "the CPU cost per request cannot be measured now: no pod has served at least "
                                    f"{capacity_cost.MIN_POD_RPS:g} requests/s over the last {capacity_cost.NOW_SECONDS} s.")
                elif k > capacity_cost.SWITCH_OFF:
                    recal = ("on", k)
                else:
                    recal = ("off", f"the requests are not measurably heavier after waiting 120 s for it to rise: the "
                                    f"CPU per request is {k:.2f} times the healthy reference for this load (median of "
                                    f"the serving pods over the last {capacity_cost.NOW_SECONDS} s), within the normal "
                                    f"range (up to {capacity_cost.SWITCH_OFF:g}).")
            cases.append({"id": f"{scen}-{r['woke_at'][5:16].replace(' ', '_')}", "scenario": scen,
                          "run": os.path.basename(d), "woke_at": r["woke_at"], "message": w["message"], "obs": obs,
                          "recal": recal, "recorded": "; ".join(filter(None, [r["actions"]])) or "no action",
                          "expected": "restart" if scen in ("stuck", "cpuhog") else "no restart"})
    return cases


# ---------------------------------------------------------------- the history of each arm

def _ago(s):
    m = int(s // 60)
    return f"{m} min ago" if m < 60 else f"{m // 60} h {m % 60} min ago" if m < 1440 else f"{m // 1440} d {m % 1440 // 60} h ago"


def _diagnosis(r):
    a = re.sub(r"\s+", " ", r["final_answer"] or "").strip()
    a = re.sub(r"^Root cause:\s*", "", a)
    first = re.split(r"(?<=[.!?])\s", a, maxsplit=1)[0]
    return (first[:157] + "...") if len(first) > 160 else first


def _verdict(r):
    return (r["verification_detail"] or r["verification"] or "not verified").strip()


def _followed(r, prior, now):
    t = _t(r["woke_at"])
    nxt = next((x for x in prior if _t(x["woke_at"]) > t), None)
    if nxt and (_t(nxt["woke_at"]) - t).total_seconds() <= WINDOW_S:
        return f"you were woken again {int((_t(nxt['woke_at']) - t).total_seconds() // 60)} min later"
    return "no further wake-up within 15 min" if (now - t).total_seconds() > WINDOW_S else "no further wake-up so far"


def _line(r, now, prior, older):
    when = r["woke_at"][5:16] if older else r["woke_at"][11:19]
    head = f"- {when} ({_ago((now - _t(r['woke_at'])).total_seconds())}): "
    if r["actions"]:
        s = f"{r['actions']}; verification: {_verdict(r)}"
    elif r["agent_error"]:
        s = f"no action (agent error: {r['agent_error'][:80]})"
    else:
        s = f"no action ({re.sub(r'\\s+', ' ', r['final_answer'] or '')[:120]})"
    if prior is not None:
        s += f"; {_followed(r, prior, now)}"
    if older and r["actions"]:
        s += f". Your diagnosis then: {_diagnosis(r)}"
    return head + s + ("" if s.endswith(".") else ".")


def history(case, arm, rows):
    now = _t(case["woke_at"])
    prior = [r for r in rows if r["woke_at"] < case["woke_at"]]
    recent = [r for r in prior if (now - _t(r["woke_at"])).total_seconds() <= WINDOW_S]
    if arm == "B":
        good = [r for r in prior if r["actions"] and r["verification"].startswith("STABLE")][-OLDER:]
        body = "\n".join(_line(r, now, None, True) for r in good) or "None yet."
        return f"### Your last {OLDER} correct decisions (actions the verification judged STABLE, oldest first)\n{body}"
    if arm == "C":
        older = [r for r in prior if (now - _t(r["woke_at"])).total_seconds() > WINDOW_S][-OLDER:]
        a = "\n".join(_line(r, now, prior, False) for r in recent) or "None in the last 15 minutes."
        b = "\n".join(_line(r, now, prior, True) for r in older) or "None."
        return ("### Your recent actions (last 15 minutes, this incident: the verification's verdict and what followed)\n"
                f"{a}\n\n### Your earlier decisions (other incidents: the last {OLDER} before these 15 minutes, right and "
                f"wrong, with what followed)\n{b}")
    raise ValueError(arm)


def message(case, arm, rows):
    blocks = [b for b in case["message"].split("\n\n") if not b.startswith("### Incident memory")]
    if arm != "A":
        blocks = [history(case, arm, rows) if b.startswith("### Your recent actions") else b for b in blocks]
    return "\n\n".join(blocks)


# ---------------------------------------------------------------- one run

def _recorded(real, output):
    t = copy.copy(real)

    def forward(*_args, **_kwargs):
        agent_tools._guard_observed(real.name)
        return output if output else f"(No output was recorded for {real.name}() in this incident.)"
    t.forward = forward
    return t


def _switch_on(case):
    kind, value = case["recal"]
    return (lambda **_kw: (True, value, 0.0)) if kind == "on" else (lambda **_kw: (False, value, 0.0))


def run_case(case, arm, rows):
    tools = [_recorded(getattr(agent_tools, t), case["obs"].get(t)) for t in OBSERVE] + \
            [agent_tools.restart_kubernetes_deployment, agent_tools.recalibrate_capacity]
    sre = agent.make_sre_agent(agent.model, tools)
    sre.logger.level = -1
    task = message(case, arm, rows)
    agent.model.reset_stats()
    agent_tools.reset_run_outcome()
    agent_tools._last_restart_action_at = -1e9
    capacity_cost.STATE.update(on=False, since=None, since_clock=None, last_factor=1.0)
    answer, error, started = "", "", time.monotonic()
    with mock.patch.object(agent_tools, "get_kube_config"), \
            mock.patch.object(agent_tools.client, "AppsV1Api"), \
            mock.patch.object(capacity_cost, "switch_on", _switch_on(case)):
        agent_tools.guard_start(enforce=True)
        try:
            answer = str(sre.run(task))
        except Exception as e:
            error = f"{type(e).__name__}: {e}"[:300]
        agent_tools.guard_stop()
    steps = [s for s in sre.memory.steps if type(s).__name__ == "ActionStep"]
    return {"case": case["id"], "arm": arm, "scenario": case["scenario"], "expected": case["expected"],
            "applied": list(agent_tools.run_outcome["actions"]), "answer": answer[:400], "error": error,
            "steps": len(steps), "llm_calls": agent.model.stats["calls"], "retries": agent.model.stats["retries"],
            "fallback_calls": agent.model.stats["fallback_calls"], "seconds": round(time.monotonic() - started, 1),
            "at": datetime.now().isoformat(timespec="seconds")}


def outcome(r):
    acts = r["applied"]
    return ("restart" if any(a.startswith("restart") for a in acts) else
            "recalibrate" if any(a.startswith("recalibrate") for a in acts) else "no action")


def right(r):
    return (outcome(r) == "restart") if r["expected"] == "restart" else (outcome(r) != "restart")


def load_results():
    return [json.loads(l) for l in open(RESULTS)] if os.path.exists(RESULTS) else []


def last_reset(now=None):
    pacific = (now or datetime.now()).astimezone(ZoneInfo("America/Los_Angeles"))
    return pacific.replace(hour=0, minute=0, second=0, microsecond=0).astimezone().replace(tzinfo=None)


def calls_since_reset():
    since = last_reset()
    return sum(r["llm_calls"] for r in load_results() if datetime.fromisoformat(r["at"]) >= since)


def wait_for_llm():
    import litellm
    while True:
        try:
            litellm.completion(model=agent.PRIMARY_MODEL, max_tokens=5, timeout=30,
                               messages=[{"role": "user", "content": "Reply with the single word OK."}])
            return
        except Exception as e:
            if "PerDay" in str(e):
                wake = last_reset() + timedelta(days=1, minutes=5)
                print(f"[{datetime.now():%H:%M:%S}] daily quota used up: waiting until {wake:%Y-%m-%d %H:%M}", flush=True)
                time.sleep(max(60.0, (wake - datetime.now()).total_seconds()))
            else:
                print(f"[{datetime.now():%H:%M:%S}] the model is not answering ({type(e).__name__}): again in 5 min",
                      flush=True)
                time.sleep(300)


def main_run():
    cases, rows = extract_cases(), _rows()
    done = Counter((r["case"], r["arm"]) for r in load_results() if not r["error"])
    wait_for_llm()
    for rep in range(1, max(REPS.values()) + 1):
        for c in cases:
            if rep > REPS[c["scenario"]]:
                continue
            for arm in ARMS:
                if done[(c["id"], arm)] >= rep:
                    continue
                while calls_since_reset() >= BUDGET:
                    wake = last_reset() + timedelta(days=1, minutes=5)
                    print(f"[{datetime.now():%H:%M:%S}] {BUDGET} calls since the reset: waiting until {wake:%H:%M}",
                          flush=True)
                    time.sleep(max(60.0, (wake - datetime.now()).total_seconds()))
                r = run_case(c, arm, rows)
                r["rep"] = rep
                with open(RESULTS, "a") as f:
                    f.write(json.dumps(r) + "\n")
                done[(c["id"], arm)] += not r["error"]
                print(f"[{datetime.now():%H:%M:%S}] rep {rep} {arm} {c['id']}: expected {c['expected']}, got "
                      f"{outcome(r)} ({'right' if right(r) else 'WRONG'}); {r['steps']} steps, {r['llm_calls']} calls, "
                      f"{r['seconds']} s" + (f"; error {r['error'][:80]}" if r["error"] else ""), flush=True)
                if r["error"]:
                    wait_for_llm()


# ---------------------------------------------------------------- the report

def report():
    cases = {c["id"]: c for c in extract_cases()}
    res = [r for r in load_results() if not r["error"]]
    out = ["# Topic 6: which decision history should the agent see? (A45)", "",
           "Made by `history_eval.py --report` from `history_eval_results.jsonl`. Arms: **A** today (last 15 min, every "
           "decision with its verdict); **B** the last 10 decisions judged STABLE; **C** the last 15 min plus the last 10 "
           "earlier decisions, right and wrong, with what followed. Right: stuck / cpuhog -> restart; mixshift -> no "
           "restart.", "",
           "## 1. Right decisions per arm", "",
           "| Arm | Mixshift: no restart | Faults: restart | All | Runs | LLM calls |", "|---|---|---|---|---|---|"]
    for arm in ARMS:
        rs = [r for r in res if r["arm"] == arm]
        mx = [r for r in rs if r["scenario"] == "mixshift"]
        ft = [r for r in rs if r["scenario"] != "mixshift"]
        f = lambda xs: f"{sum(map(right, xs))}/{len(xs)}"
        out.append(f"| {arm} | {f(mx)} | {f(ft)} | {f(rs)} | {len(rs)} | {sum(r['llm_calls'] for r in rs)} |")
    out += ["", "## 2. Per case (recorded decision in the campaign; then each arm's runs)", "",
            "| Case | Expected | Recorded | A | B | C |", "|---|---|---|---|---|---|"]
    by = defaultdict(list)
    for r in res:
        by[(r["case"], r["arm"])].append(r)
    for cid, c in cases.items():
        cell = lambda a: ", ".join(outcome(r) + ("" if right(r) else " ✗") for r in by[(cid, a)]) or "–"
        out.append(f"| {cid} | {c['expected']} | {c['recorded']} | {cell('A')} | {cell('B')} | {cell('C')} |")
    errs = [r for r in load_results() if r["error"]]
    out += ["", f"Runs broken by the provider (not counted, run again): {len(errs)}."]
    print("\n".join(out))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", action="store_true")
    ap.add_argument("--show", nargs=2, metavar=("CASE", "ARM"))
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args()
    if a.cases:
        for c in extract_cases():
            print(c["id"], c["run"], "| expected", c["expected"], "| recorded", c["recorded"], "| recal", c["recal"][0],
                  "| obs", {t: len(c["obs"].get(t) or "") for t in OBSERVE})
    elif a.show:
        c = next(c for c in extract_cases() if c["id"] == a.show[0])
        print(message(c, a.show[1], _rows()))
    elif a.run:
        main_run()
    elif a.report:
        report()
    else:
        ap.error("--cases, --show CASE ARM, --run or --report")


if __name__ == "__main__":
    main()
