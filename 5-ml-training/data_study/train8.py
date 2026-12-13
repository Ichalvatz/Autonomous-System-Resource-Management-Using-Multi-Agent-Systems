#!/usr/bin/env python3
"""
A47 (13/12, declared before any training): the health model for 1-8 pods, v16's method on the repeated collections.

Data: data_study/healthy_run{1,2,3}.csv (A37, 1-5 pods) and healthy_p678_run{1,2,3}.csv (A46, 6-8); collection k =
run k of both.
Table (safe at 0.25 s): 1-5 capacity_table.json; 6-8 the slow ladders' A(N) (pods8_report.py section 7).
Per count N the readings with p95 <= 0.25 s, errors <= 0.1%, every pod ready and a throughput in [bottom(N), safe(N)]:
  bottom(1) = 1 rps; bottom(N) = safe(N-1) - 0.5 x safe(1) for N = 2..6 (v16's d0.5);
  bottom(N) = top(N-1) - DEADBAND for N = 7, 8, top(N-1) = the highest reading of N-1's cut (all collections);
  DEADBAND = 19.9 rps, the largest ramp lag measured on 6-8 pods (A46).
The model: train_health_baseline.search as it is (gamma grid, nu, selection rule), with the range probes of A31 whose
margins (A28: EDGE 5%, ABOVE 10%, WASTE 20% of the load) are each capped so that none reaches into a neighbouring
count's band past that band's own edge margin:
  e_lo(N), e_hi(N) = min(EDGE x the edge, a quarter of the band's width in the data);
  a(N) = min(10% of top(N), top(N+1) - e_hi(N+1) - top(N))   (the last count: 10%);
  w(N) = min(20% of bottom(N), bottom(N) - bottom(N-1) - e_lo(N-1)).
Judged as in A37: probes and monotonicity; the model's deadband of each step >= the ramp lag (the larger of the two
counts); no load healthy for N and N+2 except 6 and 8 (reported); held-out across collections and each collection
alone (reported). If a deadband falls short only because the model's band of N-1 ends below its data: once,
bottom(N) = the model's top(N-1) - DEADBAND, and train again.

  .venv/bin/python3 5-ml-training/data_study/train8.py [--margins]   -> data_study/train8.md / train8.json
      --margins: print the data bands and the probe margins only (no training)
  The model -> data_study/candidates/p025_8pods/health_model.pkl
"""
import argparse
import json
import math
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ML = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ML))
sys.path.insert(0, str(ML.parent / "3-ai-agent"))
import train_health_baseline as tb  # noqa: E402
import nfr_metrics as nfr  # noqa: E402
import pods8_report  # noqa: E402
import study  # noqa: E402

PODS = list(range(1, 9))
LEVEL = nfr.SAFE_P95
D05 = 0.5
DEADBAND = 19.9
N_PLUS_2_ALLOWED = {"6&8"}
OUT_DIR = HERE / "candidates" / "p025_8pods"
REPORT, JSON = HERE / "train8.md", HERE / "train8.json"


def collections():
    out = []
    for pattern in ("healthy_run[0-9].csv", "healthy_p678_run[0-9].csv"):
        for f in sorted(HERE.glob(pattern)):
            d = pd.read_csv(f)
            d["collection"] = int(f.stem.rsplit("run", 1)[1])
            d["segment"] = d["segment"].fillna("ramp")
            out.append(d)
    return pd.concat(out, ignore_index=True)


def table():
    t = json.loads((ML / "capacity_table.json").read_text())
    safe = {int(k): float(v["max_safe_rps"]) for k, v in t.items() if int(k) <= 5}
    a = pods8_report.a_points(pods8_report.ladders())
    safe.update({n: round(float(a[n]), 1) for n in (6, 7, 8)})
    return safe


def healthy_mask(data):
    return ((data["latency_p95"] <= LEVEL) & (data["error_rate"] <= nfr.SAFE_ERRORS)
            & (data["throughput"] >= tb.MIN_RPS)
            & (data["ready_replicas"] == data["replicas"]) & (data["replicas"] == data["replicas_set"]))


