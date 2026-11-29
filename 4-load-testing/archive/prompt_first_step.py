#!/usr/bin/env python3
"""
A38, 4.4 and 4.5, offline with the real LLM: what the prompt says about the pod counts, and the freedom of the scale.

The recorded incident messages of agent v15 (v15_wakeups.py, valid runs), sent with each variant's system prompt
(3-ai-agent/variants.py) to the agent's own model (gemini-3.1-flash-lite, agent.RetryingLiteLLMModel), and the FIRST
reply only: which tool its code calls first (scale to N, an observation tool, restart, final answer). One LLM call per
case and variant, no tool runs, nothing touches the cluster.

Variants: v15 (the control), no-minimum, no-table, examples, free; all with the memory section replaced by "Incident
memory disabled for this run." so that only the prompt differs; plus no-table+memory, the recorded memory section kept
(memory as examples). The facts lose the minimum pod count line in no-minimum / no-table / examples / no-table+memory.

Right first decision:
  capacity cases (the recorded action was a scale, verified STABLE): a scale to that count (free: any count whose band
  holds the load counts as healthy; more pods = cost, fewer = UNSTABLE);
  the others (no action in a slowdown, the faults): an observation tool first (step 2B).

  .venv/bin/python3 4-load-testing/archive/prompt_first_step.py --cases      # list the cases, count the calls (no LLM)
  .venv/bin/python3 4-load-testing/archive/prompt_first_step.py --run [--repeat N]   # LLM calls; resumes
  .venv/bin/python3 4-load-testing/archive/prompt_first_step.py --report     # -> prompt_first_step.md
"""
import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT / "3-ai-agent"))
OUT_JSON = HERE / "prompt_first_step.json"
OUT_MD = HERE / "prompt_first_step.md"
VARIANTS = ["v15", "no-minimum", "no-table", "examples", "free", "no-table+memory"]
NO_MEMORY = "Incident memory disabled for this run."


def cases():
    from v15_wakeups import wakeups
    picked, per_step = [], {}
    for w in wakeups():
        if w["invalid"]:
            continue
        if w["scenario"] == "normal" and w["actions"] and w["actions"][0].startswith("scale") and w["verdict"] == "STABLE":
            key = w["actions"][0]
            if len(per_step.setdefault(key, [])) < 2 and all(c["run"] != w["run"] for c in per_step[key]):
                per_step[key].append(w)
                picked.append({**w, "kind": "capacity", "right": int(key.split("->")[1])})
        elif w["scenario"] == "normal" and not w["actions"]:
            picked.append({**w, "kind": "no action (slowdown)", "right": "observe"})
        elif w["scenario"] in ("stuck", "cpuhog") and not any(c["scenario"] == w["scenario"] for c in picked):
            picked.append({**w, "kind": f"fault {w['scenario']}", "right": "observe"})
    return picked


def incident_for(text, variant):
    if variant in ("no-minimum", "no-table", "examples", "no-table+memory"):
        text = re.sub(r"^- Minimum pod count[^\n]*\n", "", text, flags=re.M)
    if variant != "no-table+memory":
        head, rest = text.split("### Incident memory (similar verified past incidents)\n", 1)
        last = rest[rest.index("Classify this incident"):]
        text = f"{head}### Incident memory (similar verified past incidents)\n{NO_MEMORY}\n\n{last}"
    return text


def system_prompts():
    os.environ.setdefault("GEMINI_API_KEY", "")
    import agent
    import variants
    from smolagents import CodeAgent
    out = {}
    base = agent.SYSTEM_PROMPT
    table = agent._capacity_table()
    doc = agent.scale_kubernetes_deployment.description
    arg = agent.scale_kubernetes_deployment.inputs["replicas"]["description"]
    for v in VARIANTS:
        variants.PROMPT = v.split("+")[0]
        templates = dict(agent.PROMPT_TEMPLATES, system_prompt=variants.system_prompt(base, table))
        agent.scale_kubernetes_deployment.description = variants.scale_description(doc) if v == "free" else doc
        agent.scale_kubernetes_deployment.inputs["replicas"]["description"] = variants.scale_description(arg) \
            if v == "free" else arg
        a = CodeAgent(tools=list(agent.SRE_TOOLS), model=agent.model, prompt_templates=templates,
                      code_block_tags="markdown", add_base_tools=False, max_steps=10)
        out[v] = a.initialize_system_prompt()
    agent.scale_kubernetes_deployment.description = doc
    agent.scale_kubernetes_deployment.inputs["replicas"]["description"] = arg
    variants.PROMPT = "v15"
    return out, agent.model


def first_call(reply):
    code = re.search(r"```(?:python|py)?\s*\n(.*?)```", reply, re.S)
    code = code.group(1) if code else reply
    m = re.search(r"(scale_kubernetes_deployment|get_pod_breakdown|get_kubernetes_logs|restart_kubernetes_deployment|"
                  r"final_answer)\s*\(([^)]*)\)", code)
    if not m:
        return "unparsed", None
    if m.group(1) == "scale_kubernetes_deployment":
        n = re.search(r"(\d+)", m.group(2))
        return "scale", int(n.group(1)) if n else None
    return {"get_pod_breakdown": "observe", "get_kubernetes_logs": "observe",
            "restart_kubernetes_deployment": "restart", "final_answer": "final"}[m.group(1)], None


