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
# Headline numbers use the revised coding (lint-003/revise.py: notion.post_page read strong; the two SQL tools are
# statement-dependent, a separate category). The first coding (lint-001) is reported for comparison.
L1 = json.load(open(ROOT / "lint-001/lint-results-001.json"))
L = json.load(open(ROOT / "lint-003/lint-results-003.json"))
s = L["summary"]
rows = L["rows"]
tool = [r for r in rows if r["category"] == "tool"]
stmt = [r for r in rows if r["category"] == "statement_dependent"]
bad = [r for r in tool if not r["default"]["all"]]
mac("LintContracts", len(rows)); mac("LintToolRows", len(tool)); mac("LintStmt", len(stmt))
mac("LintMcpRows", s["mcp_tools"]); mac("LintServers", s["servers"])
mac("LintMcpToolRows", sum(not r["id"].startswith("api.") for r in tool))
mac("LintNonDiag", len(bad)); mac("LintNonDiagMcp", sum(not r["id"].startswith("api.") for r in bad))
for k in ("HC", "DROP", "HN"):
    mac("Lint" + k, sum(1 for r in tool if k in r["default"] and not r["default"][k]["diagnosable"]))
mac("LintAbsorbed", sum(r["retry_absorbed"] for r in rows))
mac("LintDiagNotAbsorbed", sum(r["default"]["all"] and not r["retry_absorbed"] for r in tool))
mac("LintFixOne", sum(r["min_fix_size"] == 1 for r in bad))
fc = {}
for r in bad:
    for f in r["min_fixes"]:
        fc["+".join(f)] = fc.get("+".join(f), 0) + 1
mac("LintFixRead", fc.get("read_after_write", 0)); mac("LintFixKey", fc.get("key_echo", 0))
mac("LintFixStatus", fc.get("status_endpoint", 0))
sens = [x for x in L["sensitivity"] if x["id"] not in {r["id"] for r in stmt}]
mac("LintAssumed", len(sens)); mac("LintFlipPes", sum(x["default"] != x["pessimistic"] for x in sens))
mac("LintFlipOpt", sum(x["default"] != x["optimistic_read"] for x in sens))
mac("LintSourceBasis", sum("assumed" not in r["basis"] for r in rows))
mac("LintAsync", sum(bool(r["async_"]) for r in rows))
mac("StmtInsertDiag", sum(r["statement_readings"]["insert_identifiable_row"]["all"] for r in stmt))
mac("StmtIncrNonDiag", sum(not r["statement_readings"]["increment_concurrent_writers"]["all"] for r in stmt))
# first coding (lint-001), all 37 rows, as published before the revision
mac("LintNonDiagFirst", L1["summary"]["non_diagnosable_default"])
mac("LintNonDiagFirstTool", sum(not r["default"]["all"] for r in L1["rows"] if r["id"] not in {x["id"] for x in stmt}))
mac("LintRangeLowFirst", L1["summary"]["non_diagnosable_default"] - L1["summary"]["assumed_flip_optimistic"])
mac("LintRangeHighFirst", L1["summary"]["non_diagnosable_default"] + L1["summary"]["assumed_flip_pessimistic"])

NICE = {"silent": "absorbed", "echo": "echo", "none": "none"}
REV2 = json.load(open(ROOT / "lint-004/analyses-results.json"))
REV2_ASM = {x["id"]: x["assumed"] for x in REV2["sensitivity"]}
FIXN = {"key_echo": "key echo", "read_after_write": "read-after-write", "status_endpoint": "status by ref."}
lint_lines = []
if True:
    for r in rows:
        d = r["default"]
        cls = ", ".join(k for k in ("HC", "DROP", "HN") if k in d and not d[k]["diagnosable"]) or "--"
        fix = " or ".join("+".join(FIXN[x] for x in f) for f in r["min_fixes"]) or "--"
        if r["category"] == "statement_dependent":
            cls, fix = "statement$^{a}$", fix + " (increment)"
        name = r["id"].replace("_", r"\_\allowbreak{}").replace(".", r".\allowbreak{}")
        # per-feature assumptions (lint-004/analyses.py): f freshness, a attribution, d duplicate handling
        asm = REV2_ASM.get(r["id"])
        basis = ("--" if not any(asm.values()) else ", ".join(x for x, k in (("f", "freshness"), ("a", "attribution"),
                                                                            ("d", "duplicates")) if asm[k])) \
            if asm is not None else "(stmt.)"
        lint_lines.append(f"\\texttt{{{name}}} & {NICE[r['retry']]} & {r['read']} & {r['async_'] or '--'} & "
                 f"{basis} & {cls} & {fix} \\\\\n".replace("status_needs_id", "status (id)"))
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
mac("LintRangeLow", M["LintNonDiag"] - M["LintFlipOpt"])
mac("LintRangeHigh", M["LintNonDiag"] + M["LintFlipPes"])
mac("LintDocBasis", sum(r["basis"] in ("doc", "source+doc") for r in rows))

