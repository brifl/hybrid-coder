# Session templates

Use the planner once per milestone. The controller builds each local worker request from the accepted plan and sends repair feedback automatically. Keep the plan and its supporting design in Git so the next session can start from the repository.

## Frontier model · Prepare a milestone

Replace the four bracketed values. For an existing project, point to its current plan and design docs instead of pasting them into chat.

```text
Repo: [repository URL or path]
Branch: [target branch]
Outcome: [what should work when this milestone is complete]
Constraints: [requirements, exclusions, and risks]

Read the current branch, AGENTS.md, existing plan, and relevant design
docs. Inspect the existing code and test entry points. Propose one
working milestone with observable acceptance examples, including
important edge cases.

Break it into ordered tasks. For each task give the ID, prerequisites,
objective, source to read, exact editable paths, and checks that verify
the expected behavior. Name the final milestone checks. Identify any
decision I need to make before kickoff and whether the milestone should
pause for review before publication.

Use the plan format supported by the checked-out runner. Prefer its
schema or generated template and validate the result with the runner
when available. If you lack repo access, give me the files to save and
say which values need checking. After approval, prepare a plan-only
commit if authorized. Return the plan path, branch, and exact command
for this build. Leave implementation to the local worker.
```

## Human · Hand the result back

Copy the controller's summary into ChatGPT when planning the next milestone, or when a run asks for a decision. If the summary is missing a field, pull it from the local run record.

```text
Milestone:
Run ID:
State: published / waiting for review / blocked
Branch and base commit:
Candidate or published commit:
Changed files and diff:
Required checks and outcomes:
Repairs or interventions:
Decision or next command:
```

## Frontier model · Review a result

```text
Review this milestone against the approved plan and the exact candidate
in the report. Read the diff and independent check receipts. Look for
missing cases, regressions, and changes outside the approved scope.

Return one outcome: accept the candidate, request a scoped revision
with the failing example and expected behavior, or ask one blocking
question. Attach the decision to the candidate commit or digest.
If the work is complete, identify the next milestone only when asked.
```

## Codex · Polish the plan-to-push workflow

Use this prompt in the checkout that contains the milestone runner.

```text
Polish Hybrid Coder for use on a real multi-task project. Start from the
completed plan-to-push checkout. Inspect and record its revision and
actual CLI before editing the docs.

Make the happy path repeatable. Use the runner's real schema to supply
a valid plan scaffold and an example for a small multi-task project.
Reuse existing setup, validation, launch, status, and resume commands.
Add the smallest missing automation needed to check setup and plan
validity before inference. Keep prompt assembly, task advancement,
repair feedback, verification, and authorized Git publication in the
controller. Generate a concise result that is ready to paste into the
frontier review session.

Update README.md with instructions for the human, frontier planner and
reviewer, and local worker. Include exact install or setup, plan,
launch, status, and resume commands verified from a clean WSL checkout.
Link the actual plan scaffold and keep this reusable prompt in sync.

Run a small live Qwen milestone with ordered tasks and independent
checks. Exercise real repair feedback and resumption after an
interruption. Confirm a verified push to a test branch, deduplication
on repeat launch, and preservation of a candidate when the remote
advances. Report the tested revision, commands, results, and any
workstation step that still requires the operator.
```
