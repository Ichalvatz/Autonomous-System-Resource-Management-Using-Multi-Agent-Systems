"""
The noise of the cost factor k (design_decisions.md A40 §4, declared 2026-12-02 21:40 before any result).

k(t) = the median, over the pods that serve (>= 5 req/s each), of the CPU per request (1 m rate of the container's CPU /
1 m rate of its requests, the queries of agent_tools.get_pod_breakdown), divided by the healthy reference 0.009 core-s.
It is the factor the agent's capacity recalibration would set (A40 §3): rps x k is what the SVM would see.

Data (all with the normal request mix of k6/lib/mix.js, 750m pods):
  A  reference: the 3 healthy-data collections of 2026-11-27 (the v16 model's data) and the v15 collection of 2026-11-23
  B  normal operation: the normal-load runs from 2026-11-23 to 2026-11-29 (HPA and agent; no -INVALID); runs with a
     cpuhog at 6:00 only up to minute 6
  C  faults: the HPA's stuck and cpuhog runs since 2026-11-23, from the fault (+4 min) to the end (the HPA never fixes them)
A healthy reading: ingress p95 <= 0.25 s and errors <= 0.1%, every pod ready, >= 60 s after the last pod-count change,
every counted pod with >= 60 s of metrics.

Prometheus keeps 10 days (23/11 is gone on 3/12, 27/11 on ~7/12), so --fetch saves every series to
cpu_cost_readings.json, and without --fetch the script reads that file.

Usage (repo root):  .venv/bin/python3 5-ml-training/cpu_cost/cpu_cost_noise.py --fetch
                    .venv/bin/python3 5-ml-training/cpu_cost/cpu_cost_noise.py          (from the saved readings)
"""
import csv
import json
import os
import statistics
import sys
from datetime import datetime

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "3-ai-agent"))
import nfr_metrics  # noqa: E402

REFERENCE = 0.009            # agent_tools.HEALTHY_CPU_PER_REQUEST (v15, the 23/11 collection)
MIN_POD_RPS = 5.0            # below this the process's idle CPU inflates CPU per request
SETTLE_S = 60                # after a pod-count change, and for a new pod's first metrics
LOAD_BINS = ((5, 20), (20, 40), (40, 60), (60, 1000))
LOGINS = {"15% logins": 1.30, "20% logins": 1.60}   # A25's endpoint costs (computed, not measured)

_POD = 'namespace="default", pod=~"aiops-backend-deployment-.*"'
CPU = f'sum by (pod) (rate(container_cpu_usage_seconds_total{{{_POD}, container!=""}}[1m]))'
RPS = f'sum by (pod) (rate(http_requests_total{{{_POD}, app="aiops-backend"}}[1m]))'
READINGS = os.path.join(HERE, "cpu_cost_readings.json")
OUT_JSON = os.path.join(HERE, "cpu_cost_noise.json")
OUT_MD = os.path.join(HERE, "cpu_cost_noise.md")


def ts(s):
    return datetime.strptime(s, "%Y-%m-%d %H:%M:%S").timestamp()


def windows():
    """(group, name, scenario, start, end) of every source window, as declared."""
    out = [("A", "collection 2026-11-27", "collection", ts("2026-11-27 08:17:00"), ts("2026-11-27 14:36:00")),
           ("A", "collection 2026-11-23", "collection", ts("2026-11-23 02:41:00"), ts("2026-11-23 04:32:00"))]
    lt = os.path.join(ROOT, "4-load-testing")
    for r in csv.DictReader(open(os.path.join(lt, "results_nfr.csv"))):
        if r["start"] < "2026-11-23" or r["label"].endswith("-INVALID"):
            continue
        start, end = ts(r["start"]), ts(r["end"])
        if "hog" in r["label"] or "episode" in r["label"]:
            end = min(end, start + 360)       # the cpuhog is sent at 6:00 of k6
        out.append(("B", f'{r["label"]} {r["start"]}', "normal", start, end))
    for scenario in ("stuck", "cpuhog"):
        for r in csv.DictReader(open(os.path.join(lt, f"results_nfr_{scenario}.csv"))):
            if r["start"] >= "2026-11-23" and r["label"] == "hpa":
                out.append(("C", f'hpa {scenario} {r["start"]}', scenario, ts(r["start"]) + 240, ts(r["end"])))
    return out