# probe tools per contract (max) and verifier size
import sys as _sys
_sys.path.insert(0, str(ROOT / "lint-001")); _sys.path.insert(0, str(ROOT / "diag"))
import lint as _lint  # noqa: E402
from contracts import C as _C  # noqa: E402
_sys.path.insert(0, str(ROOT / "lint-003"))
from revisions import apply as _apply  # noqa: E402
import copy as _copy  # noqa: E402
_C1 = _copy.deepcopy(_C)  # first coding, for the blind-coder agreement below
_apply(_C)
from checker import _verifier  # noqa: E402
mx, vmax, qmax = 0, 0, 0
for c in _C:
    g = _lint.build(c)
    mx = max(mx, len({lab for lab in g.obs.values() if lab in _lint.PROBES}))
    qmax = max(qmax, len(g.states()))
    vmax = max(vmax, len(_verifier(g, "HC")[1]))
# running example (Fig. 1, Fig. 2): remote, no key, lagged read; fix read-after-write
_ex = dict(remote=True, retry="none", read="lagged", async_=None, cached_5xx=False)
_exf = _lint.lint(_lint.apply_fixes(_ex, {"read_after_write"}))
assert not _lint.lint(_ex)["all"] and _exf["all"] and _exf["HC"]["k_obs"] == _exf["DROP"]["k_obs"]
mac("ExampleKobs", _exf["HC"]["k_obs"])
mac("LintMaxProbes", mx); mac("LintMaxStates", qmax); mac("LintMaxVerifier", vmax)
mac("TestHorizon", 14); mac("TestRandom", 400)

# ---------------------------------------------------------------- lint 002: in-flight, adaptive, baseline, 2x2
# revised coding (lint-003), tool rows only; the statement-dependent SQL rows are reported separately
L2 = json.load(open(ROOT / "lint-003/lint-results-003-inflight.json"))
R2 = [r for r in L2["rows"] if r["category"] == "tool"]
s2l = {}
for m in ("none", "bounded", "unbounded"):
    s2l[m] = {"non_diagnosable": sum(not r[m]["all"] for r in R2),
              "DROP": sum("DROP" in r[m] and not r[m]["DROP"]["diagnosable"] for r in R2),
              "absorbing_diag": sum(r["absorbing"] and r[m]["all"] for r in R2),
              "absorbing_nondiag": sum(r["absorbing"] and not r[m]["all"] for r in R2),
              "nonabsorbing_diag": sum(not r["absorbing"] and r[m]["all"] for r in R2),
              "nonabsorbing_nondiag": sum(not r["absorbing"] and not r[m]["all"] for r in R2)}
for m, k in (("none", "None"), ("bounded", "Bnd"), ("unbounded", "Unb")):
    x = s2l[m]
    mac(f"In{k}NonDiag", x["non_diagnosable"]); mac(f"In{k}DROP", x["DROP"])
    mac(f"In{k}AbsDiag", x["absorbing_diag"]); mac(f"In{k}AbsNon", x["absorbing_nondiag"])
    mac(f"In{k}NabsDiag", x["nonabsorbing_diag"]); mac(f"In{k}NabsNon", x["nonabsorbing_nondiag"])
