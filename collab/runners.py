"""How an agent turn is executed. The loop depends on the AgentRunner protocol, not on any one tool."""
from __future__ import annotations

import os
import shlex
import subprocess
from pathlib import Path
from typing import Callable, Protocol

from collab.protocol import AGENT_A, AGENT_B

ENTRY_BEGIN = "=====ENTRY_BEGIN====="
ENTRY_END = "=====ENTRY_END====="

# Defaults assume the Cursor CLI in headless print mode. Override per agent with
# COLLAB_AGENT_A_CMD / COLLAB_AGENT_B_CMD (shell-style string; the prompt is appended as the last
# argument unless the string contains {prompt}).
DEFAULT_COMMANDS = {
    AGENT_A: "cursor-agent -p --force --output-format text",
    AGENT_B: "cursor-agent -p --output-format text",
}
ENV_VARS = {AGENT_A: "COLLAB_AGENT_A_CMD", AGENT_B: "COLLAB_AGENT_B_CMD"}


class RunnerError(RuntimeError):
    pass


class AgentRunner(Protocol):
    def run(self, role: str, prompt: str) -> str: ...


def extract_entry(output: str) -> str:
    """Take the last ENTRY_BEGIN..ENTRY_END block; agents may chatter around it."""
    start = output.rfind(ENTRY_BEGIN)
    end = output.rfind(ENTRY_END)
    if start == -1 or end == -1 or end < start:
        raise RunnerError(f"agent output has no {ENTRY_BEGIN} ... {ENTRY_END} block")
    return output[start + len(ENTRY_BEGIN) : end].strip("\n")


class CommandRunner:
    def __init__(self, command: str, cwd: str | Path = ".", timeout_s: int = 3600):
        self.argv = shlex.split(command)
        self.cwd = str(cwd)
        self.timeout_s = timeout_s

    def run(self, role: str, prompt: str) -> str:
        argv = [a.replace("{prompt}", prompt) for a in self.argv]
        if not any("{prompt}" in a for a in self.argv):
            argv.append(prompt)
        try:
            proc = subprocess.run(argv, cwd=self.cwd, capture_output=True, text=True, timeout=self.timeout_s)  # pragma: allowlist secret
        except FileNotFoundError as exc:
            raise RunnerError(f"agent command not found: {argv[0]} (set {ENV_VARS.get(role, 'COLLAB_AGENT_*_CMD')})") from exc
        if proc.returncode != 0:
            raise RunnerError(f"{role} command exited {proc.returncode}: {proc.stderr[-500:]}")
        return proc.stdout


def runners_from_env(cwd: str | Path = ".") -> dict[str, AgentRunner]:
    return {
        role: CommandRunner(os.environ.get(ENV_VARS[role], default), cwd=cwd)
        for role, default in DEFAULT_COMMANDS.items()
    }


class MockRunner:
    """MOCK: scripted replies for tests and dry runs. Not an agent; output is prefixed accordingly."""

    MOCK_TAG = "[MOCK RUNNER - scripted reply, not a real agent]"

    def __init__(self, script: Callable[[str, str], str]):
        self.script = script
        self.calls: list[tuple[str, str]] = []

    def run(self, role: str, prompt: str) -> str:
        self.calls.append((role, prompt))
        return f"{ENTRY_BEGIN}\n{self.script(role, prompt)}\n{ENTRY_END}"
