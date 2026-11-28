#!/bin/sh
# Ground-truth shard for the d windows: the cluster-oracle tooling (run_window.py, 3 h timeout, ncpu pinned to 16),
# output to /videos-out/cluster-d. Usage (from a snapshot of the cluster-oracle branch with this file and
# windows-d.json copied into its cluster/): sh cluster/run_shard_gt.sh SHARD_FILE
here=$(cd "$(dirname "$0")" && pwd)
shard=$1; shift
out=/videos-out/cluster-d
mkdir -p "$out"
ok=0; bad=0
for id in $(grep -v '^#' "$shard"); do
  echo "=== $id $(date -u +%FT%TZ)"
  if python3 "$here/run_window.py" "$id" --windows "$here/windows-d.json" --out "$out" "$@"; then ok=$((ok+1)); else
    bad=$((bad+1))
    [ -e "$out/$id.error.json" ] || printf '{"window": {"id": "%s"}, "error": "run_window.py died"}\n' "$id" > "$out/$id.error.json"
  fi
done
rm -rf /w/scratch
echo "shard done: $ok ok, $bad failed"
