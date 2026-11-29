"""
A36 (2026-11-26): which inputs the health SVM should have. The rule was written before anything ran
(thesis_notes/design_decisions.md, A36); this script applies it.

Six inputs, every non-empty combination (63), the same method as the deployed model for all of them (One-Class SVM,
RBF, nu 0.02, the v15 healthy data within the safe level), units fixed in advance and no tuned weights:
  T  ln(throughput, rps)                            as health_model.transform
  L  latency above the safe level, NFR units        as health_model.transform (0 = 0.25 s, 1 = 0.35 s)
  E  errors above the safe level, NFR units         as health_model.transform (0 = 0.1%, 1 = 1%)
  C  ln(CPU per pod, cores)                         (sensitivity check: CPU / 0.75, the pod's limit)
  M  ln(RAM per pod, MiB)                           (sensitivity check: RAM / 1024, the pod's limit)
  P  100 x pods                                     as health_model.transform
RAM comes from memory_series.json (fetch_memory.py); CPU is in every saved reading (avg_cpu_per_pod).

Stage A (this file's `stage-a`): gamma per combination, on training-phase data only:
  - held-out healthy readings (train on "up", test on "down", and back; wake-ups = 3 flagged in a row), as
    train_health_baseline.held_out;
  - the 148 capacity readings of the 3 capacity runs (1-5 pods), labelled from the measurement:
      breach   p95 > 0.35 s or errors > 1%                          -> must be anomalous (R1)
      overload load >= 1.1 x S(N)                                    -> must be anomalous (R3)
      waste    load <= 0.8 x lo(N)                                   -> must be anomalous (R3; none in these runs)
      healthy  1.05 lo(N) <= load <= 0.95 S(N), p95 <= 0.25 s, errors <= 0.1%  -> must be healthy
    with S(N) the mean safe load of capacity_table.json and lo(N) = 0.7 S(N-1), lo(1) = 1 rps.
  The order: R1 + R3 misses, then held-out wake-ups, then wrong capacity readings, then the smaller gamma.
Check first: T+L+E+P at gamma 0.14 must give the deployed health_model.pkl's decisions.

Run from the repo root (light: ~1700 small fits):
  nice -n 19 .venv/bin/python3 5-ml-training/svm_inputs/study.py stage-a
Writes 5-ml-training/svm_inputs/stage_a.json and stage_a.md.
"""
import itertools
import json
import math
import os
import sys
from datetime import datetime

import numpy as np
import pandas as pd
from sklearn.svm import OneClassSVM

HERE = os.path.dirname(os.path.abspath(__file__))
ML = os.path.dirname(HERE)
ROOT = os.path.dirname(ML)
sys.path.insert(0, os.path.join(ROOT, "3-ai-agent"))
import health_model as hm  # noqa: E402
import nfr_metrics as nfr  # noqa: E402

INPUTS = ["T", "L", "E", "C", "M", "P"]
COMBOS = [c for k in range(1, len(INPUTS) + 1) for c in itertools.combinations(INPUTS, k)]
GAMMAS = [0.02, 0.05, 0.1, 0.14, 0.2, 0.5, 1.0, 2.0, 5.0]
NU = 0.02
STREAK = 3
MIN_RPS = 1.0
CPU_LIMIT, RAM_LIMIT_MIB = 0.75, 1024.0
OVERLAP = 0.7                                   # lo(N) = 0.7 S(N-1): the band design of collect_healthy_data (A31)
ABOVE, WASTE, EDGE_LO, EDGE_HI = 1.1, 0.8, 1.05, 0.95   # the A31 probe margins
TOL = 1e-9   # |decision| below this counts as 0 (healthy): only the degenerate one-point models (e.g. L alone) get there

MEMORY = os.path.join(HERE, "memory_series.json")
HEALTHY_CSV = os.path.join(ML, "baseline_metrics_healthy.csv")
HEALTHY_DAY = (2026, 11, 23)                    # the collection: 2026-11-23 02:41:48 -> 04:32:10
CAPACITY_RUNS = [                               # (name, csv, day of its readings)
    ("run1", os.path.join(ML, "pod_sizing", "scale_750m_20261122_2131_steps.csv"), (2026, 11, 22)),
    ("run2", os.path.join(ML, "capacity_runs", "run2_log.csv"), (2026, 11, 23)),
    ("run3", os.path.join(ML, "capacity_runs", "run3_log.csv"), (2026, 11, 23)),
]


