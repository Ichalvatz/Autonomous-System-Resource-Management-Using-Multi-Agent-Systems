#!/usr/bin/env python3
"""
A38, 4.3: a deterministic rule before the LLM, replayed on every recorded wake-up of agent v15 (v15_wakeups.py).

The rule is the prompt's step 2A done by code: when the computed facts say capacity (the minimum pod count differs from
the current one and every pod is ready; for a scale-down also the objectives met: p95 < 0.35 s and errors < 1%), scale to
the minimum within the guard (+-2 per call), with no LLM. Anything else, and a re-wake after an UNSTABLE verdict, goes to
the LLM as today.

Per wake-up: would the rule fire, would it do what the LLM did, and what the LLM cost there (calls, seconds).

  python3 4-load-testing/archive/rule_first_replay.py   -> archive/rule_first_replay.md
"""
from pathlib import Path

from v15_wakeups import wakeups

OUT = Path(__file__).with_suffix(".md")
NFR_P95, NFR_ERR, GUARD = 0.35, 0.01, 2


def rule(w, rewake):
    if rewake or w["minimum"] is None or w["ready"] != w["current"] or w["minimum"] == w["current"]:
        return None
    if w["minimum"] < w["current"] and not (w["p95"] < NFR_P95 and w["errors"] < NFR_ERR):
        return None
    step = max(-GUARD, min(GUARD, w["minimum"] - w["current"]))
    return f"scale {w['current']}->{w['current'] + step}"


def main():
    rows, prev = [], {}
    for w in wakeups():
        rewake = prev.get(w["run"]) == "UNSTABLE"
        prev[w["run"]] = w["verdict"]
        r = rule(w, rewake)
        llm = "; ".join(w["actions"]) or "no action"
        log = w["log"] or {}
        rows.append({**w, "rewake": rewake, "rule": r, "llm": llm, "same": r == llm if r else None,
                     "calls": int(log.get("llm_calls") or 0), "secs": float(log.get("agent_seconds") or 0)})
    lines = ["# A deterministic rule before the LLM, replayed on agent v15's wake-ups (A38, 4.3)", "",
             "The rule = the prompt's step 2A by code: minimum ≠ current and every pod ready (a scale-down also needs "
             "p95 < 0.35 s and errors < 1%) → scale to the minimum (±2), no LLM; anything else and a re-wake after "
             "UNSTABLE → the LLM.", ""]
    for title, sel in (("Valid runs (the round of 23/11 and the campaign of 26–27/11)", lambda r: not r["invalid"]),
                       ("The 4 invalid runs (battery; 18:42 also a host slowdown)", lambda r: r["invalid"])):
        part = [r for r in rows if sel(r)]
        fired = [r for r in part if r["rule"]]
        same = [r for r in fired if r["same"]]
        lines += [f"## {title}", "",
                  f"- Wake-ups: {len(part)}; the rule fires at **{len(fired)}**, the same action as the LLM at "
                  f"**{len(same)}/{len(fired)}**.",
                  f"- LLM calls: {sum(r['calls'] for r in part)} in all; the rule would save "
                  f"**{sum(r['calls'] for r in fired)}** ({100 * sum(r['calls'] for r in fired) / max(1, sum(r['calls'] for r in part)):.0f}%), "
                  f"and {sum(r['secs'] for r in fired):.0f} s of agent time (median "
                  f"{sorted(r['secs'] for r in fired)[len(fired) // 2] if fired else 0:.1f} s per wake-up, max "
                  f"{max((r['secs'] for r in fired), default=0):.1f} s).",
                  f"- To the LLM: {len(part) - len(fired)} wake-ups: "
                  + ", ".join(f"{k} {v}" for k, v in sorted(_count(r for r in part if not r['rule']).items())) + ".", "",
                  "| Run | At | Scenario | Pods (ready) | Minimum | p95 | LLM did | Verdict | Rule | Calls | Agent s |",
                  "|---|---|---|---|---|---|---|---|---|---|---|"]
        for r in part:
            lines.append(f"| {r['run'].replace('eval_', '')} | {r['at']} | {r['scenario']} | {r['current']} ({r['ready']}) | "
                         f"{r['minimum']} | {r['p95']:.2f} | {r['llm']} | {r['verdict'] or '-'} | "
                         f"{(r['rule'] + (' ✓' if r['same'] else ' ✗')) if r['rule'] else ('LLM (re-wake)' if r['rewake'] else 'LLM')} | "
                         f"{r['calls']} | {r['secs']:.1f} |")
        lines.append("")
    OUT.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


def _count(rows):
    out = {}
    for r in rows:
        key = ("fault " + r["scenario"]) if r["scenario"] != "normal" else ("re-wake" if r["rewake"] else
                                                                           "minimum = current" if r["minimum"] == r["current"]
                                                                           else "scale-down with objectives broken")
        out[key] = out.get(key, 0) + 1
    return out


if __name__ == "__main__":
    main()
