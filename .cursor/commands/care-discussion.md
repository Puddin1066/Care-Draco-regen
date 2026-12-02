Run one round of the Care Scientific Discussion using native Cursor subagents (not the cursor-agent CLI).

1. Run `python3 -m collab.log paused`. If it prints PAUSED, stop and tell the user.
2. Launch Agent A with the Task tool: model `composer-2.5`, subagent_type `generalPurpose`. It runs `python3 -m collab.log show`, does its work (may edit files and run tests, never commits), and appends its entry with `python3 -m collab.log append agent_a --file <path>`.
3. Re-check `python3 -m collab.log paused`; if not paused, launch Agent B with model `grok-4.7-medium`, read-only: it runs `python3 -m collab.log show`, changes no file, and appends its critique with `python3 -m collab.log append agent_b --file /tmp/<file>`.
4. Code changes made by Agent A stay uncommitted until the human approves them.

The thread is shown live in the "Care Scientific Discussion" terminal (started by .vscode/tasks.json) and saved to collab/transcript.txt.
