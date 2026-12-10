"""
The A40 checks (design_decisions.md "Α40 §8", declared 2026-12-03 ~01:58 before the runs) in one page: every run of a tag
(default a40-check-2026-12-03), with what §8 says each run must show.

Per run: its row of results_nfr*.csv (violation, recovery, cost, errors), its agent runs (incident_log.csv: actions, the
detector's verdict, recovery_s from the action, LLM calls, the answer), and from its controller.log:
  - the wake-ups, the readings the detector only logged while the agent investigated ("waiting for the agent's decision",
    A40 §1) and the moment it acted ("The agent acted after Ns");
  - the capacity requests to the HPA (svm_hpa_log.py), with the load as the model counted it;
  - the recalibration (the tool's "[SAFETY] capacity recalibrated", "Capacity recalibration off", "undone");
  - the pod counts over the run (series.json), in minutes from its start.
For mixshift, the times from the mix change (fault_at.txt, 6:00 of k6) to each of these, and whether the recalibration
switched off after the change back (20:00 of k6).
Output: <TAG>.md next to this script. Run from the repo root:
  .venv/bin/python3 4-load-testing/archive/a40_check_report.py [TAG]
"""
import csv
import json
import os
import re
import sys
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.join(ROOT, "4-load-testing")]
import svm_hpa_log  # noqa: E402

TAG = sys.argv[1] if len(sys.argv) > 1 else "a40-check-2026-12-03"
CSVS = {"mixshift": "results_nfr_mixshift.csv", "cpuhog": "results_nfr_cpuhog.csv", "stuck": "results_nfr_stuck.csv",
        "baseline": "results_nfr.csv"}
STAMP = "%Y-%m-%d %H:%M:%S"
WOKE = re.compile(r"^\[(\d\d:\d\d:\d\d)\] (ANOMALY DETECTED!|RE-WAKE)", re.M)
WAIT = re.compile(r"^\[(\d\d:\d\d:\d\d)\] .*waiting for the agent's decision \((\d+)s\)", re.M)
ACTED = re.compile(r"^\[(\d\d:\d\d:\d\d)\] The agent acted after (\d+)s: (.*?)\. The monitor", re.M)
FINISHED = re.compile(r"^\[(\d\d:\d\d:\d\d)\] The agent finished after (\d+)s(.*)$", re.M)
RECAL_ON = re.compile(r"\[SAFETY\] capacity recalibrated: requests cost ([\d.]+)")
RECAL_OFF = re.compile(r"^\[(\d\d:\d\d:\d\d)\] Capacity recalibration off: requests cost ([\d.]+)", re.M)
UNDONE = re.compile(r"^\[(\d\d:\d\d:\d\d)\] The recalibration did not help: undone", re.M)
# A40 §12 (5/12): readings while the agent's recalibration waited for the cost to show (the pods followed the load)
COST_WAIT = re.compile(r"^\[(\d\d:\d\d:\d\d)\] The agent decided to recalibrate; its tool waits .*?\((\d+)s since", re.M)
RECAL_WAITED = re.compile(r"\[SAFETY\] capacity recalibrated: requests cost [\d.]+ x the trained traffic's CPU "
                          r"\(waited (\d+)s")
COUNTED = re.compile(r"^\[(\d\d:\d\d:\d\d)\] Capacity: ([\d.]+) rps \(counted as ([\d.]+): cost x([\d.]+)\) is outside "
                     r"the healthy band of (\d+) pod\(s\): \d+ -> (\d+) requested", re.M)


def read_csv(path):
    return list(csv.DictReader(open(path, newline=""))) if os.path.exists(path) else []


def runs():
    out = []
    for scenario, name in CSVS.items():
        for r in read_csv(os.path.join(ROOT, "4-load-testing", name)):
            if r["notes"] == TAG and "INVALID" not in r["label"]:
                out.append({**r, "scenario": scenario})
    return sorted(out, key=lambda r: r["start"])


def at(day, hhmmss):
    """A controller.log time on the run's day (runs do not cross midnight here; checked by the caller)."""
    return datetime.strptime(f"{day} {hhmmss}", STAMP)


def series(run_dir):
    path = os.path.join(ROOT, run_dir, "series.json")
    return json.load(open(path)) if os.path.exists(path) else {}


def pod_path(r):
    s = series(r["run_dir"]).get("replicas", {})
    start = datetime.strptime(r["start"], STAMP).timestamp()
    out, last = [], None
    for t in sorted(s, key=float):
        n = int(round(float(s[t])))
        if n != last:
            out.append(f"{(float(t) - start) / 60:.1f}′:{n}")
            last = n
    return " → ".join(out)


def incidents(r):
    start, end = datetime.strptime(r["start"], STAMP), datetime.strptime(r["end"], STAMP)
    return [i for i in read_csv(os.path.join(ROOT, "3-ai-agent", "incident_log.csv"))
            if start <= datetime.strptime(i["woke_at"], STAMP) <= end + timedelta(minutes=5)]


