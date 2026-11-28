"""Duplicate-frame ratio of the first 10 s of each pool window (mpdecimate defaults): python3 dupratio.py POOL.json > dup.json
ratio = 1 - kept frames / frames, from `ffmpeg -ss START -t 10 -i FILE -vf mpdecimate,showinfo`-free counting via -f null frame counts.
No fit4 code is involved (PREREG-fast3.md)."""
import json, os, re, subprocess, sys
pool = json.load(open(sys.argv[1]))
out = {}
for w in pool:
    path = (os.environ.get("VIDEOS") or "/mnt/pool/videos") + "/" + w["file"]
    n = min(10, w["duration"])
    def frames(vf):
        r = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-threads", "2", "-ss", str(w["start"]), "-t", str(n), "-i", path,
                            "-an", "-vf", vf, "-f", "null", "-"], capture_output=True, text=True)
        m = re.findall(r"frame=\s*(\d+)", r.stderr)
        return int(m[-1]) if m else None
    total, kept = frames("null"), frames("mpdecimate")
    out[w["id"]] = {"frames": total, "kept": kept, "ratio": None if not total or kept is None else round(1 - kept / total, 4)}
    print(w["id"], out[w["id"]], file=sys.stderr, flush=True)
json.dump(out, sys.stdout, indent=1)
