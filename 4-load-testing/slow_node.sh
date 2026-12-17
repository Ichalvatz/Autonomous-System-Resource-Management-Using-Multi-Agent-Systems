#!/bin/bash
# The "slow node" of v17's scenarios (topics 9 + 11, decision 7 of the user, 16/12; design_decisions.md A50): a noisy
# neighbour on the machine that runs the kind node. A container next to the node (in the same Docker VM, outside
# Kubernetes) keeps THREADS busy loops (one per vCPU) at a CPU weight relative to the node's (cgroup v2 cpu.weight; the
# node container has the default 100). The pods then wait for the CPU they would otherwise get at once, as with CPU steal
# on a cloud VM: every pod, old or new, runs slower, the CPU each request costs stays the same, and a restart does not
# help. Nothing in the cluster shows the neighbour itself.
#   slow_node.sh start <weight>   start it (weight 1..10000; 100 = the same as the node)
#   slow_node.sh stop             remove it (also run by run_experiment.sh at the start and at the end of every run)
#   slow_node.sh status
NAME=aiops-slow-node
THREADS=${SLOW_NODE_THREADS:-8}
case "${1:-status}" in
  start)
    WEIGHT=${2:?weight}
    # docker's --cpu-shares becomes cpu.weight under cgroup v2 by runc's mapping: l = log2(shares),
    # weight = ceil(10^((l^2 + 125 l) / 612 - 7/34)), so shares 1024 = weight 100 (checked 17/12: shares 2622 gave 210,
    # the older linear mapping would give 100). Inverted here; the weight read back is printed.
    SHARES=$(awk -v w="$WEIGHT" 'BEGIN { c = 612 * (log(w) / log(10) + 7 / 34);
                                         l = (-125 + sqrt(125 * 125 + 4 * c)) / 2; printf "%d", 2 ^ l }')
    docker rm -f $NAME >/dev/null 2>&1
    docker run -d --name $NAME --label aiops=slow-node --cpu-shares "$SHARES" --entrypoint sh aiops-backend:latest \
      -c "for i in \$(seq $THREADS); do (while :; do :; done) & done; wait" >/dev/null || exit 1
    echo "slow node on: $THREADS busy threads, cpu.weight $(docker exec $NAME cat /sys/fs/cgroup/cpu.weight) (asked $WEIGHT)" ;;
  stop)
    docker rm -f $NAME >/dev/null 2>&1
    echo "slow node off" ;;
  status)
    docker ps --filter name=$NAME --format '{{.Names}} {{.Status}}' ;;
  *) echo "usage: $0 start <weight> | stop | status"; exit 2 ;;
esac
