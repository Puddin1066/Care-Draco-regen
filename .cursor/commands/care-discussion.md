Run one round of the Care Scientific Discussion locally, using native Cursor subagents (not the cursor-agent CLI). Optional argument: the task for the pair.

1. Run `python3 -m collab.log paused`. If it prints PAUSED, stop and tell the user.
2. If `python3 -m collab.log show` prints nothing, seed the thread with the user's task (the argument, or if none: "evaluate ezetimibe + atorvastatin on Diabetes Mellitus (MeSH D003920) in the CARE regen pipeline: A proposes, B challenges the science and NIH ReGen fit") using `python3 -m collab.log append human --file <path>`, and follow it with a human entry whose body is the contents of `collab/OBJECTIVE.md` so the standing objective is in the thread.
3. Tell each agent in its Task prompt to read `collab/OBJECTIVE.md` first. Launch Agent A with the Task tool: model `composer-2.5`, subagent_type `generalPurpose`. It runs `python3 -m collab.log show` (reading any human interjections), does its work (may edit files and run tests, never commits), and appends its entry with `python3 -m collab.log append agent_a --file <path>`.
4. Re-check `python3 -m collab.log paused`; if not paused, save `git status --porcelain` and launch Agent B with model `grok-4.7-medium`, read-only: it runs `python3 -m collab.log show`, changes no file, and appends its critique with `python3 -m collab.log append agent_b --file /tmp/<file>`. Afterwards compare `git status --porcelain`; if it changed, tell the user Agent B broke read-only.
5. Run `python3 -m collab.protocol check`. If it fails, the round is incomplete: tell the user, and have Agent A post a diff or a `## Decision: no code change` record before anyone starts another round.
6. Code changes made by Agent A stay uncommitted until the human approves them.

The thread is shown live at http://localhost:8765 and in the "Care Scientific Discussion" terminal (both started by .vscode/tasks.json), and saved to collab/transcript.txt.
