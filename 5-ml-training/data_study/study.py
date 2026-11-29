#!/usr/bin/env python3
"""
The training-data study (design_decisions.md A37, 2026-11-27; the supervisors' meeting, topic 2): repeated collections,
the safe level (0.25 s or 0.3325 s = 5% below the NFR) and the overlap of the bands, judged by the rule declared in A37
before any of these models was trained.

Input: data_study/healthy_run<N>.csv (collect_3x.sh: each a superset of every candidate band). Each candidate is a cut
of the same readings: per pod count N, the readings with p95 <= the level, errors <= 0.1%, every pod ready, and a
throughput in [bottom(N), safe(N)]:
  safe(N)   the capacity table at that level (capacity_table.json for 0.25 s; capacity_levels.json for 0.3325 s);
  bottom(1) 1 rps (and the 1-pod low-end holds); bottom(N) = r x safe(N-1) (r 0.7 = v15, 0.8, 0.9) or
            safe(N-1) - d x safe(1) (d 0.3, 0.5).
The model is v15's method as it is (train_health_baseline.search: the range probes of A31, the gamma grid of A35, the
selection rule), on the collections together. Then, per candidate:
  - the model's bands, the deadband of each step (top(N) - bottom(N+1)), whether any load is healthy for N and N+2;
  - the ramp lag of each count in the collections (95th percentile of |throughput up - throughput down| at the same k6
    target), against the deadband (rule 3c);
  - held-out across collections: train on the others, count the wake-ups (3 flagged readings in a row) on each one.
And the repetition (rule 4): the candidate's model on each collection alone (gamma, bands).

  .venv/bin/python3 5-ml-training/data_study/study.py [--save]   -> data_study/study.md / study.json
      --save: every candidate that passes the model criteria -> data_study/candidates/<name>/health_model.pkl
"""
import argparse
import json
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ML = HERE.parent
sys.path.insert(0, str(ML))
sys.path.insert(0, str(ML.parent / "3-ai-agent"))
import train_health_baseline as tb  # noqa: E402
import health_model as hm  # noqa: E402
import nfr_metrics as nfr  # noqa: E402

LEVELS = {0.25: "p025", 0.3325: "p03325"}
OVERLAPS = {"r0.7": ("r", 0.7), "r0.8": ("r", 0.8), "r0.9": ("r", 0.9), "d0.3": ("d", 0.3), "d0.5": ("d", 0.5)}
PODS = list(range(1, nfr.MAX_PODS + 1))


def capacity(level):
    if level == 0.25:
        t = json.loads((ML / "capacity_table.json").read_text())
        return {int(k): float(v["max_safe_rps"]) for k, v in t.items()}
    t = json.loads((HERE / "capacity_levels.json").read_text())[str(level)]
    return {n: float(t[str(n)]["mean"]) for n in PODS}


def bottoms(safe, overlap):
    kind, x = OVERLAPS[overlap]
    out = {1: tb.MIN_RPS}
    for n in PODS[1:]:
        out[n] = x * safe[n - 1] if kind == "r" else safe[n - 1] - x * safe[1]
    return out


def collections():
    out = []
    for f in sorted(HERE.glob("healthy_run*.csv")):
        d = pd.read_csv(f)
        d["collection"] = int(f.stem.replace("healthy_run", ""))
        d["segment"] = d["segment"].fillna("ramp")
        out.append(d)
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()


def cut(data, level, overlap):
    safe = capacity(level)
    lo = bottoms(safe, overlap)
    n = data["replicas_set"].astype(int)
    keep = ((data["latency_p95"] <= level) & (data["error_rate"] <= nfr.SAFE_ERRORS)
            & (data["throughput"] >= tb.MIN_RPS)
            & (data["ready_replicas"] == data["replicas"]) & (data["replicas"] == data["replicas_set"])
            & (data["throughput"] >= n.map(lo)) & (data["throughput"] <= n.map(safe)))
    return data[keep].reset_index(drop=True), safe, lo


def with_level(level):
    """train_health_baseline with the transform's safe level set to this level (0 = the level, 1 = the objective)."""
    tb.params_for = lambda: {"safe_p95": level, "nfr_p95": nfr.NFR_P95, "safe_errors": nfr.SAFE_ERRORS,
                             "nfr_errors": nfr.NFR_ERRORS, "pod_separation": hm.POD_SEPARATION}


