#!/usr/bin/env python3
"""
The latency-load curve with a slow ladder, from well below to above the NFR, per pod count; and the safe level as a
share p of capacity (A44, topic 5 of the supervisors' meeting of 7/12; the rule was written before the measurement).

Each repetition, for N = 1..5 pods: fresh pods, 60 s idle, then constant rates (open model, constant_rate.js, the mix
of lib/mix.js) at shares of v15's capacity (capacity_table.json slo_limit_rps: 68.7 / 141.2 / 199.9 / 257.4 / 302.4):
50%, 70%, then 76% .. 130% every 2%, 90 s each. Per step: three ingress readings whose 1 m window lies inside the step
(+60 / +75 / +89 s; +89 is the step's value, as in capacity_discovery.py), k6's own p95, errors, CPU, dropped, the
power source. A pod count stops after the first step with p95 > 1 s (ingress or k6) or errors > 5%.

No LLM; the detector must be off and no HPA / ScaledObject may exist.
  python3 5-ml-training/data_study/latency_curve.py --run 1 [--pods 1,2,3,4,5]   -> data_study/latency_curve/run1.csv
  python3 5-ml-training/data_study/latency_curve.py --check                       -> one 30 s step at 10 rps, printed
  python3 5-ml-training/data_study/latency_curve.py --report                      -> data_study/latency_curve.md
Topic 8 (12/12, up to 8 pods): --cap-file adds the C̄(N) of counts not in capacity_table.json ({"6": {"slo_limit_rps":
...}}), and --stem names the output (latency_curve/<stem>.csv), so the run<N>.csv files of A44 are not touched:
  python3 5-ml-training/data_study/latency_curve.py --run 1 --pods 6,7,8 --cap-file ../capacity_runs/p678_mean.json \
      --stem p678_run1
"""
import argparse
import csv
import json
import statistics as st
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ML = HERE.parent
sys.path.insert(0, str(ML))
from k6_driver import make_token_pool, nfr_metrics, restart_and_wait, run_k6, scale  # noqa: E402

OUT = HERE / "latency_curve"
REPORT = HERE / "latency_curve.md"
CAP = {int(n): v["slo_limit_rps"] for n, v in json.loads((ML / "capacity_table.json").read_text()).items()}
SHARES = [0.50, 0.70] + [round(0.76 + 0.02 * i, 2) for i in range(28)]   # 0.76 .. 1.30
STEP_S, IDLE_S, READ_AT = 90, 60, (60, 75, 89)
STOP_P95, STOP_ERR = 1.0, 0.05
NFR_P95, NFR_ERR = nfr_metrics.NFR_P95, nfr_metrics.NFR_ERRORS
LEVELS = (0.25, 0.35, 0.5, 1.0)


def power():
    out = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True).stdout
    return "AC" if "AC Power" in out else "BATTERY"


def wait_for_ac():
    """Added 10/12 23:05 after the charger dropped at 23:00 in repetition 1 (no valid step was lost): a step runs only
    on AC power, and after a battery spell the machine idles 60 s first."""
    if power() == "AC":
        return
    print("  on battery: waiting for AC power", flush=True)
    while power() != "AC":
        time.sleep(30)
    print("  AC power back", flush=True)
    time.sleep(IDLE_S)


class PowerWatch:
    """Samples the power source every 5 s during a step: one battery sample marks the whole step."""

    def __init__(self):
        self.battery, self._stop = False, threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        while not self._stop.is_set():
            if power() != "AC":
                self.battery = True
            self._stop.wait(5)

    def __enter__(self):
        self._t.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._t.join()


def preflight():
    busy = subprocess.run(["pgrep", "-f", "anomaly_detector|k6 run|run_experiment|full_campaign"], capture_output=True,
                          text=True).stdout.strip()
    hpa = subprocess.run(["kubectl", "get", "hpa,scaledobject", "-A", "--no-headers"], capture_output=True,
                         text=True).stdout.strip()
    if busy or hpa:
        sys.exit(f"not clean: processes [{busy}] autoscalers [{hpa}]")