def cut(data, safe, override=None):
    """The training readings and the bottoms; override: {N: bottom} (the second pass)."""
    ok = data[healthy_mask(data)]
    lo, parts = {}, []
    for n in PODS:
        if override and n in override:
            lo[n] = override[n]
        elif n == 1:
            lo[n] = tb.MIN_RPS
        elif n <= 6:
            lo[n] = safe[n - 1] - D05 * safe[1]
        else:
            lo[n] = float(parts[-1]["throughput"].max()) - DEADBAND
        g = ok[(ok["replicas_set"] == n) & (ok["throughput"] >= lo[n]) & (ok["throughput"] <= safe[n])]
        parts.append(g)
    return pd.concat(parts, ignore_index=True), lo


def margins(health):
    bands = tb.bands_of(health)
    counts = sorted(bands)
    m = {}
    for n in counts:
        lo, hi = bands[n]
        q = 0.25 * (hi - lo)
        m[n] = {"e_lo": min(tb.EDGE * lo, q), "e_hi": min(tb.EDGE * hi, q)}
    for n in counts:
        lo, hi = bands[n]
        a = (tb.ABOVE - 1) * hi
        if n != counts[-1]:
            a = min(a, bands[n + 1][1] - m[n + 1]["e_hi"] - hi)
        m[n]["a"] = max(a, 0.0)
        if n != counts[0]:
            m[n]["w"] = max(min((1 - tb.WASTE) * lo, lo - bands[n - 1][0] - m[n - 1]["e_lo"]), 0.0)
        # The multiplicative margins of A28, for the comparison.
        m[n]["a28"] = {"e_lo": tb.EDGE * lo, "e_hi": tb.EDGE * hi, "a": (tb.ABOVE - 1) * hi, "w": (1 - tb.WASTE) * lo}
    return bands, m


def build_probes_rps(bundle, health):
    """tb.build_probes with the capped margins (same probes, same numbers 1-10)."""
    bands, m = margins(health)
    counts, probes = sorted(bands), []
    found = {n: tb.intervals(bundle, n) for n in counts}
    outer = {n: (iv[0][0], iv[-1][1]) if iv else (math.nan, math.nan) for n, iv in found.items()}

    def probe(no, label, n, loads, anomaly, p95=0.0, err=0.0):
        probes.append({"no": no, "label": label, "replicas": n, "rows": tb.rows_at(loads, n, p95, err),
                       "expect_anomaly": anomaly})

    for n in counts:
        lo, hi = bands[n]
        up, down = hi + m[n]["a"], lo - m[n].get("w", 0.0)
        probe(1, f"{n}p HEALTHY across the band {lo + m[n]['e_lo']:.1f}-{hi - m[n]['e_hi']:.1f} rps", n,
              tb.between(lo + m[n]["e_lo"], hi - m[n]["e_hi"]), False)
        probes.append({"no": 2, "label": f"{n}p ONE healthy interval (no hole, no island)", "replicas": n,
                       "intervals": found[n]})
        probe(3, f"{n}p ABOVE the band (>= {up:.1f} rps)", n, tb.between(up, tb.SCAN[-1]), True)
        if n > counts[0]:
            probe(4, f"{n}p WASTE (<= {down:.1f} rps)", n, tb.between(tb.SCAN[0], down), True)
        probe(5, f"{n}p NFR p95 {nfr.NFR_P95:g}s at every load", n, tb.SCAN, True, p95=nfr.NFR_P95)
        probe(6, f"{n}p NFR {100 * nfr.NFR_ERRORS:g}% errors at every load", n, tb.SCAN, True, err=nfr.NFR_ERRORS)
        if n < counts[-1]:
            top = min(outer[n][1], up) if outer[n][1] == outer[n][1] else up
            probe(7, f"{n + 1}p AFTER scale-up from {n} ({top:.1f}-{up:.1f} rps)", n + 1, tb.between(top, up), False)
        if n > counts[0]:
            bottom = max(outer[n][0], down) if outer[n][0] == outer[n][0] else down
            probe(8, f"{n - 1}p AFTER scale-down from {n} ({down:.1f}-{bottom:.1f} rps)", n - 1,
                  tb.between(down, bottom), False)
        if n == counts[0]:
            probe(9, f"{n}p IDLE {(1 + tb.EDGE) * tb.MIN_RPS:.2f}-{tb.IDLE_TOP:g} rps", n,
                  tb.between((1 + tb.EDGE) * tb.MIN_RPS, tb.IDLE_TOP), False)
        for label, p95, err in tb.MEASURED_FAULTS:
            probe(10, f"{n}p {label}", n, [(lo + hi) / 2], True, p95=p95, err=err)
    return probes


