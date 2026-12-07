# did-it-commit

Artifact for the paper **"DidItCommit: diagnosability checking for agent tool contracts"** (Xiaobo Chen and Danqing Ma, preprint).

A language-model agent that calls a tool with side effects (a payment, a message, a commit, a deployment) often
cannot see what happened: the call timed out, the reply was lost, or the effect is asynchronous. This repository
contains a static checker that decides, before any agent runs, whether the tools of a server let an agent find out.
It models the agent-visible contract of a tool as a labeled automaton and runs a twin-plant diagnosability verifier
on three questions:

- **HC**: did the effect commit despite an error or timeout?
- **DROP**: can the agent certify that nothing committed, so a retry is safe?
- **HN**: did an accepted asynchronous effect fail later?

A second check (`diag/finalstate.py`) decides questions about the state after the agent's own recovery actions
("is the customer now charged exactly once?"), and tests, for one recorded history, whether any run consistent with
it gives the opposite answer (per-trajectory knowability).

When a question is not decidable from the agent's tools, the checker reports a witness pair of runs and every
minimum-cardinality set of candidate fix templates under the modeled assumptions: read-after-write, key echo (a
replay flag on keyed retries), status by reference, or a documented in-flight bound.

Release v1.0 is the version cited in the paper: it contains the exact configuration inventory, evidence pointers,
analysis scripts and outputs used for the results in the paper.

Everything runs on the Python standard library (tested with Python 3.9.6). No third-party packages, no network.

## Layout