def step(rep, n, share, rate, k6_log):
    started = time.time()
    with PowerWatch() as watch:
        k6 = run_k6("constant_rate.js", {"RATE": f"{rate:.1f}", "DURATION": f"{STEP_S}s"}, k6_log)
    row = {"rep": rep, "pods": n, "share": share, "rate": rate, "time": datetime.now().strftime("%H:%M:%S"),
           "power": "BATTERY" if watch.battery or power() != "AC" else "AC"}
    for t in READ_AT:
        r = nfr_metrics.fetch_reading(at=started + t) or {}
        row[f"tp_{t}"] = r.get("throughput")
        row[f"p95_{t}"] = r.get("latency_p95")
        row[f"err_{t}"] = r.get("error_rate")
        if t == READ_AT[-1]:
            row.update(replicas=r.get("replicas"), ready=r.get("ready_replicas"), cpu=r.get("avg_cpu_per_pod"))
    row.update(k6)
    return row


def stop(row):
    p95, err = row.get(f"p95_{READ_AT[-1]}"), row.get(f"err_{READ_AT[-1]}")
    return ((p95 is not None and p95 > STOP_P95) or (err is not None and err > STOP_ERR)
            or row.get("k6_p95", 0) > STOP_P95 or row.get("k6_failed_rate", 0) > STOP_ERR or not row.get("k6_requests"))


def save(rows, path):
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


def measure(rep, pods, stem=None):
    preflight()
    OUT.mkdir(exist_ok=True)
    path = OUT / f"{stem or f'run{rep}'}.csv"
    if path.exists():
        path.rename(path.with_name(f"run{rep}.{datetime.now():%Y%m%d_%H%M%S}.csv"))
    k6_log = ML / "runs" / f"latency_curve_run{rep}_{datetime.now():%Y%m%d_%H%M}.k6.log"
    make_token_pool()
    rows = []
    for n in pods:
        print(f"\n=== repetition {rep}, {n} pod(s): fresh pods; capacity (v15) {CAP[n]} rps ===", flush=True)
        wait_for_ac()
        if not restart_and_wait(n):
            print("  pods not ready in time; going on", flush=True)
        time.sleep(IDLE_S)
        for share in SHARES:
            while True:   # a step with any battery sample is kept (marked) and repeated on AC power
                wait_for_ac()
                row = step(rep, n, share, round(share * CAP[n], 1), k6_log)
                rows.append(row)
                save(rows, path)
                if row["power"] == "AC":
                    break
                print(f"  {share:.0%}: battery during the step, repeating it on AC power", flush=True)
            f = lambda x: "-" if x is None else f"{x:.3f}"
            print(f"  {share:.0%} {row['rate']:6.1f} rps: got {row.get('tp_89') or 0:6.1f}, ingress p95 "
                  f"{f(row['p95_60'])} / {f(row['p95_75'])} / {f(row['p95_89'])} s, errors "
                  f"{100 * (row.get('err_89') or 0):.2f}%, k6 p95 {f(row.get('k6_p95'))} s, dropped "
                  f"{row.get('k6_dropped', '?')}, ready {row.get('ready')}, {row['power']}", flush=True)
            if stop(row):
                print("  stop: p95 > 1 s or errors > 5%", flush=True)
                break
    scale(1)
    print(f"\ndone: {path}", flush=True)


def check():
    preflight()
    make_token_pool()
    started = time.time()
    k6 = run_k6("constant_rate.js", {"RATE": "10", "DURATION": "30s"}, ML / "runs" / "latency_curve_check.k6.log")
    print("k6:", k6)
    print("ingress at +29 s:", nfr_metrics.fetch_reading(at=started + 29), "power:", power())


# ---------- report (the rule of A44) ----------

def load():
    rows = []
    for path in sorted(OUT.glob("run[0-9].csv")):
        for r in csv.DictReader(open(path)):
            for k, v in r.items():
                if k not in ("time", "power"):
                    r[k] = float(v) if v not in ("", None) else None
            r["rep"], r["pods"] = int(r["rep"]), int(r["pods"])
            rows.append(r)
    return rows


def breaks(r):
    p, e = r.get("p95_89"), r.get("err_89")
    return p is None or p > NFR_P95 or (e or 0) > NFR_ERR


def any_reading_breaks(r):
    return any((r.get(f"p95_{t}") is None or r[f"p95_{t}"] > NFR_P95 or (r.get(f"err_{t}") or 0) > NFR_ERR)
               for t in READ_AT)


def crossing(steps, level, key):
    """The rate where the p95 first passes the level, linear between the last step below and the first above."""
    prev = None
    for s in steps:
        v = s.get(key)
        if v is None:
            continue
        if v > level:
            if prev is None or v <= prev[1]:
                return s["rate"]
            return prev[0] + (level - prev[1]) / (v - prev[1]) * (s["rate"] - prev[0])
        prev = (s["rate"], v)
    return None


