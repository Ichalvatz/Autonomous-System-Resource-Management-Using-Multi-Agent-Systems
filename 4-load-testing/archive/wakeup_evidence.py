#!/usr/bin/env python3
"""A51.3 (2026-12-21): what each recorded wake-up of wakeup_eval.py showed: the ingress p95 and errors, the worst pod against
the healthy reference of get_pod_breakdown, and whether an NFR was broken at the wake-up. No LLM call, no cluster.
Usage (repo root): .venv/bin/python3 4-load-testing/archive/wakeup_evidence.py > 4-load-testing/archive/wakeup_evidence.md"""
import contextlib
import io
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
with contextlib.redirect_stdout(io.StringIO()):
    import wakeup_eval
    CASES = wakeup_eval.extract_cases()

KIND = {"pods": "needs pods", "fault": "fault", "fault2": "fault", "normal": "normal", "normal2": "normal"}


def worst(pattern, text):
    v = [float(x) for x in re.findall(pattern, text)]
    return max(v) if v else float("nan")


print("# The evidence in every recorded wake-up (A51.3)\n\nMade by `archive/wakeup_evidence.py`. The NFR is broken when the "
      "ingress p95 is over 0.35 s or the errors over 1%.\n\n"
      "| Case | Kind | Pods | p95 (s) | Errors | NFR broken | CPU per request, x reference | Pod p95 (s) | Loop lag (s) | "
      "Throttled | 5xx/s | Live |\n|---|---|---|---|---|---|---|---|---|---|---|---|")
total, broken = {}, {}
for c in CASES:
    pods = c["obs"].get("get_pod_breakdown", "")
    pods = pods[pods.find("\n"):]
    p95 = float(re.search(r"p95 latency: ([\d.]+)", c["message"]).group(1))
    err = float(re.search(r"Errors: ([\d.]+)", c["message"]).group(1))
    kind, bad = KIND[c["kind"]], p95 > 0.35 or err > 1
    total[kind] = total.get(kind, 0) + 1
    broken[kind] = broken.get(kind, 0) + bad
    print(f"| {c['id']} | {kind} | {c['replicas']} | {p95:.2f} | {err:.1f}% | {'yes' if bad else 'no'} | "
          f"{worst(r'([0-9.]+) times the reference', pods):.2f} | {worst(r'[|] p95 ([0-9.]+) s', pods):.2f} | "
          f"{worst(r'lag p99 ([0-9.]+) s', pods):.2f} | {worst(r'throttled ([0-9.]+)%', pods):.0f}% | "
          f"{worst(r'5xx ([0-9.]+)/s', pods):.1f} | {c['recorded']} |")
print("\n" + "; ".join(f"{k}: the NFR was broken in {broken[k]} of {total[k]}" for k in total) + ".")