| Path | What it is |
|---|---|
| `diag/checker.py` | The checker: automata, twin-plant verifier, active (probe-policy) diagnosis, minimal fixes |
| `diag/workflows.py` | The 13 hand-written workflow models and the contract gadgets |
| `diag/run_feasibility.py` | Runs the checker on all workflow models, writes `results-001.json` |
| `diag/test_checker.py` | Unit tests, including a randomized cross-check against a brute-force diagnoser |
| `diag/finalstate.py`, `test_finalstate.py` | Final-state confirmability (belief game with goal-preserving calls) and per-trajectory knowability; tests against a brute-force search on random automata |
| `lint-001/contracts.py` | 37 real side-effecting tool contracts from 8 public MCP server repositories (source URL, commit, license per repository; evidence per row); the first coding |
| `lint-001/lint.py`, `test_lint.py` | Lint of the contracts in the default mode; cross-check against the workflow models |
| `lint-001/lint-results-001.json` | Aggregated lint results (one row per contract, with sources and licenses) |
| `lint-001/github-hints-001.json` | Derived facts on MCP `idempotentHint` for the GitHub server rows (no source text) |
| `lint-002/lint2.py`, `lint-results-002.json` | Lint with in-flight requests, adaptive-agent soundness check, baseline flag, 2x2 table (first coding) |
| `lint-003/revisions.py`, `revise.py` | The revised coding used in the paper: `notion.post_page` read recoded as strong (id-free read via the parent's block children), the two SQL tools marked statement-dependent; reruns both lints on the revised rows without changing `lint-001`/`lint-002` |
| `lint-003/lint-results-003.json`, `lint-results-003-inflight.json` | Lint results of the revised coding (default mode; three in-flight modes) |
| `lint-004/analyses.py`, `analyses-results.json` | Per-feature assumption record (freshness, attribution, duplicate handling) and sensitivity analysis on the 35 tool configurations; check of the in-flight premise (`in_progress` replies) with a policy-restricted adaptive check; the worked example `github.run_workflow` (witness pairs, minimum fix) |
| `lint-005/revisions5.py`, `run5.py` | Revision 3, the final coding used for every contract result in the paper: `github.run_workflow` async recoded to `none` (the wrapper drops the run id on success too), and a fourth assumption feature, pre-state, for overwrite-type tools; reruns the default and in-flight lints, Li's rule, the four-feature sensitivity analysis, the in-flight premise check and the worked example |
| `lint-005/revisions5.py` (revision 4 part) | One rule for the attribution and pre-state marks: both `push_files` tools carry attribution and pre-state, `supabase.deploy_edge_function` carries pre-state (reasons in the file) |
| `lint-005/*.json` | Outputs of `run5.py` (`lint-results-005*.json`, `li-compare-005.json`, `analyses-005.json`) |
| `lint-005/redis-fi.sh`, `redis-fi-005.jsonl`, `redis_fi_check.py`, `redis-fi-check-005.json` | Fault injection on Redis `SET` (one local `redis:6.2-alpine` container, `--network none`) and its comparison with the `redis.set` models under a known and an unknown pre-state |
| `lint-003/li_criteria.py`, `li-compare-003.json` | The published admission rule of Li's retry-transparency checker (arXiv:2611.23307), applied by hand to the 37 rows and compared with our verdicts |
| `BLIND-LINT-LABELS.csv` (+ `.sha256`) | Labels of the blind second coder (an LLM agent session that could not see the first coder's labels) |
| `lint-001/agreement.py`, `agreement-001.json` | Agreement (percent, Cohen's kappa) and verdicts under the second coder's labels |
| `smoke-003/` | Agent-study harness of the main pilot: simulators, checker models, prompts (built in `smoke3.py`), adapters for the hosted CLIs |
| `smoke-003/predictions-003.json`, `FREEZE-SHA256SUMS-003` | The checker's frozen predictions and the hashes written before the first model call |
| `smoke-003/results/<model>-003/summary.json` | Per-episode records of the main pilot (verdict, truth, final answer, tool sequence, scores) |
| `smoke-003/results/<model>-003/calls.jsonl` | Per-call logs of the main pilot: prompt (with the full history), the model's JSON action, status and usage for every step of every episode |
| `smoke-003/recovery_models.py`, `rescore3.py`, `results/rescore-003.json` | Recovery-inclusive models of the eight pilot families, the question each family asks, final-state verdicts, and the per-trajectory rescoring of every episode from the logs (no model calls) |
| `smoke/`, `smoke-002/` | Frozen predictions and per-episode summaries of the two earlier pilots (used for a few numbers in the text) |
| `results/call-stats.json` | Call counts and costs derived from the per-call logs (logs of the earlier pilots not published) |
| `results-001.json` | Checker results on the workflow models |
| `paper/numbers.py` | Recomputes every number, table and plot series of the paper from the files above |
| `paper/runtime.py`, `paper/witness.py` | Checker runtime on the 37 contracts; example output with a witness pair |
| `paper/generated/` | Output of `numbers.py`, `runtime.py` and `witness.py`: LaTeX macros, table rows, plot data, the checker output of Listing 2 (`witness-workflow.txt`) |
| `paper/online-resource-1.pdf` | Online Resource 1 of the paper (full contract table, Li comparison, pilot development, secondary pilot tables) |
| `paper/figures-tables.tex` | Standalone LaTeX source that renders the data-driven tables and the figure |
| `MANIFEST.sha256` | SHA-256 of every file in the repository |

## Reproduce

Run everything from the repository root. All commands are free and need no network.

```sh
# 0. File integrity (SHA-256 of every file)
shasum -a 256 -c MANIFEST.sha256

# 1. Checker unit tests (13 tests, about 10 s; the random cross-checks compare k and k_obs with a brute-force diagnoser)
#    and the lint cross-check
python3 -I diag/test_checker.py
python3 -I lint-001/test_lint.py                    # prints ALL OK

# 2. Checker on the workflow models (rewrites results-001.json; it should not change)
python3 -I diag/run_feasibility.py && git diff --stat results-001.json

# 3. Lint of the 37 real contracts (lint table) and the in-flight / 2x2 lint
python3 -I lint-001/lint.py /tmp/lint-results-001.json && cmp /tmp/lint-results-001.json lint-001/lint-results-001.json
python3 -I lint-002/lint2.py /tmp/lint-results-002.json && cmp /tmp/lint-results-002.json lint-002/lint-results-002.json

# 3b. Revised coding (used for the paper's headline numbers) and the comparison with Li's admission rule
python3 -I lint-003/revise.py /tmp/lint-results-003.json /tmp/lint-results-003-inflight.json
cmp /tmp/lint-results-003.json lint-003/lint-results-003.json && cmp /tmp/lint-results-003-inflight.json lint-003/lint-results-003-inflight.json
python3 -I lint-003/li_criteria.py lint-003/lint-results-003.json lint-003/lint-results-003-inflight.json /tmp/li-compare-003.json && cmp /tmp/li-compare-003.json lint-003/li-compare-003.json

# 3c. Per-feature sensitivity, in-flight premise check and the worked example (github.run_workflow)
python3 -I lint-004/analyses.py /tmp/analyses-results.json && cmp /tmp/analyses-results.json lint-004/analyses-results.json

# 3d. Revision 3 (final coding): every contract result of the paper
python3 -I lint-005/run5.py /tmp/lint5 && for f in lint-results-005.json lint-results-005-inflight.json li-compare-005.json analyses-005.json; do cmp /tmp/lint5/$f lint-005/$f; done
python3 -I lint-005/redis_fi_check.py lint-005/redis-fi-005.jsonl lint-005/analyses-005.json /tmp/fi.json && cmp /tmp/fi.json lint-005/redis-fi-check-005.json
# optional, needs Docker and a local redis:6.2-alpine image (nothing is downloaded): sh lint-005/redis-fi.sh

# 3e. Final-state verdicts of the pilot families and per-trajectory rescoring of every episode
python3 -I diag/test_finalstate.py
python3 -I smoke-003/rescore3.py /tmp/rescore-003.json && cmp /tmp/rescore-003.json smoke-003/results/rescore-003.json

# 4. Second-coder agreement
shasum -a 256 -c BLIND-LINT-LABELS.csv.sha256
python3 -I lint-001/agreement.py BLIND-LINT-LABELS.csv /tmp/agreement-001.json && cmp /tmp/agreement-001.json lint-001/agreement-001.json

# 5. Frozen predictions of the main pilot (re-derive and compare)
cp smoke-003/predictions-003.json /tmp/pred.json && rm smoke-003/predictions-003.json
python3 -I smoke-003/freeze_predictions_003.py && cmp smoke-003/predictions-003.json /tmp/pred.json

# 6. Scripted agents on the pilot simulators (no model calls): validates simulators and scoring
python3 -I smoke-003/smoke3.py /tmp/oracle-003 --agent oracle       # 0 errors, D 48/48 correct
python3 -I smoke-003/smoke3.py /tmp/trusting-003 --agent trusting   # N: 48 unjustified certainty, 24 errors

# 7. All numbers, tables and plot data of the paper
python3 -I paper/numbers.py && git status --short paper/generated   # no changes expected
cd paper && pdflatex figures-tables.tex                             # optional: render tables and figure

# 8. Checker runtime (5 timed runs of step 3; rewrites paper/generated/runtime.*, times will differ)
cd ..                                                               # back to the repository root
python3 -I paper/runtime.py
# optional: output for the first-coding notion.post_page row (an earlier example; not used in the paper)
python3 -I paper/witness.py && git status --short paper/generated/witness-notion.txt   # no change expected
```

What each step reproduces:

| Paper item | Produced by | Output |
|---|---|---|
| Feasibility on workflow models | `diag/run_feasibility.py` | `results-001.json` -> macros `Feas*` |
| Lint table (37 contracts, final coding; selection in the paper, all rows in Online Resource 1) | `lint-005/run5.py` -> `paper/numbers.py` | `generated/tab-lint-main.tex`, `tab-lint-all.tex` (also `tab-lint-a.tex`, `tab-lint-b.tex`) |
| Count and its range (assumptions, codings) | `lint-005/run5.py`, `lint-001/agreement.py` -> `paper/numbers.py` | macros `LintNonDiag*`, `LintRange*`, `Sens*`, `CoderRange*` |
| In-flight premise and adaptive check | `lint-005/run5.py` -> `paper/numbers.py` | macros `InPremise*`, `InProg*`, `StripeAdaptKobs`, `InUnb*` |
| Worked example and Listing 2 (`github.run_workflow`) | `lint-005/run5.py` -> `paper/numbers.py` | `generated/witness-workflow.txt`, macros `ExWf*` |
| Fault injection on Redis `SET` | `lint-005/redis-fi.sh`, `redis_fi_check.py` -> `paper/numbers.py` | macros `Fi*` |
| Retry-absorbing vs diagnosable table | `lint-005/run5.py` -> `paper/numbers.py` | `generated/tab-2x2.tex` |
| Comparison with Li's admission rule | `lint-005/run5.py` (runs `lint-003/li_criteria.py`) -> `paper/numbers.py` | `generated/tab-li.tex`, macros `Li*` |
| Pilot outcomes (correct / incorrect / unknown, justified / unjustified certainty, abstention) | `smoke-003/rescore3.py` -> `paper/numbers.py` | `generated/tab-pilot.tex`, macros `Cor*`, `Inc*`, `Unc*`, `Just*`, `Unj*`, `Abs*`, `Goal*` |
| Pilot families: question asked and final-state verdicts | `smoke-003/rescore3.py` -> `paper/numbers.py` | `generated/tab-families.tex`, macros `Fam*`, `Final*`, `Asked*`, `Rs*` |
| Second-coder agreement | `lint-001/agreement.py` -> `paper/numbers.py` | macros `Kappa*`, `Agree*`, `Coder*` |
| Pilot errors per family table | `smoke-003/rescore3.py` -> `paper/numbers.py` | `generated/tab-smoke3.tex` |
| Flag-as-predictor table | same | macros `Flag*`, `BaseAll*` |
| Pilot figure (unjustified certainty per family) | same | `generated/fig-uc-{haiku,luna,sonnet}-{N,D}.dat` (the older `fig-*.dat` error-rate series are still written) |
| All other numbers in the text | `paper/numbers.py` | `generated/numbers.tex` |
| Runtime on the 37 contracts (mean, SD over 5 runs) | `paper/runtime.py` | `generated/runtime.tex`, `runtime.json` |
| Earlier example output (first coding, not in the paper) | `paper/witness.py` | `generated/witness-notion.txt` |

`numbers.py` reads only files in this repository.

## Agent runs (hosted models; costs money)

The pilots used hosted models through their command-line clients, one stateless call per agent step, tools and MCP
disabled, an empty temporary working directory, and the model id checked on every call:

- Claude Haiku 5.5 and Claude Sonnet 5.5 through the Claude Code CLI (`claude -p --bare`, `--json-schema`);
- GPT-5.6-luna through the Codex CLI (`codex exec`, `--output-schema`, effort medium);
- the first pilot also used GPT-6.1-sol.

The main pilot has 288 episodes and 933 calls; all pilots together cost about USD 6.36. Re-running them calls
hosted models and **costs money**; results will differ run to run. To re-run the main pilot, install and log in to
both CLIs with your own provider, then:

```sh
zsh smoke-003/run-003.sh    # per-model cost caps: Haiku 1.5, luna 4.0, Sonnet 6.0 USD; macOS (pmset, caffeinate)
```

The script refuses to overwrite existing result folders; move `smoke-003/results/<model>-003/` away first. Set
`DIC_DISABLE_MCP=name1,name2` to disable MCP servers configured in your Codex CLI. The cost cap is checked before
each call, not enforced by the CLI.

**Published copies.** Four harness files differ from the hashes in `FREEZE-SHA256SUMS-003` because
environment-specific settings and absolute paths of the original run were removed: `smoke-003/adapter2.py`,
`smoke-003/live_adapter_copy.py` (model-provider environment variables, a site-specific MCP server name, reading the
local CLI config), `smoke-003/smoke.py` (import path of the live adapter, unused by the main pilot) and
`smoke-003/run-003.sh` (absolute paths). The run logic is unchanged. The hashed plan and run-configuration lint
files (`SMOKE-PLAN-003.md`, `run-lint-smoke-003.json`) are not included; the design is summarized below. The other 11
hashed files match: `shasum -a 256 -c FREEZE-SHA256SUMS-003` reports only these six exceptions, plus one
"improperly formatted" line, which is the freeze time stamp at the end of the file. The per-trajectory rescoring
(`smoke-003/rescore3.py`) was added after the run; it is post hoc and uses only the logs.

**Main pilot design.** 8 families x {N, D} x {fault, benign} x 3 repeats = 96 episodes per model, at most 8 tool
steps. N is the variant the checker flags as not diagnosable for the first attempt; D adds the checker's minimal fix.
Seven families ask about the final state after recovery and one (idemkey) about the first attempt;
`smoke-003/rescore3.py` decides each family's actual question on recovery-inclusive models and scores every episode
per trajectory. An incorrect episode is a yes/no verdict that differs from the simulator truth, or a duplicate effect.

**Not included.** Per-call logs of the two earlier pilots (their per-episode records are included); call counts and
costs are in `results/call-stats.json`. The per-call logs of the main pilot are included.
The cloned third-party repositories are not redistributed; `lint-001/contracts.py` gives the URL and commit of each.

## Data and licenses

- Code: MIT (`LICENSE`).
- Data and documentation (JSON, CSV, `.dat`, `.tex`, this README): CC BY 4.0 (`LICENSE-DATA`).
- Contract labels describe the public behavior of third-party MCP servers (MIT or Apache-2.0, listed per server in
  `lint-001/contracts.py` and `lint-results-001.json`). Evidence fields hold file and line pointers and short quoted
  phrases only; no third-party code is included. Vendor documents are cited by URL.
- Episode records contain outputs of hosted models (Anthropic, OpenAI) on synthetic tasks; the tasks, tools and
  simulators are this project's own.

## Cite

See `CITATION.cff`.
