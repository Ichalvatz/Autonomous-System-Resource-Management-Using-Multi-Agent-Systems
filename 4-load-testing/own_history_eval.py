#!/usr/bin/env python3
"""
A51.4 (design_decisions.md, 2026-12-21): does "Your recent actions" make the agent change a move that failed? The three
wake-ups of v17 that came right after an UNSTABLE action, each replayed with the real LLM with its history as recorded and
with an empty history ("None in the last 15 minutes."); nothing else differs. The rule was written before any call.

The replay is wakeup_eval.py's (recorded tool outputs, real action tools on a mocked cluster), arm v17, with v17's own code.
The two arms of a repetition run one after the other, so a change of model (a rate limit of the primary sends the call to
the fallback) meets both. fallback_calls says which runs it touched.

Usage (repo root):
  .venv/bin/python3 4-load-testing/own_history_eval.py --show            # the two histories of each case (no LLM)
  .venv/bin/python3 4-load-testing/own_history_eval.py --run             # the runs still missing (resumable; needs the key)
  .venv/bin/python3 4-load-testing/own_history_eval.py --report > 4-load-testing/own_history_eval.md
"""
import argparse
import json
import math
import os
import re
import time
from collections import Counter
from datetime import datetime

import wakeup_eval as w

RESULTS = os.path.join(w.LT, "own_history_results.jsonl")
FALLBACK = "gemini/gemini-3.5-flash-lite"
ARMS = ("with history", "without history")
REPS = 4
FAILED = {"slownode-17_14:48": ("hold 4", lambda r: any(a.startswith("hold 4") for a in r["applied"])),
          "mixshift20-18_22:52": ("restart", lambda r: r["outcome"] == "restart"),
          "mixshift20-18_23:01": ("scale 2->4, undone by the model", lambda r: r["outcome"] == "scale undone")}
HISTORY = re.compile(r"(### Your recent actions[^\n]*\n)(.*?)(\n\nClassify this incident)", re.S)


def cases():
    found = {c["id"]: c for c in w.extract_cases()}
    return [found[i] for i in FAILED]


def with_arm(case, arm):
    if len(HISTORY.findall(case["message"])) != 1:
        raise SystemExit(f"{case['id']}: no single history section")
    if arm == "with history":
        return case
    return {**case, "message": HISTORY.sub(r"\1None in the last 15 minutes.\3", case["message"])}


def load():
    return [json.loads(l) for l in open(RESULTS)] if os.path.exists(RESULTS) else []


def run():
    w.agent.FALLBACK_MODEL = FALLBACK
    done, failed = Counter((r["case"], r["arm"]) for r in load() if not r["error"]), 0
    for rep in range(1, REPS + 1):
        for c in cases():
            for arm in ARMS:
                if done[(c["id"], arm)] >= rep:
                    continue
                began = time.monotonic()
                r = {**w.run_case(with_arm(c, arm), "v17"), "arm": arm, "rep": rep}
                r["same_move"] = bool(FAILED[c["id"]][1](r))
                with open(RESULTS, "a") as f:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
                done[(c["id"], arm)] += not r["error"]
                print(f"[{datetime.now():%H:%M:%S}] rep {rep} {c['id']} {arm}: {r['outcome']} {r['applied']} "
                      f"({'right' if r['right'] else 'WRONG'}); {r['llm_calls']} calls, {r['retries']} retries, "
                      f"{r['fallback_calls']} fallback, {r['seconds']} s" + (f"; error {r['error'][:120]}" if r["error"] else ""),
                      flush=True)
                failed = failed + 1 if r["error"] else 0
                if failed >= 3:
                    raise SystemExit("3 runs in a row failed: stopping (the runs done are kept)")
                time.sleep(max(0, r["llm_calls"] * w.SECONDS_PER_CALL - (time.monotonic() - began)))


def fisher(a, n, b, m):
    """One-sided: the chance of at least a right of n with history, given a + b right in all."""
    k = a + b
    return sum(math.comb(n, i) * math.comb(m, k - i) for i in range(a, min(n, k) + 1) if 0 <= k - i <= m) / math.comb(n + m, k)


def report():
    rs = [r for r in load() if not r["error"]]
    of = lambda arm, case=None: [r for r in rs if r["arm"] == arm and case in (None, r["case"])]
    right = lambda x: f"{sum(r['right'] for r in x)}/{len(x)}"
    print("# A51.4: the wake-ups after a failed action, with and without the agent's own history\n\n"
          "Made by `own_history_eval.py --report` from `own_history_results.jsonl`. The rule is in `design_decisions.md` "
          "A51.4.\n\n| Case | What had failed | Right, with history | Right, without | The failed move again, with | without |\n"
          "|---|---|---|---|---|---|")
    for c, (move, _) in FAILED.items():
        a, b = of(ARMS[0], c), of(ARMS[1], c)
        print(f"| {c} | {move} | {right(a)} | {right(b)} | {sum(r['same_move'] for r in a)} | {sum(r['same_move'] for r in b)} |")
    a, b = of(ARMS[0]), of(ARMS[1])
    print(f"| **All** | | **{right(a)}** | **{right(b)}** | {sum(r['same_move'] for r in a)} | {sum(r['same_move'] for r in b)} |")
    if a and b:
        print(f"\nFisher's exact test, one-sided (more right with history): p = "
              f"{fisher(sum(r['right'] for r in a), len(a), sum(r['right'] for r in b), len(b)):.3f}.")
    p = [r for r in rs if not r["fallback_calls"]]
    print(f"\nRuns with the primary model alone: {len(p)} of {len(rs)} (right {right([r for r in p if r['arm'] == ARMS[0]])} with, "
          f"{right([r for r in p if r['arm'] == ARMS[1]])} without). {sum(r['llm_calls'] for r in rs)} LLM calls. "
          f"Runs broken by the provider, run again: {len(load()) - len(rs)}.\n\n## Every run\n\n"
          "| Case | Arm | Decisions, repetitions 1-4 |\n|---|---|---|")
    for c in FAILED:
        for arm in ARMS:
            print(f"| {c} | {arm} | " + ", ".join((", ".join(r["applied"]) or "no action") + ("" if r["right"] else " ✗")
                                                    for r in of(arm, c)) + " |")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    for flag in ("--show", "--run", "--report"):
        ap.add_argument(flag, action="store_true")
    args = ap.parse_args()
    if args.show:
        for c in cases():
            for arm in ARMS:
                print(f"=== {c['id']} | {arm}\n" + HISTORY.search(with_arm(c, arm)["message"]).group(0) + "\n")
    elif args.run:
        run()
    elif args.report:
        report()
    else:
        ap.print_help()
