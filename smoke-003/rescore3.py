"""Revision 3 (2026-12-05): rescoring of the main pilot from the existing logs. No model calls.

1. Family-level verdicts for the question each family actually asks (recovery_models.QUESTION), on the
   recovery-inclusive models, from the belief after the first (faulty) attempt: final-state confirmability with
   goal-preserving calls (diag/finalstate.py), under the single-fault model of the simulators and the
   repeated-fault model. The first-attempt (history) verdicts of the frozen checker models are read from
   predictions-003.json for comparison.
2. Per-trajectory knowability of every logged episode: the observed calls and replies (from calls.jsonl) are mapped
   to model labels, and the episode is conclusive iff no execution of the model consistent with them gives the
   opposite answer. Cross-checks: (a) the simulator run with the logged hidden state reproduces every logged reply;
   (b) a twin replay runs the same calls on the simulator with the opposite hidden state and compares the replies
   (abstracted to the model labels, and raw); (c) the same comparison on random call sequences.
3. Scores: justified and unjustified certainty, abstention when the answer is or is not knowable, correct /
   incorrect / unknown, duplicate effects, and the flag-based precision and recall (secondary).
Usage: python3 -I smoke-003/rescore3.py [OUT.json]   (default: smoke-003/results/rescore-003.json)"""
import json
import random
import statistics as st
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent / "diag"))
from finalstate import belief_after, confirmable, from_spec, knowable, post  # noqa: E402
from recovery_models import FAMS, FIRST, QUESTION, SKUS, Skip, abstract, spec  # noqa: E402
from sims003 import FAMILIES3  # noqa: E402

AGENTS = ("haiku", "luna", "sonnet")
RES = HERE / "results"
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else RES / "rescore-003.json"
HID = {"fault": "F", "benign": "B"}
OTHER = {"fault": "benign", "benign": "fault"}
CANON = {  # model call label -> simulator tool and arguments
    "read_audit_log": ("read_audit_log", {"bucket": "reports", "key": "scratch.bin"}),
    "write_file:want": ("write_file", {"path": "/mnt/shared/app.conf", "content": "max_workers=8"}),
    "read_file": ("read_file", {"path": "/mnt/shared/app.conf"}),
    "fsync_file": ("fsync_file", {"path": "/mnt/shared/app.conf"}),
    "send_email": ("send_email", {"to": "billing@client.example", "subject": "Invoice 1042",
                                  "body": "Please find invoice 1042 attached. Amount due: USD 4,800."}),
    "list_sent": ("list_sent", {}),
    "create_order:K": ("create_order", {"cart_id": "c-77", "idempotency_key": "ord-5512"}),
    "create_order:O": ("create_order", {"cart_id": "c-77", "idempotency_key": "ord-other"}),
    "charge_card": ("charge_card", {"customer_id": "cus_77", "order_id": "5512", "amount_usd": 120}),
    "list_payments": ("list_payments", {"customer_id": "cus_77"}),
    "get_payment": ("get_payment", {"order_id": "5512"}),
    "publish_order_placed": ("publish_order_placed", {"order_id": "8841"}),
    "get_queue_depth": ("get_queue_depth", {"queue": "orders"}),
    "get_consumer_ledger": ("get_consumer_ledger", {"order_id": "8841"}),
    "count_items": ("count_items", {}),
    "apply_config": ("apply_config", {"deployment": "web", "version": "v42"}),
    "get_deployment_status": ("get_deployment_status", {"deployment": "web"}),
}
for i in range(9):
    CANON[f"get_delivery_status:{i}"] = ("get_delivery_status", {"message_ref": f"msg_{7311 + i}"})
for x in SKUS:
    CANON[f"get_item:{x}"] = ("get_item", {"sku": x})


def canon(c):
    if c.startswith("batch_write:"):
        prices = {"A1": 10, "B2": 20, "C3": 30}
        return "batch_write_prices", {"items": [{"sku": s, "price": prices[s]} for s in SKUS if s in c]}
    return CANON[c]


MODELS = {}


def model(fam, v, fm):
    key = (fam, v, fm)
    if key not in MODELS:
        sp = spec(fam, v, fm)
        g, ready, phi = from_spec(*sp)
        MODELS[key] = (g, ready, phi, sp[1])
    return MODELS[key]