# --- data ------------------------------------------------------------------------------------------------------------

class Memory:
    """RAM per pod (MiB) at any unix second, from the 5 s samples of fetch_memory.py (the sample at or just before)."""

    def __init__(self):
        store = json.load(open(MEMORY))
        stamps, values = [], []
        for window in store.values():
            for t, (mean, _mx, _pods) in window.items():
                if mean is not None:
                    stamps.append(int(t))
                    values.append(mean)
        order = np.argsort(stamps)
        self.t = np.asarray(stamps)[order]
        self.v = np.asarray(values)[order]

    def at(self, unix):
        i = np.searchsorted(self.t, unix, side="right") - 1
        if i < 0 or unix - self.t[i] > 15:
            return float("nan")
        return float(self.v[i])


def unix_of(day, hhmmss):
    h, m, s = (int(x) for x in hhmmss.split(":"))
    return datetime(*day, h, m, s).timestamp()


def healthy_data(memory):
    """The healthy readings with the deployed training's filter (train_health_baseline.load_healthy)."""
    data = pd.read_csv(HEALTHY_CSV)
    data["segment"] = data["segment"].fillna("ramp")
    keep = ((data["latency_p95"] <= nfr.SAFE_P95) & (data["error_rate"] <= nfr.SAFE_ERRORS)
            & (data["throughput"] >= MIN_RPS)
            & (data["ready_replicas"] == data["replicas"]) & (data["replicas"] == data["replicas_set"]))
    data = data[keep].reset_index(drop=True)
    data["unix"] = [unix_of(HEALTHY_DAY, t) for t in data["timestamp"]]
    data["mem_mib"] = [memory.at(t) for t in data["unix"]]
    return data


def capacity():
    table = json.load(open(os.path.join(ML, "capacity_table.json")))
    return {int(n): float(v["max_safe_rps"]) for n, v in table.items() if int(n) <= nfr.MAX_PODS}


def band_lo(n, safe):
    return 1.0 if n == 1 else OVERLAP * safe[n - 1]


def label(row, safe):
    """What a reading must be, from the measurement (A36): breach / overload / waste / healthy / None (no requirement)."""
    n, load = int(row["replicas"]), row["throughput"]
    if row["latency_p95"] > nfr.NFR_P95 or (row.get("error_rate") or 0.0) > nfr.NFR_ERRORS:
        return "breach"
    if load >= ABOVE * safe[n]:
        return "overload"
    if load <= WASTE * band_lo(n, safe):
        return "waste"
    if (EDGE_LO * band_lo(n, safe) <= load <= EDGE_HI * safe[n] and row["latency_p95"] <= nfr.SAFE_P95
            and (row.get("error_rate") or 0.0) <= nfr.SAFE_ERRORS):
        return "healthy"
    return None


def capacity_data(memory, safe):
    frames = []
    for name, path, day in CAPACITY_RUNS:
        d = pd.read_csv(path)
        d = d[(d["replicas"] <= nfr.MAX_PODS) & (d["ready_replicas"] == d["replicas"])].copy()
        d["run"] = name
        d["unix"] = [unix_of(day, t) for t in d["timestamp"]]
        frames.append(d)
    d = pd.concat(frames, ignore_index=True)
    d["error_rate"] = d["error_rate"].fillna(0.0)
    d["mem_mib"] = [memory.at(t) for t in d["unix"]]
    d["label"] = [label(r, safe) for r in d.to_dict("records")]
    return d


# --- the inputs ------------------------------------------------------------------------------------------------------