def train(health, level):
    with_level(level)
    results = tb.search(health)
    best = results[0]
    params = tb.params_for()
    model = tb.fit(params, health, best["gamma"])
    bundle = tb.make_bundle(params, model, best["gamma"], health)
    bundle["bands"] = {n: [round(iv[0][0], 1), round(iv[-1][1], 1)]
                       for n, iv in ((n, tb.intervals(bundle, n)) for n in sorted(tb.bands_of(health))) if iv}
    bands = tb.bands_of(health)
    bundle["memory_similar_max"] = float(np.median([
        np.linalg.norm(np.diff(hm.transform(params, tb.rows_at([(a + b) / 2, tb.ABOVE * b], n)), axis=0))
        for n, (a, b) in bands.items()]))
    return best, bundle, results


def ramp_lag(data):
    """Per count: the 95th percentile of |throughput up - throughput down| at the same k6 target, over the three
    collections' ramps. The down ramp's readings sit between the up ramp's targets (and on 1 pod on another grid), so
    its throughput is interpolated at each up target inside its range. (Until 27/11 10:30, before any candidate was
    trained: the nearest down target within 1%, which left 1 pod without a value; both in study.md.)"""
    out, nearest = {}, {}
    ramp = data[data["segment"] == "ramp"]
    for n, g in ramp.groupby("replicas_set"):
        diffs, near = [], []
        for _, c in g.groupby("collection"):
            up, down = c[c["direction"] == "up"], c[c["direction"] == "down"].sort_values("target_rps")
            if up.empty or len(down) < 2:
                continue
            inside = up[(up["target_rps"] >= down["target_rps"].min()) & (up["target_rps"] <= down["target_rps"].max())]
            diffs += list(np.abs(np.interp(inside["target_rps"], down["target_rps"], down["throughput"])
                                 - inside["throughput"]))
            for _, u in up.iterrows():
                j = (down["target_rps"] - u["target_rps"]).abs().idxmin()
                if abs(down.loc[j, "target_rps"] - u["target_rps"]) <= 0.01 * u["target_rps"]:
                    near.append(abs(down.loc[j, "throughput"] - u["throughput"]))
        out[int(n)] = round(float(np.percentile(diffs, 95)), 1) if diffs else None
        nearest[int(n)] = round(float(np.percentile(near, 95)), 1) if near else None
    ramp_lag.nearest = nearest
    return out


def wakes_on(bundle, rows):
    flags_total = wakes = 0
    for _, g in rows.groupby(["replicas_set", "segment", "direction"]):
        flags = hm.decision(bundle, g) < 0
        flags_total += int(flags.sum())
        wakes += tb.runs_of(flags)
    return flags_total, wakes


def across_collections(health, level, gamma):
    with_level(level)
    params = tb.params_for()
    out = {}
    for k in sorted(health["collection"].unique()):
        train_rows, test = health[health["collection"] != k], health[health["collection"] == k]
        if train_rows.empty:
            continue
        m = tb.fit(params, train_rows, gamma)
        b = tb.make_bundle(params, m, gamma, train_rows)
        out[int(k)] = dict(zip(("flagged", "wakes"), wakes_on(b, test)), readings=len(test))
    return out


