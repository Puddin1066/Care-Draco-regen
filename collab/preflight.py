"""Dry-run of the agent launch: resolve the exact commands and check each one can start. Never touches the log."""
from __future__ import annotations

import os
import shlex
import shutil
import subprocess
from dataclasses import dataclass

from collab.protocol import AGENT_A, AGENT_B
from collab.runners import command_for, model_for


@dataclass
class AgentCheck:
    role: str
    model: str
    command: str
    binary_found: bool
    authenticated: bool | None
    model_listed: bool | None
    live_reply_ok: bool | None
    problems: list[str]

    @property
    def ok(self) -> bool:
        return not self.problems


def _run(argv: list[str], timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(argv, capture_output=True, text=True, timeout=timeout)  # pragma: allowlist secret


def check_agent(role: str, live: bool = False, env: dict | None = None) -> AgentCheck:  # pragma: allowlist secret
    command, model = command_for(role, env), model_for(role, env)
    argv = shlex.split(command)
    problems: list[str] = []
    found = shutil.which(argv[0]) is not None
    authed = listed = reply = None
    if not found:
        problems.append(f"binary '{argv[0]}' not found on PATH (install the Cursor CLI: curl https://cursor.com/install -fsS | bash)")
    else:
        status = _run([argv[0], "status"])
        authed = status.returncode == 0 and "not logged in" not in (status.stdout + status.stderr).lower()
        if not authed:
            problems.append("not authenticated: set CURSOR_API_KEY (Cursor dashboard > Cloud Agents > Secrets) or run `cursor-agent login`")
        else:
            models = _run([argv[0], "--list-models"])
            listed = model in models.stdout
            if not listed:
                problems.append(f"model '{model}' not in `cursor-agent --list-models` for this account")
            elif live:
                out = _run([*argv, "Reply with exactly the word READY and nothing else."], timeout=300)
                reply = out.returncode == 0 and "READY" in out.stdout
                if not reply:
                    problems.append(f"live launch failed (exit {out.returncode}): {(out.stderr or out.stdout)[-200:]}")
    return AgentCheck(role, model, command, found, authed, listed, reply, problems)


def preflight(live: bool = False) -> list[AgentCheck]:  # pragma: allowlist secret
    checks = [check_agent(AGENT_A, live), check_agent(AGENT_B, live)]
    return checks


def render(checks: list[AgentCheck]) -> str:
    lines = []
    for c in checks:
        lines.append(f"{c.role}  model={c.model}  {'OK' if c.ok else 'FAIL'}")
        lines.append(f"  command: {c.command} <prompt>")
        lines.append(f"  binary={c.binary_found} authenticated={c.authenticated} model_listed={c.model_listed} live_reply={c.live_reply_ok}")
        lines.extend(f"  problem: {p}" for p in c.problems)
    if len({c.model for c in checks}) < 2:
        lines.append("WARNING: both agents use the same model (no model diversity)")
    return "\n".join(lines)
