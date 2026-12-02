"""How an agent turn is executed. The loop depends on the AgentRunner protocol, not on any one tool."""
from __future__ import annotations

import os
import re
import shlex
import subprocess
from pathlib import Path
from typing import Callable, Protocol

from collab.protocol import AGENT_A, AGENT_B

ENTRY_BEGIN = "=====ENTRY_BEGIN====="
ENTRY_END = "=====ENTRY_END====="

# Explicit user choices (text models, no voice models): builder Composer 2.5, challenger Grok 4.7.
# Pinned in .cursor/agents/*.md too; test_collab.py fails if the two places drift apart.
AGENT_MODELS = {
    AGENT_A: "composer-2.5",  # builder: Composer 2.5
    AGENT_B: "grok-4.7-medium",  # challenger: Grok 4.7 (standard, non-fast, medium effort)
}
MODEL_ENV_VARS = {AGENT_A: "COLLAB_AGENT_A_MODEL", AGENT_B: "COLLAB_AGENT_B_MODEL"}
ENV_VARS = {AGENT_A: "COLLAB_AGENT_A_CMD", AGENT_B: "COLLAB_AGENT_B_CMD"}
CLI = "cursor-agent -p --force --output-format text"
_MODEL_FLAG = re.compile(r"--model[ =](\S+)")


def command_for(role: str, env: dict | None = None) -> str:
    """COLLAB_AGENT_<A|B>_CMD wins; otherwise the Cursor CLI with this agent's pinned model.
    The prompt is appended as the last argument unless the command contains {prompt}."""
    env = env if env is not None else os.environ
    pinned = env.get(MODEL_ENV_VARS[role], AGENT_MODELS[role])
    return env.get(ENV_VARS[role]) or f"{CLI} --model {pinned}"


def model_for(role: str, env: dict | None = None) -> str:
    """The model recorded in the log is read from the command that will actually run."""
    m = _MODEL_FLAG.search(command_for(role, env))
    return m.group(1) if m else "unspecified"


class RunnerError(RuntimeError):
    pass


class AgentRunner(Protocol):
    model: str

    def run(self, role: str, prompt: str) -> str: ...


def extract_entry(output: str) -> str:
    """Take the last ENTRY_BEGIN..ENTRY_END block; agents may chatter around it."""
    start = output.rfind(ENTRY_BEGIN)
    end = output.rfind(ENTRY_END)
    if start == -1 or end == -1 or end < start:
        raise RunnerError(f"agent output has no {ENTRY_BEGIN} ... {ENTRY_END} block")
    return output[start + len(ENTRY_BEGIN) : end].strip("\n")


class CommandRunner:
    def __init__(self, command: str, cwd: str | Path = ".", timeout_s: int = 3600, model: str = "unspecified"):
        self.model = model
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
        role: CommandRunner(command_for(role), cwd=cwd, model=model_for(role)) for role in AGENT_MODELS
    }


class MockRunner:
    """MOCK: scripted replies for tests and dry runs. Not an agent; output is prefixed accordingly."""

    MOCK_TAG = "[MOCK RUNNER - scripted reply, not a real agent]"

    def __init__(self, script: Callable[[str, str], str], model: str = "mock-runner"):
        self.model = model
        self.script = script
        self.calls: list[tuple[str, str]] = []

    def run(self, role: str, prompt: str) -> str:
        self.calls.append((role, prompt))
        return f"{ENTRY_BEGIN}\n{self.script(role, prompt)}\n{ENTRY_END}"
