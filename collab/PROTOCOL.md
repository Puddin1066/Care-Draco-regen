# Builder / Challenger collaboration protocol

Roles (one each, enforced in code, see `collab/protocol.py` `ALLOWED_TYPES`):

| Who | Role | May write log entries | May change files |
|---|---|---|---|
| Agent A | builder | `WORK` | anything except the log and `collab/roles/` |
| Agent B | challenger | `REVIEW` | only under `collab/` (read-only elsewhere) |
| Human | tie-break | `OPEN`, `HUMAN` | anything |
| Orchestrator (`collab/loop.py`) | referee | `CHECK`, `HALT` | `collab/` only |

## The canonical record
`collab/DISCUSSION_LOG.txt` is plain text, append-only and hash-chained: each entry stores the hash of the
previous one and its own hash. Editing, deleting, reordering or truncating any entry breaks `verify`.
`python -m collab.loop verify --git-base <ref>` also proves the committed log is an exact prefix of the
working log. Audio or chat can be a front end, but only entries in this file count.

## One cycle
1. Agent A writes a `WORK` entry (`collab/templates/work.md`): summary, evidence, which review it answers,
   `agrees`, and the result of its assigned next action.
2. Agent B writes a `REVIEW` entry (`collab/templates/review.md`). It must contain all three artifacts:
   1. `critique`: items `- C<n> [wrong|unproven]: ...`, each naming a file/claim or entry id (or a
      specific `NO_ISSUES:` line listing checks run).
   2. `next_action`: `assignee` (exactly one of agent_a / agent_b), a specific `task`, and a `test`.
   3. `stop_condition`: `kind` (passing_test | agreed_decision | human_tiebreak), `condition`, `met`, and
      `verify_command` for passing_test.
   Entries missing any artifact are rejected, the agent is re-asked once, and a second failure halts the loop.
3. The orchestrator appends a `CHECK` entry: it runs `verify_command` itself (it does not trust either agent's
   claim), fingerprints the repo outside `collab/`, and records whether the stop condition is verified met.

## Halt and escalate to the human
The loop stops and writes a `HALT` entry (plus `collab/ESCALATION.md`, and `COLLAB_NOTIFY_CMD` if set) when:

| Reason | Trigger |
|---|---|
| `STOP_MET` | passing_test: verify command exits 0. agreed_decision: B says met and A `agrees: yes`. |
| `NO_PROGRESS` | B's critique matches the previous cycle's (similarity >= 0.85) and the repo is unchanged between them |
| `HUMAN_TIEBREAK_REQUESTED` | B chose `kind: human_tiebreak` |
| `MAX_CYCLES` | default 6 cycles since the last human entry without meeting the stop condition |
| `MALFORMED_ENTRY` | an agent could not produce a valid entry after one retry |
| `ROLE_VIOLATION` | Agent B changed files outside `collab/` (its review is discarded) |
| `LOG_INTEGRITY` | the log was edited outside the loop |

A halted thread stays halted until a human records a `HUMAN` entry: `python -m collab.loop human --decision
"..." --closes yes|no [--guidance "..."]`. `--closes no` resumes the loop with the guidance in both prompts.

## Security note
The orchestrator runs B's `verify_command` through the shell with your privileges. The command is written to
the log before it runs, so it is auditable, but read it if you do not trust the agent environment.

## Agent launch and models
Both agents are text models launched as separate `cursor-agent -p` processes (voice-capable models are not used).
User-chosen pins live in `collab/runners.py` (`AGENT_MODELS`) and are mirrored in `.cursor/agents/*.md`:
A (builder) `composer-2.5` (Composer 2.5), B (challenger) `grok-4.7-medium` (Grok 4.7, standard, medium effort).
Override with `COLLAB_AGENT_A_MODEL` / `COLLAB_AGENT_B_MODEL`, or replace the whole command with
`COLLAB_AGENT_A_CMD` / `COLLAB_AGENT_B_CMD` (the logged model is read from its `--model` flag).
Every `WORK` and `REVIEW` entry header records `model=<id>`, covered by the entry hash, and the log rejects agent
entries without one. Authenticate with `CURSOR_API_KEY`. Check the launch first: `python -m collab.loop dry-run --live`.
