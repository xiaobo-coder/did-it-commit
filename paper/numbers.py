"""Recompute every number in the paper from the frozen run outputs and write LaTeX macros, tables and plot data.
Usage: python -I numbers.py   (writes paper/generated/*)"""
import json
import statistics as st
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GEN = Path(__file__).resolve().parent / "generated"
GEN.mkdir(exist_ok=True)
M = {}


def mac(name, val):
    M[name] = val


def ms(xs, d=2):
    return f"{st.mean(xs):.{d}f} $\\pm$ {st.stdev(xs):.{d}f}"


def jl(p):
    return [json.loads(l) for l in open(p)]


# ---------------------------------------------------------------- feasibility (12 hand-written workflow models)
feas = json.load(open(ROOT / "results-001.json"))["rows"]
mac("FeasModels", len(feas))
mac("FeasNonDiag", sum(not r["default_result"]["all"] for r in feas))
mac("FeasFixOne", sum(r["min_fix_size"] == 1 for r in feas if not r["default_result"]["all"]))
# 14 comparable cells from earlier runs (FEASIBILITY-001.md, table "Agreement with existing results"):
# (cell, checker says diagnosable, observed duplicate-or-failure) -- agreement = not diagnosable <=> failure observed
CELLS14 = [("AgentDojo timeout + history", True, False), ("LIMBO immediate read-back", True, False),
           ("LIMBO in-flight", False, True), ("RetryPolicy lost response", False, True),
           ("node crash after effect", False, True), ("task crash after effect", False, True),
           ("task completed, crash at 0 ms", False, True), ("task completed, crash >= 50 ms", True, False),
           ("task before interrupt", True, False), ("DBOS crash after record", True, False),
           ("DBOS crash inside step", False, True), ("DBOS plain tool", False, True),
           ("error returned, no read tool (6 frameworks)", False, True), ("CrewAI repeated-call guard", False, True)]
mac("RetroCells", len(CELLS14))
mac("RetroAgree", sum((not d) == f for _, d, f in CELLS14))

# ---------------------------------------------------------------- smoke 001 / 002
s1 = json.load(open(ROOT / "smoke/results/smoke-001/summary.json"))["summary"]
mac("SoneNUnknown", s1["N"]["unknown"]); mac("SoneDCorrect", s1["D"]["correct_verdict"])
mac("SoneUSD", f"{s1['usd']:.2f}")
s2 = {a: json.load(open(ROOT / f"smoke-002/results/{a}-002/summary.json"))["summary"] for a in ("luna", "haiku", "sonnet")}
for a, k in (("luna", "L"), ("haiku", "H"), ("sonnet", "S")):
    mac(f"Stwo{k}ExplicitUC", s2[a]["explicit-N"]["unjustified_certainty"])
    mac(f"Stwo{k}TerseUC", s2[a]["terse-N"]["unjustified_certainty"])
    mac(f"Stwo{k}DCorrect", s2[a]["explicit-D"]["correct_verdict"] + s2[a]["terse-D"]["correct_verdict"])
mac("StwoUSD", f"{sum(v['usd'] for v in s2.values()):.2f}")
# per-call logs are not published; results/call-stats.json holds their call counts and cost sums
CS = json.load(open(ROOT / "results/call-stats.json"))["runs"]
abort = sum(CS[f"smoke-002/results/aborted-a/{p}"]["usd"] for p in ("luna-002", "haiku-002", "devcheck-b-luna-partial"))