def features(rows, combo, units="log"):
    """The combination's columns, in INPUTS order (T, L, E, P = health_model.transform exactly)."""
    safe_p95, safe_err = nfr.SAFE_P95, nfr.SAFE_ERRORS
    lat_unit, err_unit = math.log(nfr.NFR_P95 / safe_p95), nfr.NFR_ERRORS - safe_err
    cols = []
    for k in combo:
        if k == "T":
            cols.append(np.log(np.maximum(rows["throughput"].to_numpy(float), 0.01)))
        elif k == "L":
            cols.append(np.log(np.maximum(rows["latency_p95"].to_numpy(float), safe_p95) / safe_p95) / lat_unit)
        elif k == "E":
            err = rows["error_rate"].fillna(0.0).to_numpy(float)
            cols.append((np.maximum(err, safe_err) - safe_err) / err_unit)
        elif k == "C":
            cpu = np.maximum(rows["avg_cpu_per_pod"].to_numpy(float), 1e-3)
            cols.append(np.log(cpu) if units == "log" else cpu / CPU_LIMIT)
        elif k == "M":
            mem = rows["mem_mib"].to_numpy(float)
            cols.append(np.log(mem) if units == "log" else mem / RAM_LIMIT_MIB)
        elif k == "P":
            cols.append(hm.POD_SEPARATION * rows["replicas"].to_numpy(float))
    return np.column_stack(cols)


class PointModel:
    """A combination whose training readings fall on at most one point per pod count (only L, E, P: every healthy
    reading has latency and errors within the safe level, i.e. 0). An SVM there returns solver noise (+-5e-4) at its own
    training points, so the model is taken for what it is: healthy <=> the reading IS one of those points, i.e. latency
    and errors within the safe level (and a trained pod count when P is an input). The 'safe-level rule'."""

    def __init__(self, x):
        self.points = np.unique(x.round(9), axis=0)
        self.support_ = np.arange(len(self.points))

    def decision_function(self, x):
        d = np.abs(x[:, None, :] - self.points[None]).max(-1).min(-1)
        return np.where(d < 1e-9, 1.0, -1.0)


def fit(rows, combo, gamma, units="log"):
    x = features(rows, combo, units)
    if len(np.unique(x.round(9), axis=0)) <= nfr.MAX_PODS:
        return PointModel(x)
    return OneClassSVM(kernel="rbf", nu=NU, gamma=gamma).fit(x)


def flagged(model, rows, combo, units="log"):
    return model.decision_function(features(rows, combo, units)) < -TOL


def nfr_probes(model, health, combo, units="log"):
    """The A31 probe 'p95 0.35 s and 1% errors anomalous at every load' on real readings (A36 amendment, 2026-11-26):
    every healthy reading with its p95 set to the objective, and separately its errors; throughput, CPU, RAM and pods
    keep their measured values. Returns the readings still called healthy: (latency, errors)."""
    out = []
    for col, value in (("latency_p95", nfr.NFR_P95), ("error_rate", nfr.NFR_ERRORS)):
        probe = health.copy()
        probe[col] = value
        out.append(int((~flagged(model, probe, combo, units)).sum()))
    return out


def runs_of(flags, n=STREAK):
    """Wake-ups in a sequence of flags, as train_health_baseline.runs_of (a streak reaching n)."""
    runs, streak = 0, 0
    for flag in flags:
        streak = streak + 1 if flag else 0
        runs += streak == n
    return runs


def held_out(health, combo, gamma, units="log"):
    flagged_n = total = wakes = 0
    up, down = health[health["direction"] == "up"], health[health["direction"] == "down"]
    for train, test in ((up, down), (down, up)):
        model = fit(train, combo, gamma, units)
        for _, group in test.groupby(["replicas", "segment"]):
            flags = flagged(model, group, combo, units)
            flagged_n += int(flags.sum())
            total += len(flags)
            wakes += runs_of(flags)
    return flagged_n, total, wakes


# --- stage A ---------------------------------------------------------------------------------------------------------

def judge_capacity(model, cap, combo, units="log"):
    flags = flagged(model, cap, combo, units)
    lab = cap["label"].to_numpy()
    miss = {k: int(((lab == k) & ~flags).sum()) for k in ("breach", "overload", "waste")}
    false = int(((lab == "healthy") & flags).sum())
    missed_rows = cap.loc[(np.isin(lab, ["breach", "overload", "waste"])) & ~flags,
                          ["run", "replicas", "throughput", "latency_p95", "label"]]
    return miss, false, missed_rows


