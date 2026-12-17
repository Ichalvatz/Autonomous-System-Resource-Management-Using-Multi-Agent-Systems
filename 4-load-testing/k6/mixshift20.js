// Written by hand on 2026-12-17 (topics 9 + 11, decision 10 of the user: the scenario ends with the cause still there,
// as a fault does; design_decisions.md A49): k6/mixshift.js (A40 §7, frozen, measured in the v16 / v16.1 campaigns) cut
// at 20:00, with the logins at 20% from 6:00 to the end. FROZEN for the measured runs. The request mix: lib/mix.js;
// open model (arrival rate). 1 pod of 750m with 20% logins: safe 33.75 rps, the 0.35 s objective breaks at 41.25
// (A40 §5-§6), while the health model's bands count requests per second of the normal mix.
// SCENARIO mixshift20 (20 min):
//   0:00- 2:00  ramp to 45 rps, normal mix                1 pod (band 1-57)
//   2:00- 6:00  45 rps, normal mix                         1 pod
//   6:00-12:00  45 rps, 20% logins                         2 pods: one pod breaks at ~41 rps with this mix, while
//                                                          45 rps is inside the 1-pod band (and the 2-pod band,
//                                                          34.3-115.7)
//  12:00-15:00  ramp to 90 rps, 20% logins
//  15:00-20:00  90 rps, 20% logins                         3 pods (2 pods serve ~116 / 1.6-1.7 = 67-72 rps; 90 rps is
//                                                          inside the 2-pod band and the 3-pod band, 89.3-172.7)
// run_experiment.sh (SCENARIO=mixshift20) records the change at 6:00 as fault_at.txt: recovery_s and the violation
// after it. "Correct provisioning" (the capacity table of the normal mix) does not hold after 6:00, so the scenario is
// scored by NFR violation, recovery and replica-minutes, and the agent by what it did and told the administrator.
import exec from 'k6/execution';
import { loginPool, mixedRequest } from './lib/mix.js';

const HEAVY_FROM_S = 360, HEAVY_LOGINS = 0.20;

export const options = {
    scenarios: {
        load: { executor: 'ramping-arrival-rate', startRate: 0, stages: [
                { duration: '2m', target: 450 },  // 45.0 rps  warm-up, normal mix -> 1 pod
                { duration: '4m', target: 450 },  // 45.0 rps  normal mix
                { duration: '6m', target: 450 },  // 45.0 rps  20% logins from 6:00 -> 2 pods
                { duration: '3m', target: 900 },  // 90.0 rps  20% logins, ramp
                { duration: '5m', target: 900 },  // 90.0 rps  20% logins -> 3 pods
            ], timeUnit: '10s', preAllocatedVUs: 200, maxVUs: 3000 },
    },
    summaryTrendStats: ['avg', 'p(50)', 'p(95)', 'p(99)', 'max'],
};

// The login share at s seconds into the scenario: undefined = the normal mix of lib/mix.js.
export function loginShareAt(s) { return s >= HEAVY_FROM_S ? HEAVY_LOGINS : undefined; }

export function setup() { return loginPool(); }
export default function (pool) { mixedRequest(pool, loginShareAt((Date.now() - exec.scenario.startTime) / 1000)); }
