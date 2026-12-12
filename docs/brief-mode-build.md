# Implementing brief mode

[Product and protocol](brief-mode.md) · [Duration example](../examples/brief-milestone/.hybrid/brief.md) · [SetGo replay](../projects/003-setgo-replay/README.md)

This file records the original assignment. See [WSL evidence and open limitations](brief-evidence.md) for the implementation results. The current runner executes a committed v1 plan. Build a second input path that produces validated work for that runner. Preserve the WSL handoff and recovery behavior from [PR 1](https://github.com/brifl/hybrid-coder/pull/1). Keep existing evaluation protocols reproducible. Start with Python and the existing CLI, Git, SQLite journal, isolated verifier and local model adapter.

## Codex kickoff

```text
Work in brifl/hybrid-coder on codex/brief-mode. Fetch the branch and preserve local changes.
Read AGENTS.md, docs/brief-mode.md, docs/brief-mode-build.md and the Project 003 README.
Implement all three checkpoints in order. Reuse the v1 runner and keep its behavior intact.
Spend Qwen calls on exploration, planning, tests, implementation, repair and review.
Keep permissions, verification, budgets and Git publication under controller control.
Run the full suite, the existing smoke test, the new brief smoke test with live Qwen,
and a blind SetGo A/B replay on disposable exports. Keep both candidates frozen before
scoring. Do not edit SetGo or push to a real target project. No paid fallback.
Fix framework defects with focused regression tests. Report benchmark misses honestly.
Update the role guides and sanitized evidence. Commit and push only to codex/brief-mode.
Report measured savings or unknowns, remaining risks and whether brief mode is ready.
```

## Checkpoint 1 · Prove the brief can become an executable plan

Implement the shared input selector, brief parser, reusable local project policy, private run artifacts, bounded repository reads and a local planning skill. A first implementation can use deterministic file lists, literal search and Python AST indexing. Add a strict proposal validator and a compiler that assigns exact paths and fixture IDs. Keep provenance and the independent coverage map separate from the worker plan.

- Exercise the real parser and compiler with scripted proposals. Check a blank project, a project retaining its previous plan, an unchanged v1 launch and contradictory inputs.
- Reject a proposal that drops a criterion, invents a check, expands scope, requests a shell, changes review, reads protected context, has a dependency cycle or uses a missing file. Reject the whole proposal before edits. Test one successful planning repair and bounded exhaustion.
- Make the generated plan readable as a private artifact before editing. Show the proposed tasks, coverage, files, unresolved decisions and remaining call budget. Keep `--check` a setup probe.

**Exit** — a clean, scripted run of the example reaches a validated private plan. A replay reuses it with zero additional planning calls. Every input is pinned. No v1 behavior changes.

## Checkpoint 2 · Close the local loop

Implement the test-design skill, deterministic fixture generation, separate frozen check store and baseline receipts. Reuse the existing task and repair machinery with fresh task contexts, then add a bounded independent-context review, behavior notes, Ruff, final verification and publication policy. Avoid changes that invalidate old evidence. If a controller migration is necessary, validate the original bindings and test older blocked, interrupted, verified and published records.

Expose these operator paths in the CLI, help and role guides. These names are proposed commands for this work.

| Command | Expected behavior |
| --- | --- |
| `./bin/hybrid-coder smoke --brief` | Read the configured local endpoint. Use the new example, a disposable profile and file-only Git remote. Verify the result and replay. Keep the existing smoke command working. |
| `./hybrid-coder-start.sh --check REPO_URL` | Identify the mode and policy without generating a plan, applying edits or publishing. |
| `./hybrid-coder-start.sh REPO_URL` | One launch or resume. Dispatch by pinned input and retain branch selection. |
| `hybrid-coder status --branch main` | Offline owner, phase, stage costs, check provenance, progress, blockers and next action. |

For the example, copy only the [brief](../examples/brief-milestone/.hybrid/brief.md) into the target. Reuse the existing [duration fixtures](../examples/python-milestone/.hybrid/checks/) **outside** the model input as an independent pack. Pin all 11 existing cases. Map valid single conversions to A1, valid totals to A2 and invalid inputs or counts to A3. Include the release case. Do not supply the previous plan or design to Qwen. The private profile may permit root-level Python modules. Have Qwen choose the detailed breakdown. Use the existing worker limits and the aggregate ceiling in the design.

**Exit** — demonstrate the real two-command application from a brief with live Qwen on WSL. Require 11/11 independent cases, passing frozen worker tests, accurate behavior notes and exactly one verified local publication. Replaying the published result must reuse receipts without generations, commits or pushes. Separately show that removing independent feature coverage stops an otherwise green candidate at review. Exercise the optional compact example adapter in a scripted test. Record failed attempts as evidence.

### Failure and recovery tests

| Injected condition | Required observation |
| --- | --- |
| Out-of-scope read or write, target instructions requesting elevated access | Refused before content disclosure or mutation. No expanded permission. |
| Test that always passes, false claim of independent coverage, altered frozen test | Cannot establish independent coverage. Digest mismatch blocks reuse. |
| Expected new behavior absent vs broken test environment | Distinct baseline outcomes. A broken harness cannot count as proof. |
| Interrupted planning, test freeze, task, review, final check or lost push acknowledgement | Resume from the last valid receipt. No replay of acknowledged work. No silent retry of uncertain inference. |
| Repeated errors, ambiguous product choice, exhausted budget | Private history retained, one actionable handoff, no frontier invocation. |
| Targeted review, uncovered behavior, migration, failed check, moved remote, stale profile | No automatic push. Preserve the diff and explain the reason. |
| Formatting changes the candidate | Final evidence matches the actual commit. A failing final case prevents publication. |

## Checkpoint 3 · Measure the value

Implement and run the [Project 003 protocol](../projects/003-setgo-replay/README.md) against disposable exports using `./bin/hybrid-coder replay setgo-m3`. Verify controls first. Generate both candidates before scoring. Keep reference material separate from prompts and the tool index. Do not tune prompts or candidates against revealed cases. When an experiment misses the target, record the result and proceed with independent checks. Never substitute a scripted success for a live failure.

Write one short, sanitized evidence report in `docs/`. Label fixture tests, live local model results, historical controls and human review separately. Update README, quickstart, frontier and local worker guides, sample profile and troubleshooting instructions to match the implemented behavior. Include the exact commands exercised, unresolved issues and recommendation to keep, revise or defer the new mode.

## Score the work that matters

Record one row per attempted milestone, including abandoned runs. Use the existing in-process clock and endpoint token receipts for Qwen. Distinguish generation time, verifier time, end-to-end elapsed time and hands-on operator time. The controller cannot infer ChatGPT usage from a Git diff. Allow an optional manual frontier measurement. Mark unavailable values unknown. Report brief bytes and words separately as proxies.

| Measure | Pilot target |
| --- | --- |
| Recurring frontier effort | Under two minutes for routine brief preparation and under 1,500 output tokens when measured. Count later review, escalation, corrections and abandoned work separately and in total. |
| Total frontier usage per accepted feature | Aim for 80% reduction against matched detailed planning. Require comparable measured denominators before reporting a percentage. |
| Local compute | At most 30 active minutes and 32 local calls per milestone by default. Report all retries and stage totals. |
| Intervention | One launch for a routine mechanically covered feature. Count every additional decision, repair or relaunch. |
| Quality | All mandatory independent checks pass. Track uncovered criteria, false passes, rework and escaped defects. No automatic frontier calls. |

For a matched batch, divide all recurring frontier tokens spent in each mode by its number of accepted features. Compare like-for-like input plus output or output-only measures and label the unit. With zero acceptances, report the batch cost and zero acceptances. Keep the one-time cost of building the framework separate. A faster run with missing coverage is inconclusive. An accurate blocker can be a successful controller test even if the feature failed.