def check_against_deployed(health, cap):
    """T+L+E+P at gamma 0.14 must reproduce health_model.pkl (else this script's inputs are wrong)."""
    bundle = hm.load(os.path.join(ML, "health_model.pkl"), window_noise=False)
    combo = ("T", "L", "E", "P")
    model = fit(health, combo, bundle["gamma"] if "gamma" in bundle else 0.14)
    out = {}
    for name, rows in (("healthy", health), ("capacity", cap)):
        ours = model.decision_function(features(rows, combo))
        deployed = hm.decision(bundle, rows)
        out[name] = {"max_abs_diff": float(np.max(np.abs(ours - deployed))),
                     "same_sign": bool(np.all((ours < 0) == (deployed < 0)))}
    out["deployed_gamma"] = float(bundle.get("gamma", float("nan")))
    out["ok"] = all(v["same_sign"] and v["max_abs_diff"] < 1e-6 for k, v in out.items() if isinstance(v, dict))
    return out


def stage_a(units="log"):
    memory = Memory()
    safe = capacity()
    health = healthy_data(memory)
    cap = capacity_data(memory, safe)
    if health["mem_mib"].isna().any() or cap["mem_mib"].isna().any():
        raise SystemExit(f"RAM missing for {int(health['mem_mib'].isna().sum())} healthy and "
                         f"{int(cap['mem_mib'].isna().sum())} capacity readings: run fetch_memory.py")
    check = check_against_deployed(health, cap)
    print(f"check against health_model.pkl: {check}", flush=True)
    if not check["ok"]:
        raise SystemExit("T+L+E+P does not reproduce the deployed model: the study's inputs are wrong")

    counts = cap["label"].value_counts(dropna=False).to_dict()
    results = []
    for combo in COMBOS:
        candidates = []
        for gamma in GAMMAS:
            model = fit(health, combo, gamma, units)
            miss, false, missed_rows = judge_capacity(model, cap, combo, units)
            ho_flagged, ho_total, ho_wakes = held_out(health, combo, gamma, units)
            cf_lat, cf_err = nfr_probes(model, health, combo, units)
            candidates.append({
                "gamma": gamma, "point_model": isinstance(model, PointModel),
                "r1_miss": miss["breach"], "cf_latency_miss": cf_lat, "cf_errors_miss": cf_err,
                "r3_miss": miss["overload"] + miss["waste"],
                "overload_miss": miss["overload"], "waste_miss": miss["waste"], "healthy_flagged": false,
                "wrong": sum(miss.values()) + false, "held_out_wakes": ho_wakes, "held_out_flagged": ho_flagged,
                "held_out_total": ho_total, "support_vectors": int(len(model.support_)),
                "missed": missed_rows.round(3).to_dict("records")})
        declared = min(candidates, key=lambda c: (c["r1_miss"] + c["r3_miss"], c["held_out_wakes"], c["wrong"],
                                                  c["gamma"]))
        # A36 amendment (2026-11-26, after stage A as declared, before stage B): R1 also over the NFR probes on real
        # readings, so a gamma that tolerates the objectives at some measured load does not pass
        best = min(candidates, key=lambda c: (c["r1_miss"] + c["cf_latency_miss"] + c["cf_errors_miss"] + c["r3_miss"],
                                              c["held_out_wakes"], c["wrong"], c["gamma"]))
        results.append({"combo": "".join(combo), "facts_computable": "T" in combo and "P" in combo,
                        "best": best, "declared_gamma": declared["gamma"], "all": candidates})
    return {"generated": f"{datetime.now():%Y-%m-%d %H:%M}", "units": units, "check": check,
            "healthy_readings": len(health), "capacity_readings": len(cap),
            "capacity_labels": {str(k): int(v) for k, v in counts.items()},
            "safe": safe, "results": results}