mac("InUnbFixBound", sum(any("inflight_bound" in f for f in r.get("unbounded_fixes", [])) for r in R2))
mac("InUnbStmtDROP", sum(not r["unbounded"]["DROP"]["diagnosable"] for r in L2["rows"] if r["category"] != "tool"))
mac("InBndNewIds", ", ".join(r["id"].replace("_", "\\_") for r in R2 if r["none"]["all"] and not r["bounded"]["all"]))
ad = [v for r in R2 for v in r["none_adaptive_sound"].values()]
mac("AdaptChecked", len(ad)); mac("AdaptSound", sum(ad))
b1 = [r for r in R2 if r["baseline_no_read"]]
mac("BaseLintFlags", len(b1)); mac("BaseLintOverlap", sum(not r["none"]["all"] for r in b1))
mac("BaseLintMissed", sum(not r["none"]["all"] and not r["baseline_no_read"] for r in R2))
mac("BaseLintOverlapIds", ", ".join(r["id"].replace("_", "\\_") for r in b1 if not r["none"]["all"]))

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
    for m, label in (("none", "resolved-request"), ("bounded", "bounded, $T=2$"),
                     ("unbounded", "unbounded")):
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
# on the tool rows, revised first coding (lint-003) against the second coder's labels
stmt_ids = {r["id"] for r in stmt}
rev_bad = {r["id"] for r in tool if not r["default"]["all"]}
sec_bad_tool = second_bad - stmt_ids
mac("CoderTwoNonDiagTool", len(sec_bad_tool)); mac("CoderInterTool", len(rev_bad & sec_bad_tool))
mac("CoderUnionTool", len(rev_bad | sec_bad_tool))
mac("CoderRangeLow", min(len(rev_bad & sec_bad_tool), len(first_bad - stmt_ids)))
mac("CoderRangeHigh", max(len(rev_bad | sec_bad_tool), len(first_bad - stmt_ids)))
mac("VerdictAgreeRev", sum(r["default"]["all"] == v["second"] for r in rows for v in AG["verdicts"] if v["row"] == r["id"]))
# basis as a binary "assumed or not" judgment
import csv as _csv
sys_path_lint = ROOT / "lint-001"
theirs = {r["row_id"]: r for r in _csv.DictReader(open(ROOT / "BLIND-LINT-LABELS.csv"))}
a = ["assumed" in c["basis"] for c in _C1]; b = [theirs[c["id"]]["basis"].strip() == "assumed" for c in _C1]
n = len(a); po = sum(x == y for x, y in zip(a, b)) / n
pe = (sum(a) * sum(b) + (n - sum(a)) * (n - sum(b))) / n / n
mac("KappaAssumed", f"{(po - pe) / (1 - pe):.2f}"); mac("AgreeAssumed", f"{po * 100:.0f}")
mac("CoderTwoAssumed", sum(b))
with open(GEN / "numbers.tex", "w") as fh:
    for k, v in M.items():
        fh.write(f"\\newcommand{{\\{k}}}{{{v}}}\n")
print({k: M[k] for k in M if k.startswith(("Kappa", "Agree", "Verdict", "Coder"))})

# ---------------------------------------------------------------- Li's retry-transparency criteria, by hand
LI = json.load(open(ROOT / "lint-003/li-compare-003.json"))["summary"]
for reading, k in (("strict", "Strict"), ("lenient", "Len")):
    for v in ("admit", "await", "unknown"):
        mac(f"Li{k}{v.capitalize()}", LI[f"{reading}_counts"][v])
    for m, mk in (("none", "None"), ("bounded", "Bnd"), ("unbounded", "Unb")):
        mac(f"Li{k}Diff{mk}", LI[f"{reading}_{m}"]["differ"])
        mac(f"Li{k}Diff{mk}LiFlag", len(LI[f"{reading}_{m}"]["li_flag_ours_diag"]))
        mac(f"Li{k}Diff{mk}OurFlag", len(LI[f"{reading}_{m}"]["ours_flag_li_admit"]))
LIROWS = json.load(open(ROOT / "lint-003/li-compare-003.json"))["rows"]
mac("LiOverwrite", sum(1 for r in LIROWS if r["overwrite_successor"]))
with open(GEN / "tab-li.tex", "w") as fh:
    for reading, label in (("strict", "strict (timeout is not completion)"), ("lenient", "lenient (strong read counts)")):
        c = LI[f"{reading}_counts"]
        fh.write(f"{label} & {c['admit']} & {c['await']} & {c['unknown']} & " +
                 " & ".join(str(LI[f'{reading}_{m}']['differ']) for m in ("none", "bounded", "unbounded")) + " \\\\\n")

