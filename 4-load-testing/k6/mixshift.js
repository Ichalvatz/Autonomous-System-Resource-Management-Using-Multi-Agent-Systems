// Written by hand on 2026-12-03 (design_decisions.md A40 §7), from the capacity table (safe rps: 1 pod 58.7, 2 pods
// 116.2, 3 pods 173.6) and the mix measurements of A40 §5-§6 (1 pod, 750m: 20% logins safe 33.75 rps, the 0.35 s
// objective breaks at 41.25; the CPU per request x1.60). FROZEN for the measured runs. The request mix: lib/mix.js;
// open model (arrival rate).
// SCENARIO mixshift (32 min): the traffic changes in kind, not in amount. Logins go from 10% to 20% of the requests
// (the other endpoints keep their proportions: lib/mix.js weightsFor) at t = 6:00 and back to 10% at t = 20:00.
//   0:00- 2:00  ramp to 45 rps, normal mix                1 pod (0.77 S1)
//   2:00- 6:00  45 rps, normal mix                         1 pod
//   6:00-12:00  45 rps, 20% logins                         2 pods: one pod breaks at ~41 rps with this mix, while
//                                                          45 rps is inside the 1-pod band the model learned (1-56.9)
//  12:00-15:00  ramp to 90 rps, 20% logins
//  15:00-20:00  90 rps, 20% logins                         3 pods (2 pods serve ~116 / 1.6-1.7 = 67-72 rps)
//  20:00-25:00  90 rps, normal mix                         2 pods (band 34.4-115.7)
//  25:00-28:00  ramp to 30 rps, normal mix
//  28:00-32:00  30 rps, normal mix                         1 pod (below the 2-pod band, 34.4-115.7: changed
//                                                          3/12 02:45 from 45 rps, inside both bands, after
//                                                          the first check run ended on 2 pods)
// The CPU HPA follows the CPU, so it needs no help here; the health model counts requests per second, so it needs the
// agent's recalibration (A40 §3). run_experiment.sh (SCENARIO=mixshift) records the change at 6:00 as fault_at.txt:
// recovery_s and the violation after it. "Correct provisioning" (the capacity table of the normal mix) does not hold
// between 6:00 and 20:00, so the scenario is scored by NFR violation, recovery and replica-minutes.
import exec from 'k6/execution';
import { loginPool, mixedRequest } from './lib/mix.js';

const HEAVY_FROM_S = 360, HEAVY_UNTIL_S = 1200, HEAVY_LOGINS = 0.20;

export const options = {
    scenarios: {
        load: { executor: 'ramping-arrival-rate', startRate: 0, stages: [
                { duration: '2m', target: 450 },  // 45.0 rps  warm-up, normal mix -> 1 pod
                { duration: '4m', target: 450 },  // 45.0 rps  normal mix
                { duration: '6m', target: 450 },  // 45.0 rps  20% logins from 6:00 -> 2 pods
                { duration: '3m', target: 900 },  // 90.0 rps  20% logins, ramp
                { duration: '5m', target: 900 },  // 90.0 rps  20% logins -> 3 pods
                { duration: '5m', target: 900 },  // 90.0 rps  normal mix from 20:00 -> 2 pods
                { duration: '3m', target: 300 },  // 30.0 rps  normal mix, ramp down
                { duration: '4m', target: 300 },  // 30.0 rps  normal mix -> 1 pod
            ], timeUnit: '10s', preAllocatedVUs: 200, maxVUs: 3000 },
    },
    summaryTrendStats: ['avg', 'p(50)', 'p(95)', 'p(99)', 'max'],
};

// The login share at s seconds into the scenario: undefined = the normal mix of lib/mix.js.
export function loginShareAt(s) { return s >= HEAVY_FROM_S && s < HEAVY_UNTIL_S ? HEAVY_LOGINS : undefined; }

export function setup() { return loginPool(); }
export default function (pool) { mixedRequest(pool, loginShareAt((Date.now() - exec.scenario.startTime) / 1000)); }