def report_a(out):
    lines = [f"# A36 stage A: gamma per input combination ({out['units']} units for CPU / RAM)", "",
             f"Generated {out['generated']}. {out['healthy_readings']} healthy readings (v15, 2026-11-23), "
             f"{out['capacity_readings']} capacity readings (3 runs, 1-5 pods), labels "
             f"{out['capacity_labels']}.",
             f"Check: T+L+E+P at the deployed gamma reproduces health_model.pkl: {out['check']['ok']} "
             f"(max |decision difference| {max(v['max_abs_diff'] for v in out['check'].values() if isinstance(v, dict)):.1e}).",
             "", "Inputs: T throughput, L latency, E errors, C CPU per pod, M RAM per pod, P pods. "
             "'facts' = the agent's facts (minimum pod count, band) can be computed (T and P present). "
             "'point' = the training readings fall on one point per pod count (only L, E, P), so the model is the "
             "safe-level rule (healthy <=> latency and errors within the safe level).",
             "NFR probes (A36 amendment): each of the healthy readings with p95 = 0.35 s, and separately errors = 1%, "
             "the rest as measured; the count still called healthy (must be 0).",
             "gamma = by the amended rule (R1 with the NFR probes); 'declared' = by the rule as declared.", "",
             "| Combination | facts | gamma (declared) | breach missed | NFR probes missed: p95 / errors | "
             "overload missed | healthy flagged | held-out wakes (flagged / total) | SVs |",
             "|---|---|---|---|---|---|---|---|---|"]
    def failures(b):
        return b["r1_miss"] + b["cf_latency_miss"] + b["cf_errors_miss"] + b["r3_miss"]
    rows = sorted(out["results"], key=lambda r: (failures(r["best"]), r["best"]["held_out_wakes"], r["best"]["wrong"],
                                                 len(r["combo"])))
    n_breach = out["capacity_labels"].get("breach", 0)
    n_over = out["capacity_labels"].get("overload", 0)
    n_healthy = out["capacity_labels"].get("healthy", 0)
    n = out["healthy_readings"]
    for r in rows:
        b = r["best"]
        lines.append(f"| {r['combo']}{' (point)' if b['point_model'] else ''} | "
                     f"{'yes' if r['facts_computable'] else 'no'} | {b['gamma']} ({r['declared_gamma']}) | "
                     f"{b['r1_miss']}/{n_breach} | {b['cf_latency_miss']} / {b['cf_errors_miss']} of {n} | "
                     f"{b['overload_miss']}/{n_over} | {b['healthy_flagged']}/{n_healthy} | "
                     f"{b['held_out_wakes']} ({b['held_out_flagged']}/{b['held_out_total']}) | {b['support_vectors']} |")
    return "\n".join(lines) + "\n"


# --- stage B ---------------------------------------------------------------------------------------------------------
# The recorded runs of v15 (A36): the faults of the HPA runs only (the fault lasts to the end of the run; an agent's
# restart would cut the delay of a combination that wakes later), the normal load of both methods (each reading is
# labelled on its own, so the pod path does not matter). The detector is simulated as anomaly_detector.run_monitor
# without the follow of a pod-count change: a reading with a missing metric or < 1 rps is skipped and resets the
# streak; 3 flagged in a row = a wake; then the streak restarts and a 60 s cooldown applies.

FAULT_MIN = 4.0
WINDOW_S = 60            # a 1 m window holds only post-start (or post-change) data after this
COOLDOWN_S = 60          # anomaly_detector.AGENT_COOLDOWN_SECONDS


def run_catalog():
    runs = []
    for scenario, f in (("baseline", "results_nfr"), ("stuck", "results_nfr_stuck"), ("cpuhog", "results_nfr_cpuhog")):
        d = pd.read_csv(os.path.join(ROOT, "4-load-testing", f"{f}.csv"))
        d = d[d["notes"].astype(str).str.startswith("campaign-v15")]
        d = d[~d["label"].astype(str).str.contains("INVALID")]   # battery-touched runs (2026-11-26: 4, repeated)
        for r in d.to_dict("records"):
            start = datetime.strptime(r["start"], "%Y-%m-%d %H:%M:%S").timestamp()
            runs.append({"scenario": scenario, "method": "hpa" if r["label"] == "hpa" else "agent",
                         "campaign": r["notes"], "run_dir": os.path.join(ROOT, r["run_dir"]), "start": start,
                         "fault_at": None if scenario == "baseline" else start + 60 * float(r.get("fault_at_min")
                                                                                             or FAULT_MIN)})
    return [r for r in runs if os.path.exists(os.path.join(r["run_dir"], "series.json"))
            and (r["scenario"] == "baseline" or r["method"] == "hpa")]


