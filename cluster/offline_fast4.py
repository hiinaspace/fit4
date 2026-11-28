"""Offline table for PREREG-fast4.md: VP9 candidates with floor ratio in [LO, 2.0), first-try overshoot vs later tries.

Ratio = prune.floor_ratio on the probe saved in the fast3 JSON (same code as the pipeline). Outcomes come from the
ground-truth (full sweep) JSONs: every VP9 entry (screening and final) for that label. Usage:
  python3 offline_fast4.py EVAL_ROOT   (EVAL_ROOT = /mnt/pool/fit4-sweep-eval)
"""
import json, sys
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from fit4 import prune
from fit4.preflight import Probe

root = Path(sys.argv[1])
LIMIT = 4 << 20
rows = []
for gt_dir in ("cluster", "cluster-d"):
    for p in sorted((root / gt_dir).glob("*.json")):
        wid = p.stem
        if p.name.endswith(".error.json"):
            continue
        fp = root / "cluster-fast3" / p.name
        if not fp.exists():
            continue
        f, gt = json.load(open(fp)), json.load(open(p))
        if "probe" not in f:
            continue
        pr = Probe.from_json(json.dumps(f["probe"]))
        for c in gt["dump"]["candidates"]:
            if c["codec"] != "vp9" or not c.get("tries") or float(c["fps"]) < 0.75 * pr.src_fps:
                continue
            cand = NS(codec="vp9", height=c["height"], fps=c["fps"])
            r = prune.floor_ratio(pr, cand, LIMIT, 0.0)
            if r is None or not (1.2 <= r < 2.0):
                continue
            t = c["tries"]
            rows.append(dict(win=wid, label=c["label"], final=c["final"], ratio=r, n=len(t),
                             first_over=t[0]["size"] / LIMIT - 1, sizes=[x["size"] for x in t],
                             fits=[x["fits"] for x in t], fit_any=any(x["fits"] for x in t),
                             cpu_first=t[0]["cpu_s"], cpu_all=sum(x["cpu_s"] for x in t),
                             failed=c.get("failed_to_fit")))
rows.sort(key=lambda r: (r["ratio"], r["win"], not r["final"]))
print("| ratio | window | label | stage | first-try size over limit | tries | later tries fit | fit on try | CPU first | CPU all |")
print("|---|---|---|---|---|---|---|---|---|---|")
for r in rows:
    k = r["fits"].index(True) + 1 if r["fit_any"] else "-"
    print(f"| {r['ratio']:.2f} | {r['win']} | {r['label']} | {'final' if r['final'] else 'screen'} | {r['first_over']*100:+.1f}% | {r['n']} | "
          f"{'yes' if r['fit_any'] and k != 1 else ('fit first' if r['fit_any'] else 'no')} | {k} | {r['cpu_first']:.0f} | {r['cpu_all']:.0f} |")
json.dump(rows, open(sys.argv[2], "w"), indent=1) if len(sys.argv) > 2 else None