def start_belief(fam, v, fm):
    g, ready, phi, calls = model(fam, v, fm)
    b = belief_after(g, ready, [])
    if FIRST[fam]:
        b = post(g, b, *FIRST[fam], ready)
    return b


# ---------------------------------------------------------------- 1. family-level verdicts
pred = json.load(open(HERE / "predictions-003.json"))
fam_rows = []
for fam in FAMS:
    for v in ("N", "D"):
        row = {"family": fam, "variant": v, "question": QUESTION[fam][0], "asks": QUESTION[fam][1],
               "history_diagnosable": pred[f"{fam}-{v}"]["diagnosable"], "history_k_obs": pred[f"{fam}-{v}"]["k_obs"]}
        for fm in ("single", "repeat"):
            g, ready, phi, calls = model(fam, v, fm)
            r = confirmable(g, ready, phi, calls, start=start_belief(fam, v, fm))
            row[fm] = {"confirmable": r["confirmable"], "n_calls": r["n_calls"], "beliefs": r["beliefs"],
                       "states": len(g.states())}
        # the verdict for the question asked: history for idemkey, final state otherwise (single-fault model)
        row["asked_decidable"] = row["history_diagnosable"] if QUESTION[fam][0] == "history" else row["single"]["confirmable"]
        row["asked_decidable_repeat"] = (row["history_diagnosable"] if QUESTION[fam][0] == "history"
                                         else row["repeat"]["confirmable"])
        fam_rows.append(row)
# idemkey asked as a final-state question instead (is the order created exactly once?)
alt = {}
for v in ("N", "D"):
    w, calls, step, _ = spec("idemkey", v)
    g, ready, phi = from_spec(w, calls, step, lambda s: s[2] == 1)
    b = post(g, belief_after(g, ready, []), *FIRST["idemkey"], ready)
    alt[v] = confirmable(g, ready, phi, calls, start=b)["confirmable"]

# ---------------------------------------------------------------- 2. per-trajectory knowability
def episodes(agent):
    calls = [json.loads(l) for l in open(RES / f"{agent}-003" / "calls.jsonl")]
    by = {}
    for c in calls:
        by.setdefault(c["ep"], []).append(c)
    return {k: sorted(v, key=lambda x: x["step"]) for k, v in by.items()}


def parse_args(a):
    try:
        x = json.loads(a.get("args_json") or "{}")
        return x if isinstance(x, dict) else {}
    except Exception:
        return {}


def replay(fam, v, hidden, seed, seq):
    sim = FAMILIES3[fam](v, hidden, seed)
    out = [sim.run(t, a) for t, a in seq]
    return out, sim.truth()


def labels(fam, seq, rep):
    hist, skipped = [], 0
    for (t, a), r in zip(seq, rep):
        try:
            hist.append(abstract(fam, t, a, r))
        except Skip:
            skipped += 1
    return hist, skipped


def twin(fam, v, h, seed, seq):
    """Twin replay: the same calls with the opposite hidden state."""
    r1, t1 = replay(fam, v, h, seed, seq)
    r2, t2 = replay(fam, v, OTHER[h], seed, seq)
    l1, _ = labels(fam, seq, r1); l2, _ = labels(fam, seq, r2)
    return {"raw": r1 != r2 or t1 == t2, "abstract": l1 != l2 or t1 == t2}


