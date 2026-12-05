"""Cross-check the contract builder against the frozen feasibility models (diag/workflows.py W1, W4)."""
import sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent / "diag"))
import lint  # noqa: E402
from run_feasibility import MODELS, best, build_for  # noqa: E402

base = dict(remote=True, retry="none", read="none", async_=None, cached_5xx=False)
cases = [  # (contract overrides, frozen model prefix, frozen fix set)
    ({}, "W1", set()), ({"read": "strong"}, "W1", {"readback"}), ({"retry": "silent"}, "W1", {"key_noecho"}),
    ({"retry": "echo"}, "W1", {"key_echo"}), ({"remote": False, "read": "unattr"}, "W4", {"select_readback"}),
]
ok = True
for over, pre, fx in cases:
    mine = lint.lint({**base, **over})
    name = [n for n in MODELS if n.startswith(pre + " ")][0]
    ref = best(build_for(name, MODELS[name], fx), MODELS[name]["drop"])
    for k in ("HC", "DROP"):
        if k in ref and k in mine:
            same = mine[k]["diagnosable"] == ref[k]["diagnosable"]
            ok &= same
            print(pre, sorted(fx), k, "lint", mine[k]["diagnosable"], mine[k]["k_obs"], "frozen", ref[k]["diagnosable"],
                  ref[k]["k_obs"], "OK" if same else "MISMATCH")
print("ALL OK" if ok else "MISMATCH FOUND")