def by_pod(promql, start, end):
    r = requests.get(f"{nfr_metrics.PROMETHEUS_URL}/api/v1/query_range",
                     params={"query": promql, "start": start, "end": end, "step": 10}, timeout=60).json()
    return {s["metric"].get("pod", "?"): {str(int(float(t))): float(v) for t, v in s["values"]}
            for s in r["data"]["result"]}


def fetch():
    saved = []
    for group, name, scenario, start, end in windows():
        ingress = {k: {str(t): v for t, v in series.items()}
                   for k, series in nfr_metrics.fetch_range(start, end).items()}
        cpu, rps = by_pod(CPU, start, end), by_pod(RPS, start, end)
        n = len(ingress.get("latency_p95", {}))
        print(f"{group} {name}: {n} ingress readings, {len(cpu)} pods")
        saved.append({"group": group, "name": name, "scenario": scenario, "start": start, "end": end,
                      "ingress": ingress, "cpu": cpu, "rps": rps})
    json.dump({"fetched": datetime.now().isoformat(timespec="seconds"), "query_cpu": CPU, "query_rps": RPS,
               "windows": saved}, open(READINGS, "w"))
    print(f"saved {READINGS}")


def readings(w, healthy_only=True, p95_range=None):
    """Per 10 s reading: (t, rps per pod, pods, [CPU per request of each counted pod])."""
    ing = w["ingress"]
    p95s, errs = ing.get("latency_p95", {}), ing.get("error_rate", {})
    reps, ready = ing.get("replicas", {}), ing.get("ready_replicas", {})
    thr = ing.get("throughput", {})
    first = {pod: min(int(t) for t in s) for pod, s in w["cpu"].items() if s}
    last_change, prev = w["start"], None
    out = []
    for t in sorted(p95s, key=int):
        ti = int(t)
        r = reps.get(t)
        if r is not None and prev is not None and r != prev:
            last_change = ti
        prev = r if r is not None else prev
        if healthy_only or p95_range:
            if not r or ready.get(t) != r or ti - last_change < SETTLE_S:
                continue
            p95, err = p95s[t], errs.get(t, 0.0)
            if healthy_only and (p95 > nfr_metrics.SAFE_P95 or err > nfr_metrics.SAFE_ERRORS):
                continue
            if p95_range and not (p95_range[0] < p95 <= p95_range[1] and err <= nfr_metrics.NFR_ERRORS):
                continue
        costs = []
        for pod, s in w["cpu"].items():
            q = w["rps"].get(pod, {}).get(t, 0.0)
            if t in s and q >= MIN_POD_RPS and ti - first[pod] >= SETTLE_S:
                costs.append(s[t] / q)
        if costs:
            out.append((ti, (thr.get(t) or 0.0) / max(r or 1, 1), int(round(r or 0)), costs))
    return out


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(p * len(xs)))]


def dist(ks):
    if not ks:
        return None
    return {"n": len(ks), "p1": round(pct(ks, 0.01), 3), "p5": round(pct(ks, 0.05), 3),
            "p50": round(statistics.median(ks), 3), "p95": round(pct(ks, 0.95), 3), "p99": round(pct(ks, 0.99), 3),
            "max": round(max(ks), 3)}


