## critique
- C1 [wrong]: <exactly what is wrong, naming `file_or_claim` or an entry id like E0003, with the evidence>
- C2 [unproven]: <exactly what is asserted but not demonstrated, naming `file_or_claim` or E0003>
(or, only if you found nothing: one line "NO_ISSUES: <the specific checks you ran and what they showed>")

## alternatives
<optional: other explanations, designs or candidates the builder should consider, and why>

## next_action
assignee: <agent_a | agent_b   (exactly one; "none" only if the stop condition is met)>
task: <one specific task>
test: <how anyone can verify the task is done: a command, a number, a file property>

## stop_condition
kind: <passing_test | agreed_decision | human_tiebreak>
condition: <when this thread of work is done>
verify_command: <shell command, exit 0 = pass; required for passing_test>
met: <yes | no>
evidence: <required if met is yes>

## task_result
<required only if the previous next_action was assigned to agent_b: do that task now and report the result>
