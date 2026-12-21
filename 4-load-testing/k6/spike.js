// Written by hand on 2026-12-22 (design_decisions.md A51.7): a sudden rise of the load. FROZEN for the measured runs.
// The request mix: lib/mix.js; open model (arrival rate), so the load does not fall when the service slows down.
// SCENARIO spike (15.5 min):
//   0:00- 2:00  ramp to 45 rps                      1 pod (band 1-57 of the 1-8 model)
//   2:00- 5:00  45 rps                              1 pod
//   5:00- 5:30  45 -> 180 rps in 30 s               the pods cannot be ready in time: every method breaks the NFR for a while
//   5:30-15:30  180 rps                             4 pods (band 145.7-228.2)
// run_experiment.sh records 5:00 as fault_at.txt: recovery_s = how long until the NFRs hold again.
import { loginPool, mixedRequest } from './lib/mix.js';

export const options = {
    scenarios: {
        load: { executor: 'ramping-arrival-rate', startRate: 0, stages: [
                { duration: '2m', target: 450 },    // 45.0 rps  warm-up
                { duration: '3m', target: 450 },    // 45.0 rps
                { duration: '30s', target: 1800 },  // 180.0 rps  the spike
                { duration: '10m', target: 1800 },  // 180.0 rps
            ], timeUnit: '10s', preAllocatedVUs: 200, maxVUs: 3000 },
    },
    summaryTrendStats: ['avg', 'p(50)', 'p(95)', 'p(99)', 'max'],
};

export function setup() { return loginPool(); }
export default function (pool) { mixedRequest(pool); }
