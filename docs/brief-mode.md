# Local planning from a feature brief

**Python pilot** · [Build checkpoints](brief-mode-build.md) · [Example input](../examples/brief-milestone/.hybrid/brief.md) · [SetGo experiment](../projects/003-setgo-replay/README.md)

The goal is to spend fewer frontier tokens per **accepted** feature. In SetGo's [M2](https://github.com/brifl/setgo/commit/18a75883f507627983e1d43d06affe44aa684c18) and [M3](https://github.com/brifl/setgo/commit/f5a842e22706b1e501d04acae282064211b06f16) planning commits, verification code and fixtures accounted for 626 of 802 and 725 of 1,019 added lines respectively. These counts identify work to delegate. Token savings require separate measurement.

## One feature, one launch

1. **Human and frontier** settle the goal, product decisions, constraints and examples of correct behavior. The frontier commits one new or updated `.hybrid/brief.md` on the selected target branch when authorized. Leave detailed implementation choices to Qwen.
2. **Human** runs the existing command from the Hybrid Coder checkout. Use the same command for recovery. No per-file confirmations, new editor extension or automatic frontier calls.

   ```bash
   ./hybrid-coder-start.sh https://github.com/YOUR_ACCOUNT/YOUR_PROJECT.git
   ```

3. **Qwen** inspects relevant source, defines interfaces, breaks the work into tasks, designs and writes tests, implements, repairs, reviews and documents the result. Each stage gets a fresh context and only the tools it needs.
4. **Controller** checks the proposed plan against local policy, generates repetitive fixtures, freezes checks, manages budgets and verifies the exact release tree. Publish to the selected branch only when the independent evidence and launch policy allow it. Otherwise preserve the candidate and name the next owner.
5. **Frontier** intervenes at a design decision or required review. For successful routine work, start the next conversation with the published behavior note and any decision that remains open. Avoid a full repository review by default.

## Frontier prompt

Copy this into the planning chat for a profile-approved feature.

> Write one Hybrid Coder feature brief for the agreed change. Read the current brief or plan ID, the latest implementation note and only the product documentation needed to make decisions. Use the example format. Specify observable results, critical edge cases, hard constraints and exclusions. Give exact interfaces only where another consumer depends on them. Leave file discovery, decomposition, detailed design, tests, fixtures and implementation to the local worker. Aim for 300–700 words, less for a small request. Ask only about a consequential unresolved choice. When authorized, commit the brief and return the branch, milestone ID and launch command.

## Input and compatibility

The [example](../examples/brief-milestone/.hybrid/brief.md) defines the format. Parse UTF-8 with LF or CRLF, maximum 12 KiB. Require a single `# <milestone-id>`, one `Baseline: <plan-id>` or `Baseline: none`, then nonempty `## Goal`, `## Constraints`, `## Acceptance` and `## Out of scope` sections in order. Each acceptance item is one line starting `- A1 `, `- A2 ` and so on, with unique IDs. Use existing identifier validation. Reject duplicate sections, missing values and unknown headings with line numbers. Text is data. Never evaluate commands, follow URLs or expand include directives.

For routine CLI changes the frontier may append a single `## Examples` section with one compact JSON array per line. Its fields are criterion ID, Python entrypoint, argument list, expected exit, stdout and stderr. Stdin defaults to empty. For example, these two lines replace two handwritten fixture objects.

```jsonl
["A1","duration.py",["02:05"],0,"125\n",""]
["A3","duration.py",["3:60"],2,"","invalid duration\n"]
```

Validate with the existing CLI fixture rules, require known criterion IDs and a permitted entrypoint, and assign deterministic IDs. Only pinned examples supplied before planning and permitted by the operator's profile can count as independent checks. Show missing coverage at preflight. A reusable check pack can supply it instead. No frontier-written verifier is required for a routine CLI case.

