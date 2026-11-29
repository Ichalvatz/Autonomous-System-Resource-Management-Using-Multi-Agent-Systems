"""
The v16 checks of 29/11 (A39) in one page, for every run of a tag (default v16-check-2026-11-29).

Per run: the row of results_nfr*.csv (violation, cost, provisioning, recovery), and for the normal-load runs every
pod-count change with the load at that moment, so the methods can be compared on *when* they scale:
  - svm-hpa runs: each capacity request of the detector (controller.log, svm_hpa_log.py), when the HPA applied it and
    when the new pods were ready (series.json), plus the first reading before it whose load was outside the band of the
    current count (the v16 model). Lag = that reading -> pods ready.
  - the CPU HPA and v15's agent runs (campaign-v15-2026-11-26, valid, normal load): the desired-count changes of
    series.json and the load at each; for v15 the same "first reading outside the band" with v15's model.
  - the NFR violation split as violation_split_v15.split_run (over capacity / after a change / capacity enough).
Output: <TAG>.md next to this script. Run from the repo root:
  .venv/bin/python3 4-load-testing/archive/v16_check_report.py [TAG]
"""
import json
import os
import sys
from datetime import datetime

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.join(ROOT, "3-ai-agent"), os.path.join(ROOT, "4-load-testing"), HERE]
import health_model  # noqa: E402
import svm_hpa_log  # noqa: E402
import variants  # noqa: E402
from violation_split_v15 import capacity_safe, split_run  # noqa: E402

TAG = sys.argv[1] if len(sys.argv) > 1 else "v16-check-2026-11-29"
V16 = health_model.load(os.path.join(ROOT, "5-ml-training/data_study/candidates/p025_d0.5/health_model.pkl"))
V15 = health_model.load(os.path.join(ROOT, "5-ml-training/health_model.pkl"))
CSVS = {"baseline": "results_nfr.csv", "stuck": "results_nfr_stuck.csv", "cpuhog": "results_nfr_cpuhog.csv"}


def rows(tag_prefix, exact=True):
    out = []
    for scenario, name in CSVS.items():
        path = os.path.join(ROOT, "4-load-testing", name)
        if not os.path.exists(path):
            continue
        d = pd.read_csv(path)
        notes = d["notes"].astype(str)
        d = d[(notes == tag_prefix) if exact else notes.str.startswith(tag_prefix)]
        d = d[~d["label"].astype(str).str.contains("INVALID")]
        for r in d.to_dict("records"):
            out.append({**r, "scenario": scenario})
    return out


def series(run_dir):
    path = os.path.join(ROOT, run_dir, "series.json")
    return json.load(open(path)) if os.path.exists(path) else None


def hhmmss(t):
    return datetime.fromtimestamp(t).strftime("%H:%M:%S")


def changes(s):
    """[(t, from, to)] of the desired pod count."""
    out, prev = [], None
    for t in sorted(int(k) for k in s["replicas"]):
        n = s["replicas"][str(t)]
        if n is None:
            continue
        n = int(round(n))
        if prev is not None and n != prev:
            out.append((t, prev, n))
        prev = n
    return out


def first_outside(bundle, s, t_change, n_before):
    """The first reading of the run of readings just before t_change whose load is outside the band of n_before."""
    ts = [t for t in sorted(int(k) for k in s["throughput"]) if t < t_change]
    first = None
    for t in reversed(ts):
        rps = s["throughput"][str(t)]
        if rps is None or rps < 1 or variants.load_in_band(bundle, rps, n_before):
            break
        first = t
    return first


def ready_at(s, t_change, n_after, n_before):
    up = n_after > n_before
    for t in sorted(int(k) for k in s["ready_replicas"]):
        if t < t_change:
            continue
        r = s["ready_replicas"][str(t)]
        if r is not None and ((r >= n_after) if up else (r <= n_after)):
            return t
    return None


def change_table(bundle, s):
    lines = ["| Αλλαγή | Ώρα (desired) | Φορτίο τότε (rps) | Πρώτη μέτρηση εκτός ζώνης | Έτοιμα | Από την πρώτη εκτός ζώνης ως έτοιμα (s) |",
             "|---|---|---|---|---|---|"]
    lags = []
    for t, a, b in changes(s):
        rps = s["throughput"].get(str(t))
        f = first_outside(bundle, s, t, a) if bundle is not None else None
        rdy = ready_at(s, t, b, a)
        lag = (rdy - f) if (f and rdy) else None
        if lag is not None and b > a:
            lags.append(lag)
        lines.append(f"| {a}→{b} | {hhmmss(t)} | {rps:.1f} | {hhmmss(f) if f else '–'} | {hhmmss(rdy) if rdy else '–'} | "
                     f"{lag if lag is not None else '–'} |")
    return lines, lags


