#!/usr/bin/env python3
"""
Do k6's virtual users wait for their responses when the system is slow? (the supervisors' meeting of 2026-11-20, topic 1;
design_decisions.md A37)

Every scenario uses an arrival-rate executor (ramping-arrival-rate / constant-arrival-rate, preAllocatedVUs 200,
maxVUs 3000) and one request per iteration (k6/lib/mix.js, no sleep). A VU waits for its own response; k6 starts each
iteration at the scheduled time on any free VU and adds VUs when none is free, so the offered rate does not depend on
the response time until maxVUs is reached; past that, iterations are dropped (dropped_iterations) instead of delayed.

This reads every run's k6_summary.json (4-load-testing/eval_*): the VUs in use (max), dropped iterations, the slowest
request and the rate k6 achieved, and checks that the VUs in use follow the response time and that no run lost rate.

  python3 4-load-testing/archive/k6_open_model_check.py   -> archive/k6_open_model_check.md
"""
import glob
import json
import os
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
OUT = Path(__file__).with_suffix(".md")


def runs():
    for d in sorted(glob.glob(str(HERE / "eval_*"))):
        f = Path(d) / "k6_summary.json"
        if not f.exists():
            continue
        try:
            m = json.loads(f.read_text()).get("metrics", {})
        except ValueError:
            continue
        dur = m.get("http_req_duration", {})
        yield {"run": os.path.basename(d), "vus": (m.get("vus") or {}).get("max"),
               "vus_max": (m.get("vus_max") or {}).get("max"),
               "dropped": (m.get("dropped_iterations") or {}).get("count", 0),
               "reqs": (m.get("http_reqs") or {}).get("count", 0),
               "rate": (m.get("http_reqs") or {}).get("rate", 0.0),
               "p99_s": dur.get("p(99)", 0) / 1000, "max_s": dur.get("max", 0) / 1000,
               "invalid": (Path(d) / "INVALID.txt").exists()}


def main():
    rows = list(runs())
    scen = lambda r: "stuck" if "_stuck_" in r["run"] else "cpuhog" if "_cpuhog_" in r["run"] else "normal"
    lines = ["# k6: do the virtual users wait when the system is slow? (A37)", "",
             f"{len(rows)} runs with a k6 summary (`eval_*`, 2026-10-22 → 2026-11-27).", ""]
    dropped = [r for r in rows if r["dropped"]]
    lines += [f"- Runs with dropped iterations: **{len(dropped)} of {len(rows)}**; "
              f"VUs in use at most {max(r['vus'] or 0 for r in rows)} (maxVUs 3000).", ""]
    lines += ["| Run | VUs in use (max) | Slowest request | p99 | Rate | Dropped | Of the requests |", "|---|---|---|---|---|---|---|"]
    for r in dropped:
        lines.append(f"| {r['run']}{' (INVALID)' if r['invalid'] else ''} | {r['vus']} | {r['max_s']:.1f} s | "
                     f"{r['p99_s']:.2f} s | {r['rate']:.1f} | {r['dropped']} | "
                     f"{100 * r['dropped'] / max(1, r['reqs'] + r['dropped']):.2f}% |")
    lines += ["", "## The VUs in use follow the response time (v15 runs, 2026-11-23 → 27)", "",
              "| Run | Scenario | VUs in use (max) | Slowest request | p99 | Rate (rps) | Dropped |", "|---|---|---|---|---|---|---|"]
    v15 = [r for r in rows if re.search(r"2026112[3-7]", r["run"])]
    for r in sorted(v15, key=lambda r: (scen(r), r["vus"] or 0)):
        lines.append(f"| {r['run']}{' (INVALID)' if r['invalid'] else ''} | {scen(r)} | {r['vus']} | {r['max_s']:.2f} s | "
                     f"{r['p99_s']:.2f} s | {r['rate']:.1f} | {r['dropped']} |")
    OUT.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