| Selected remote revision | Controller behavior |
| --- | --- |
| Only `.hybrid/plan.json` | Existing version 1 path, unchanged. No planner call. |
| Only `.hybrid/brief.md` | Require `Baseline: none`. Use the approved project profile and its registered checks. |
| Both files | Require the brief to name the exact distinct milestone in the pinned v1 plan. Import its checks as mandatory regressions. Ignore its old task list and publication policy for the new feature. |
| Missing, invalid or conflicting input | Stop before contacting Qwen. Explain how to fix the selected revision. Never silently run an old plan. |

Use the same selector in the URL launcher, direct CLI and setup check. `--check` may use the existing short chat probe. Report mode, revision, milestone, profile, effective review and baseline coverage. Send no source, start no planning and make no push. To return to v1, archive the brief outside the active path and commit a new plan ID. Use a fresh ID for changed inputs. Keep the same ID for an unchanged retry.

## Authority and context

Bind a reusable operator-approved profile to repository identity and branch on the workstation. The profile sets readable and writable roots or filename patterns, permitted file creation, protected paths, allowed check profiles, coverage mappings, budgets and the strongest allowed publication mode. Ship narrow profiles for the disposable examples and a setup helper for ordinary Python projects. Show the effective scope at setup. An unconfigured real project stops with one actionable setup command. A remote brief or model response can narrow authority only.

For this release, support edits and new files within approved Python source roots. Protect Git metadata, credentials, environment files, `.hybrid/`, workflows, existing checks, verification code, deployment configuration and controller-owned documentation. Reject absolute paths, traversal, aliases, symlinks, path collisions, deletes and permission changes. Resolve the worker's proposals to exact paths before execution. Qwen has no direct repository, shell, Git, network, credential or publication access.

## Workstation profile

In the target checkout run `hybrid-coder profile --branch main --pattern '*.py'`. Edit the printed file under `$XDG_CONFIG_HOME/hybrid-coder/profiles` or `$HOME/.config/hybrid-coder/profiles`. Keep the generated identity. It hashes the configured origin and full branch ref. Changing origin spelling or branch selects a different profile. See the [example](../examples/brief-milestone/profile.example.json).

| Field | Operator decision |
| --- | --- |
| `pattern`, `create`, `protect` | Use a filename or prefix wildcard in one fixed directory, for example `src/app_*.py`. The same filter applies to reads and writes. Set `create` false to restrict to existing files. List excluded exact paths in `protect`. Check for embedded secrets before approving source. |
| `review` | Default `targeted`. Set `mechanical` only for trusted, low-risk work with approved independent coverage. Risk detection is conservative and incomplete. Keep migrations and security-sensitive projects targeted. |
| `examples`, `checks` | Only enable `examples` for independently reviewed brief examples. All supplied examples must pass. Each local check entry has a `fixture` object with the existing `entrypoint` and `cases` fields, plus `covers` containing current acceptance IDs. Confirm mappings whenever the brief changes. Independent fixtures stay outside prompts. |
| `regressions` | To require a retained development pack add an object with its absolute `path`, `sha256` from status and `parent` from the pack. Keep this file private and back it up with the profile. A missing registered pack stops launch. It never supplies independent coverage. |
| `context` | Optional reviewed public interface text up to 8192 UTF-8 bytes. No file references, secrets or hidden tests. |
| `calls`, `seconds` | Lower either persistent ceiling to cap local use. Maximum 32 calls and 1800 active seconds. |

For a new brief with a retained plan, use the previous exact ID even across multiple briefs. The old plan must parse and its entrypoints must exist. Run coverage is pinned to this revision and profile. Replacing inputs in the middle of a run invalidates reuse. Restore the pinned inputs or start from a fresh milestone ID.

The development pack uses isolated scripts or CLI cases with controller-generated names. Cases run with a read-only view of approved Python files and temporary storage. Keep shared helpers within the pattern. Only independent checks can grant new feature coverage. A green test against the base can serve as a regression. Each task must also show a failing development case before edits. The validator rejects obvious harness errors and trivial tests but cannot prove semantic quality.

