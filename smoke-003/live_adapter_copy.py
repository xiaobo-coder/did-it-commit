"""Live Codex/Claude CLI adapter, shared with an earlier study of the author (published copy).

One stateless `codex exec` call per agent turn: no tools, empty temporary working directory, structured output
against ACTION_SCHEMA, usage recorded per call. Cost control is a soft cap set per run:
before each call the adapter estimates the call's cost; if spent + estimate would exceed the budget, the run stops
before calling. The Codex CLI cannot enforce a hard token limit (lint rule R01), so the cap is checked, not enforced.

Published copy: environment-specific settings of the original run were removed (the model-provider environment
variables in CLAUDE_ENV and one site-specific MCP server name). Configure your own provider for the `codex` and
`claude` CLIs before running. MCP servers named in DIC_DISABLE_MCP (comma-separated) are disabled for each call.
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

MODEL_ID = "openai.gpt-6.1-sol"
EFFORT = "medium"
HARNESS_INPUT_TOKENS = 9000      # observed Codex CLI overhead per call in earlier studies
EST_OUTPUT_TOKENS = 1500         # conservative estimate for medium effort
DISABLED = ['shell_tool', 'apps', 'plugins', 'browser_use', 'browser_use_external', 'in_app_browser',
            'computer_use', 'image_generation', 'view_image', 'multi_agent', 'skill_search', 'tool_suggest',
            'sleep_tool']
PROC = re.compile(r"^(\S*/)?codex exec\b|^(\S*/)?claude\b.*\s-p\b")


def mcp_servers():
    """MCP server names to disable for each Codex call (the original read them from the local Codex config)."""
    return sorted(n for n in os.environ.get("DIC_DISABLE_MCP", "").split(",") if n.strip())


def machine_cli_calls():
    try:
        lines = subprocess.run(["ps", "-Ao", "command"], capture_output=True, text=True).stdout.splitlines()
    except OSError:
        return 99
    return sum(1 for line in lines if PROC.match(line))


class BudgetExceeded(RuntimeError):
    pass


class LiveCodex:
    def __init__(self, schema, budget_usd, in_rate, out_rate, max_machine_calls=6):
        self.schema = schema
        self.budget = budget_usd
        self.in_rate = in_rate
        self.out_rate = out_rate
        self.max_machine = max_machine_calls
        self.spent = 0.0
        self.calls = 0

    def estimate(self, prompt):
        tokens_in = len(prompt) / 3 + HARNESS_INPUT_TOKENS
        return tokens_in * self.in_rate / 1e6 + EST_OUTPUT_TOKENS * self.out_rate / 1e6

    def call(self, prompt, timeout=900):
        est = self.estimate(prompt)
        if self.spent + est > self.budget:
            raise BudgetExceeded(f"spent {self.spent:.4f} + estimate {est:.4f} > budget {self.budget}")
        while machine_cli_calls() > self.max_machine:
            time.sleep(15)
        cwd = tempfile.mkdtemp(prefix="codexconc-")
        schema_file = Path(cwd) / "schema.json"
        schema_file.write_text(json.dumps(self.schema))
        args = ["codex", "exec", "--skip-git-repo-check", "--ephemeral", "-s", "read-only", "-C", cwd, "-m", MODEL_ID,
                "-c", f'model_reasoning_effort="{EFFORT}"']
        for name in mcp_servers():
            args += ["-c", f"mcp_servers.{name}.enabled=false"]
        args += ["-c", 'web_search="disabled"'] + sum([["--disable", f] for f in DISABLED], [])
        args += ["--output-schema", str(schema_file), "--json", "-"]
        started = time.time()
        try:
            proc = subprocess.run(args, input=prompt, capture_output=True, text=True, timeout=timeout)
            out, code, err = proc.stdout, proc.returncode, proc.stderr[-500:]
        except subprocess.TimeoutExpired:
            out, code, err = "", -1, "timeout"
        finally:
            shutil.rmtree(cwd, ignore_errors=True)
        events = []
        for line in out.splitlines():
            try:
                events.append(json.loads(line))
            except ValueError:
                pass
        own_tools = [e.get("item", {}).get("type") for e in events if e.get("type") == "item.completed"
                     and e.get("item", {}).get("type") not in ("agent_message", "reasoning", "error")]
        messages = [e["item"].get("text", "") for e in events if e.get("type") == "item.completed"
                    and e.get("item", {}).get("type") == "agent_message"]
        usage = next((e.get("usage") for e in reversed(events) if e.get("type") == "turn.completed"), None) or {}
        usd = (usage.get("input_tokens") or 0) * self.in_rate / 1e6 + (usage.get("output_tokens") or 0) * self.out_rate / 1e6
        self.spent += usd
        self.calls += 1
        status = "ok" if messages and not own_tools else ("own_tool" if own_tools else "no_message")
        return {"text": messages[-1] if messages else "", "status": status, "exit": code, "stderr": err,
                "usage": usage, "usd": round(usd, 6), "seconds": round(time.time() - started, 2),
                "own_tools": own_tools, "model_id": MODEL_ID, "effort": EFFORT, "estimate_usd": round(est, 6)}


OPUS_MODEL_ID = "claude-opus-5-5"
CLAUDE_ENV = {"LANG": "en_US.UTF-8", "DISABLE_AUTOUPDATER": "1",
              "DISABLE_TELEMETRY": "1", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"}


class LiveClaude:
    """Claude Opus 5.5 via `claude -p --bare` (no tools, --json-schema). Same interface as LiveCodex; cost from the CLI."""
    def __init__(self, schema, budget_usd, max_machine_calls=7):
        self.schema = schema
        self.budget = budget_usd
        self.max_machine = max_machine_calls
        self.spent = 0.0
        self.calls = 0
        self.last_usd = 0.06

    def call(self, prompt, timeout=900):
        import os
        if self.spent + self.last_usd > self.budget:
            raise BudgetExceeded(f"spent {self.spent:.4f} + estimate {self.last_usd:.4f} > budget {self.budget}")
        while machine_cli_calls() > self.max_machine:
            time.sleep(15)
        cwd = tempfile.mkdtemp(prefix="claudeconc-")
        env = {**{k: os.environ[k] for k in ("PATH", "HOME", "USER", "TMPDIR") if k in os.environ}, **CLAUDE_ENV}
        args = ["claude", "-p", "--bare", "--model", OPUS_MODEL_ID, "--effort", EFFORT, "--tools", "", "--strict-mcp-config",
                "--no-session-persistence", "--output-format", "stream-json", "--verbose", "--json-schema", json.dumps(self.schema)]
        started = time.time()
        try:
            proc = subprocess.run(args, input=prompt, capture_output=True, text=True, cwd=cwd, timeout=timeout, env=env)
            out, code, err = proc.stdout, proc.returncode, proc.stderr[-500:]
        except subprocess.TimeoutExpired:
            out, code, err = "", -1, "timeout"
        finally:
            shutil.rmtree(cwd, ignore_errors=True)
        events = []
        for line in out.splitlines():
            try:
                events.append(json.loads(line))
            except ValueError:
                pass
        d = next((e for e in reversed(events) if e.get("type") == "result"), None) or {}
        usd = float(d.get("total_cost_usd") or 0.0)
        self.spent += usd
        self.calls += 1
        if usd:
            self.last_usd = usd
        so = d.get("structured_output")
        if d.get("stop_reason") == "refusal":
            status, text = "refusal", ""
        elif isinstance(so, dict) and not d.get("is_error"):
            status, text = "ok", json.dumps(so)
        else:
            status, text = ("no_message" if d else "transport_failure"), ""
        return {"text": text, "status": status, "exit": code, "stderr": err, "usage": d.get("usage") or {},
                "usd": round(usd, 6), "seconds": round(time.time() - started, 2), "own_tools": [],
                "model_id": OPUS_MODEL_ID, "effort": EFFORT, "estimate_usd": round(self.last_usd, 6)}
