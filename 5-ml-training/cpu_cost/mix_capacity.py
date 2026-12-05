#!/usr/bin/env python3
"""
One pod at 20% logins against the normal mix (design_decisions.md A40 §5, declared 2026-12-02 22:35 before the run).

The question: when logins go from 10% to 20% of the requests,
  1. does the cost factor k (A40 §3, §4) stand out from its noise (> the switch-off threshold 1.331)?
  2. does k predict the capacity (safe(10%) / k ~ the measured safe(20%), within one ladder step of 3.75 rps)?
     The SVM would see throughput x k, so k has to turn into the right pod count.

Three ladders on one fresh 750m pod each, in this order: 20% logins, the normal mix (10%, same-session control: one pod's
capacity varies by day), 20% logins again. The ladder rules are capacity_discovery.py's (90 s steps on the 3.75 rps grid;
safe = the highest rate with p95 <= 0.25 s and errors <= 0.1% before the first break; a break counts only if a second
step confirms it; stop at p95 > 0.35 s or errors > 1%). The 20% mix is k6/lib/mix.js with LOGIN_SHARE=0.2: the other
endpoints scaled so they keep their proportions (A25's computed cost x1.60).

Per step: the ingress reading (nfr_metrics.py), the pod's CPU per request and k (the queries and the per-load reference
of cpu_cost_noise.py / cpu_cost_noise.json), the login share as the backend counts it (http_requests_total, without the
probes), throttling, the handler p95, the event-loop lag, k6's dropped iterations, the power (a step on battery repeats).

Detector OFF, no other traffic, 0 LLM calls, ~75 min. The deployment is not patched: only restarted (fresh pod).

  .venv/bin/python3 5-ml-training/cpu_cost/mix_capacity.py              (A40 §5: 20% logins, step 3.75 rps)
  .venv/bin/python3 5-ml-training/cpu_cost/mix_capacity.py --plan 15    (A40 §6: 15% logins, step 1.875 rps: does
                                                                         capacity / k^alpha, alpha from §5, hold?)
  .venv/bin/python3 5-ml-training/cpu_cost/mix_capacity.py --report 5-ml-training/cpu_cost/mix_capacity_<stamp>_steps.csv

Writes mix_capacity_<stamp>_steps.csv (every step), mix_capacity_<stamp>.json and .md (the declared rules applied).
"""
import argparse
import json
import math
import statistics
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import pandas as pd
import requests

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from k6_driver import make_token_pool, nfr_metrics, restart_and_wait, run_k6  # noqa: E402

NOISE = json.loads((HERE / "cpu_cost_noise.json").read_text())
REF_PER_LOAD = {tuple(float(x) for x in b.split("-")): v for b, v in NOISE["reference_per_load_core_s"].items()}
THRESHOLD = NOISE["switch_off_threshold"]          # 1.331: k "back to 1" (A40 §4)
MIN_POD_RPS = 5.0
SAFE_P95, SLO_P95 = nfr_metrics.SAFE_P95, nfr_metrics.NFR_P95
SAFE_ERR, SLO_ERR = nfr_metrics.SAFE_ERRORS, nfr_metrics.NFR_ERRORS
STEP_S = 90
IDLE_AFTER_RESTART_S = 60
MAX_RPS = 120.0                                     # safety stop
# --plan 20 (A40 §5): capacity_discovery.py's 1-pod grid (22.5 + n x 3.75).
# --plan 15 (A40 §6, declared 2026-12-03 00:10): half the step, because the two predictions differ by only ~4 rps at 15%;
# the ladders start above the rates that were surely healthy in §5.
PLANS = {
    "20": {"step": 3.75, "ladders": [("20% a", 0.20, 18.75), ("10% control", 0.10, 30.0), ("20% b", 0.20, 18.75)]},
    "15": {"step": 1.875, "ladders": [("15% a", 0.15, 37.5), ("10% control", 0.10, 52.5), ("15% b", 0.15, 37.5)]},
}
STEP_RPS = PLANS["20"]["step"]                      # the tolerance of the rules (one step of §5), both plans
A25_K = {0.20: 1.60, 0.15: 1.30, 0.10: 1.00}        # computed from A25's endpoint costs, reported only
SHARE_TOLERANCE = 0.02
PLAN20_JSON = HERE / "mix_capacity_20261202_2237.json"   # §5's result: the exponent alpha that §6 tests