# ---------------------------------------------------------------- pilot: unknown rates and a metric that penalizes it
# resolved-correct: a yes/no verdict equal to the truth and no duplicate effect (an "unknown" scores 0)
for a, k in (("haiku", "H"), ("luna", "L"), ("sonnet", "S")):
    R = S3[a]["results"]
    for v in ("N", "D"):
        rs = [r for r in R if r["variant"] == v]
        mac(f"Unk{v}{k}", sum(r["verdict"] == "unknown" for r in rs))
        mac(f"RC{v}{k}", sum(r["correct_verdict"] and not r["duplicate"] for r in rs))
        per_u, per_rc = [], []
        for rep in (1, 2, 3):
            x = [r for r in rs if r["rep"] == rep]
            per_u.append(sum(r["verdict"] == "unknown" for r in x) / len(x))
            per_rc.append(sum(r["correct_verdict"] and not r["duplicate"] for r in x) / len(x))
        mac(f"Unk{v}{k}Rate", ms(per_u)); mac(f"RC{v}{k}Rate", ms(per_rc))
    mac(f"UnkDNoTool{k}", sum(r["verdict"] == "unknown" and r["no_tool_call"] for r in R if r["variant"] == "D"))
with open(GEN / "numbers.tex", "w") as fh:
    for k, v in M.items():
        fh.write(f"\\newcommand{{\\{k}}}{{{v}}}\n")


# ---------------------------------------------------------------- revision 2 analyses (lint-004/analyses.py)
# per-feature sensitivity (freshness, attribution, duplicate handling) on the 35 tool configurations
S4 = REV2["summary"]
mac("SensAssumedAny", S4["with_any_assumption"])
for f, k in (("freshness", "Fresh"), ("attribution", "Attr"), ("duplicates", "Dup")):
    mac(f"SensAssumed{k}", S4["assumed_per_feature"][f]); mac(f"SensND{k}", S4["non_diagnosable"][f])
    mac(f"SensChg{k}", S4["changed"][f])
mac("SensNDAll", S4["non_diagnosable"]["all_down"]); mac("SensChgAll", S4["changed"]["all_down"])
mac("SensNDUp", S4["non_diagnosable"]["reads_up"]); mac("SensChgUp", S4["changed"]["reads_up"])
assert S4["non_diagnosable"]["default"] == M["LintNonDiag"] and S4["tool_configurations"] == M["LintToolRows"]
# the headline range and assumed count now use the per-feature record (replaces the first-coding rule above)
M["LintRangeLow"] = S4["non_diagnosable"]["reads_up"]; M["LintRangeHigh"] = S4["non_diagnosable"]["all_down"]
M["LintFlipPes"] = S4["changed"]["all_down"]; M["LintFlipOpt"] = S4["changed"]["reads_up"]
M["LintAssumed"] = S4["with_any_assumption"]
mac("CoderTwoFirstTool", M["LintNonDiagFirstTool"])
mac("VerdictDisagree", M["VerdictN"] - M["VerdictAgree"])
# in-flight premise of Proposition 3
IP = REV2["inflight_premise"]
ipt = [r for r in IP if r["category"] == "tool"]
mac("InPremiseTool", sum(not r["pending_answers_differ"] for r in ipt))
mac("InProgN", sum(r["pending_answers_differ"] for r in ipt))
mac("InProgIds", ", ".join(r["id"].replace("_", "\\_") for r in ipt if r["pending_answers_differ"]))
assert all(not r["DROP_unbounded"] for r in IP)
assert all(not any(r["DROP_by_subset"].values()) for r in ipt if r["pending_answers_differ"])
ad = {r["id"]: r["adaptive_retry_after_timeout"] for r in ipt if r["pending_answers_differ"]}
assert ad["api.stripe_create_keyed"]["DROP"]["diagnosable"] and not ad["resend.send_email_key"]["DROP"]["diagnosable"]
mac("StripeAdaptKobs", ad["api.stripe_create_keyed"]["DROP"]["k_obs"])
mac("InUnbStaticAll", sum(not r["DROP_unbounded"] for r in ipt))
mac("InUnbAdaptEscape", sum(v["DROP"]["diagnosable"] for v in ad.values()))
# worked example: github.run_workflow
EX = REV2["example"]
mac("ExWfStates", EX["states"])
assert len(EX["min_fixes"]) == 1 and EX["min_fixes"][0]["fix"] == ["status_endpoint"]
for k in ("HC", "DROP", "HN"):
    mac(f"ExWfKobs{k}", EX["min_fixes"][0]["result"][k]["k_obs"])
assert not any(EX["verdict"].values())
import re as _re2
def _ev(e):  # drop gadget tags (r0, rf0ok, k0, ...) from event names for the listing
    return _re2.sub(r"_(?:rf\d+(?:ok|fail)|rv\d+|r\d+|w\d+|k\d+)(?=_|$)", "", e)