def interp(steps, rate, key):
    pts = [(s["rate"], s[key]) for s in steps if s.get(key) is not None]
    for (r0, v0), (r1, v1) in zip(pts, pts[1:]):
        if r0 <= rate <= r1:
            return v0 + (rate - r0) / (r1 - r0) * (v1 - v0)
    return None


def report():
    rows = [r for r in load()]
    battery = [r for r in rows if r["power"] != "AC"]
    rows = [r for r in rows if r["power"] == "AC"]
    reps = sorted({r["rep"] for r in rows})
    pods = sorted({r["pods"] for r in rows})
    series = {(rep, n): sorted((r for r in rows if r["rep"] == rep and r["pods"] == n), key=lambda r: r["rate"])
              for rep in reps for n in pods}
    f = lambda x, d=3: "–" if x is None else f"{x:.{d}f}"
    out = ["# The latency-load curve and the safe level as a share of capacity (A44)", "",
           f"Repetitions {reps}; steps on AC power {len(rows)}, on battery (left out) {len(battery)}. v15's capacity "
           f"C̄(N) = {', '.join(f'{CAP[n]}' for n in pods)} rps. Ingress p95 = the +89 s reading (1 m window inside the "
           "step); k6 p95 = the client's, over the whole 90 s step.", ""]

    out += ["## 1. The curve: p95 by share of v15's capacity (ingress +89 s; k6 in brackets)", ""]
    for n in pods:
        out += [f"**{n} pod(s)** (C̄ = {CAP[n]} rps)", "",
                "| Share | Rate | " + " | ".join(f"Rep {rep}" for rep in reps) + " | Within the step (+60 → +89), rep 1 |",
                "|---|---|" + "---|" * len(reps) + "---|"]
        for share in SHARES:
            cells, rate, within = [], None, "–"
            for rep in reps:
                s = next((x for x in series[(rep, n)] if abs(x["share"] - share) < 1e-6), None)
                if s:
                    rate = s["rate"]
                    cells.append(f"{f(s['p95_89'])} ({f(s.get('k6_p95'))})" + (" ✗" if breaks(s) else ""))
                    if rep == reps[0]:
                        within = f"{f(s['p95_60'])} → {f(s['p95_89'])}"
                else:
                    cells.append("–")
            if rate is not None:
                out.append(f"| {share:.0%} | {rate} | " + " | ".join(cells) + f" | {within} |")
        out.append("")

    out += ["## 2. Where the p95 passes 0.25 / 0.35 / 0.5 / 1.0 s (rps, linear between steps)", "",
            "| Pods | Rep | " + " | ".join(f"{lv} s" for lv in LEVELS) + " | 0.25→0.35 | 0.35→0.5 | (k6) 0.25→0.35 | "
            "(k6) 0.35→0.5 |", "|---|---|" + "---|" * (len(LEVELS) + 4)]
    gaps = {"ing": ([], []), "k6": ([], [])}
    for n in pods:
        for rep in reps:
            s = series[(rep, n)]
            c = {lv: crossing(s, lv, "p95_89") for lv in LEVELS}
            k = {lv: crossing(s, lv, "k6_p95") for lv in LEVELS}
            d = lambda a, b: (b - a) if a is not None and b is not None else None
            g1, g2, k1, k2 = d(c[0.25], c[0.35]), d(c[0.35], c[0.5]), d(k[0.25], k[0.35]), d(k[0.35], k[0.5])
            for lst, v in ((gaps["ing"][0], g1), (gaps["ing"][1], g2), (gaps["k6"][0], k1), (gaps["k6"][1], k2)):
                if v is not None:
                    lst.append(v / CAP[n])
            pct = lambda v: "–" if v is None else f"{v:.1f} ({v / CAP[n]:.1%})"
            out.append(f"| {n} | {rep} | " + " | ".join(f(c[lv], 1) for lv in LEVELS) +
                       f" | {pct(g1)} | {pct(g2)} | {pct(k1)} | {pct(k2)} |")
    out.append("")
    for name, (a, b) in gaps.items():
        if a and b:
            out.append(f"- {'Ingress' if name == 'ing' else 'k6'}: 0.25→0.35 s spans a median {st.median(a):.1%} of "
                       f"capacity ({min(a):.1%}–{max(a):.1%}); 0.35→0.5 s a median {st.median(b):.1%} "
                       f"({min(b):.1%}–{max(b):.1%}).")
    out.append("")

    out += ["## 3. Capacity: the first step whose +89 reading breaks the NFR", "",
            "| Pods | " + " | ".join(f"Rep {rep}" for rep in reps) + " | C'(N) mean | v15 C̄(N) | C' / C̄ |",
            "|---|" + "---|" * (len(reps) + 3)]
    cap = {}
    for n in pods:
        vals = [next((s["rate"] for s in series[(rep, n)] if breaks(s)), None) for rep in reps]
        known = [v for v in vals if v is not None]
        cap[n] = st.mean(known) if known else None
        out.append(f"| {n} | " + " | ".join(f(v, 1) for v in vals) + f" | {f(cap[n], 1)} | {CAP[n]} | "
                   f"{'–' if cap[n] is None else f'{cap[n] / CAP[n]:.2f}'} |")
    out.append("")

    def p_of(base, bad):
        """The largest share p (0.5% grid) such that no step at a rate <= p x base(N) has a bad reading, any rep / N."""
        best = None
        for i in range(0, 161):
            p = 0.50 + 0.005 * i
            if any(bad(s) for (rep, n), ss in series.items() if base.get(n) for s in ss if s["rate"] <= p * base[n]):
                break
            best = p
        return best

    k6_bad = lambda s: s.get("k6_p95") is None or s["k6_p95"] > NFR_P95 or (s.get("k6_failed_rate") or 0) > NFR_ERR
    p_main = p_of(cap, any_reading_breaks)
    out += ["## 4. p: the largest share of capacity with no reading above the NFR, in every repetition and pod count", "",
            f"- **Ingress, any of the three readings, against C'(N): p = {f(p_main, 3)}**",
            f"- Ingress, against v15's C̄(N): p = {f(p_of(CAP, any_reading_breaks), 3)}",
            f"- k6 p95, against C'(N): p = {f(p_of(cap, k6_bad), 3)}", ""]

    if p_main is not None:
        lv = [interp(series[(rep, n)], p_main * cap[n], "p95_89") for rep in reps for n in pods if cap.get(n)]
        lv = [v for v in lv if v is not None]
        if lv:
            out += ["## 5. The latency level this gives (the number that is 0.25 s today)", "",
                    f"- p95 at p × C'(N): median {st.median(lv):.3f} s, range {min(lv):.3f}–{max(lv):.3f} "
                    f"({len(lv)} rep × pod count); as a share of the NFR: {st.median(lv) / NFR_P95:.0%}.", ""]
    REPORT.write_text("\n".join(out))
    print("\n".join(out))


