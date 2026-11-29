#!/usr/bin/env python3
"""
A38, 5, offline after the live memory runs: does the memory section change the agent's FIRST decision, on the same
state, beyond the LLM's own variation?

One recorded wake-up (a run dir and the wake-up's time, default: the first one after the fault), its incident message
sent N times as recorded (with the memory the live run showed) and N times with "Incident memory disabled for this
run.", with v15's system prompt and the agent's own model; the first reply's first tool call is counted. 2 x N LLM calls.
If the live run showed its closest incident as "No similar past incident ... For reference only" (2026-11-27 21:29: the
episode of the run before, at distance 1.2 > 0.37), a third arm "as similar" (N more calls): the same entry under the
header the agent gets for a similar incident, with the limit at that distance, i.e. an episode memory whose threshold
admits the same fault from another run.

  .venv/bin/python3 4-load-testing/archive/memory_first_step.py <eval dir> [--at HH:MM:SS] [--n 5]
      -> archive/memory_first_step_<run>.md / .json
"""
import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import prompt_first_step as pfs  # noqa: E402
from v15_wakeups import _boxes, _after  # noqa: E402

W = r"\s+"
NO_SIMILAR = re.compile(W.join(r"No similar past incident: the closest verified one \(distance ([\d.]+); similar means up to [\d.]+\) is a different situation, so its action does not carry over to this one; decide from the current reading\. For reference only:".split(" ")))


def as_similar(text, resolved):
    """The recorded message with its 'not similar' memory section in the form of a similar one (agent_tools.format_memory)."""
    m = NO_SIMILAR.search(text)
    if not m:
        return None
    head = (f"1 of the {resolved} verified past incidents is close to this state (distance up to {float(m.group(1)):.2f} "
            "in the health model's space; 0 = the same state). Most similar first:")
    text = text[:m.start()] + head + text[m.end():]
    i = text.index("\n\nClassify")
    return text[:i].rstrip() + "\nThese are hints: check them against the current reading." + text[i:]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_dir")
    ap.add_argument("--at")
    ap.add_argument("--n", type=int, default=5)
    ap.add_argument("--report", action="store_true", help="rebuild the .md from the saved .json (no LLM call)")
    a = ap.parse_args()
    run = Path(a.run_dir)
    lines = open(run / "controller.log", errors="ignore").read().splitlines()
    boxes = list(_boxes(run / "controller.log"))
    fault = (run / "fault_at.txt").read_text().strip()[11:19] if (run / "fault_at.txt").exists() else "00:00:00"
    pick = None
    for n, (i, j, text) in enumerate(boxes):
        at = re.search(r"## Incident at (\d\d:\d\d:\d\d)", text).group(1)
        if (a.at and at == a.at) or (not a.at and at >= fault):
            end = boxes[n + 1][0] if n + 1 < len(boxes) else len(lines)  # this agent run only, up to the next one
            pick = (at, text, _after(lines, j, end)[0])
            break
    if not pick:
        sys.exit("no such wake-up")
    at, text, live_actions = pick
    out = HERE / f"memory_first_step_{run.name}"
    if a.report:
        saved = json.loads(out.with_suffix(".json").read_text())
        saved["live_first_actions"] = live_actions
        out.with_suffix(".json").write_text(json.dumps(saved, indent=1))
        return write_md(out, run.name, at, live_actions, saved["memory"], saved["results"])
    after = "\n".join(lines[[j for i, j, t in boxes if t == text][0]:])
    resolved = int((re.search(r"of the (\d+) verified past incidents", after) or re.search(r"(\d+)", "0")).group(1))
    similar = as_similar(text, resolved)
    arms = {"as recorded": text, "memory disabled": pfs.incident_for(text, "v15")}
    if similar:
        arms["as similar"] = similar
    prompts, model = pfs.system_prompts()
    results = []
    for variant, msg in arms.items():
        for k in range(a.n):
            reply = model.generate([{"role": "system", "content": [{"type": "text", "text": prompts["v15"]}]},
                                    {"role": "user", "content": [{"type": "text", "text": "New task:\n" + msg}]}]).content or ""
            kind, n = pfs.first_call(reply)
            results.append({"variant": variant, "k": k, "first": kind, "replicas": n, "reply": reply[:1200]})
            print(variant, k, kind, n or "", flush=True)
    memory = text.split("### Incident memory (similar verified past incidents)\n", 1)[1].split("\n\nClassify")[0]
    out.with_suffix(".json").write_text(json.dumps({"run": run.name, "at": at, "live_first_actions": live_actions,
                                                    "memory": memory, "as_similar": similar, "results": results},
                                                   indent=1))
    write_md(out, run.name, at, live_actions, memory, results)


def write_md(out, name, at, live_actions, memory, results):
    label = lambda r: f"scale {r['replicas']}" if r["first"] == "scale" else r["first"]
    kinds = sorted({label(r) for r in results})
    arms = list(dict.fromkeys(r["variant"] for r in results))
    count = lambda v: [sum(1 for r in results if r["variant"] == v and label(r) == k) for k in kinds]
    md = [f"# Memory and the first decision: {name}, wake-up at {at} (A38, 5)", "",
          f"Live, this wake-up did: {live_actions or 'no action'}.", "", "The memory section it saw:", "", "```",
          memory, "```", "", "| Memory section | " + " | ".join(kinds) + " |", "|---|" + "---|" * len(kinds)]
    for v in arms:
        md.append(f"| {v} | " + " | ".join(str(x) for x in count(v)) + " |")
    out.with_suffix(".md").write_text("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