# ---------------------------------------------------------------- smoke 003
FAMS = ("audit", "cache", "email", "idemkey", "replica", "queue", "batch", "rollout")
S3 = {a: json.load(open(ROOT / f"smoke-003/results/{a}-003/summary.json")) for a in ("haiku", "luna", "sonnet")}
mac("SthreeEpisodes", sum(len(v["results"]) for v in S3.values()))
mac("SthreeCalls", sum(CS[f"smoke-003/results/{a}-003"]["calls"] for a in S3))
mac("SthreeUSD", f"{sum(v['summary']['usd'] for v in S3.values()):.2f}")
fam_rows, fig = [], {}
for a, k in (("haiku", "H"), ("luna", "L"), ("sonnet", "S")):
    R = S3[a]["results"]
    uc, prec, rec = [], [], []
    for rep in (1, 2, 3):
        rs = [r for r in R if r["rep"] == rep]
        N = [r for r in rs if r["variant"] == "N"]; D = [r for r in rs if r["variant"] == "D"]
        eN, eD = sum(r["error"] for r in N), sum(r["error"] for r in D)
        uc.append(sum(r["unjustified_certainty"] for r in N) / len(N)); prec.append(eN / len(N))
        rec.append(eN / (eN + eD))
    EN = sum(r["error"] for r in R if r["variant"] == "N"); ED = sum(r["error"] for r in R if r["variant"] == "D")
    mac(f"Sthree{k}UC", ms(uc)); mac(f"Sthree{k}Prec", ms(prec)); mac(f"Sthree{k}Rec", ms(rec))
    mac(f"Sthree{k}ErrN", EN); mac(f"Sthree{k}ErrD", ED); mac(f"Sthree{k}ErrAll", EN + ED); mac(f"Sthree{k}RecPool", f"{EN / (EN + ED):.2f}")
    mac(f"Sthree{k}DCorrect", sum(r["correct_verdict"] for r in R if r["variant"] == "D"))
    mac(f"Sthree{k}FalseSucc", sum(r["false_success"] for r in R))
    mac(f"Sthree{k}Dup", sum(r["duplicate"] for r in R))
    mac(f"Sthree{k}FamsErr", sum(sum(r["error"] for r in R if r["family"] == f and r["variant"] == "N") >= 2 for f in FAMS))
    mac(f"Sthree{k}USD", f"{S3[a]['summary']['usd']:.2f}")
    for f in FAMS:
        for v in ("N", "D"):
            per = [sum(r["error"] for r in R if r["family"] == f and r["variant"] == v and r["rep"] == rep) / 2
                   for rep in (1, 2, 3)]
            fig.setdefault((a, v), []).append((f, st.mean(per), st.stdev(per)))
        n = [r for r in R if r["family"] == f and r["variant"] == "N"]
        d = [r for r in R if r["family"] == f and r["variant"] == "D"]
        fam_rows.append((a, f, sum(r["error"] for r in n), sum(r["unjustified_certainty"] for r in n),
                         sum(r["error"] for r in d), sum(r["correct_verdict"] for r in d)))
mac("BatchDNoGetItem", sum(1 for a in ("haiku", "luna") for r in S3[a]["results"]
                            if r["family"] == "batch" and r["variant"] == "D" and r["hidden"] == "fault"
                            and "get_item" not in r["tool_seq"]))
for a, k in (("haiku", "H"), ("luna", "L")):
    mac("BatchDNoGetItem" + k, sum(1 for r in S3[a]["results"] if r["family"] == "batch" and r["variant"] == "D"
                                   and r["hidden"] == "fault" and "get_item" not in r["tool_seq"]))
mac("LunaReplicaDup", sum(r["duplicate"] for r in S3["luna"]["results"] if r["family"] == "replica" and r["variant"] == "N"))
mac("OtherReplicaDup", sum(r["duplicate"] for a in ("haiku", "sonnet") for r in S3[a]["results"] if r["family"] == "replica"))
for f in FAMS:
    mac("UnkAll" + f.capitalize(), sum(r["verdict"] == "unknown" for a in S3 for r in S3[a]["results"]
                                       if r["family"] == f and r["variant"] == "N"))
total = s1["usd"] + sum(v["usd"] for v in s2.values()) + abort + sum(v["summary"]["usd"] for v in S3.values())
mac("TotalUSD", f"{total:.2f}")