def main():
    safe = capacity_safe()
    runs = rows(TAG)
    md = [f"# Έλεγχοι του v16, {TAG}", "",
          f"Φτιάχτηκε {datetime.now():%Y-%m-%d %H:%M} από το `archive/v16_check_report.py`. Έλεγχοι του μηχανισμού "
          "(n = 1–2), όχι καμπάνια. Μοντέλο v16 = `data_study/candidates/p025_d0.5`. Για τη σύγκριση: τα έγκυρα runs "
          "κανονικού φορτίου της `campaign-v15-2026-11-26` (v15 και CPU HPA, άλλη μέρα, άρα όχι ελεγχόμενη σύγκριση).", "",
          "## Τα runs", "",
          "| Run | Label | Σενάριο | Παραβίαση NFR (s) | Κόστος (replica-min) | Σωστή παροχή | Αλλαγές pods | "
          "Ανάκαμψη (s) | Σφάλματα | Κλήσεις LLM | Μπαταρία (s) |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in runs:
        md.append(f"| {os.path.basename(r['run_dir'])} | {r['label']} | {r['scenario']}"
                  f"{' + cpuhog ' + str(r['fault_at_min']) + ' min' if r['scenario'] == 'baseline' and str(r.get('fault_at_min')) not in ('nan', '') else ''}"
                  f" | {r['nfr_violation_s']} | {r['replica_minutes']} | {r['correct_prov_pct']}% | {r['replica_changes']} | "
                  f"{r.get('recovery_s', '')} | {r['errors_pct']}% | {r['llm_calls']} | {r['on_battery_s']} |")
    md.append("")
    for r in runs:
        md += [f"## {os.path.basename(r['run_dir'])} ({r['label']}, {r['scenario']})", ""]
        if svm_hpa_log.is_svm_hpa(r["run_dir"]):
            md += [f"- svm-hpa: {svm_hpa_log.describe(r['run_dir'])}"]
        md += [f"- Αλλαγές pods (evaluate_run): {r['scale_actions']}",
               f"- Agent: {r['incidents']} αφυπνίσεις, {r['agent_actions']}" if str(r.get("agent_actions")) != "nan"
               else f"- Agent: {r['incidents']} αφυπνίσεις"]
        s = series(r["run_dir"])
        if s and r["scenario"] == "baseline":
            bundle = V16 if svm_hpa_log.is_svm_hpa(r["run_dir"]) else None
            lines, lags = change_table(bundle, s)
            split, ex = split_run(r, safe)
            md += ["", *lines, "",
                   f"- Παραβίαση {r['nfr_violation_s']} s = πάνω από τη χωρητικότητα {split['over_capacity']} + μετά από "
                   f"αλλαγή {split['after_change']} + με αρκετά pods {split['capacity_enough']}; p95 του backend > 0.25 s "
                   f"σε {split['backend_p95_over_0.25']} s" + (f" (με αρκετά pods: {'; '.join(ex[:3])})" if ex else "")]
        md.append("")
    md += ["## Σύγκριση: πότε γίνεται το scale (κανονικό φορτίο)", "",
           "Το φορτίο τη στιγμή που αλλάζει ο ζητούμενος αριθμός pods. Μέσοι όροι ανά βήμα, με όλα τα runs κάθε μεθόδου.", ""]
    groups = {}
    for r in runs:
        if r["scenario"] == "baseline" and series(r["run_dir"]):
            groups.setdefault(f"{r['label']} (σήμερα)", []).append((r, V16 if svm_hpa_log.is_svm_hpa(r["run_dir"]) else None))
    for r in rows("campaign-v15-2026-11-26"):
        if r["scenario"] == "baseline" and series(r["run_dir"]):
            groups.setdefault(f"{r['label']} (campaign-v15-2026-11-26)", []).append((r, V15 if r["label"].startswith("llm") else None))
    steps = ["1→2", "2→3", "3→4", "4→5", "5→4", "5→3", "4→3", "3→2", "2→1"]
    md += ["| Μέθοδος | n | " + " | ".join(steps) + " | Από την πρώτη εκτός ζώνης ως έτοιμα, άνοδος (s) | Κόστος | Παραβίαση (s) |",
           "|---|---|" + "---|" * (len(steps) + 3)]
    for name, rs in groups.items():
        at = {k: [] for k in steps}
        lags = []
        for r, bundle in rs:
            s = series(r["run_dir"])
            for t, a, b in changes(s):
                k = f"{a}→{b}"
                if k in at and s["throughput"].get(str(t)) is not None:
                    at[k].append(s["throughput"][str(t)])
            if bundle is not None:
                lags += change_table(bundle, s)[1]
        cells = [f"{sum(v) / len(v):.0f} ({len(v)})" if v else "–" for v in at.values()]
        cost = sum(float(r["replica_minutes"]) for r, _ in rs) / len(rs)
        viol = sum(float(r["nfr_violation_s"]) for r, _ in rs) / len(rs)
        md.append(f"| {name} | {len(rs)} | " + " | ".join(cells) +
                  f" | {(f'{sum(lags) / len(lags):.0f} (n {len(lags)})') if lags else '–'} | {cost:.1f} | {viol:.0f} |")
    md.append("")
    out = os.path.join(HERE, f"{TAG}.md")
    open(out, "w").write("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