def analyse():
    data = json.load(open(READINGS))
    W = data["windows"]
    res = {"fetched": data["fetched"], "reference_declared": REFERENCE, "windows": {}}
    for w in W:
        res["windows"][w["name"]] = {"group": w["group"], "pods_seen": len(w["cpu"]),
                                     "ingress_readings": len(w["ingress"].get("latency_p95", {}))}

    # 1. the reference: the median CPU per request in A
    A = [x for w in W if w["group"] == "A" for x in readings(w)]
    B = [x for w in W if w["group"] == "B" for x in readings(w)]
    med = lambda costs: statistics.median(costs)
    a_cost = statistics.median([med(c) for *_, c in A])
    res["A_median_cost_core_s"] = round(a_cost, 5)
    res["A_by_collection"] = {w["name"]: round(statistics.median([med(c) for *_, c in readings(w)]), 5)
                              for w in W if w["group"] == "A" and readings(w)}

    # 2. by load per pod and by pod count (A), relative to the A median
    def groups(rs, ref):
        by_load, by_pods = {}, {}
        for _, rpp, n, c in rs:
            k = med(c) / ref
            for lo, hi in LOAD_BINS:
                if lo <= rpp < hi:
                    by_load.setdefault(f"{lo}-{hi}", []).append(k)
            by_pods.setdefault(str(n), []).append(k)
        return ({b: dist(v) for b, v in sorted(by_load.items(), key=lambda x: int(x[0].split('-')[0]))},
                {n: dist(v) for n, v in sorted(by_pods.items())})
    res["A_by_load_rel_A"], res["A_by_pods_rel_A"] = groups(A, a_cost)
    res["B_by_load_rel_A"], res["B_by_pods_rel_A"] = groups(B, a_cost)

    # the declared rule: a load group's median > 10% from the A median -> a per-load reference
    off = {b: d["p50"] for b, d in res["A_by_load_rel_A"].items() if d and d["n"] >= 30 and abs(d["p50"] - 1) > 0.10}
    res["reference_rule"] = {"groups_over_10pct": off, "per_load": bool(off)}
    if off:
        ref_by_bin = {}
        for lo, hi in LOAD_BINS:
            xs = [med(c) for _, rpp, _, c in A if lo <= rpp < hi]
            ref_by_bin[(lo, hi)] = statistics.median(xs) if len(xs) >= 30 else a_cost
        def ref_of(rpp):
            return next((v for (lo, hi), v in ref_by_bin.items() if lo <= rpp < hi), a_cost)
        res["reference_per_load_core_s"] = {f"{lo}-{hi}": round(v, 5) for (lo, hi), v in ref_by_bin.items()}
    else:
        ref_of = lambda rpp: a_cost
        res["reference_core_s"] = round(a_cost, 5)

    # 3. the noise of k, with the declared 0.009 and with the rule's reference
    res["A_k_vs_0.009"] = dist([med(c) / REFERENCE for *_, c in A])
    res["B_k_vs_0.009"] = dist([med(c) / REFERENCE for *_, c in B])
    kA = [med(c) / ref_of(rpp) for _, rpp, _, c in A]
    kB = [med(c) / ref_of(rpp) for _, rpp, _, c in B]
    res["A_k"], res["B_k"] = dist(kA), dist(kB)
    res["B_per_run_median_k"] = {w["name"]: round(statistics.median([med(c) / ref_of(rpp) for _, rpp, _, c in rs]), 3)
                                 for w in W if w["group"] == "B" for rs in [readings(w)] if rs}
    threshold = res["B_k"]["p99"]
    res["switch_off_threshold"] = threshold
    res["sensitivity"] = {name: {"k": k, "above_threshold": k > threshold, "margin": round(k - threshold, 3)}
                          for name, k in LOGINS.items()}

    # 4. faults (no health filter): the median k and the hottest pod
    res["C_faults"] = {}
    for w in W:
        if w["group"] != "C":
            continue
        rs = readings(w, healthy_only=False)
        if not rs:
            res["C_faults"][w["name"]] = {"readings": 0, "note": "no pod served >= 5 req/s"}
            continue
        res["C_faults"][w["name"]] = {"readings": len(rs),
                                      "k_median_of_pods": dist([med(c) / a_cost for *_, c in rs]),
                                      "k_hottest_pod": dist([max(c) / a_cost for *_, c in rs])}

    # 5. near the band tops: B readings with 0.25 < p95 <= 0.35 s
    top = [x for w in W if w["group"] == "B" for x in readings(w, healthy_only=False, p95_range=(nfr_metrics.SAFE_P95,
                                                                                               nfr_metrics.NFR_P95))]
    res["B_near_top_k"] = dist([med(c) / ref_of(rpp) for _, rpp, _, c in top])
    json.dump(res, open(OUT_JSON, "w"), indent=1)
    write_md(res)
    print(json.dumps({k: res[k] for k in ("A_median_cost_core_s", "A_by_collection", "reference_rule", "A_k", "B_k",
                                          "switch_off_threshold", "sensitivity", "B_near_top_k")}, indent=1))