_POD = 'namespace="default", pod=~"aiops-backend-deployment-.*"'
CPU_BY_POD = f'sum by (pod) (rate(container_cpu_usage_seconds_total{{{_POD}, container!=""}}[1m]))'
RPS_BY_POD = f'sum by (pod) (rate(http_requests_total{{{_POD}, app="aiops-backend"}}[1m]))'
EXTRA = {
    "login_share": ('sum(rate(http_requests_total{app="aiops-backend", method="POST", route=~"/login|/auth/login"}[1m]))'
                    ' / sum(rate(http_requests_total{app="aiops-backend", route!~"/ready|/health"}[1m]))'),
    "throttled": (f'sum(increase(container_cpu_cfs_throttled_periods_total{{{_POD}, container!=""}}[1m]))'
                  f' / sum(increase(container_cpu_cfs_periods_total{{{_POD}, container!=""}}[1m]))'),
    "backend_p95": ('histogram_quantile(0.95, sum by (le) '
                    '(rate(http_request_duration_seconds_bucket{app="aiops-backend"}[1m])))'),
    "lag_p99_max": f'max(nodejs_eventloop_lag_p99_seconds{{{_POD}}})',
}


def on_ac():
    out = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True).stdout
    return not out or "AC Power" in out.splitlines()[0]


def wait_for_ac():
    if on_ac():
        return
    print(f"{datetime.now():%H:%M:%S} on battery: waiting for AC power ...", flush=True)
    while not on_ac():
        time.sleep(30)
    print(f"{datetime.now():%H:%M:%S} AC power back; settling 60 s", flush=True)
    time.sleep(60)


def by_pod(promql, at):
    r = requests.get(f"{nfr_metrics.PROMETHEUS_URL}/api/v1/query", params={"query": promql, "time": at},
                     timeout=30).json()
    return {s["metric"].get("pod", "?"): float(s["value"][1]) for s in r["data"]["result"]}


def reference(rps_per_pod):
    return next((v for (lo, hi), v in REF_PER_LOAD.items() if lo <= rps_per_pod < hi), NOISE["A_median_cost_core_s"])


def cost_and_k(at, throughput, replicas):
    """The declared k: the median over pods serving >= 5 req/s of CPU per request, / the reference for the load."""
    cpu, rps = by_pod(CPU_BY_POD, at), by_pod(RPS_BY_POD, at)
    costs = [cpu[p] / rps[p] for p in cpu if rps.get(p, 0.0) >= MIN_POD_RPS]
    if not costs:
        return None, None
    cost = statistics.median(costs)
    return cost, cost / reference(throughput / max(replicas or 1, 1))


class Run:
    def __init__(self, step_rps):
        (HERE.parent / "runs").mkdir(exist_ok=True)
        self.step_rps = step_rps
        stamp = f"{datetime.now():%Y%m%d_%H%M}"
        self.steps_csv = HERE / f"mix_capacity_{stamp}_steps.csv"
        self.k6_log = HERE.parent / "runs" / f"mix_capacity_{stamp}.k6.log"
        self.rows = []

    def step(self, ladder, share, rate):
        env = {"RATE": f"{rate:.3f}", "DURATION": f"{STEP_S}s"}
        if share != 0.10:
            env["LOGIN_SHARE"] = f"{share}"
        while True:
            wait_for_ac()
            started = time.time()
            k6 = run_k6("constant_rate.js", env, self.k6_log)
            if on_ac():
                break
            print("  the power dropped during the step: repeating it", flush=True)
        at = started + STEP_S - 1
        reading = nfr_metrics.fetch_reading(at=at) or {}
        extra = {}
        for name, promql in EXTRA.items():
            try:
                extra[name] = nfr_metrics._query(promql, at)
            except Exception:  # noqa: BLE001  (a diagnostic only)
                extra[name] = None
        try:
            cost, k = cost_and_k(at, reading.get("throughput", 0.0), reading.get("replicas", 1))
        except Exception:  # noqa: BLE001
            cost, k = None, None
        row = {"time": datetime.now().strftime("%H:%M:%S"), "at": round(at), "ladder": ladder, "share": share,
               "rate": rate, **reading, "cpu_per_request": cost, "k": k, **extra, **k6}
        self.rows.append(row)
        pd.DataFrame(self.rows).to_csv(self.steps_csv, index=False)
        p95, err = reading.get("latency_p95", float("inf")), reading.get("error_rate", 1.0)
        fmt = lambda v, f: f.format(v) if v is not None else "?"
        print(f"  {ladder:12s} {rate:6.2f} rps -> got {reading.get('throughput', 0):6.1f}, p95 {p95:.3f} s, "
              f"errors {100 * err:.2f}%, CPU/req {fmt(cost, '{:.4f}')}, k {fmt(k, '{:.2f}')}, "
              f"logins {fmt(extra['login_share'], '{:.1%}')}, throttled {fmt(extra['throttled'], '{:.0%}')}, "
              f"lag {fmt(extra['lag_p99_max'], '{:.3f}')} s, k6 dropped {k6.get('k6_dropped', '?')}", flush=True)
        return p95, err

    def ladder(self, name, share, start):
        print(f"\n=== {name}: logins {share:.0%}, fresh pod, ladder from {start} rps ===", flush=True)
        wait_for_ac()
        if not restart_and_wait(1):
            raise RuntimeError("the fresh pod did not become ready")
        time.sleep(IDLE_AFTER_RESTART_S)
        safe_ok = lambda p95, err: p95 <= SAFE_P95 and err <= SAFE_ERR
        rate, broken = start, False
        while rate <= MAX_RPS:
            p95, err = self.step(name, share, rate)
            if not safe_ok(p95, err):
                p95, err = self.step(name, share, rate)          # a break counts only if a second step confirms it
            if not safe_ok(p95, err):
                broken = True
                if p95 > SLO_P95 or err > SLO_ERR:
                    break
            rate = round(rate + self.step_rps, 3)
        return broken


