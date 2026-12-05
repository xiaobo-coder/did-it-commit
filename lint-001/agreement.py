"""Agreement between the first coder (contracts.py) and the blind second coder (BLIND-LINT-LABELS.csv):
percent agreement and Cohen's kappa per feature, disagreement list, and the checker verdicts under the
second coder's labels. Usage: python -I agreement.py ../BLIND-LINT-LABELS.csv OUT.json"""
import csv
import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from contracts import C  # noqa: E402
import lint  # noqa: E402

FEAT = ("remote", "retry", "read", "async", "cached_5xx", "basis")


def mine(c, f):
    if f == "remote":
        return "yes" if c["remote"] else "no"
    if f == "async":
        return c["async_"] or "none"
    if f == "cached_5xx":
        return "yes" if c["cached_5xx"] else "no"
    if f == "basis":
        return "assumed" if "assumed" in c["basis"] else ("doc" if c["basis"] == "doc" else "source")
    return c[f]


def kappa(a, b):
    n = len(a); po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / n / n
    return po, (po - pe) / (1 - pe) if pe < 1 else 1.0


theirs = {r["row_id"].strip(): r for r in csv.DictReader(open(sys.argv[1]))}
out, dis = {}, []
for f in FEAT:
    a = [mine(c, f) for c in C if c["id"] in theirs]
    b = [theirs[c["id"]][f].strip() for c in C if c["id"] in theirs]
    po, k = kappa(a, b)
    out[f] = {"n": len(a), "agreement": round(po, 3), "kappa": round(k, 3)}
    dis += [{"row": c["id"], "feature": f, "first": x, "second": y} for c, x, y in zip([c for c in C if c["id"] in theirs], a, b) if x != y]
verd = []
for c in C:
    if c["id"] not in theirs:
        continue
    t = theirs[c["id"]]
    c2 = dict(c, remote=t["remote"].strip() == "yes", retry=t["retry"].strip(), read=t["read"].strip(),
              async_=None if t["async"].strip() in ("none", "") else t["async"].strip(),  # no_status: HN branch, no status probe
              cached_5xx=t["cached_5xx"].strip() == "yes")
    verd.append({"row": c["id"], "first": lint.lint(c)["all"], "second": lint.lint(c2)["all"]})
out["verdict_agreement"] = sum(v["first"] == v["second"] for v in verd)
out["verdict_n"] = len(verd)
out["second_non_diagnosable"] = sum(not v["second"] for v in verd)
out["disagreements"] = dis
out["verdicts"] = verd
Path(sys.argv[2]).write_text(json.dumps(out, indent=1))
print(json.dumps({k: v for k, v in out.items() if k not in ("disagreements", "verdicts")}, indent=1))
