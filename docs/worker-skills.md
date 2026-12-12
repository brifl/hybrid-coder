# Skills for the local coding worker

A skill is a versioned set of instructions for one recurring coding task. It tells Qwen what information it will receive, what change to make and how to return a result. The controller owns dispatch, permitted paths, test execution, retry limits and acceptance. A project can reuse the same skills with different source files and test profiles.

## Brief mode pilot

For a [committed brief](brief-mode.md), the controller dispatches small versioned prompts for discovery and planning, test design and fresh review. See [the planner](../hybrid_coder/planner.py), [case generator](../hybrid_coder/brief_tests.py) and [review stage](../hybrid_coder/brief_execute.py). Each starts from explicitly selected data and returns JSON. The controller pins the plan, runs the generated cases against the base and freezes the test pack outside the checkout. The [edit skill](local-coder.md) receives the current scoped source and the relevant development checks. Repairs see the first observed mismatch. Independent fixtures and prior transcripts stay outside prompts. Worker tests never supply independent coverage.

## First three skills

| Skill | Selected when | Inputs given to Qwen | Expected result |
| --- | --- | --- | --- |
| `implement` | An authorized task is ready | Goal, interface, relevant files, behavioral examples, editable paths and response format | A small edit or a specific blocker |
| `add-tests` | The plan calls for worker-authored regression coverage | Behavior, known failure, public interface and editable test path | A focused regression test for an observable condition |
| `repair` | An allowed edit or a required check failed | Current candidate, failing input, expected and observed result, relevant source and remaining attempts | A correction addressing that failure, or a blocker identifying the missing decision |

Start with `implement` and `repair` for existing files. Add `add-tests` and file creation for the first project that needs them. The controller invokes the trusted test profile after each candidate. Worker-authored tests supplement the independent acceptance suite. A local run reaches a targeted review by preparing the diff and evidence for the reviewer.

## Package and dispatch

Install the skill catalog with Hybrid Coder. Each entry consists of `SKILL.md` with a short identifier, integer version, accepted inputs and response type, followed by its prompt. A skill can refer to a small bundled example. Keep executable checks in the controller's trusted check registry. A target repository may select installed skills in its plan. New project instructions can supply naming conventions, examples and domain constraints within the authorized task.

The dispatcher selects the skill from task type and the last verified event. Load only the selected skill for a turn. Read each resource at its pinned revision and record its digest with the attempt. Scope comes from the intersection of the launch authorization, task manifest and controller policy. Skill text cannot add permissions. A mismatched skill version or missing required input produces an explainable blocked state.

### Example repair skill

```markdown
---
id: repair
version: 1
inputs: [task, editable_source, observed_failure, attempts_remaining]
response: edit_or_blocked
---
Reproduce the observed failure from the supplied input. Identify the behavior
that differs from the task. Edit the smallest owning function that corrects
it while preserving the other acceptance examples. Use only editable paths.
If an interface decision is missing, return the question that resolves it.
Return one response in the work contract's format.
```

For a local example, consider an empty CSV export that produces an empty file. The original requirement says a header row must always exist. The repair skill receives the empty input, expected header, observed bytes, export function and the remaining attempts. Qwen edits the exporter. The controller reruns both the empty and populated cases and retains the actual results.

## Output and versioning

For existing files, use an edit with unique before-text and snapshot validation. To support a new file, have the task declare its exact new path at kickoff. The planned `create` operation carries that path and full contents. The controller verifies absence in both the pinned input and the candidate, checks the entire batch for conflicts and applies it atomically. The runtime owns the verifier and its inputs. [Existing edit format](work-contract.md)

```json
{"kind":"edit","edits":[{"op":"create","path":"tests/fixtures/empty.csv","content":"id,name\n"}]}
```

At each attempt record the skill ID and version, provider/model ID, task and input digests, candidate diff, actual check results, elapsed time and any intervention. A useful skill reduces attempts, human time or frontier use at a comparable acceptance rate. Change skills on development tasks and evaluate changes on fresh tasks.

## First implementation check

Run one scripted implement → failing check → repair → passing check sequence with a mechanically reviewed task. Verify that only the selected skill is present on each turn, the repair receives the actual failure, the worker cannot choose its own check result, and the controller advances within the approved batch. Include an out-of-scope model response and a missing-input case. Use the frozen prompts for [Project 001](../projects/001-vibe-handoff/README.md) when running its controlled comparison.
