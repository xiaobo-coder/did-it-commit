"""Measure the checker's runtime on the 37 lint contracts (package code, run with python3 -I).
Runs lint-001/lint.py (default mode: verdicts, k_obs, minimal-fix search, sensitivity) and lint-002/lint2.py
(three in-flight modes, adaptive check, fixes) as fresh interpreters, 5 times each, and reports wall-clock
mean and SD (includes interpreter start-up). Outputs are written to a temporary folder and compared with the
published results (they must not change).
Usage: python3 -I paper/runtime.py [PACKAGE_ROOT]   (default: the repository root)   (writes generated/runtime.tex and generated/runtime.json)"""
import json
import os
import platform
import statistics as st
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
GEN = Path(__file__).resolve().parent / "generated"
RUNS = 5
JOBS = {"lint": ("lint-001/lint.py", "lint-001/lint-results-001.json"),
        "inflight": ("lint-002/lint2.py", "lint-002/lint-results-002.json")}
n_contracts = len(json.load(open(ROOT / JOBS["lint"][1]))["rows"])
times, same = {k: [] for k in JOBS}, {}
load_before = os.getloadavg()
with tempfile.TemporaryDirectory() as tmp:
    for i in range(RUNS):
        for k, (script, ref) in JOBS.items():
            out = Path(tmp) / f"{k}-{i}.json"
            t0 = time.perf_counter()
            subprocess.run([sys.executable, "-I", str(ROOT / script), str(out)], cwd=tmp, check=True,
                           stdout=subprocess.DEVNULL)
            times[k].append(time.perf_counter() - t0)
            same[k] = same.get(k, True) and out.read_bytes() == (ROOT / ref).read_bytes()
load_after = os.getloadavg()
res = {"runs": RUNS, "contracts": n_contracts, "seconds": times, "outputs_identical": same,
       "python": platform.python_version(), "machine": platform.machine(), "system": platform.system(),
       "cpu_count": os.cpu_count(), "loadavg_before": load_before, "loadavg_after": load_after}
(GEN / "runtime.json").write_text(json.dumps(res, indent=1))
M = {"RtRuns": RUNS, "RtPython": platform.python_version(),
     "RtLintMean": f"{st.mean(times['lint']):.2f}", "RtLintSD": f"{st.stdev(times['lint']):.2f}",
     "RtInflightMean": f"{st.mean(times['inflight']):.2f}", "RtInflightSD": f"{st.stdev(times['inflight']):.2f}",
     "RtLintPerContractMs": f"{1000 * st.mean(times['lint']) / n_contracts:.0f}",
     "RtLoad": f"{load_before[0]:.1f}"}
with open(GEN / "runtime.tex", "w") as fh:
    for k, v in M.items():
        fh.write(f"\\newcommand{{\\{k}}}{{{v}}}\n")
print(json.dumps(res, indent=1)); print(M)