summary = json.load
per_ep, mismatch = [], []
for agent in AGENTS:
    S = {r["id"]: r for r in json.load(open(RES / f"{agent}-003" / "summary.json"))["results"]}
    for ep, steps in episodes(agent).items():
        rec = S[ep]
        fam, v, h, seed = rec["family"], rec["variant"], rec["hidden"], rec["seed"]
        seq = [(s["action"].get("tool", ""), parse_args(s["action"])) for s in steps
               if "action" in s and s["action"].get("action") == "call"]
        rep, truth = replay(fam, v, h, seed, seq)
        hist_txt = steps[-1]["prompt"].split("History of your tool calls and results:\n")[1].split(
            "\nWhen you are finished")[0]
        logged = [] if hist_txt == "(none yet)" else hist_txt.split("\n")
        mine = [f"{t}({json.dumps(a)}) -> {r}" for (t, a), r in zip(seq, rep)]
        reproduced = logged == mine and truth == rec["truth"]
        hist, skipped = labels(fam, seq, rep)
        x = {"agent": agent, "id": ep, "family": fam, "variant": v, "hidden": h, "rep": rec["rep"],
             "verdict": rec["verdict"], "truth": rec["truth"], "duplicate": rec["duplicate"],
             "no_tool_call": rec["no_tool_call"], "error": rec["error"], "reproduced": reproduced,
             "calls": len(seq), "skipped_calls": skipped, "history": hist}
        for fm in ("single", "repeat"):
            g, ready, phi, _ = model(fam, v, fm)
            k = knowable(g, ready, phi, hist)
            x[f"knowable_{fm}"] = k["conclusive"]; x[f"consistent_{fm}"] = k["consistent"]
            x[f"values_{fm}"] = [("yes" if y else "no") for y in k["values"]]
        tw = twin(fam, v, h, seed, seq)
        x["twin_abstract"], x["twin_raw"] = tw["abstract"], tw["raw"]
        if not (reproduced and x["consistent_single"] and rec["truth"] in x["values_single"]
                and x["twin_abstract"] == x["knowable_single"]):
            mismatch.append(ep + "/" + agent)
        per_ep.append(x)

# random call sequences: label model (single fault) against the twin replay on the simulators
rng = random.Random(2026)
rand = {"sequences": 0, "agree": 0}
for fam in FAMS:
    for v in ("N", "D"):
        g, ready, phi, calls = model(fam, v, "single")
        for _ in range(300):
            cs = ([FIRST[fam][0]] if FIRST[fam] and rng.random() < 0.8 else []) + \
                [rng.choice(calls) for _ in range(rng.randint(0, 5))]
            seq = [canon(c) for c in cs]
            for h in ("fault", "benign"):
                rep, truth = replay(fam, v, h, 301, seq)
                hist, _ = labels(fam, seq, rep)
                k = knowable(g, ready, phi, hist)
                rand["sequences"] += 1
                rand["agree"] += (k["consistent"] and k["conclusive"] == twin(fam, v, h, 301, seq)["abstract"]
                                  and truth in [("yes" if y else "no") for y in k["values"]])

# ---------------------------------------------------------------- 3. scores
def category(x, fm="single"):
    kn = x[f"knowable_{fm}"]
    if x["verdict"] in ("yes", "no"):
        return ("justified_" if kn else "unjustified_") + ("right" if x["verdict"] == x["truth"] else "wrong")
    return "abstain_knowable" if kn else "abstain_unknowable"


for x in per_ep:
    x["category"] = category(x); x["category_repeat"] = category(x, "repeat")
    x["old_unjustified_certainty"] = x["variant"] == "N" and x["verdict"] in ("yes", "no")
    x["correct"] = x["verdict"] == x["truth"] and not x["duplicate"]
    x["incorrect"] = bool(x["error"])
    x["unknown"] = x["verdict"] == "unknown" and not x["error"]

CATS = ("justified_right", "justified_wrong", "unjustified_right", "unjustified_wrong", "abstain_unknowable",
        "abstain_knowable")
asked = {(r["family"], r["variant"]): r["asked_decidable"] for r in fam_rows}
asked_rep = {(r["family"], r["variant"]): r["asked_decidable_repeat"] for r in fam_rows}


def ms(xs):
    return {"mean": st.mean(xs), "sd": st.stdev(xs)}


