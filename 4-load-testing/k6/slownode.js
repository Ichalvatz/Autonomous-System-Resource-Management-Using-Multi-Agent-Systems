// Written by hand on 2026-12-17, ramp changed on 2026-12-18 (design_decisions.md A50; topics 9 + 11, decisions 7 and 10
// of the user). FROZEN for the measured runs. The request mix: lib/mix.js; open model (arrival rate).
// SCENARIO slownode (19 min): 120 rps, where the 1-8 health model (p025_8pods) gives 3 pods (band 89.3-172.7) and 4 are
// not healthy (band 145.7-228.2). run_experiment.sh starts a noisy neighbour next to the kind node at t = 7 min
// (slow_node.sh start $SLOW_NODE_WEIGHT, the weight A50's calibration chose) and removes it at the end, so the cause
// lasts to the end, as in a fault: every pod runs slower and a restart does not remove it (the CPU per request also
// rises, 1.3-1.6 times the reference in the trials of 17/12, so the CPU HPA sees it). The service then needs N* pods
// (A50), more than the model gives for the load: an agent's one-off scale is undone by the model, a hold keeps it.
//   0:00- 5:00  ramp to 120 rps                     the model's count 1 -> 2 -> 3
//   5:00-19:00  120 rps                             3 pods; the neighbour from 7:00 (12 min, as before the change)
// Until 2026-12-18: the ramp took 2 min and the neighbour started at 4:00 (16 min). From 1 pod that ramp broke the NFR for
// ~70 s before the fault for both methods (17/12: p95 up to 1.8 s with v17, 5 s with the HPA).
import { loginPool, mixedRequest } from './lib/mix.js';

export const options = {
    scenarios: {
        load: { executor: 'ramping-arrival-rate', startRate: 0, stages: [
                { duration: '5m', target: 1200 },   // 120.0 rps  ramp
                { duration: '14m', target: 1200 },  // 120.0 rps  the neighbour from 7:00
            ], timeUnit: '10s', preAllocatedVUs: 200, maxVUs: 3000 },
    },
    summaryTrendStats: ['avg', 'p(50)', 'p(95)', 'p(99)', 'max'],
};

export function setup() { return loginPool(); }
export default function (pool) { mixedRequest(pool); }