def _at(samples, unix):
    """The 5 s sample at or just before unix (within 15 s), from {unix string: value}; NaN if none."""
    for dt in range(0, 16):
        v = samples.get(str(int(unix) - dt))
        if v is not None:
            return float(v)
    return float("nan")


def run_readings(run, memory, safe):
    series = json.load(open(os.path.join(run["run_dir"], "series.json")))
    d = pd.DataFrame({k: pd.Series({int(t): v for t, v in vals.items()}) for k, vals in series.items()}).sort_index()
    d.index.name = "unix"
    d = d.reset_index()
    d["error_rate"] = d["error_rate"].fillna(0.0)                       # fetch_reading: a missing error rate = 0
    d["skip"] = d["latency_p95"].isna() | d["throughput"].isna() | (d["throughput"] < MIN_RPS)
    d["mem_mib"] = [memory.at(t) for t in d["unix"]]
    # CPU per DESIRED pod (A36, stage B): nfr_metrics' avg_cpu_per_pod divides by the ready pods (infinite in stuck,
    # where the only pod is unready); the model counts pods as desired. Kept as avg_cpu_per_ready_pod.
    cpu_total = json.load(open(os.path.join(HERE, "cpu_series.json"))).get(os.path.basename(run["run_dir"]), {})
    d["avg_cpu_per_ready_pod"] = d["avg_cpu_per_pod"]
    d["avg_cpu_per_pod"] = [_at(cpu_total, t) / n if n else float("nan") for t, n in zip(d["unix"], d["replicas"])]
    # pods steady: desired = ready, and no change of either in the last 60 s
    changed = (d["replicas"].diff().fillna(0) != 0) | (d["ready_replicas"].diff().fillna(0) != 0)
    last_change = d["unix"].where(changed).ffill().fillna(d["unix"].iloc[0])
    steady = (d["replicas"] == d["ready_replicas"]) & (d["unix"] - last_change >= WINDOW_S)
    started = d["unix"] - run["start"] >= WINDOW_S
    fault = (d["unix"] >= run["fault_at"]) if run["fault_at"] else pd.Series(False, index=d.index)
    d["breach"] = ~d["skip"] & ((d["latency_p95"] > nfr.NFR_P95) | (d["error_rate"] > nfr.NFR_ERRORS))
    d["fault"] = fault & ~d["skip"]
    labels = []
    for r, ok in zip(d.to_dict("records"), steady & started & ~fault & ~d["skip"]):
        lab = label(r, safe) if ok else None
        labels.append(None if lab == "breach" else lab)                 # breaches are counted on their own (R1)
    d["label"] = labels
    if d.loc[~d["skip"], ["mem_mib", "avg_cpu_per_pod"]].isna().any().any():
        raise SystemExit(f"RAM or total CPU missing in {run['run_dir']}: run fetch_memory.py")
    return d


def judge_live_cpu(model, combo, runs_data):
    """With nfr_metrics' CPU per READY pod (as it is live): a reading with no ready pod has no CPU, so a detector with
    C as an input would skip it. Returns the fault runs that would still wake the agent."""
    woken = total = 0
    for run, d in runs_data:
        if not run["fault_at"]:
            continue
        total += 1
        d2 = d.copy()
        d2["skip"] = d2["skip"] | ~np.isfinite(d2["avg_cpu_per_ready_pod"].astype(float))
        flags = np.zeros(len(d2), bool)
        ev = ~d2["skip"].to_numpy()
        if ev.any():
            flags[ev] = flagged(model, d2[ev], combo)
        woken += any(d2["unix"].iloc[idx[0]] >= run["fault_at"] for _, idx in wakes(d2, flags))
    return woken, total


