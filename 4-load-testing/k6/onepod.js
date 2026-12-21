// Written by hand on 2026-12-22 (design_decisions.md A51.6): a fault in ONE of several pods. FROZEN for the measured runs.
// The load is k6/slownode.js's (A50): 120 rps, where the 1-8 health model gives 3 pods (band 89.3-172.7). The request mix:
// lib/mix.js; open model (arrival rate). Two scenarios of run_experiment.sh use it (19 min):
//   SCENARIO=cpuhogone   at t = 7 min POST /chaos/cpuhog to one of the 3 pods; the other two stay healthy
//   SCENARIO=stuckone    at t = 7 min POST /chaos/stuck to one of the 3 pods: its /ready fails, so Kubernetes stops routing
//                        to it and two pods serve 120 rps (the 2-pod band ends at 115.7)
//   0:00- 5:00  ramp to 120 rps                     the model's count 1 -> 2 -> 3
//   5:00-19:00  120 rps                             3 pods; the fault from 7:00 (12 min)
// Right fix: a restart, as in stuck / cpuhog on one pod (k6/stuck.js, k6/cpuhog.js).
import { loginPool, mixedRequest } from './lib/mix.js';

export const options = {
    scenarios: {
        load: { executor: 'ramping-arrival-rate', startRate: 0, stages: [
                { duration: '5m', target: 1200 },   // 120.0 rps  ramp
                { duration: '14m', target: 1200 },  // 120.0 rps  the fault in one pod from 7:00
            ], timeUnit: '10s', preAllocatedVUs: 200, maxVUs: 3000 },
    },
    summaryTrendStats: ['avg', 'p(50)', 'p(95)', 'p(99)', 'max'],
};

export function setup() { return loginPool(); }
export default function (pool) { mixedRequest(pool); }