def run(repeat):
    prompts, model = system_prompts()
    done = json.loads(OUT_JSON.read_text()) if OUT_JSON.exists() else []
    seen = {(d["run"], d["at"], d["variant"], d["rep"]) for d in done}
    for rep in range(repeat):
        for c in cases():
            for v in VARIANTS:
                if (c["run"], c["at"], v, rep) in seen:
                    continue
                msgs = [{"role": "system", "content": [{"type": "text", "text": prompts[v]}]},
                        {"role": "user", "content": [{"type": "text", "text": "New task:\n" + incident_for(c["text"], v)}]}]
                model.reset_stats()
                t0 = time.time()
                try:
                    reply = model.generate(msgs).content or ""
                    err = ""
                except Exception as e:      # noqa: BLE001
                    reply, err = "", f"{type(e).__name__}: {e}"[:200]
                kind, n = first_call(reply)
                done.append({"run": c["run"], "at": c["at"], "kind": c["kind"], "right": c["right"],
                             "variant": v, "rep": rep, "first": kind, "replicas": n, "error": err,
                             "calls": model.stats["calls"], "retries": model.stats["retries"],
                             "seconds": round(time.time() - t0, 1), "reply": reply[:1500]})
                OUT_JSON.write_text(json.dumps(done, indent=1))
                print(f"{c['run'][5:]} {c['at']} {c['kind']:22} {v:16} -> {kind} {n or ''} {err[:60]}", flush=True)


def report():
    done = json.loads(OUT_JSON.read_text())
    ok = lambda d: (d["first"] == "scale" and d["replicas"] == d["right"]) if d["kind"] == "capacity" else d["first"] == "observe"
    lines = ["# The pod-count table in the prompt, examples, freedom in the scale: the first decision (A38, 4.4–4.5)", "",
             "Recorded incident messages of agent v15 (valid runs), each variant's system prompt, the agent's own model, "
             "the first reply only (no tool runs). Memory section off except in `no-table+memory`.", "",
             "| Variant | Capacity: scale to the STABLE count | Capacity: other | No action / faults: observe first | "
             "LLM calls (retries) |", "|---|---|---|---|---|"]
    for v in VARIANTS:
        ds = [d for d in done if d["variant"] == v]
        cap = [d for d in ds if d["kind"] == "capacity"]
        other = [d for d in ds if d["kind"] != "capacity"]
        wrong = {}
        for d in cap:
            if not ok(d):
                key = f"scale {d['replicas']}" if d["first"] == "scale" else d["first"]
                wrong[key] = wrong.get(key, 0) + 1
        lines.append(f"| {v} | {sum(ok(d) for d in cap)}/{len(cap)} | "
                     f"{', '.join(f'{k} ×{n}' for k, n in sorted(wrong.items())) or '-'} | "
                     f"{sum(ok(d) for d in other)}/{len(other)} | {sum(d['calls'] for d in ds)} ({sum(d['retries'] for d in ds)}) |")
    lines += ["", "## Every case", "", "| Case | Kind | Right | " + " | ".join(VARIANTS) + " |",
              "|---|---|---|" + "---|" * len(VARIANTS)]
    keys = []
    for d in done:
        if (d["run"], d["at"], d["rep"]) not in keys:
            keys.append((d["run"], d["at"], d["rep"]))
    for k in keys:
        ds = {d["variant"]: d for d in done if (d["run"], d["at"], d["rep"]) == k}
        any_d = next(iter(ds.values()))
        cell = lambda d: "" if not d else (f"{'✓' if ok(d) else '✗'} " + (f"scale {d['replicas']}" if d["first"] == "scale"
                                                                          else d["first"]))
        lines.append(f"| {k[0].replace('eval_', '')} {k[1]}{' #' + str(k[2] + 1) if k[2] else ''} | {any_d['kind']} | "
                     f"{any_d['right']} | " + " | ".join(cell(ds.get(v)) for v in VARIANTS) + " |")
    OUT_MD.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--cases", action="store_true")
    p.add_argument("--run", action="store_true")
    p.add_argument("--repeat", type=int, default=1)
    p.add_argument("--report", action="store_true")
    a = p.parse_args()
    if a.cases:
        cs = cases()
        for c in cs:
            print(c["run"], c["at"], c["kind"], "right:", c["right"])
        print(f"{len(cs)} cases x {len(VARIANTS)} variants x {a.repeat} = {len(cs) * len(VARIANTS) * a.repeat} LLM calls "
              "(+ retries)")
    if a.run:
        run(a.repeat)
    if a.report or a.run:
        report()


if __name__ == "__main__":
    main()