def judge(c, lag):
    bands = c["bands"]
    steps = []
    for n in PODS[:-1]:
        if n in bands and n + 1 in bands:
            dead = round(bands[n][1] - bands[n + 1][0], 1)
            need = max(x for x in (lag.get(n), lag.get(n + 1)) if x is not None)
            steps.append({"step": f"{n}|{n + 1}", "deadband": dead, "lag": need, "ok": dead >= need})
    n_plus_2 = [f"{n}&{n + 2}" for n in PODS[:-2] if n in bands and n + 2 in bands and bands[n + 2][0] <= bands[n][1]]
    model_ok = c["probe_failures"] == 0 and c["monotone"]
    return {"model_ok": model_ok, "steps": steps, "n_and_n_plus_2": n_plus_2,
            "b": not n_plus_2, "c": all(s["ok"] for s in steps),
            "deadband_total": round(sum(s["deadband"] for s in steps), 1)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--save", action="store_true")
    ap.add_argument("--only", help="comma-separated candidate names, e.g. p025_r0.7")
    args = ap.parse_args()
    data = collections()
    if data.empty:
        sys.exit("no data_study/healthy_run*.csv yet")
    lag = ramp_lag(data)
    print(f"{len(data)} readings in {data['collection'].nunique()} collection(s); ramp lag per count (rps): {lag}")
    out, lines = {"ramp_lag": lag, "ramp_lag_nearest_1pct": ramp_lag.nearest,
                  "collections": sorted(int(x) for x in data["collection"].unique()), "candidates": {}}, []
    for level, lname in LEVELS.items():
        for oname in OVERLAPS:
            name = f"{lname}_{oname}"
            if args.only and name not in args.only.split(","):
                continue
            health, safe, lo = cut(data, level, oname)
            best, bundle, results = train(health, level)
            c = {"level": level, "overlap": oname, "n_train": len(health), "gamma": best["gamma"],
                 "probe_failures": best["probe_failures"], "failed": best["failed"][:6], "monotone": best["monotone"],
                 "held_out_wakes": best["held_out_wakes"], "held_out_flagged": best["held_out_flagged"],
                 "margin_over_noise": best["margin_over_noise"], "support_vectors": best["support_vectors"],
                 "bands": {int(k): v for k, v in bundle["bands"].items()},
                 "data_bands": {n: [round(lo[n], 1), round(safe[n], 1)] for n in PODS},
                 "passing_gammas": [r["gamma"] for r in results if r["probe_failures"] == 0 and r["monotone"]]}
            c["across"] = across_collections(health, level, best["gamma"])
            c["judge"] = judge(c, lag)
            per = {}
            for k in sorted(health["collection"].unique()):
                one = health[health["collection"] == k].reset_index(drop=True)
                b1, bun1, _ = train(one, level)
                per[int(k)] = {"gamma": b1["gamma"], "probe_failures": b1["probe_failures"],
                               "bands": {int(n): v for n, v in bun1["bands"].items()}}
            c["per_collection"] = per
            out["candidates"][name] = c
            print(f"{name}: gamma {c['gamma']} probes failed {c['probe_failures']} monotone {c['monotone']} held-out "
                  f"{c['held_out_wakes']} bands {c['bands']} judge {c['judge']} across {c['across']}", flush=True)
            if args.save and c["judge"]["model_ok"]:
                d = HERE / "candidates" / name
                d.mkdir(parents=True, exist_ok=True)
                bundle.update(trained_at=pd.Timestamp.now().isoformat(timespec="seconds"), n_train=len(health),
                              study="A37 " + name)
                joblib.dump(bundle, d / "health_model.pkl")
    (HERE / "study.json").write_text(json.dumps(out, indent=1, default=str))
    write_md(out)


def write_md(out):
    L = ["# The training-data study (A37): safe level × overlap, on the repeated collections", "",
         f"Collections: {out['collections']}. Ramp lag per pod count (95th percentile of |up − down| at the same "
         f"target, the down ramp interpolated, rps): {out['ramp_lag']} (nearest down target within 1%: "
         f"{out.get('ramp_lag_nearest_1pct')}).", "",
         "| Candidate | γ | Probes | Monotone | Held-out wakes | Across collections: wakes (flagged) | Model bands (rps) | "
         "Deadbands | N & N+2 both healthy | 3c deadband ≥ lag |", "|---|---|---|---|---|---|---|---|---|---|"]
    for name, c in out["candidates"].items():
        j = c["judge"]
        bands = " / ".join(f"{a:g}–{b:g}" for a, b in (c["bands"][n] for n in sorted(c["bands"])))
        dead = ", ".join(f"{s['step']} {s['deadband']:g}" for s in j["steps"])
        across = ", ".join(f"#{k}: {v['wakes']} ({v['flagged']}/{v['readings']})" for k, v in c["across"].items())
        L.append(f"| {name} | {c['gamma']} | {'✓' if c['probe_failures'] == 0 else '✗ ' + str(c['probe_failures'])} | "
                 f"{'✓' if c['monotone'] else '✗'} | {c['held_out_wakes']} | {across} | {bands} | {dead} | "
                 f"{', '.join(j['n_and_n_plus_2']) or 'none ✓'} | "
                 f"{'✓' if j['c'] else '✗ ' + ', '.join(s['step'] for s in j['steps'] if not s['ok'])} |")
    L += ["", "## The repetition: each candidate's model on each collection alone", "",
          "| Candidate | Collection | γ | Probes failed | Bands (rps) |", "|---|---|---|---|---|"]
    for name, c in out["candidates"].items():
        for k, p in c["per_collection"].items():
            L.append(f"| {name} | {k} | {p['gamma']} | {p['probe_failures']} | "
                     + " / ".join(f"{a:g}–{b:g}" for a, b in (p["bands"][n] for n in sorted(p["bands"]))) + " |")
    (HERE / "study.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