def posthoc():
    """After the data (11/12), NOT part of A44's declared rule: what sets p, how often a step breaks the NFR by share,
    the first steps after fresh pods, and the same rule for other objectives (0.30 / 0.40 / 0.50 s)."""
    rows = [r for r in load() if r["power"] == "AC"]
    reps, pods = sorted({r["rep"] for r in rows}), sorted({r["pods"] for r in rows})
    series = {(rep, n): sorted((r for r in rows if r["rep"] == rep and r["pods"] == n), key=lambda r: r["rate"])
              for rep in reps for n in pods}
    for ss in series.values():
        for i, s in enumerate(ss):
            s["index"] = i                       # 0 = the first step after fresh pods and 60 s idle

    def bad(s, nfr):
        return any(s.get(f"p95_{t}") is None or s[f"p95_{t}"] > nfr or (s.get(f"err_{t}") or 0) > NFR_ERR
                   for t in READ_AT)

    def capacity(nfr):
        cap = {}
        for n in pods:
            vals = [next((s["rate"] for s in series[(rep, n)]
                          if s.get("p95_89") is None or s["p95_89"] > nfr or (s.get("err_89") or 0) > NFR_ERR), None)
                    for rep in reps]
            have = sum(1 for rep in reps if series[(rep, n)])     # repetitions 4-7 (12/12) have 1 pod only
            vals = [v for v in vals if v is not None]
            cap[n] = st.mean(vals) if vals and len(vals) == have else None
        return cap

    def p_and_binding(nfr, cap):
        best, binding = None, None
        for i in range(0, 161):
            p = 0.50 + 0.005 * i
            hit = [(rep, n, s) for (rep, n), ss in series.items() if cap.get(n) for s in ss
                   if s["rate"] <= p * cap[n] and bad(s, nfr)]
            if hit:
                binding = hit
                break
            best = p
        return best, binding

    f = lambda x, d=3: "–" if x is None else f"{x:.{d}f}"
    out = ["# The latency-load curve: checks after the data (not part of A44's declared rule)", "",
           "Made by `latency_curve.py --posthoc` from the same runs (`latency_curve/run{1,2,3}.csv`, AC only).", ""]

    cap = capacity(NFR_P95)
    p, binding = p_and_binding(NFR_P95, cap)
    out += ["## 1. What sets p", "", f"p = {f(p)}. The first steps that break the NFR at a higher p:", ""]
    for rep, n, s in binding:
        readings = " / ".join(f(s.get(f"p95_{t}")) for t in READ_AT)
        out.append(f"- rep {rep}, {n} pod(s): {s['rate']} rps = {s['rate'] / cap[n]:.1%} of C'(N) "
                   f"({s['share']:.0%} of v15's), ingress {readings} s, k6 {f(s.get('k6_p95'))} s, "
                   f"step {s['index'] + 1} after fresh pods")
    out.append("")

    bands = [(0, .7), (.7, .8), (.8, .85), (.85, .9), (.9, .95), (.95, 1.0), (1.0, 1.05), (1.05, 1.1), (1.1, 1.3)]
    out += ["## 2. How often a step breaks the NFR (any of its three ingress readings), by share of C'(N)", "",
            "| Share of C'(N) | Steps | Broke the NFR | Share broken | Median p95 (+89) |", "|---|---|---|---|---|"]
    allsteps = [(s["rate"] / cap[n], s) for (rep, n), ss in series.items() for s in ss]
    for lo, hi in bands:
        v = [s for x, s in allsteps if lo <= x < hi]
        if v:
            k = sum(bad(s, NFR_P95) for s in v)
            out.append(f"| {lo:.0%}–{hi:.0%} | {len(v)} | {k} | {k / len(v):.0%} | "
                       f"{st.median(s['p95_89'] for s in v if s.get('p95_89') is not None):.3f} |")
    out.append("")

    early = [(rep, n, s) for (rep, n), ss in series.items() for s in ss if s["rate"] / cap[n] < 0.80]
    hot = [(rep, n, s) for rep, n, s in early if (s.get("p95_89") or 0) > 0.28 or bad(s, 0.30)]
    out += ["## 3. Steps below 80% of capacity with a p95 above 0.28–0.30 s (the fresh-pod question)", "",
            f"{len(hot)} of {len(early)} steps below 80%:", ""]
    for rep, n, s in hot:
        out.append(f"- rep {rep}, {n} pod(s), {s['rate'] / cap[n]:.0%} of C'(N), step {s['index'] + 1} after fresh "
                   f"pods: ingress {' / '.join(f(s.get(f'p95_{t}')) for t in READ_AT)} s")
    out.append("")

    out += ["## 4. The same rule for other objectives", "",
            "| NFR | C'(N) for 1–5 pods (rps) | p | p95 at p × C'(N), median (range) | as a share of the NFR |",
            "|---|---|---|---|---|"]
    for nfr in (0.30, 0.35, 0.40, 0.50):
        c = capacity(nfr)
        if any(v is None for v in c.values()):
            out.append(f"| {nfr} s | not reached in every repetition | | | |")
            continue
        pn, _ = p_and_binding(nfr, c)
        lv = [interp(series[(rep, n)], pn * c[n], "p95_89") for rep in reps for n in pods] if pn else []
        lv = [v for v in lv if v is not None]
        out.append(f"| {nfr} s | {' / '.join(f'{c[n]:.1f}' for n in pods)} | {f(pn)} | "
                   f"{st.median(lv):.3f} ({min(lv):.3f}–{max(lv):.3f}) | {st.median(lv) / nfr:.0%} |")
    out.append("")
    (HERE / "latency_curve_posthoc.md").write_text("\n".join(out))
    print("\n".join(out))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", type=int)
    ap.add_argument("--pods", default="1,2,3,4,5")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--posthoc", action="store_true")
    ap.add_argument("--cap-file", help="JSON with the C̄(N) (slo_limit_rps) of counts not in capacity_table.json")
    ap.add_argument("--stem", help="the output's name stem (default run<N>)")
    a = ap.parse_args()
    if a.cap_file:
        extra = json.loads(Path(a.cap_file).read_text())
        CAP.update({int(n): v["slo_limit_rps"] for n, v in extra.items() if int(n) not in CAP})
    if a.posthoc:
        posthoc()
    elif a.check:
        check()
    elif a.report:
        report()
    elif a.run:
        measure(a.run, [int(x) for x in a.pods.split(",")], a.stem)
    else:
        ap.error("--run N, --check or --report")


if __name__ == "__main__":
    main()