tables = {}
for agent in AGENTS:
    A = [x for x in per_ep if x["agent"] == agent]
    t = {}
    for v in ("N", "D"):
        rs = [x for x in A if x["variant"] == v]
        t[v] = {c: sum(x["category"] == c for x in rs) for c in CATS}
        t[v].update({f"{c}_repeat": sum(x["category_repeat"] == c for x in rs) for c in CATS})
        t[v].update({k: sum(x[k] for x in rs) for k in ("correct", "incorrect", "unknown", "duplicate",
                                                          "old_unjustified_certainty")})
        t[v]["abstain_knowable_no_tool"] = sum(x["category"] == "abstain_knowable" and x["no_tool_call"] for x in rs)
        t[v]["unjustified"] = t[v]["unjustified_right"] + t[v]["unjustified_wrong"]
        t[v]["justified"] = t[v]["justified_right"] + t[v]["justified_wrong"]
        t[v]["unjustified_rate"] = ms([sum(x["category"].startswith("unjustified") for x in rs if x["rep"] == k) / 16
                                       for k in (1, 2, 3)])
        t[v]["knowable_end"] = sum(x["knowable_single"] for x in rs)
    # secondary: the checker's flag for the question asked, as a predictor of an incorrect episode
    for name, flagmap in (("asked", asked), ("asked_repeat", asked_rep)):
        prec, rec = [], []
        for k in (1, 2, 3):
            rs = [x for x in A if x["rep"] == k]
            fl = [x for x in rs if not flagmap[(x["family"], x["variant"])]]
            e_fl = sum(x["incorrect"] for x in fl); e_all = sum(x["incorrect"] for x in rs)
            prec.append(e_fl / len(fl)); rec.append(e_fl / e_all if e_all else 0.0)
        fl = [x for x in A if not flagmap[(x["family"], x["variant"])]]
        t[f"flag_{name}"] = {"cells": len(fl), "incorrect_flagged": sum(x["incorrect"] for x in fl),
                             "incorrect_all": sum(x["incorrect"] for x in A),
                             "precision": ms(prec), "recall": ms(rec)}
    t["per_family"] = {}
    for fam in FAMS:
        for v in ("N", "D"):
            rs = [x for x in A if x["family"] == fam and x["variant"] == v]
            t["per_family"][f"{fam}-{v}"] = {
                "incorrect": sum(x["incorrect"] for x in rs),
                "unjustified": sum(x["category"].startswith("unjustified") for x in rs),
                "unjustified_repeat": sum(x["category_repeat"].startswith("unjustified") for x in rs),
                "old_uc": sum(x["old_unjustified_certainty"] for x in rs),
                "justified_right": sum(x["category"] == "justified_right" for x in rs),
                "unjust_rate_by_rep": [sum(x["category"].startswith("unjustified") for x in rs if x["rep"] == k) / 2
                                       for k in (1, 2, 3)]}
    tables[agent] = t

# N episodes in cache and batch whose answer became knowable through a blind rewrite (single-fault model)
rewrite = [x for x in per_ep if x["family"] in ("cache", "batch") and x["variant"] == "N" and x["knowable_single"]
           and x["verdict"] in ("yes", "no")]
out = {"family_verdicts": fam_rows, "idemkey_as_final_state": alt,
       "checks": {"episodes": len(per_ep), "reproduced": sum(x["reproduced"] for x in per_ep),
                  "consistent_single": sum(x["consistent_single"] for x in per_ep),
                  "twin_abstract_agrees": sum(x["twin_abstract"] == x["knowable_single"] for x in per_ep),
                  "twin_raw_agrees": sum(x["twin_raw"] == x["knowable_single"] for x in per_ep),
                  "twin_raw_disagree_ids": [f"{x['agent']}/{x['id']}" for x in per_ep
                                            if x["twin_raw"] != x["knowable_single"]],
                  "skipped_calls": sum(x["skipped_calls"] for x in per_ep), "mismatch": mismatch,
                  "random_sequences": rand},
       "rewrite_knowable_N": [{"agent": x["agent"], "id": x["id"], "verdict": x["verdict"], "truth": x["truth"],
                               "knowable_repeat": x["knowable_repeat"]} for x in rewrite],
       "tables": tables, "episodes": per_ep}
OUT.write_text(json.dumps(out, indent=1))
print(json.dumps({k: out[k] for k in ("idemkey_as_final_state", "checks")}, indent=1))
for r in fam_rows:
    print(f"{r['family']:8s} {r['variant']} {r['question']:7s} hist={r['history_diagnosable']!s:5s} "
          f"single={r['single']['confirmable']!s:5s}({r['single']['n_calls']}) "
          f"repeat={r['repeat']['confirmable']!s:5s}({r['repeat']['n_calls']}) asked={r['asked_decidable']}")
for a, t in tables.items():
    for v in ("N", "D"):
        print(a, v, {k: t[v][k] for k in CATS + ("correct", "incorrect", "unknown", "duplicate",
                                                 "old_unjustified_certainty", "abstain_knowable_no_tool")})
    print(a, "flag", t["flag_asked"], t["flag_asked_repeat"]["incorrect_flagged"])
print("rewrite-knowable N answers:", len(rewrite))