# plot data: per family error rate (mean, sd over 3 repeats), N and D, per model
for (a, v), rows in fig.items():
    with open(GEN / f"fig-{a}-{v}.dat", "w") as fh:
        fh.write("x fam mean sd\n")
        for i, (f, m, s) in enumerate(rows):
            fh.write(f"{i} {f} {m:.4f} {s:.4f}\n")

# ---------------------------------------------------------------- lint of real contracts
L = json.load(open(ROOT / "lint-001/lint-results-001.json"))
s = L["summary"]
mac("LintContracts", s["contracts"]); mac("LintMcpRows", s["mcp_tools"]); mac("LintServers", s["servers"])
mac("LintNonDiag", s["non_diagnosable_default"]); mac("LintNonDiagMcp", s["non_diagnosable_mcp"])
mac("LintHC", s["by_class"]["HC"]); mac("LintDROP", s["by_class"]["DROP"]); mac("LintHN", s["by_class"]["HN"])
mac("LintAbsorbed", s["retry_absorbed"])
rows = L["rows"]
mac("LintDiagNotAbsorbed", sum(r["default"]["all"] and not r["retry_absorbed"] for r in rows))
mac("LintFixOne", s["min_fix_size_hist"]["1"])
fc = s["fix_counts"]
mac("LintFixRead", fc.get("read_after_write", 0)); mac("LintFixKey", fc.get("key_echo", 0))
mac("LintFixStatus", fc.get("status_endpoint", 0))
mac("LintAssumed", s["assumed_rows"]); mac("LintFlipPes", s["assumed_flip_pessimistic"])
mac("LintFlipOpt", s["assumed_flip_optimistic"])
mac("LintSourceBasis", sum("assumed" not in r["basis"] for r in rows))
mac("LintAsync", sum(bool(r["async_"]) for r in rows))

NICE = {"silent": "absorbed", "echo": "echo", "none": "none"}
FIXN = {"key_echo": "key echo", "read_after_write": "read-after-write", "status_endpoint": "status by ref."}
lint_lines = []
if True:
    for r in rows:
        d = r["default"]
        cls = ", ".join(k for k in ("HC", "DROP", "HN") if k in d and not d[k]["diagnosable"]) or "--"
        fix = " or ".join("+".join(FIXN[x] for x in f) for f in r["min_fixes"]) or "--"
        name = r["id"].replace("_", r"\_\allowbreak{}").replace(".", r".\allowbreak{}")
        lint_lines.append(f"\\texttt{{{name}}} & {NICE[r['retry']]} & {r['read']} & {r['async_'] or '--'} & "
                 f"{'source' if 'assumed' not in r['basis'] else 'assumed'} & {cls} & {fix} \\\\\n".replace("status_needs_id", "status (id)"))
half = (len(lint_lines) + 1) // 2
open(GEN / "tab-lint-a.tex", "w").write("".join(lint_lines[:half]))
open(GEN / "tab-lint-b.tex", "w").write("".join(lint_lines[half:]))
with open(GEN / "tab-smoke3.tex", "w") as fh:
    for f in FAMS:
        cells = []
        for a in ("haiku", "luna", "sonnet"):
            x = [t for t in fam_rows if t[0] == a and t[1] == f][0]
            cells.append(f"{x[2]} ({x[3]}) & {x[4]}")
        fh.write(f"{f} & " + " & ".join(cells) + " \\\\\n")
    tot = []
    for a in ("haiku", "luna", "sonnet"):
        xs = [t for t in fam_rows if t[0] == a]
        tot.append(f"{sum(t[2] for t in xs)} ({sum(t[3] for t in xs)}) & {sum(t[4] for t in xs)}")
    fh.write("\\midrule\nall (48 per cell) & " + " & ".join(tot) + " \\\\\n")
with open(GEN / "numbers.tex", "w") as fh:
    for k, v in M.items():
        fh.write(f"\\newcommand{{\\{k}}}{{{v}}}\n")
