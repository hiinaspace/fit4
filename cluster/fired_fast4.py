"""Which windows ran a floor try or a half-rate check, and what they did: python3 fired_fast4.py FAST_DIR [PREFIXES] (reads ID/log.txt)."""
import re, sys
from pathlib import Path
d = Path(sys.argv[1]); pre = tuple(sys.argv[2].split(",")) if len(sys.argv) > 2 else ()
for p in sorted(d.glob("*/log.txt")):
    if not p.parent.name.startswith(pre):
        continue
    lines = p.read_text().splitlines()
    out = []
    for i, l in enumerate(lines):
        if "floor try:" in l:
            out.append(l.strip())
            for m in lines[i + 1:i + 12]:
                if re.search(r"final round|skipped: never|encodes\)", m) and "floor" not in m:
                    out.append("   " + m.strip())
                if m.startswith("half-rate") or m.startswith("first passes"):
                    break
        elif "half-rate check" in l:
            out.append(l.strip())
    ch = [l for l in lines if l.startswith("chose ")]
    if out:
        print(f"{p.parent.name}:"); [print("  " + o) for o in out]; print("  " + (ch[-1] if ch else "?"))
