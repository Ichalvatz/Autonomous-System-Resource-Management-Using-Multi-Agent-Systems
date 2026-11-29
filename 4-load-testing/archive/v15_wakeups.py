#!/usr/bin/env python3
"""
Every recorded wake-up of agent v15 (the round of 23/11, the campaign of 26-27/11 with its invalid runs), read from
each run's controller.log, for the offline studies of A38 (rule_first_replay.py, prompt_first_step.py).

Per wake-up: the run, the scenario, the incident message as the agent got it (the "New run" box, unwrapped), the
computed facts parsed from it (minimum pod count, current, ready), and what happened: the actions applied, the
verification's verdict, and the incident_log.csv row (LLM calls, agent seconds, memory hit, final answer).
"""
import csv
import glob
import os
import re
from pathlib import Path

LT = Path(__file__).resolve().parent.parent
ROOT = LT.parent
RUNS_FROM, RUNS_TO = "20261123_0000", "20261127_0600"


def _scenario(run):
    return "stuck" if "_stuck_" in run else "cpuhog" if "_cpuhog_" in run else "normal"


def unwrap(box_lines):
    """The box's lines -> the message: a line that starts a new item (#, -, a blank line) starts a new line; any other
    line continues the one before (rich wrapped it)."""
    out = []
    for line in box_lines:
        text = line.strip().strip("│").rstrip()
        text = text[1:] if text.startswith(" ") else text
        starts = (not text) or text.startswith(("#", "- ", "None in", "No ", "Incident memory", "Classify",
                                                "The health monitor", "Load:"))
        if out and not starts and out[-1] and not out[-1].startswith("#"):
            out[-1] = out[-1] + " " + text.strip()
        else:
            out.append(text.rstrip())
    while out and not out[0]:
        out.pop(0)
    while out and not out[-1]:
        out.pop()
    return "\n".join(out)


def _boxes(log):
    lines = open(log, errors="ignore").read().splitlines()
    i = 0
    while i < len(lines):
        if "New run" in lines[i] and lines[i].lstrip().startswith("╭"):
            j = i + 1
            while j < len(lines) and not lines[j].lstrip().startswith("╰"):
                j += 1
            yield i, j, unwrap(lines[i + 1:j])
            i = j
        i += 1


def _after(lines, start, end):
    """What the agent run starting at line `start` did, up to the next run."""
    actions, verdict = [], ""
    for line in lines[start:end]:
        m = re.search(r"Actions (\[.*?\]) (applied|verified STABLE|not confirmed \(verification: (\w+)\))", line)
        if m:
            actions = eval(m.group(1))
            if m.group(2) == "verified STABLE":
                verdict = "STABLE"
            elif m.group(3):
                verdict = m.group(3)
    return actions, verdict


def wakeups():
    log_rows = list(csv.DictReader(open(ROOT / "3-ai-agent" / "incident_log.csv")))
    for d in sorted(glob.glob(str(LT / "eval_*llm_*"))):
        run = os.path.basename(d)
        stamp = run.rsplit("_", 2)[-2] + "_" + run.rsplit("_", 1)[-1]
        if not (RUNS_FROM <= stamp <= RUNS_TO):
            continue
        log = Path(d) / "controller.log"
        if not log.exists():
            continue
        lines = open(log, errors="ignore").read().splitlines()
        boxes = list(_boxes(log))
        day = f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}"
        for k, (i, j, text) in enumerate(boxes):
            end = boxes[k + 1][0] if k + 1 < len(boxes) else len(lines)
            actions, verdict = _after(lines, j, end)
            at = re.search(r"## Incident at (\d\d:\d\d:\d\d)", text)
            m = re.search(r"Minimum pod count[^:]*: (\d+)[^.]*\. Current: (\d+)\.", text)
            ready = re.search(r"Pods ready: (\d+|unknown) of (\d+)", text)
            trend = re.search(r"trend over the last minute: ([^\n]*?)\.\n", text + "\n")
            row = None
            if at:
                # the incident_log row: same day (or the next, after midnight), woke within 15 s of the reading
                hh = at.group(1)
                for r in log_rows:
                    t = r["woke_at"][11:19]
                    if r["woke_at"][:10] >= day and abs(_sec(t) - _sec(hh)) <= 15 and r["woke_at"][:10] <= _next(day):
                        row = r
                        break
            yield {"run": run, "scenario": _scenario(run), "invalid": (Path(d) / "INVALID.txt").exists(),
                   "at": at.group(1) if at else "", "text": text,
                   "minimum": int(m.group(1)) if m else None, "current": int(m.group(2)) if m else None,
                   "ready": None if not ready or ready.group(1) == "unknown" else int(ready.group(1)),
                   "trend": trend.group(1) if trend else "",
                   "p95": float(re.search(r"p95 latency: ([\d.]+) s", text).group(1)),
                   "errors": float(re.search(r"Errors: ([\d.]+)%", text).group(1)) / 100,
                   # a re-wake: the verification of the action before said UNSTABLE (shown in "Your recent actions")
                   "rewake": "UNSTABLE" in text.split("### Your recent actions")[1].split("###")[0],
                   "actions": actions, "verdict": verdict, "log": row}


def _sec(hms):
    h, m, s = (int(x) for x in hms.split(":"))
    return h * 3600 + m * 60 + s


def _next(day):
    import datetime as dt
    return (dt.date.fromisoformat(day) + dt.timedelta(days=1)).isoformat()


if __name__ == "__main__":
    for w in wakeups():
        print(w["run"], w["at"], w["scenario"], "INVALID" if w["invalid"] else "", "min", w["minimum"], "cur",
              w["current"], "ready", w["ready"], w["p95"], w["actions"], w["verdict"], "rewake" if w["rewake"] else "",
              (w["log"] or {}).get("llm_calls"), (w["log"] or {}).get("agent_seconds"))