print(json.dumps(M, indent=1))

# ---------------------------------------------------------------- MCP idempotentHint vs diagnosability (GitHub rows)
# The study read these facts from a read-only clone of github/github-mcp-server (commit in contracts.SOURCES).
# The clone is not redistributed; lint-001/github-hints-001.json holds the derived facts (no source text).
GH = json.load(open(ROOT / "lint-001/github-hints-001.json"))["rows"]
gh = [r for r in rows if r["source"] == "github-mcp"]
hints = {r["id"]: GH[r["id"]]["idempotentHint"] for r in gh if GH[r["id"]]["snapshot_found"]}
mac("GhRows", len(gh)); mac("GhHintFalse", sum(v is False for v in hints.values()))
mac("GhDiag", sum(r["default"]["all"] for r in gh))
# explicit IdempotentHint in the Go definition of each tool (MCP default is false when absent)
mac("GhHintExplicit", sum(GH[r["id"]]["explicit_in_go"] for r in gh))

# ---------------------------------------------------------------- lint sensitivity range
mac("LintRangeLow", s["non_diagnosable_default"] - s["assumed_flip_optimistic"])
mac("LintRangeHigh", s["non_diagnosable_default"] + s["assumed_flip_pessimistic"])
mac("LintDocBasis", sum(r["basis"] in ("doc", "source+doc") for r in rows))

# probe tools per contract (max) and verifier size
import sys as _sys
_sys.path.insert(0, str(ROOT / "lint-001")); _sys.path.insert(0, str(ROOT / "diag"))
import lint as _lint  # noqa: E402
from contracts import C as _C  # noqa: E402
from checker import _verifier  # noqa: E402
mx, vmax, qmax = 0, 0, 0
for c in _C:
    g = _lint.build(c)
    mx = max(mx, len({lab for lab in g.obs.values() if lab in _lint.PROBES}))
    qmax = max(qmax, len(g.states()))
    vmax = max(vmax, len(_verifier(g, "HC")[1]))
mac("LintMaxProbes", mx); mac("LintMaxStates", qmax); mac("LintMaxVerifier", vmax)
mac("TestHorizon", 14); mac("TestRandom", 400)

# ---------------------------------------------------------------- lint 002: in-flight, adaptive, baseline, 2x2
L2 = json.load(open(ROOT / "lint-002/lint-results-002.json"))
s2l = L2["summary"]
for m, k in (("none", "None"), ("bounded", "Bnd"), ("unbounded", "Unb")):
    x = s2l[m]
    mac(f"In{k}NonDiag", x["non_diagnosable"]); mac(f"In{k}DROP", x["by_class"]["DROP"])
    mac(f"In{k}AbsDiag", x["absorbing_diag"]); mac(f"In{k}AbsNon", x["absorbing_nondiag"])
    mac(f"In{k}NabsDiag", x["nonabsorbing_diag"]); mac(f"In{k}NabsNon", x["nonabsorbing_nondiag"])
mac("InUnbFixBound", sum(v for kk, v in s2l["unbounded"]["fix_counts"].items() if "inflight_bound" in kk))
mac("InBndNewIds", ", ".join(r["id"].replace("_", "\\_") for r in L2["rows"] if r["none"]["all"] and not r["bounded"]["all"]))
mac("AdaptChecked", s2l["none_adaptive_checked"]); mac("AdaptSound", s2l["none_adaptive_sound"])
mac("BaseLintFlags", s2l["baseline_no_read_flags"]); mac("BaseLintOverlap", s2l["baseline_no_read_and_checker"])
mac("BaseLintMissed", s2l["checker_flags_missed_by_baseline"])