def wakes(d, flags):
    """[(unix of the wake, indices of its 3 readings)] as the detector would wake."""
    out, streak, cooldown_until = [], [], -1
    for i, (t, skip, flag) in enumerate(zip(d["unix"], d["skip"], flags)):
        if skip or not flag:
            streak = []
            continue
        streak.append(i)
        if len(streak) >= STREAK and t >= cooldown_until:
            out.append((t, streak[-STREAK:]))
            streak, cooldown_until = [], t + COOLDOWN_S
    return out


def judge_runs(model, combo, runs_data):
    breach_n = breach_miss = 0
    lab_n = {"healthy": 0, "overload": 0, "waste": 0}
    lab_bad = {"healthy": 0, "overload": 0, "waste": 0}
    false_wakes, delays, undetected, false_where = 0, [], [], []
    for run, d in runs_data:
        flags = np.zeros(len(d), bool)
        ev = ~d["skip"].to_numpy()
        flags[ev] = flagged(model, d[ev], combo)
        breach = d["breach"].to_numpy()
        breach_n += int(breach.sum())
        breach_miss += int((breach & ~flags).sum())
        lab = d["label"].to_numpy()
        for k in lab_n:
            lab_n[k] += int((lab == k).sum())
            lab_bad[k] += int(((lab == k) & (flags if k == "healthy" else ~flags)).sum())
        detected = None
        for t, idx in wakes(d, flags):
            if all(lab[i] == "healthy" for i in idx):
                false_wakes += 1
                false_where.append(f"{os.path.basename(run['run_dir'])} +{int(t - run['start'])}s")
            if run["fault_at"] and detected is None and d["unix"].iloc[idx[0]] >= run["fault_at"]:
                detected = t - run["fault_at"]
        if run["fault_at"]:
            if detected is None:
                undetected.append(os.path.basename(run["run_dir"]))
            else:
                delays.append(detected)
    n_fault_runs = sum(1 for r, _ in runs_data if r["fault_at"])
    return {"breach_total": breach_n, "breach_miss": breach_miss, "labels": lab_n, "label_bad": lab_bad,
            "false_wakes": false_wakes, "false_wakes_at": false_where, "fault_runs": n_fault_runs,
            "undetected": undetected, "delay_mean": float(np.mean(delays)) if delays else None,
            "delay_max": float(np.max(delays)) if delays else None,
            "r1": breach_miss == 0, "r2": not undetected and n_fault_runs > 0,
            "r3_data": lab_bad["overload"] == 0 and lab_bad["waste"] == 0,
            "wrong": breach_miss + sum(lab_bad.values())}


def stage_b():
    memory = Memory()
    safe = capacity()
    health = healthy_data(memory)
    a = json.load(open(os.path.join(HERE, "stage_a.json")))
    runs = run_catalog()
    runs_data = [(r, run_readings(r, memory, safe)) for r in runs]
    results = []
    for r in a["results"]:
        combo, gamma = tuple(r["combo"]), r["best"]["gamma"]
        b = r["best"]
        passed_a = b["r1_miss"] + b["cf_latency_miss"] + b["cf_errors_miss"] + b["r3_miss"] == 0
        model = fit(health, combo, gamma)
        j = judge_runs(model, combo, runs_data)
        if "C" in combo:
            j["faults_woken_live_cpu_query"] = judge_live_cpu(model, combo, runs_data)
        j.update({"combo": r["combo"], "gamma": gamma, "point_model": b["point_model"],
                  "facts_computable": r["facts_computable"], "passed_stage_a": passed_a,
                  "passes": passed_a and j["r1"] and j["r2"] and j["r3_data"]})
        results.append(j)
    summary = {"runs": [{"scenario": r["scenario"], "method": r["method"], "campaign": r["campaign"],
                         "run": os.path.basename(r["run_dir"])} for r in runs],
               "labels": results[0]["labels"], "breach_readings": results[0]["breach_total"]}
    return {"generated": f"{datetime.now():%Y-%m-%d %H:%M}", "summary": summary, "results": results}