Private `plan.json`, `worker-tests.json`, `review-1.json`, `candidate.diff`, `record.sqlite3` and `report.md` are in the run directory printed by `status` as stages complete. Preserve this directory. Repair malformed proposals before freezing. Once frozen, a test defect needs a reviewed new revision and fresh ID. A lost inference receipt requires reconciliation. Avoid deleting the run to bypass a budget or uncertainty.

### Measuring recurring effort

Optionally pass a private file to `hybrid-coder status --branch main --effort /path/to/effort.json`. This prints manually reported totals separately and leaves the run unchanged. Use nonnegative integers. Enter zero only for measured zero. A missing measurement (`null`) makes the corresponding total unknown.

```json
{
  "preparation": {"operator_seconds": null, "frontier_output_tokens": null},
  "review": {"operator_seconds": null, "frontier_output_tokens": null},
  "corrections": {"operator_seconds": null, "frontier_output_tokens": null},
  "abandoned": {"operator_seconds": null, "frontier_output_tokens": null}
}
```

The controller records local token counts when returned by the endpoint. No frontier service receives this file. Count each attempt once across a batch. The cost comparison needs the number of independently accepted features and matched detailed-plan measurements.

### Local skills and tools

Use the [worker skill contract](worker-skills.md) for small, versioned instructions dispatched by the controller. Reuse the existing edit protocol and model adapter. No general-purpose agent runtime is required.

| Stage | Qwen supplies | Controller supplies and checks |
| --- | --- | --- |
| Explore | Relevant symbols, files, dependencies, uncertainties | Start with a bounded file tree and Python symbol index. Offer scoped text search, source ranges, definitions and references over the pinned export. Parse source without importing it. |
| Plan | Proposed tasks, interfaces, task dependencies, paths, criterion IDs and test ideas | Validate structure, availability, coverage and scope. Sort dependencies deterministically. Pin the approved plan. |
| Design tests | Cases for normal, boundary, negative and regression behavior, plus focused Python checks when necessary | Generate fixed CLI fixtures and IDs, validate the tests, run against the starting tree and freeze them before implementation. |
| Implement and repair | Scoped edit, actual behavior note, optional ambiguity or a blocking question | Supply only relevant source, public constraints and permitted feedback. Reuse scoped apply, trusted checks and bounded repairs. |
| Review | A fresh review of the diff against the brief, with criterion, file and observable impact for each finding | Give the aggregate diff, criterion coverage and check summaries. Allow one bounded correction cycle and require re-verification. A model verdict cannot authorize publication. |
| Document or escalate | Corrected behavior notes or one specific unresolved question | Aggregate passing notes, measured results and remaining gaps. Produce a compact handoff. |

Prefer deterministic preparation over extra calls. For a small project let one response cover exploration and planning. Return search results only from allowed source text, with paths and line numbers, stable order, size limits and explicit truncation. Never include hidden checks, previous solutions, local logs or secrets in prompts. Support bounded read requests as structured JSON over the existing chat endpoint. No dependency on native function calling.

## Compiling a plan

Qwen proposes data like this. The controller assigns check identities, paths, limits and review policy. The sample shows one task from a larger plan.

```json
{
  "kind": "plan",
  "tasks": [{
    "id": "convert",
    "objective": "Implement the single-duration command and a reusable parser.",
    "depends_on": [],
    "context": [],
    "write_paths": ["duration.py"],
    "covers": ["A1", "A3"],
    "interfaces": ["duration.parse_duration(value: str) -> int"],
    "test_ideas": ["leading zeros", "reject seconds greater than 59"]
  }]
}
```

Validate strict JSON and reject extra authority fields, duplicate IDs, unknown references, cycles, missing criteria, unavailable context, impossible entrypoints, tasks without checks and unordered writes to the same file. Each cross-task interface needs a producer and a consumer or a public requirement. Require all declared writes to fit the approved profile. Use plan order to break ties. Return precise validation errors for one bounded planning repair. A rejected proposal cannot change the workspace or consume an implementation attempt.

