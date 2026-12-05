"""Write the example checker output of the Tool section (generated/witness-notion.txt) with the package code.
Contract notion.post_page from lint-001/contracts.py: verdicts and witness pair under the best static probe set
(checker.active_check + run_feasibility.evaluate, as in lint.py), then the minimal fix from lint.py's search.
Usage: python3 -I paper/witness.py [PACKAGE_ROOT]   (default: the repository root)"""
import sys
import textwrap
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "diag")); sys.path.insert(0, str(ROOT / "lint-001"))
import lint as L  # noqa: E402
from checker import active_check  # noqa: E402
from contracts import C  # noqa: E402
from run_feasibility import evaluate  # noqa: E402

CID, W = "notion.post_page", 46
c = next(x for x in C if x["id"] == CID)
res, keep = active_check(L.build(c), L.PROBES, evaluate=lambda h: evaluate(h, L.DROP))
# first single named fix that makes every class diagnosable (lint.py reports minimum fix size 1 for this row)
fx = next([f] for f in L.FIXES if L.lint(L.apply_fixes(c, {f}))["all"])
after = L.lint(L.apply_fixes(c, set(fx)))
out = [f"contract  {CID}", f"probes    {', '.join(keep)}"]
for k in ("HC", "DROP", "HN"):
    if k in res:
        out.append(f"{k:<9} " + ("diagnosable, k_obs = %d" % res[k]["k_obs"] if res[k]["diagnosable"]
                                  else "not diagnosable"))
w = res["HC"]["witness"]
out.append("HC witness pair (same observations):")
for name, seq in (("faulty", w["faulty_trace"]), ("normal", w["normal_trace"]),
                  ("observed", w["shared_observation"])):
    lines = textwrap.wrap(" ".join(seq), W - 10)
    out += [f"{name:<9} {lines[0]}"] + [" " * 10 + x for x in lines[1:]]
out.append(f"fix       {' + '.join(fx)}")
out.append("after     " + ", ".join(f"{k} k_obs = {after[k]['k_obs']}" for k in ("HC", "DROP", "HN") if k in after))
(Path(__file__).resolve().parent / "generated" / "witness-notion.txt").write_text("\n".join(out) + "\n")
print("\n".join(out))