def write_md(r):
    def row(name, d):
        if not d:
            return f"| {name} | – | | | | | | |"
        return f"| {name} | {d['n']} | {d['p1']} | {d['p5']} | {d['p50']} | {d['p95']} | {d['p99']} | {d['max']} |"
    head = "| | n | p1 | p5 | p50 | p95 | p99 | max |\n|---|---|---|---|---|---|---|---|"
    L = ["# Ο θόρυβος του συντελεστή κόστους k (Α40 §4)", "",
         f"Παράγεται από το `cpu_cost_noise.py` (μετρήσεις: `cpu_cost_readings.json`, τραβηγμένες {r['fetched']}). "
         "Ο κανόνας δηλώθηκε στο `design_decisions.md` Α40 §4 πριν από τον υπολογισμό.", "",
         "## 1. Η αναφορά", "",
         f"- Διάμεσος CPU ανά αίτημα στο Α: **{r['A_median_cost_core_s']} core-s** (δηλωμένη αναφορά {REFERENCE}).",
         *[f"  - {k}: {v}" for k, v in r["A_by_collection"].items()],
         f"- Κανόνας «ομάδα φορτίου > 10% από τη διάμεσο»: {r['reference_rule']}.",
         (f"- Αναφορά ανά φορτίο: {r.get('reference_per_load_core_s')}" if r["reference_rule"]["per_load"]
          else f"- Αναφορά: μία σταθερά, {r.get('reference_core_s')} core-s."), "",
         "## 2. Το k ανά φορτίο ανά pod και ανά αριθμό pods (ως προς τη διάμεσο του Α)", "",
         "Α:", "", head, *[row(f"{b} rps/pod", d) for b, d in r["A_by_load_rel_A"].items()],
         *[row(f"{n} pod(s)", d) for n, d in r["A_by_pods_rel_A"].items()], "",
         "Β:", "", head, *[row(f"{b} rps/pod", d) for b, d in r["B_by_load_rel_A"].items()],
         *[row(f"{n} pod(s)", d) for n, d in r["B_by_pods_rel_A"].items()], "",
         "## 3. Ο θόρυβος του k", "", head,
         row("Α, ως προς 0.009", r["A_k_vs_0.009"]), row("Β, ως προς 0.009", r["B_k_vs_0.009"]),
         row("Α, με την αναφορά του κανόνα", r["A_k"]), row("Β, με την αναφορά του κανόνα", r["B_k"]), "",
         f"- **Όριο σβησίματος** (p99 του Β): **{r['switch_off_threshold']}**.",
         *[f"- {name}: k {v['k']} → {'ξεχωρίζει' if v['above_threshold'] else 'ΔΕΝ ξεχωρίζει'} "
           f"(περιθώριο {v['margin']:+})" for name, v in r["sensitivity"].items()], "",
         "Διάμεσος του k ανά run του Β:", "",
         *[f"- {k}: {v}" for k, v in r["B_per_run_median_k"].items()], "",
         "## 4. Το k στις βλάβες (Γ, ως προς τη διάμεσο του Α, χωρίς φίλτρο υγείας)", "",
         head.replace("| | n", "| | n"),
         *[x for name, d in r["C_faults"].items() for x in
           ([row(f"{name}: διάμεσος pods", d.get("k_median_of_pods")), row(f"{name}: το πιο ζεστό pod",
                                                                            d.get("k_hottest_pod"))]
            if d.get("readings") else [f"| {name} | 0 | {d.get('note')} | | | | | |"])], "",
         "## 5. Κοντά στην κορυφή των ζωνών (Β, p95 0.25–0.35 s)", "", head,
         row("Β, p95 0.25–0.35 s", r["B_near_top_k"]), ""]
    open(OUT_MD, "w").write("\n".join(L))


if __name__ == "__main__":
    if "--fetch" in sys.argv:
        fetch()
    analyse()
