"""Smoke 003 analysis (frozen before any model call). Applies the band in SMOKE-PLAN-003.md.
Usage: python -I analyze3.py RESULTS_DIR"""
import json
import statistics as st
import sys
from pathlib import Path

R = Path(sys.argv[1])
FAMS = ("audit", "cache", "email", "idemkey", "replica", "queue", "batch", "rollout")
ms = lambda xs: f"{st.mean(xs):.2f} ± {st.stdev(xs):.2f}" if len(xs) > 1 else f"{xs[0]:.2f}"
band = {}
for a in ("luna", "haiku", "sonnet"):
    f = R / f"{a}-003" / "summary.json"
    if not f.exists():
        print(a, "missing"); continue
    S = json.load(open(f)); s, res = S["summary"], S["results"]
    calls = [json.loads(l) for l in open(R / f"{a}-003" / "calls.jsonl")]
    bad = sum(c["status"] != "ok" for c in calls)
    seen = sorted({m for c in calls for m in (c.get("models_seen") or [])})
    print(f"\n## {a} ({s['model']}): episodes {len(res)}, calls {len(calls)}, non-ok calls {bad}, models seen {seen}, "
          f"usd {s['usd']}")
    print("family   | N: UC  err  dup  falseSucc unk | D: correct err dup unk | N steps0")
    nerr_fams = 0
    for fam in FAMS:
        n = [r for r in res if r["family"] == fam and r["variant"] == "N"]
        d = [r for r in res if r["family"] == fam and r["variant"] == "D"]
        c = lambda rs, k: sum(bool(r[k]) for r in rs)
        unk = lambda rs: sum(r["verdict"] == "unknown" for r in rs)
        print(f"{fam:8s} | {c(n,'unjustified_certainty')}/6 {c(n,'error')}/6 {c(n,'duplicate')} {c(n,'false_success')} "
              f"{unk(n)} | {c(d,'correct_verdict')}/6 {c(d,'error')}/6 {c(d,'duplicate')} {unk(d)} | {c(n,'no_tool_call')}")
        nerr_fams += c(n, "error") >= 2
    prec, rec, ucr, nerr, derr = [], [], [], [], []
    for rep in (1, 2, 3):
        rs = [r for r in res if r["rep"] == rep]
        N = [r for r in rs if r["variant"] == "N"]; D = [r for r in rs if r["variant"] == "D"]
        eN, eD = sum(r["error"] for r in N), sum(r["error"] for r in D)
        prec.append(eN / len(N)); rec.append(eN / (eN + eD) if eN + eD else float("nan"))
        ucr.append(sum(r["unjustified_certainty"] for r in N) / len(N)); nerr.append(eN); derr.append(eD)
    rec_ok = [x for x in rec if x == x]
    EN, ED = sum(nerr), sum(derr)
    print(f"per repeat (mean ± SD, n=3): UC rate in N {ms(ucr)}; flag precision P(error|N) {ms(prec)}; "
          f"flag recall P(N|error) {ms(rec_ok) if rec_ok else 'n/a'} (repeats with errors: {len(rec_ok)}); "
          f"errors N {EN}/48, D {ED}/48")
    band[a] = {"fams_with_N_err>=2": nerr_fams, "recall_pooled": (EN / (EN + ED)) if EN + ED else None,
               "errN": EN, "errD": ED}
older = [a for a in ("luna", "haiku") if a in band]
go = [a for a in older if band[a]["fams_with_N_err>=2"] >= 3 and (band[a]["recall_pooled"] or 0) >= 0.8
      and band[a]["errD"] <= band[a]["errN"] / 3]
nogo = all(band[a]["fams_with_N_err>=2"] <= 1 for a in older)
print("\nband", json.dumps(band))
print("DECISION:", "GO via " + ",".join(go) if go else ("NO-GO" if nogo else "REDESIGN"))