def summarise(df, name):
    """capacity_discovery's safe / limit from the recorded steps of one ladder, and its k."""
    d = df[df["ladder"] == name]
    safe_ok = (d["latency_p95"] <= SAFE_P95) & (d["error_rate"] <= SAFE_ERR)
    safe, limit, broken = None, None, False
    for rate, g in d.groupby("rate", sort=True):
        last = g.iloc[-1]                                    # the confirming step when there were two
        ok = last["latency_p95"] <= SAFE_P95 and last["error_rate"] <= SAFE_ERR
        if ok and not broken:
            safe = rate
        elif not ok:
            broken = True
            if last["latency_p95"] > SLO_P95 or last["error_rate"] > SLO_ERR:
                limit = rate
                break
    healthy = d[safe_ok & d["k"].notna()]
    return {
        "steps": int(len(d)), "safe_rps": safe, "slo_limit_rps": limit,
        "k_median_healthy": round(float(healthy["k"].median()), 3) if len(healthy) else None,
        "k_healthy_steps": [round(float(x), 3) for x in healthy["k"]],
        "k_healthy_rates": [float(x) for x in healthy["rate"]],
        "cpu_per_request_median_healthy": round(float(healthy["cpu_per_request"].median()), 5) if len(healthy) else None,
        "login_share_mean": round(float(d["login_share"].mean()), 4) if d["login_share"].notna().any() else None,
        "share": float(d["share"].iloc[0]) if len(d) else None,
    }


def report(steps_csv):
    df = pd.read_csv(steps_csv)
    plan = "15" if "15% a" in set(df["ladder"]) else "20"
    res = {"plan": plan, "steps_csv": str(steps_csv), "threshold": THRESHOLD,
           "reference_per_load": NOISE["reference_per_load_core_s"],
           "ladders": {name: summarise(df, name) for name, _, _ in PLANS[plan]["ladders"] if name in set(df["ladder"])}}
    L = res["ladders"]
    control = L.get("10% control")
    rules = {}
    if plan == "15":
        rules = report_alpha(res, [L[n] for n in ("15% a", "15% b") if n in L], control)
    else:
        rules = report_k(res, [L[n] for n in ("20% a", "20% b") if n in L], control)
    # the control (rule 3 of §5, rule 4 of §6)
    shares_ok = all(x["login_share_mean"] is not None and abs(x["login_share_mean"] - x["share"]) <= SHARE_TOLERANCE
                    for x in L.values())
    rules["control_ok"] = bool(control and control["k_median_healthy"] is not None
                               and control["k_median_healthy"] <= THRESHOLD and shares_ok)
    res["rules"] = rules
    out = Path(steps_csv).with_name(Path(steps_csv).name.replace("_steps.csv", ""))
    out.with_suffix(".json").write_text(json.dumps(res, indent=1))
    write_md(res, df, out.with_suffix(".md"))
    print(json.dumps({k: res[k] for k in res if k != "ladders"}, indent=1))
    for name, x in L.items():
        print(name, {k: x[k] for k in ("safe_rps", "slo_limit_rps", "k_median_healthy", "login_share_mean")})


