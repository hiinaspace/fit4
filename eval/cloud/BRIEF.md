# Measure fit4 on a cloud machine

For an agent on a fresh Linux machine. Measure and report; don't change fit4, open a pull request or push anything. One machine is enough: start no other sessions or subagents. Use only the clips the script fetches or makes.

The question: does the speedup of the predicting sweep (`main`) over the version before it (`4726c4c`) hold on this CPU, does it pick the same encodes, and are timings here steady enough to trust?

## Set up

Script it, and note each step's time and anything the network policy blocks. Report a blocked download; don't work around the policy.

1. `git fetch origin cloud-check && git checkout --detach origin/cloud-check`, then `git worktree add --detach /tmp/fit4-old 4726c4c`. Fetch more history if the clone is shallow.
2. Put an FFmpeg 7.1 or later on PATH, with `libx264`, `libvpx-vp9`, `libwebp` and the `xpsnr` filter. Check what is installed first. Prefer a build that links libvpx dynamically as `libvpx.so.12` (conda-forge, for example): the fast VP9 library from the `libvpx-fit4` wheel only loads there. A static build uses its own libvpx. The script prints which one ran as `vp9`.
3. `uv sync`, then `uv run pytest -q`.

## Measure

Run nothing else meanwhile.

1. `uv run python eval/cloud/compare.py /tmp/quick.json --quick --old /tmp/fit4-old` checks the setup.
2. In the background: `uv run python eval/cloud/compare.py /tmp/full.json --old /tmp/fit4-old --only quake,city,generated`. It saves after every step. Expect about an hour on 4 CPUs. Wait in long single waits, not frequent polls. Stop at 90 minutes and report what there is.
3. Afterwards: `uv run python eval/cloud/compare.py /tmp/spread2.json --parts spread`, to see drift.

## Report

In the final message: the setup commands that worked, the exact contents of `/tmp/full.json` and `/tmp/spread2.json` as code blocks, the pytest result with reasons for skips, CPU model, core count, memory and disk, any time, disk or network limits met, the total time, and what was not checked.