def judge(bands, lag):
    steps = []
    for n in PODS[:-1]:
        if n in bands and n + 1 in bands:
            dead = round(bands[n][1] - bands[n + 1][0], 1)
            need = max(x for x in (lag.get(n), lag.get(n + 1)) if x is not None)
            steps.append({"step": f"{n}|{n + 1}", "deadband": dead, "lag": need, "ok": dead >= need})
    n2 = {f"{n}&{n + 2}": round(bands[n][1] - bands[n + 2][0], 1)
          for n in PODS[:-2] if n in bands and n + 2 in bands and bands[n + 2][0] <= bands[n][1]}
    return {"steps": steps, "n_and_n_plus_2": n2, "c": all(s["ok"] for s in steps),
            "b": all(k in N_PLUS_2_ALLOWED for k in n2)}


def run(data, safe, lag, override=None):
    health, lo = cut(data, safe, override)
    best, bundle, results = study.train(health, LEVEL)
    bands = {int(k): v for k, v in bundle["bands"].items()}
    return {"health": health, "lo": lo, "best": best, "bundle": bundle, "results": results, "bands": bands,
            "judge": judge(bands, lag)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--margins", action="store_true")
    args = ap.parse_args()
    tb.build_probes = build_probes_rps
    data = collections()
    safe = table()
    lag = study.ramp_lag(data)
    health, lo = cut(data, safe)
    bands, m = margins(health)
    print(f"table {safe}\nramp lag {lag}\nbottoms {({n: round(v, 1) for n, v in lo.items()})}")
    for n in sorted(bands):
        a28 = m[n]["a28"]
        print(f"  {n}: data band {bands[n][0]:.1f}-{bands[n][1]:.1f} ({(health['replicas_set'] == n).sum()} readings); "
              f"e_lo {m[n]['e_lo']:.2f} (A28 {a28['e_lo']:.2f}) e_hi {m[n]['e_hi']:.2f} ({a28['e_hi']:.2f}) "
              f"a {m[n]['a']:.2f} ({a28['a']:.2f}) w {m[n].get('w', float('nan')):.2f} ({a28['w']:.2f})")
    if args.margins:
        return

    first = run(data, safe, lag)
    passes = [first]
    j = first["judge"]
    if not j["c"]:
        override = {}
        for s in j["steps"]:
            n = int(s["step"].split("|")[1])
            if not s["ok"] and n >= 7 and first["bands"][n - 1][1] < first["lo"][n] + DEADBAND:
                override[n] = first["bands"][n - 1][1] - DEADBAND
        if override:
            passes.append(run(data, safe, lag, override))
    final = passes[-1]
    best, bundle, health = final["best"], final["bundle"], final["health"]
    model_ok = best["probe_failures"] == 0 and best["monotone"]
    across = study.across_collections(health, LEVEL, best["gamma"])
    per = {}
    for k in sorted(health["collection"].unique()):
        b1, bun1, _ = study.train(health[health["collection"] == k].reset_index(drop=True), LEVEL)
        per[int(k)] = {"gamma": b1["gamma"], "probe_failures": b1["probe_failures"], "failed": b1["failed"][:4],
                       "bands": {int(n): v for n, v in bun1["bands"].items()}}
    if model_ok:
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        bundle.update(trained_at=pd.Timestamp.now().isoformat(timespec="seconds"), n_train=len(health),
                      study="A47 p025_8pods", capacity=safe)
        joblib.dump(bundle, OUT_DIR / "health_model.pkl")

    out = {"table": safe, "ramp_lag": lag, "passes": [], "across": across, "per_collection": per, "model_ok": model_ok,
           "saved": model_ok}
    for p in passes:
        out["passes"].append({"bottoms": {n: round(v, 1) for n, v in p["lo"].items()}, "gamma": p["best"]["gamma"],
                              "probe_failures": p["best"]["probe_failures"], "failed": p["best"]["failed"],
                              "monotone": p["best"]["monotone"], "held_out_wakes": p["best"]["held_out_wakes"],
                              "held_out_flagged": p["best"]["held_out_flagged"],
                              "margin_over_noise": p["best"]["margin_over_noise"],
                              "support_vectors": p["best"]["support_vectors"], "bands": p["bands"],
                              "n_train": {int(n): int((p["health"]["replicas_set"] == n).sum()) for n in PODS},
                              "judge": p["judge"],
                              "gammas": [{k: r[k] for k in ("gamma", "probe_failures", "monotone", "held_out_wakes",
                                                            "margin_over_noise")} | {"failed": r["failed"][:3]}
                                         for r in p["results"]]})
    JSON.write_text(json.dumps(out, indent=1, default=str))
    write_md(out, m, bands)


def write_md(out, m, data_bands):
    L = ["# A47: the health model for 1–8 pods (declared before training)", "",
         "Made by `train8.py`. v16's method (train_health_baseline.search) with the probe margins capped at the "
         "neighbouring bands; the rule is in design_decisions.md A47.", "",
         f"Table (safe at 0.25 s, rps): {out['table']}. Ramp lag (rps): {out['ramp_lag']}.", "",
         "## Probe margins (rps; A28's multiplicative margins in brackets)", "",
         "| Pods | Data band | e_lo | e_hi | Above a | Waste w |", "|---|---|---|---|---|---|"]
    for n in sorted(data_bands):
        a = m[n]["a28"]
        w = f"{m[n]['w']:.1f} ({a['w']:.1f})" if "w" in m[n] else "–"
        L.append(f"| {n} | {data_bands[n][0]:.1f}–{data_bands[n][1]:.1f} | {m[n]['e_lo']:.2f} ({a['e_lo']:.2f}) | "
                 f"{m[n]['e_hi']:.1f} ({a['e_hi']:.1f}) | {m[n]['a']:.1f} ({a['a']:.1f}) | {w} |")
    for i, p in enumerate(out["passes"], 1):
        j = p["judge"]
        L += ["", f"## Pass {i}", "",
              f"Bottoms: {p['bottoms']}. Training readings per count: {p['n_train']}.", "",
              f"Chosen γ {p['gamma']}: probe failures {p['probe_failures']} {p['failed'][:6]}, monotone {p['monotone']}, "
              f"held-out (up ↔ down) wakes {p['held_out_wakes']} ({p['held_out_flagged']} flagged), margin / noise "
              f"{p['margin_over_noise']}, {p['support_vectors']} support vectors.", "",
              "| Pods | Model band (rps) |", "|---|---|"]
        L += [f"| {n} | {b[0]:g}–{b[1]:g} |" for n, b in sorted(p["bands"].items())]
        L += ["", "| Step | Model deadband | Ramp lag (need) | ≥ |", "|---|---|---|---|"]
        L += [f"| {s['step']} | {s['deadband']:g} | {s['lag']:g} | {'✓' if s['ok'] else '✗'} |" for s in j["steps"]]
        L += ["", f"N and N+2 both healthy: {j['n_and_n_plus_2'] or 'none'} (allowed: 6&8).", "",
              "Every γ of the grid:", "", "| γ | Probe failures | Monotone | Held-out wakes | Margin / noise | First failures |",
              "|---|---|---|---|---|---|"]
        L += [f"| {g['gamma']} | {g['probe_failures']} | {g['monotone']} | {g['held_out_wakes']} | "
              f"{g['margin_over_noise']} | {'; '.join(g['failed'])} |" for g in p["gammas"]]
    L += ["", "## Held-out across collections (train on the other two, wakes = 3 flagged readings in a row)", "",
          "| Collection | Wakes | Flagged / readings |", "|---|---|---|"]
    L += [f"| {k} | {v['wakes']} | {v['flagged']}/{v['readings']} |" for k, v in out["across"].items()]
    L += ["", "## Each collection alone", "", "| Collection | γ | Probe failures | Bands (rps) |", "|---|---|---|---|"]
    for k, p in out["per_collection"].items():
        L.append(f"| {k} | {p['gamma']} | {p['probe_failures']} {p['failed'][:2] if p['probe_failures'] else ''} | "
                 + " / ".join(f"{a:g}–{b:g}" for a, b in (p["bands"][n] for n in sorted(p["bands"]))) + " |")
    L += ["", f"Model criteria (probes + monotone): {'PASS' if out['model_ok'] else 'FAIL'}; saved: {out['saved']}.", ""]
    REPORT.write_text("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