def report_run(r):
    log = open(os.path.join(ROOT, r["run_dir"], "controller.log"), errors="replace").read() \
        if os.path.exists(os.path.join(ROOT, r["run_dir"], "controller.log")) else ""
    day = r["start"][:10]
    start = datetime.strptime(r["start"], STAMP)
    fault = start + timedelta(minutes=float(r["fault_at_min"])) if r.get("fault_at_min") else None
    since = (lambda t: f"{(at(day, t) - fault).total_seconds():+.0f} s") if fault else (lambda t: t)
    inc = incidents(r)
    woke = WOKE.findall(log)
    waits = WAIT.findall(log)
    acted = ACTED.findall(log)
    counted = COUNTED.findall(log)
    off = RECAL_OFF.findall(log)
    undone = UNDONE.findall(log)
    cost_waits = COST_WAIT.findall(log)
    cap = svm_hpa_log.capacity(r["run_dir"])
    lines = [f"## {r['scenario']} · {r['label']} · {r['start']} (`{r['run_dir']}`)", ""]
    lines.append(f"- NFR violation {r.get('nfr_violation_s')} s · errors {r.get('errors_pct')}% · replica-min "
                 f"{r.get('replica_minutes')} · max pods {r.get('max_replicas_after_fault') or '–'} · on battery "
                 f"{r.get('on_battery_s') or 0} s")
    if fault:
        lines.append(f"- After the {'mix change' if r['scenario'] == 'mixshift' else 'fault'} "
                     f"({fault:%H:%M:%S}): recovery {r.get('recovery_s')} s, violation "
                     f"{r.get('nfr_violation_after_fault_s')} s")
    lines.append(f"- Pods (minutes from the start): {pod_path(r) or '–'}")
    if svm_hpa_log.is_svm_hpa(r["run_dir"]):
        lines.append(f"- Wake-ups: {', '.join(f'{t} ({since(t)}){' re-wake' if k.startswith('RE') else ''}' for t, k in woke) or 'none'}")
        if waits:
            lines.append(f"- Readings only logged while the agent investigated (A40 §1): {len(waits)}, the longest "
                         f"{max(int(s) for _, s in waits)} s after its wake-up")
        if cost_waits:
            lines.append(f"- Readings while the recalibration waited for the cost (A40 §12): {len(cost_waits)}, from "
                         f"{cost_waits[0][0]} ({since(cost_waits[0][0])}) to {cost_waits[-1][0]}")
        if acted:
            lines.append("- Actions as the detector saw them: "
                         + "; ".join(f"{t} ({since(t)}): {a} after {s} s" for t, s, a in acted))
        for t, s, rest in FINISHED.findall(log):
            lines.append(f"- {t}: the agent's run ended after {s} s{rest[:120]}")
        if counted:
            first = counted[0]
            lines.append(f"- The model counted the load by the cost: first {first[0]} ({since(first[0])}) "
                         f"{first[1]} rps counted as {first[2]} (x{first[3]}) on {first[4]} pod(s) → {first[5]}; "
                         f"{len(counted)} such request(s)")
        if RECAL_ON.search(log):
            waited = RECAL_WAITED.search(log)
            lines.append(f"- Recalibrated at cost x{RECAL_ON.search(log).group(1)}"
                         + (f" after the tool waited {waited.group(1)} s for it" if waited else "")
                         + (f"; switched off {off[0][0]} ({since(off[0][0])}) at k {off[0][1]}" if off else
                            "; never switched off")
                         + (f"; undone after UNSTABLE at {', '.join(t for t in undone)}" if undone else ""))
        lines.append(f"- Capacity: {svm_hpa_log.describe(r['run_dir'])}")
    for i in inc:
        lines.append(f"- Agent {i['woke_at'][11:]}: {i['actions'] or 'no action'} → {i['verification'] or '–'}"
                     f" (recovery {i['recovery_s'] or '–'} s; {i['llm_calls']} LLM calls, {i['llm_retries']} retries, "
                     f"{i['llm_fallback_calls']} fallback; {i['agent_seconds']} s)"
                     + (f"; error {i['agent_error'][:80]}" if i["agent_error"] else ""))
        lines.append(f"  - «{i['final_answer'][:300]}»")
    refused = log.count("Refused (")
    if refused:
        lines.append(f"- Guard refusals in the log: {refused}")
    if "Traceback" in log:
        lines.append("- ⚠ a Traceback in the controller log")
    lines.append("")
    return lines


def main():
    rs = runs()
    md = [f"# Οι έλεγχοι της Α40 (`{TAG}`)", "",
          f"Παράγεται από το `archive/a40_check_report.py` ({datetime.now():%Y-%m-%d %H:%M}). Τα κριτήρια είναι στο "
          f"`design_decisions.md` Α40 {'§13' if TAG.startswith('a40-check4') else '§8'}, γραμμένα πριν από τα runs. Έλεγχοι του μηχανισμού (n = 1), όχι καμπάνια.", ""]
    for r in rs:
        md += report_run(r)
    out = os.path.join(HERE, f"{TAG}.md")
    open(out, "w").write("\n".join(md) + "\n")
    print(f"{len(rs)} runs -> {out}")


if __name__ == "__main__":
    main()