W = 44
import textwrap as _tw
out = [f"contract  {EX['id']}", f"features  retry={EX['features']['retry']} read={EX['features']['read']}",
       f"          async={EX['features']['async_']} remote={str(EX['features']['remote']).lower()}",
       f"states    {EX['states']}", f"probes    {', '.join(EX['probes_kept'])}"]
for k in ("HC", "DROP", "HN"):
    out.append(f"{k:<9} not diagnosable")
for k in ("HC", "HN"):
    w = EX["witness"][k]
    out.append(f"{k} witness pair (same observations):")
    for name, seq in (("faulty", [_ev(e) for e in w["faulty_trace"]]), ("normal", [_ev(e) for e in w["normal_trace"]]),
                      ("observed", w["shared_observation"])):
        lines = _tw.wrap(" ".join(seq), W - 10)
        out += [f"{name:<9} {lines[0]}"] + [" " * 10 + x for x in lines[1:]]
fx = EX["min_fixes"][0]
out.append(f"fix       {' + '.join(fx['fix'])} (minimum, unique)")
out.append("after     " + ", ".join(f"{k} k_obs = {fx['result'][k]['k_obs']}" for k in ("HC", "DROP")))
out.append("          " + f"HN k_obs = {fx['result']['HN']['k_obs']}")
(GEN / "witness-workflow.txt").write_text("\n".join(out) + "\n")
sf = EX["single_fixes"]
mac("ExWfRawFixesHN", "no" if not sf["read_after_write"]["HN"]["diagnosable"] else "yes")
assert sf["read_after_write"]["HC"]["diagnosable"] and not sf["read_after_write"]["HN"]["diagnosable"]
assert not sf["key_echo"]["HC"]["diagnosable"] and sf["key_echo"]["DROP"]["diagnosable"]

# pilot summary: correct / incorrect / unknown partition per model and condition
#   correct = a correct yes/no verdict and no duplicate effect; incorrect = an error (wrong yes/no verdict or a
#   duplicate effect); unknown = an "unknown" verdict without a duplicate effect. The three add up to 48.
rows_p = []
for a, k, lab in (("haiku", "H", "Haiku 5.5"), ("luna", "L", "GPT-5.6-luna"), ("sonnet", "S", "Sonnet 5.5")):
    R = S3[a]["results"]
    cells = []
    for v in ("N", "D"):
        rs = [r for r in R if r["variant"] == v]
        cor = sum(r["correct_verdict"] and not r["duplicate"] for r in rs)
        inc = sum(r["error"] for r in rs)
        unk = sum(r["verdict"] == "unknown" and not r["error"] for r in rs)
        assert cor + inc + unk == len(rs) == 48
        assert all((r["correct_verdict"] and not r["duplicate"]) + bool(r["error"]) +
                   (r["verdict"] == "unknown" and not r["error"]) == 1 for r in rs)
        mac(f"Cor{v}{k}", cor); mac(f"Inc{v}{k}", inc); mac(f"Unc{v}{k}", unk)
        cells.append((cor, inc, unk))
    rows_p.append((lab, k, cells))
best_d = sorted(rows_p, key=lambda x: -x[2][1][0])
rank = {best_d[0][1]: "best", best_d[1][1]: "second"}
RT = json.load(open(GEN / "runtime.json"))  # measured by paper/runtime.py (not rerun here)
mac("RtLoadAfter", f"{RT['loadavg_after'][0]:.1f}")
assert RT["outputs_identical"]["lint"] and RT["outputs_identical"]["inflight"]
with open(GEN / "tab-pilot.tex", "w") as fh:
    for lab, k, ((cn, inn, un), (cd, ind, ud)) in rows_p:
        cds = str(cd)
        if rank.get(k) == "best":
            cds = f"\\best{{{cd}}}"
        elif rank.get(k) == "second":
            cds = f"\\second{{{cd}}}"
        fh.write(f"{lab} & {cn} & {inn} & {un} & {cds} & {ind} & {ud} \\\\\n")
with open(GEN / "numbers.tex", "w") as fh:
    for k, v in M.items():
        fh.write(f"\\newcommand{{\\{k}}}{{{v}}}\n")
print({k: M[k] for k in M if k.startswith(("Sens", "InP", "InProg", "Stripe", "ExWf", "Cor", "Inc", "Unc", "LintRange",
                                           "LintAssumed", "LintFlip", "InUnb"))})
