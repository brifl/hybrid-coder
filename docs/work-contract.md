# Work contract

[Overview](../README.md) · [Architecture](architecture.md) · [Example task](../projects/001-vibe-handoff/task.json)

This is a proposed version 1 interface. It describes what the controller should enforce. The first executable artifact is a separate offline verifier.

## What the adviser supplies

Use one task for one behavior with a stable interface and a short feedback loop. Split a task when it needs an undecided interface, new dependency, migration or unrelated behavior. Keep coupled edits together if separating them would create a broken intermediate state.

The [example manifest](../projects/001-vibe-handoff/task.json) defines a single task. A larger plan can reference several such files in dependency order. Keep the manifest as data. It names trusted check profiles and contains no executable commands.

| Field | Meaning |
| --- | --- |
| `version`, `id`, `checkpoint`, `depends_on` | Format version, stable identity, review group and required predecessor IDs. Reject unknown versions, missing tasks and cycles. |
| `target` | Repository identity and exact starting Git commit. The controller resolves it only in an authorized source. |
| `objective`, `acceptance`, `non_goals` | Observable behavior, individually numbered requirements, and decisions outside this task. |
| `context`, `write_paths` | Relevant source paths and an exact write allowlist. Resolve paths inside the export. Reject traversal, symlink escapes and writes to protected material. |
| `checks` | Trusted check IDs and the acceptance claims each can support. No command strings from model responses or target configuration. |
| `limits` | Maximum candidate submissions, elapsed seconds and automatic frontier requests. A local policy may reduce these bounds. |
| `review` | `targeted` requires independent review. `mechanical` is reserved for explicitly low-risk tasks fully covered by trusted checks. |

Record authorization separately from the task. Bind it to the plan commit or digest, target base, approved operations, actor and budget. A manifest cannot authorize itself. Reject stale revisions. For a dependent task, pin the exact verified predecessor output as its input and preserve the original base for the aggregate diff.

For a routine project, Start covers all named tasks or the locally approved project profile and its fixed scope. Mechanically verified work advances through the batch. A targeted review pauses at the specified checkpoint. The worker receives the [implement, add-tests or repair instructions](worker-skills.md) for its current task.

### Example decomposition

For a feature that shows whether the latest build is safe to preview, the adviser fixes the meaning of “latest” and the response format once. The controller can then assign three tasks under one checkpoint.

| Task | Supplied interface | Independent check |
| --- | --- | --- |
| Select evidence | A pure function takes the current commit and test receipts | A delayed success for an older commit cannot make the current build green |
| Expose status | A read-only endpoint returns the commit, state and reason | The endpoint reports unknown when the required check did not finish |
| Show progress | A UI component receives that exact response | The page identifies the tested commit and hides the preview action until eligible |

The reviewer sees a single running feature and a replay of the delayed result. The model implementing the view never needs to infer the rules for accepting evidence.

## What Qwen sees

Compose a fresh request for each task from the objective, constraints, interfaces, a nearby working example where useful, acceptance examples and the relevant source. Exclude private state, earlier model transcripts, credentials, expected hidden results and other tasks. If a reference is missing, allow a narrow read of an authorized file or return the missing dependency to the adviser.

The first implementation can accept just two response types. These examples show the proposed shape.

```json
{"kind":"edit","edits":[{"path":"src/example.py","before":"return n > 1","after":"return n >= 1"}]}
```

```json
{"kind":"blocked","reason":"The spec assigns two different meanings to an empty result.","question":"Should an empty result be retried?"}
```

Have the controller supply input hashes and track the candidate they refer to. Require a nonempty, unique match for each edit against the same input snapshot. Reject overlaps, path changes, oversized replies and partial application. Preserve bytes outside edited spans. The Project 001 runner mixes CRLF and LF. Match a normalized view against original byte offsets and use the local line ending for inserted lines. A whole-file newline conversion would hide a small change in a large diff. Apply the edits atomically in a fresh candidate copy. A later extension can support new files and named check requests when a real task needs them.

Qwen may write task-specific unit tests in authorized files. The controller runs the check profile after each proposal. Its separate acceptance suite remains immutable. A model cannot claim success by editing a test, skipping collection or printing a success marker.

## How a job advances

| State | Controller action | Exit |
| --- | --- | --- |
| `QUEUED` | Validate the frozen job, permission and inputs. Acquire one lease per run. | `RUNNING` or `BLOCKED` |
| `RUNNING` | Capture the baseline, request an edit and validate it. | `CHECKING`, bounded repair or `BLOCKED` |
| `CHECKING` | Run required checks against the exact candidate. Preserve exit status, counts and bounded diagnostic output. | Repair, next authorized task, `IN_REVIEW`, mechanical completion or `BLOCKED` |
| `IN_REVIEW` | Publish the evidence through an authorized channel. Pause dependent work. | Accept, request a scoped revision or record a decision needed |
| `BLOCKED` | Record the failing case, what was tried and the smallest decision or dependency needed. | Explicit resume with valid inputs or cancellation |
| `DONE` | Record accepted scope and notify once. Track preview and release outcomes separately. | Terminal |

A cancellation stops new work and records any running or uncertain operation. Reconcile it before resuming. The first controller runs one task at a time. Subsequent versions can continue independent authorized work while a review is pending.

**Suggested repair policy.** Start with one attempt and two repairs. Count rejected edit proposals against the cap. Return the first useful counterexample, expected and actual values, relevant stack frame and current code. Stop early on the same failure with no progress, an out-of-scope change, a missing dependency or timeout. Preserve evidence of pre-existing failures. Infrastructure failures do not justify weakening a test. The controlled pilot fixes its attempt rule separately to keep the comparison fair.

## Evidence and recovery

Store run state locally in SQLite once persistence is needed. A run identifies the approved job, input tree and an explicit trial ID. Retrying a dispatch resumes that trial. A deliberate repetition gets a new trial ID. Record decisions, attempt number, source and check digests, test environment, model configuration, timestamps, candidate hash and bounded diagnostics. Retain failed patches locally for review. Apply a cleanup limit to large logs.

Invalidate evidence after a change to candidate code, check code, configuration, dependencies or relevant inputs. Reconcile uncertain commits, deployments and notifications with their destination before retrying. A lost response is never a pass.

A review packet should fit on one screen before opening the diff.

- **Scope** includes goal, approved base, candidate identity and a link to the complete diff.
- **Evidence** maps each criterion to the test result, environment and any remaining uncertainty. Distinguish mock, live provider, on-device and human observations.
- **Decision** gives the strongest remaining risk, the smallest reproducer and a precise question when blocked. Add a preview link and build identity when applicable.

Reviewers inspect the actual change. Accept, request a bounded revision, or return a product decision. Acceptance applies only to the reviewed candidate. A successful preview, permission to merge and permission to deploy to production are distinct facts.