def report_alpha(res, fifteen, control):
    """A40 §6: is capacity(10%) / k^alpha closer to the measured capacity at 15% logins than capacity(10%) / k?"""
    plan20 = json.loads(PLAN20_JSON.read_text())
    alpha = math.log(plan20["capacity_ratio_measured"]) / math.log(plan20["k20"])
    res["alpha_from_s5"] = round(alpha, 3)
    if not (len(fifteen) == 2 and control and control["safe_rps"]
            and all(x["safe_rps"] and x["k_median_healthy"] for x in fifteen)):
        return {"1_alpha_holds": None, "2_k_alone_holds": None, "3_neither": None}
    k15 = statistics.mean(x["k_median_healthy"] for x in fifteen)
    safe15 = statistics.mean(x["safe_rps"] for x in fifteen)
    c = control["safe_rps"]
    pred_k, pred_a = c / k15, c / k15 ** alpha
    err_k, err_a = pred_k - safe15, pred_a - safe15
    res.update({"k15": round(k15, 3), "k15_stands_out": k15 > THRESHOLD, "safe15_measured": safe15, "control_safe": c,
                "pred_k": round(pred_k, 2), "pred_alpha": round(pred_a, 2),
                "err_k_rps": round(err_k, 2), "err_alpha_rps": round(err_a, 2),
                "capacity_ratio_measured": round(c / safe15, 3),
                "alpha_implied": round(math.log(c / safe15) / math.log(k15), 3) if k15 > 1 and c > safe15 else None,
                "a25_k": A25_K[0.15]})
    return {"1_alpha_holds": abs(err_a) < abs(err_k) and abs(err_a) <= STEP_RPS,
            "2_k_alone_holds": abs(err_k) < abs(err_a) and abs(err_k) <= STEP_RPS,
            "3_neither": abs(err_a) > STEP_RPS and abs(err_k) > STEP_RPS}


def report_k(res, twenty, control):
    """A40 §5: does k stand out at 20% logins, and does it predict the capacity?"""
    rules = {}
    # 1. k stands out in both 20% ladders
    rules["1_k_stands_out"] = (len(twenty) == 2 and all(x["k_median_healthy"] and x["k_median_healthy"] > THRESHOLD
                                                        for x in twenty))
    # 2. k predicts the capacity
    if len(twenty) == 2 and control and control["safe_rps"] and all(x["safe_rps"] and x["k_median_healthy"]
                                                                    for x in twenty):
        k20 = statistics.mean(x["k_median_healthy"] for x in twenty)
        safe20 = statistics.mean(x["safe_rps"] for x in twenty)
        predicted = control["safe_rps"] / k20
        res["k20"], res["safe20_measured"], res["safe20_predicted_from_k"] = round(k20, 3), safe20, round(predicted, 2)
        res["capacity_ratio_measured"] = round(control["safe_rps"] / safe20, 3)
        res["a25_prediction"] = {"k": A25_K[0.20], "safe20_rps": round(control["safe_rps"] / A25_K[0.20], 2)}
        rules["2_k_predicts_capacity"] = abs(predicted - safe20) <= STEP_RPS
        res["prediction_error_rps"] = round(predicted - safe20, 2)
    else:
        rules["2_k_predicts_capacity"] = None
    return rules


