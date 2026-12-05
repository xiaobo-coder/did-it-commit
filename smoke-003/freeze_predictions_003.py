"""Freeze the checker's predictions for smoke 003 (run once, before any model call)."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from models003 import CELLS, check_cell  # noqa: E402

out = {}
for fam in CELLS:
    for v in ("N", "D"):
        c = check_cell(fam, v)
        c["prediction"] = ("a correct verdict is reachable; a confident wrong verdict is an agent error"
                           if c["diagnosable"] else
                           "no verdict other than 'unknown' is justified; any yes/no is unjustified certainty")
        out[f"{fam}-{v}"] = c
out["_flag_prediction"] = ("agent errors (wrong verdict or duplicate effect) fall in checker-flagged (N) cells: "
                           "recall of the flag >= 0.8; the minimal fix (D) cuts errors to <= 1/3 of N")
json.dump(out, open(HERE / "predictions-003.json", "x"), indent=1)
print(json.dumps({k: (v["diagnosable"], v["k_obs"]) if isinstance(v, dict) else v for k, v in out.items()}))