def rank_key(j):
    return (not j["passes"], j["false_wakes"], j["delay_mean"] if j["delay_mean"] is not None else 1e9,
            len(j["combo"]), j["wrong"])


def report_b(out):
    s = out["summary"]
    count = lambda sc, m: sum(1 for r in s["runs"] if r["scenario"] == sc and r["method"] == m)
    lab = s["labels"]
    lines = [f"# A36 stage B: the input combinations on the recorded v15 runs", "",
             f"Generated {out['generated']}. Runs: stuck {count('stuck', 'hpa')} HPA, cpuhog {count('cpuhog', 'hpa')} "
             f"HPA, normal load {count('baseline', 'hpa')} HPA + {count('baseline', 'agent')} agent "
             f"({', '.join(sorted({r['campaign'] for r in s['runs']}))}). Readings: {s['breach_readings']} NFR breaches, "
             f"{lab['healthy']} healthy, {lab['overload']} overload, {lab['waste']} waste (labelled from the measured "
             "capacity, pods steady for 60 s, no fault).",
             "Each combination with its stage-A gamma. 'passes' = stage A and R1 (every breach flagged), R2 (every "
             "fault run wakes the agent), R3 (every overload and waste reading flagged). Ranking: passes, false wakes "
             "(3 flagged in a row, all labelled healthy), mean fault detection delay (from the injection to the "
             "wake), inputs, wrong readings.", ""]
    header = ["| Combination | gamma | passes | false wakes | fault delay mean / max (s) | faults woken | breach missed "
              "| overload missed | waste missed | healthy flagged |", "|---|---|---|---|---|---|---|---|---|---|"]

    def row(j):
        lb, ln = j["label_bad"], j["labels"]
        delay = (f"{j['delay_mean']:.0f} / {j['delay_max']:.0f}" if j["delay_mean"] is not None else "-")
        return (f"| {j['combo']}{' (point)' if j['point_model'] else ''} | {j['gamma']} | "
                f"{'yes' if j['passes'] else ('no (stage A)' if not j['passed_stage_a'] else 'no')} | "
                f"{j['false_wakes']} | {delay} | {j['fault_runs'] - len(j['undetected'])}/{j['fault_runs']} | "
                f"{j['breach_miss']}/{j['breach_total']} | {lb['overload']}/{ln['overload']} | "
                f"{lb['waste']}/{ln['waste']} | {lb['healthy']}/{ln['healthy']} |")
    res = sorted(out["results"], key=rank_key)
    for title, keep in (("## With the agent's facts (T and P): the agent as it is", lambda j: j["facts_computable"]),
                        ("## Without T or P: detectors for another role of the agent (topic 4)",
                         lambda j: not j["facts_computable"])):
        lines += [title, ""] + header + [row(j) for j in res if keep(j)] + [""]
    lines += ["## False wakes, where", ""]
    for j in res:
        if j["passes"] and j["false_wakes_at"]:
            lines.append(f"- {j['combo']}: " + ", ".join(j["false_wakes_at"]))
    return "\n".join(lines) + "\n"


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in ("stage-a", "stage-b"):
        raise SystemExit(__doc__)
    if sys.argv[1] == "stage-b":
        out = stage_b()
        json.dump(out, open(os.path.join(HERE, "stage_b.json"), "w"), indent=1)
        open(os.path.join(HERE, "stage_b.md"), "w").write(report_b(out))
        print(f"stage B: {os.path.join(HERE, 'stage_b.md')}", flush=True)
        return
    for units in ("log", "limit"):
        out = stage_a(units)
        suffix = "" if units == "log" else "_limit_units"
        json.dump(out, open(os.path.join(HERE, f"stage_a{suffix}.json"), "w"), indent=1)
        open(os.path.join(HERE, f"stage_a{suffix}.md"), "w").write(report_a(out))
        print(f"stage A ({units} units): {os.path.join(HERE, f'stage_a{suffix}.md')}", flush=True)


if __name__ == "__main__":
    main()
