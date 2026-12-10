# The safe level as a share of capacity (topic 5, analysis of 10/12)

Capacity = the load where N pods break the 0.35 s NFR (`capacity_discovery.py`'s `slo_limit_rps`, the mean of the 3 runs of v15). Made by `safe_fraction.py` from recorded data only.

## 1. Today's 0.25 s as a share of the load where the NFR breaks (capacity runs)

| Pods | Breaks at (runs 1/2/3, mean) | Safe at 0.25 s, share of the mean break (runs 1/2/3) | Last step with no reading > 0.35 s, share |
|---|---|---|---|
| 1 | 71.0 / 71.2 / 63.8, **68.7** | 93% / 87% / 76% | 92.6% / 98.3% / 87.4% |
| 2 | 138.6 / 142.5 / 142.5, **141.2** | 82% / 80% / 85% | 87.5% / 95.6% / 90.3% |
| 3 | 206.1 / 202.4 / 191.2, **199.9** | 86% / 84% / 90% | 91.8% / 95.6% / 90.0% |
| 4 | 262.3 / 255.0 / 255.0, **257.4** | 90% / 93% / 87% | 96.1% / 93.2% / 93.2% |
| 5 | 288.6 / 299.9 / 318.6, **302.4** | 89% / 93% / 87% | 89.3% / 93.0% / 99.2% |

- Today's level as a share of capacity: mean 86.9%, range 76.5%–93.2% (15 run × pod count).
- The strictest last clean step: 87.4% of capacity (the ladder's resolution: one step is 5–6% of capacity).

## 2. The ingress p95 by share of capacity (3 healthy collections, 15 s readings on ramps)

| Share of capacity | All pods: median p95 | 90th pct | Readings > 0.35 s | n |
|---|---|---|---|---|
| 0%–30% | 0.099 | 0.114 | 0 | 211 |
| 30%–50% | 0.097 | 0.108 | 0 | 139 |
| 50%–70% | 0.125 | 0.156 | 0 | 360 |
| 70%–80% | 0.174 | 0.230 | 0 | 194 |
| 80%–85% | 0.216 | 0.278 | 1 | 95 |
| 85%–90% | 0.248 | 0.314 | 4 | 101 |
| 90%–95% | 0.274 | 0.363 | 13 | 98 |
| 95%–100% | 0.304 | 0.356 | 1 | 5 |

(Throughput is a 1 m rate, so on a ramp it lags the target: the shares are approximate.)

## 3. The p95 at p × capacity (capacity runs, interpolated between 90 s steps)

| p | Median over run × pod count | Min | Max | n |
|---|---|---|---|---|
| 0.80 | 0.201 | 0.172 | 0.274 | 15 |
| 0.85 | 0.230 | 0.198 | 0.270 | 15 |
| 0.87 | 0.246 | 0.210 | 0.289 | 15 |
| 0.90 | 0.273 | 0.230 | 0.324 | 15 |
| 0.93 | 0.300 | 0.246 | 0.386 | 14 |

## 4. Scale-ups of v16 / v16.1 on normal load (time to a new pod; the p95 meanwhile)

| Label | Run | Step | rps at the request | New pod ready in the readings | Highest p95, request → +60 s after ready |
|---|---|---|---|---|---|
| llm-v16 | eval_svmhpa_20261205_2133 | 1→2 | 60.1 | +40 s | 0.227 |
| llm-v16 | eval_svmhpa_20261205_2133 | 2→3 | 118.7 | +40 s | 0.232 |
| llm-v16 | eval_svmhpa_20261205_2133 | 3→4 | 173.7 | +50 s | 0.195 |
| llm-v16 | eval_svmhpa_20261205_2133 | 4→5 | 230.3 | +40 s | 0.247 |
| llm-v16 | eval_svmhpa_20261206_0204 | 1→2 | 58.5 | +40 s | 0.899 |
| llm-v16 | eval_svmhpa_20261206_0204 | 2→3 | 117.1 | +40 s | 0.249 |
| llm-v16 | eval_svmhpa_20261206_0204 | 3→4 | 175.7 | +30 s | 0.271 |
| llm-v16 | eval_svmhpa_20261206_0204 | 4→5 | 230.7 | +40 s | 0.279 |
| llm-v16 | eval_svmhpa_20261206_0635 | 1→2 | 58.8 | +40 s | 0.315 |
| llm-v16 | eval_svmhpa_20261206_0635 | 2→3 | 118.0 | +41 s | 0.298 |
| llm-v16 | eval_svmhpa_20261206_0635 | 3→4 | 175.9 | +40 s | 0.262 |
| llm-v16 | eval_svmhpa_20261206_0635 | 4→5 | 229.1 | +50 s | 0.285 |
| llm-v16 | eval_svmhpa_20261206_1340 | 1→2 | 57.8 | +30 s | 0.228 |
| llm-v16 | eval_svmhpa_20261206_1340 | 2→3 | 116.2 | +40 s | 0.293 |
| llm-v16 | eval_svmhpa_20261206_1340 | 3→4 | 175.0 | +40 s | 0.240 |
| llm-v16 | eval_svmhpa_20261206_1340 | 4→5 | 228.5 | +41 s | 0.229 |
| llm-v16.1 | eval_svmhpa_20261206_1808 | 1→2 | 59.5 | +40 s | 0.249 |
| llm-v16.1 | eval_svmhpa_20261206_1808 | 2→3 | 118.9 | +40 s | 0.259 |
| llm-v16.1 | eval_svmhpa_20261206_1808 | 3→4 | 175.6 | +41 s | 0.237 |
| llm-v16.1 | eval_svmhpa_20261206_1808 | 4→5 | 229.5 | +30 s | 0.234 |
| llm-v16.1 | eval_svmhpa_20261206_2239 | 1→2 | 59.7 | +41 s | 0.228 |
| llm-v16.1 | eval_svmhpa_20261206_2239 | 2→3 | 116.0 | +50 s | 0.294 |
| llm-v16.1 | eval_svmhpa_20261206_2239 | 3→4 | 176.4 | +40 s | 0.241 |
| llm-v16.1 | eval_svmhpa_20261206_2239 | 4→5 | 228.5 | +30 s | 0.225 |
| llm-v16.1 | eval_svmhpa_20261207_0310 | 1→2 | 57.1 | +30 s | 0.211 |
| llm-v16.1 | eval_svmhpa_20261207_0310 | 2→3 | 116.7 | +40 s | 0.221 |
| llm-v16.1 | eval_svmhpa_20261207_0310 | 3→4 | 174.1 | +51 s | 0.261 |
| llm-v16.1 | eval_svmhpa_20261207_0310 | 4→5 | 230.5 | +40 s | 0.259 |

- Request → new pod ready: median 40 s, range 30–51 s (28 scale-ups; readings every 10 s, kube-state-metrics lag included).
- llm-v16: highest p95 in that time, median 0.256 s, max 0.899 s (16 scale-ups).
- llm-v16.1: highest p95 in that time, median 0.239 s, max 0.294 s (12 scale-ups).
