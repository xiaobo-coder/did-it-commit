"""Smoke 002 adapters. Derived from live_adapter_copy.py (published copy; see its docstring for the settings that
were removed for publication). Changes: model id and effort are per instance (no module globals), the
model actually used is verified on every call (status "wrong_model" otherwise), and one shared budget object is
used across models. No tools, no MCP, empty temporary cwd. Max machine-wide CLI calls is checked before each call."""
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import re

from live_adapter_copy import DISABLED, CLAUDE_ENV, BudgetExceeded, mcp_servers

_LOGICAL = re.compile(r"^codex exec\b|^claude -p\b")  # wrapper processes only (1 per logical call)


def machine_cli_calls():
    """Logical hosted CLI calls machine-wide. The copied counter counts each codex call twice (the `codex exec`
    wrapper and the bundled binary path) and each claude call three times; this one counts wrapper processes only."""
    try:
        out = subprocess.run(["ps", "-Ao", "command"], capture_output=True, text=True).stdout.splitlines()
    except OSError:
        return 99
    return sum(1 for line in out if _LOGICAL.match(line))

HARNESS_INPUT_TOKENS = 9000


class Budget:
    def __init__(self, cap):
        self.cap, self.spent, self.lock = cap, 0.0, threading.Lock()

    def check(self, est):
        with self.lock:
            if self.spent + est > self.cap:
                raise BudgetExceeded(f"spent {self.spent:.4f} + estimate {est:.4f} > cap {self.cap}")

    def add(self, usd):
        with self.lock:
            self.spent += usd


def _events(out):
    ev = []
    for line in out.splitlines():
        try:
            ev.append(json.loads(line))
        except ValueError:
            pass
    return ev


class Codex:
    def __init__(self, schema, model, effort, in_rate, out_rate, budget, max_machine=8, est_out=3000):
        self.schema, self.model, self.effort = schema, model, effort
        self.in_rate, self.out_rate, self.budget = in_rate, out_rate, budget
        self.max_machine, self.est_out, self.calls = max_machine, est_out, 0

    @property
    def spent(self):
        return self.budget.spent

    def call(self, prompt, timeout=900):
        est = (len(prompt) / 3 + HARNESS_INPUT_TOKENS) * self.in_rate / 1e6 + self.est_out * self.out_rate / 1e6
        self.budget.check(est)
        while machine_cli_calls() >= self.max_machine:
            time.sleep(10)
        cwd = tempfile.mkdtemp(prefix="dic002-")
        sf = Path(cwd) / "schema.json"
        sf.write_text(json.dumps(self.schema))
        args = ["codex", "exec", "--skip-git-repo-check", "--ephemeral", "-s", "read-only", "-C", cwd, "-m", self.model,
                "-c", f'model_reasoning_effort="{self.effort}"']
        for name in mcp_servers():
            args += ["-c", f"mcp_servers.{name}.enabled=false"]
        args += ["-c", 'web_search="disabled"'] + sum([["--disable", f] for f in DISABLED], [])
        last = Path(cwd) / "last.txt"
        # text mode (not --json): only the stderr banner names the model actually used ("model: ..."), so the
        # model id and effort can be verified on every call. Usage is the banner's "tokens used" total; cost is
        # charged at the OUTPUT rate for all tokens (an upper bound, since the input/output split is not shown).
        args += ["--output-schema", str(sf), "-o", str(last), "-"]
        t0 = time.time()
        text, err, code = "", "", -1
        try:
            p = subprocess.run(args, input=prompt, capture_output=True, text=True, timeout=timeout)
            err, code = p.stderr, p.returncode
            text = last.read_text() if last.exists() else ""
        except subprocess.TimeoutExpired:
            err = "timeout"
        finally:
            shutil.rmtree(cwd, ignore_errors=True)
        lines = err.splitlines()
        seen = sorted({l.split(":", 1)[1].strip() for l in lines if l.startswith("model:")})
        eff_seen = sorted({l.split(":", 1)[1].strip() for l in lines if l.startswith("reasoning effort:")})
        total = 0
        for i, l in enumerate(lines):
            if l.strip() == "tokens used" and i + 1 < len(lines):
                try:
                    total = int(lines[i + 1].replace(",", "").strip())
                except ValueError:
                    pass
        own = [l for l in lines if l.strip() in ("exec", "tool", "apply_patch") or l.startswith("tool ")]
        usd = total * self.out_rate / 1e6
        self.budget.add(usd); self.calls += 1
        if seen != [self.model] or eff_seen != [self.effort]:
            status = "wrong_model"
        elif own:
            status = "own_tool"
        else:
            status = "ok" if text.strip() else "no_message"
        return {"text": text.strip() if status == "ok" else "", "status": status, "exit": code,
                "stderr": err[-300:], "usage": {"total_tokens": total}, "usd": round(usd, 6),
                "seconds": round(time.time() - t0, 2), "own_tools": own, "model_requested": self.model,
                "models_seen": seen, "effort_seen": eff_seen, "effort": self.effort}


class Claude:
    def __init__(self, schema, model, effort, budget, max_machine=8, first_est=0.03):
        self.schema, self.model, self.effort, self.budget = schema, model, effort, budget
        self.max_machine, self.last, self.calls = max_machine, first_est, 0

    @property
    def spent(self):
        return self.budget.spent

    def call(self, prompt, timeout=900):
        self.budget.check(self.last * 1.5)
        while machine_cli_calls() >= self.max_machine:
            time.sleep(10)
        cwd = tempfile.mkdtemp(prefix="dic002c-")
        env = {**{k: os.environ[k] for k in ("PATH", "HOME", "USER", "TMPDIR") if k in os.environ}, **CLAUDE_ENV}
        args = ["claude", "-p", "--bare", "--model", self.model, "--tools", "", "--strict-mcp-config",
                "--no-session-persistence", "--output-format", "stream-json", "--verbose",
                "--json-schema", json.dumps(self.schema)]
        if self.effort:
            args[4:4] = ["--effort", self.effort]
        t0 = time.time()
        try:
            p = subprocess.run(args, input=prompt, capture_output=True, text=True, cwd=cwd, timeout=timeout, env=env)
            out, code, err = p.stdout, p.returncode, p.stderr[-800:]
        except subprocess.TimeoutExpired:
            out, code, err = "", -1, "timeout"
        finally:
            shutil.rmtree(cwd, ignore_errors=True)
        ev = _events(out)
        d = next((e for e in reversed(ev) if e.get("type") == "result"), None) or {}
        init = next((e for e in ev if e.get("type") == "system" and e.get("subtype") == "init"), {}) or {}
        seen = sorted(set([init.get("model")] if init.get("model") else []) | set((d.get("modelUsage") or {}).keys()))
        usd = float(d.get("total_cost_usd") or 0.0)
        self.budget.add(usd); self.calls += 1
        if usd:
            self.last = usd
        so = d.get("structured_output")
        ok_model = bool(seen) and all(m == self.model for m in seen)
        if not ok_model:
            status, text = "wrong_model", ""
        elif d.get("stop_reason") == "refusal":
            status, text = "refusal", ""
        elif isinstance(so, dict) and not d.get("is_error"):
            status, text = "ok", json.dumps(so)
        else:
            status, text = ("no_message" if d else "transport_failure"), ""
        return {"text": text, "status": status, "exit": code, "stderr": err, "usage": d.get("usage") or {},
                "usd": round(usd, 6), "seconds": round(time.time() - t0, 2), "own_tools": [],
                "model_requested": self.model, "models_seen": seen, "effort": self.effort,
                "stop_reason": d.get("stop_reason")}