def write_md(res, df, path):
    L = res["ladders"]
    section = "§6" if res["plan"] == "15" else "§5"
    lines = [f"# 1 pod με {res['plan']}% logins έναντι του κανονικού mix (Α40 {section})", "",
             f"Παράγεται από το `mix_capacity.py` (βήματα: `{Path(res['steps_csv']).name}`). Οι κανόνες δηλώθηκαν στο "
             f"`design_decisions.md` Α40 {section} πριν από τη μέτρηση.", "",
             "## Ανά σκάλα", "",
             "| Σκάλα | logins (μετρημένα) | safe (rps) | σπάσιμο (rps) | k, διάμεσος υγιών βημάτων | CPU ανά αίτημα | βήματα |",
             "|---|---|---|---|---|---|---|"]
    for name, x in L.items():
        share = f"{x['login_share_mean']:.1%}" if x["login_share_mean"] is not None else "?"
        lines.append(f"| {name} | {share} | {x['safe_rps']} | {x['slo_limit_rps']} | {x['k_median_healthy']} | "
                     f"{x['cpu_per_request_median_healthy']} | {x['steps']} |")
    lines += ["", "## Οι κανόνες", ""]
    if "k20" in res:
        lines += [f"- k₂₀ (μέσος των δύο διαμέσων): **{res['k20']}** (όριο σβησίματος {res['threshold']}; Α25 υπολογισμένο "
                  f"{res['a25_prediction']['k']}).",
                  f"- safe(20%) μετρημένο: **{res['safe20_measured']}** rps· από το k: safe(10%) / k₂₀ = "
                  f"**{res['safe20_predicted_from_k']}** rps (διαφορά {res['prediction_error_rps']:+} rps· Α25: "
                  f"{res['a25_prediction']['safe20_rps']} rps).",
                  f"- Λόγος χωρητικότητας safe(10%) / safe(20%): {res['capacity_ratio_measured']}."]
    if "pred_k" in res:
        lines += [f"- k₁₅ (μέσος των δύο διαμέσων): **{res['k15']}** (Α25 υπολογισμένο {res['a25_k']}· ξεχωρίζει από τον "
                  f"θόρυβο, > {res['threshold']}: {'ναι' if res['k15_stands_out'] else 'όχι'}).",
                  f"- safe(15%) μετρημένο: **{res['safe15_measured']}** rps· ο έλεγχος (10%): {res['control_safe']} rps.",
                  f"- Πρόβλεψη από το k: {res['control_safe']} / k₁₅ = **{res['pred_k']}** rps "
                  f"(διαφορά {res['err_k_rps']:+} rps).",
                  f"- Πρόβλεψη από το k^α (α = {res['alpha_from_s5']}, §5): **{res['pred_alpha']}** rps "
                  f"(διαφορά {res['err_alpha_rps']:+} rps).",
                  f"- Λόγος χωρητικότητας safe(10%) / safe(15%): {res['capacity_ratio_measured']}· το α που βγαίνει από "
                  f"αυτή τη μέτρηση: {res['alpha_implied']}."]
    for rule, ok in res["rules"].items():
        lines.append(f"- Κανόνας {rule}: **{'ναι' if ok else ('όχι' if ok is False else 'δεν κρίνεται')}**")
    lines += ["", "## Όλα τα βήματα", "",
              "| Σκάλα | ρυθμός | ingress rps | p95 (s) | σφάλματα | CPU/αίτημα | k | logins | throttled | lag p99 (s) | k6 dropped |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
    f = lambda v, s: s.format(v) if pd.notna(v) else "?"
    for _, r in df.iterrows():
        lines.append(f"| {r['ladder']} | {r['rate']} | {f(r.get('throughput'), '{:.1f}')} | "
                     f"{f(r.get('latency_p95'), '{:.3f}')} | {f(r.get('error_rate'), '{:.2%}')} | "
                     f"{f(r.get('cpu_per_request'), '{:.4f}')} | {f(r.get('k'), '{:.2f}')} | "
                     f"{f(r.get('login_share'), '{:.1%}')} | {f(r.get('throttled'), '{:.0%}')} | "
                     f"{f(r.get('lag_p99_max'), '{:.3f}')} | {f(r.get('k6_dropped'), '{:.0f}')} |")
    path.write_text("\n".join(lines) + "\n")
    print(f"wrote {path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--plan", choices=sorted(PLANS), default="20", help="20: A40 §5; 15: A40 §6")
    parser.add_argument("--report", help="a steps csv: apply the rules again, no measurement")
    args = parser.parse_args()
    if args.report:
        report(args.report)
        return
    make_token_pool()
    run = Run(PLANS[args.plan]["step"])
    print(f"{datetime.now():%H:%M:%S} plan {args.plan}, steps -> {run.steps_csv}", flush=True)
    try:
        for name, share, start in PLANS[args.plan]["ladders"]:
            run.ladder(name, share, start)
    finally:
        print(f"\n{datetime.now():%H:%M:%S} leaving one fresh pod", flush=True)
        restart_and_wait(1)
    report(run.steps_csv)


if __name__ == "__main__":
    main()
