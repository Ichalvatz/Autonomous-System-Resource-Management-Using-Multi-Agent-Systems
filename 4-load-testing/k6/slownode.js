// Written by hand on 2026-12-17 (design_decisions.md A50; topics 9 + 11, decisions 7 and 10 of the user). FROZEN for the
// measured runs. The request mix: lib/mix.js; open model (arrival rate).
// SCENARIO slownode (16 min): 120 rps, where the 1-8 health model (p025_8pods) gives 3 pods (band 89.3-172.7) and 4 are
// not healthy (band 145.7-228.2). run_experiment.sh starts a noisy neighbour next to the kind node at t = 4 min
// (slow_node.sh start $SLOW_NODE_WEIGHT, the weight A50's calibration chose) and removes it at the end, so the cause
// lasts to the end, as in a fault: every pod runs slower, the CPU per request stays the same, and a restart or new pods
// do not remove it. The service then needs N* pods (A50), more than the model gives for the load: an agent's one-off
// scale is undone by the model, a hold keeps it.
//   0:00- 2:00  ramp to 120 rps                     the model's count 1 -> 2 -> 3
//   2:00-16:00  120 rps                             3 pods; the neighbour from 4:00
import { loginPool, mixedRequest } from './lib/mix.js';

export const options = {
    scenarios: {
        load: { executor: 'ramping-arrival-rate', startRate: 0, stages: [
                { duration: '2m', target: 1200 },   // 120.0 rps  ramp
                { duration: '14m', target: 1200 },  // 120.0 rps  the neighbour from 4:00
            ], timeUnit: '10s', preAllocatedVUs: 200, maxVUs: 3000 },
    },
    summaryTrendStats: ['avg', 'p(50)', 'p(95)', 'p(99)', 'max'],
};

export function setup() { return loginPool(); }
export default function (pool) { mixedRequest(pool); }