Build an internal plan compatible with the existing ordered task runner. Preserve the original acceptance text verbatim and track coverage from criterion to task, check origin and final receipt. Keep the generated plan, checks and hashes in the private run directory. Do not overwrite the target's v1 plan or loosen its validator. If fixtures require a filesystem layout, use a separate controller-owned overlay. Only the permitted source changes and controller-generated behavior notes enter the release commit.

Keep the frozen worker test pack available for subsequent local regression runs, with its origin, digest and parent commit. Report its location in offline status. Any promotion to the project's shared independent check set is a separate reviewed change. A new checkout must identify missing required packs explicitly. Never silently discard a required regression, including when a new feature intentionally changes a previous expectation.

## What counts as verification

| Evidence | Use |
| --- | --- |
| Pinned existing regression checks | Mandatory preservation of existing behavior. Count coverage of a new requirement only when explicitly mapped by the approved independent policy. |
| Independent feature checks | Exact expectations from an operator-approved check pack, trusted reference or explicit frontier examples compiled by deterministic adapters. Require coverage of every new criterion for automatic release. |
| Qwen-authored tests | Mandatory development feedback once frozen. Never let these satisfy the independent coverage requirement by themselves. |
| Fresh Qwen review | Find omissions and inconsistencies. Record unresolved findings and route consequential ones to the frontier. |

For a CLI case, accept a structured entrypoint, arguments, stdin and expected exit and streams. For repeated Python cases, accept a case ID and let the controller generate the standard argument and success output. The controller derives provenance from the input source. A worker cannot label its own expected result independent. Keep independent verifier inputs immutable and separate from worker tests. Execute untrusted test code only inside the existing isolated, bounded verifier with a disposable tree. Never run target test commands in the controller process.

Record a baseline result for each generated case. A new feature should have a meaningful failing case before its fix. Distinguish a missing feature from a broken harness, failed import of a test dependency, invalid entrypoint, timeout or sandbox error. Existing regressions should start green. Repair invalid tests before freezing. A discovered test defect after freezing requires an explicit new test revision, retained evidence and a complete rerun. Never let implementation repairs silently weaken tests.

**Release rule.** Require a valid task history, all mandatory checks passing on the exact formatted commit, complete independent coverage, a mechanical local policy, explicit push authorization and an unchanged remote base. Otherwise stop for review or failure. A migration, new dependency, permission change, destructive operation or unresolved design risk requires targeted review even if checks pass. Ineligible operations remain out of scope. For incomplete independent coverage, keep the verified candidate, report the uncovered IDs and use `IN_REVIEW`. Do not send the human back to write hundreds of lines of tests. Offer the smallest missing decision or independent example.

## Recovery and cost control

Extend the existing journal, locks, status, diagnostics and release path. Preserve protected snapshots and original replies. Bind the brief, profile, model identity, controller and skill versions, plan, frozen tests and candidate hashes to the run. Append stage receipts as artifacts become available. Validate every available binding on resume. Checkpoint before model dispatch and after each result. Never repeat a completed call, successful case on the same inputs, commit or confirmed push. An uncertain request needs reconciliation. A moved remote preserves evidence and stops publication.

Initial adjustable limits for the pilot are eight tasks, 32 total model submissions and 30 minutes of active run time per milestone, including all planning, test, review and repair calls. Limit discovery to six tool turns with at most four operations each. Preserve existing per-task and per-request caps where stricter. A malformed response, timeout or repair consumes the appropriate budget. Reserve capacity for review and verification. Persist consumption across restarts. Use the existing bounded retry policy within the global ceiling. At exhaustion show a clear handoff. Never automatically spend frontier credits.

The target's local `.hybrid/state.md` always names the current owner, stage, next action, task and remaining budget. Log stage, prompt and skill hashes, call counts, timings, rejected proposals, ambiguities, test failures, recoveries and publication errors to the existing private diagnostics. Keep the raw source and test values out. A decision request should fit on one screen with the criterion, conflict, attempted fixes, evidence and one question. Route workstation failures to the human, implementation failures to Qwen within budget and product choices to the frontier.