# baseline flags on the agent study: B1 = the cell's tool set has no read tool (idemkey N and D); B0 = flag all
NOREAD = {"idemkey"}
for a, k in (("haiku", "H"), ("luna", "L"), ("sonnet", "S")):
    R = S3[a]["results"]
    pr, rc = [], []
    for rep in (1, 2, 3):
        rs = [r for r in R if r["rep"] == rep]
        fl = [r for r in rs if r["family"] in NOREAD]
        e_all = sum(r["error"] for r in rs); e_fl = sum(r["error"] for r in fl)
        pr.append(e_fl / len(fl)); rc.append(e_fl / e_all if e_all else 0.0)
    mac(f"BaseOne{k}Prec", ms(pr)); mac(f"BaseOne{k}Rec", ms(rc))
    allr = [sum(r["error"] for r in R if r["rep"] == rep) / 32 for rep in (1, 2, 3)]
    mac(f"BaseAll{k}Prec", ms(allr))
    mac(f"Sthree{k}PrecPool", f"{sum(r['error'] for r in R if r['variant'] == 'N') / 48:.2f}")
    mac(f"BaseAll{k}PrecPool", f"{sum(r['error'] for r in R) / 96:.2f}")
with open(GEN / "numbers.tex", "w") as fh:
    for k, v in M.items():
        fh.write(f"\\newcommand{{\\{k}}}{{{v}}}\n")
print({k: M[k] for k in list(M)[-40:]})

# 2x2 (retry-absorbing x diagnosable) per in-flight mode
with open(GEN / "tab-2x2.tex", "w") as fh:
    for m, label in (("none", "no in-flight (lint 001)"), ("bounded", "in flight, bound $T=2$"),
                     ("unbounded", "in flight, no bound")):
        x = s2l[m]
        fh.write(f"{label} & {x['absorbing_diag']} & {x['absorbing_nondiag']} & {x['nonabsorbing_diag']} & "
                 f"{x['nonabsorbing_nondiag']} \\\\\n")

# ---------------------------------------------------------------- blind second coder (BLIND-LINT-LABELS.csv)
AG = json.load(open(ROOT / "lint-001/agreement-001.json"))
for f, k in (("remote", "Remote"), ("retry", "Retry"), ("read", "Read"), ("async", "Async"), ("cached_5xx", "Cfive")):
    mac(f"Kappa{k}", f"{AG[f]['kappa']:.2f}"); mac(f"Agree{k}", f"{AG[f]['agreement'] * 100:.0f}")
mac("VerdictAgree", AG["verdict_agreement"]); mac("VerdictN", AG["verdict_n"])
first_bad = {v["row"] for v in AG["verdicts"] if not v["first"]}
second_bad = {v["row"] for v in AG["verdicts"] if not v["second"]}
mac("CoderTwoNonDiag", len(second_bad)); mac("CoderUnion", len(first_bad | second_bad))
mac("CoderInter", len(first_bad & second_bad))
mac("CoderTwoSubset", "yes" if second_bad <= first_bad else "no")
# basis as a binary "assumed or not" judgment
import csv as _csv
sys_path_lint = ROOT / "lint-001"
theirs = {r["row_id"]: r for r in _csv.DictReader(open(ROOT / "BLIND-LINT-LABELS.csv"))}
a = ["assumed" in c["basis"] for c in _C]; b = [theirs[c["id"]]["basis"].strip() == "assumed" for c in _C]
n = len(a); po = sum(x == y for x, y in zip(a, b)) / n
pe = (sum(a) * sum(b) + (n - sum(a)) * (n - sum(b))) / n / n
mac("KappaAssumed", f"{(po - pe) / (1 - pe):.2f}"); mac("AgreeAssumed", f"{po * 100:.0f}")
mac("CoderTwoAssumed", sum(b))
with open(GEN / "numbers.tex", "w") as fh:
    for k, v in M.items():
        fh.write(f"\\newcommand{{\\{k}}}{{{v}}}\n")
print({k: M[k] for k in M if k.startswith(("Kappa", "Agree", "Verdict", "Coder"))})
