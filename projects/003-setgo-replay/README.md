# Project 003 · How much guidance does Qwen need?

**Local feasibility pilot.** See [the measured report](../../docs/brief-evidence.md). Run `./bin/hybrid-coder replay setgo-m3 --source-repo /path/to/read-only-mirror.git --run-root /private/fresh-directory` with the WSL controller and configured local model. Compare [a brief](brief.md) with the same brief plus [public interface information](public-interface.md). Use the [pinned manifest](benchmark.json). This is a local experiment. Never launch against SetGo's working checkout, push a commit to GitHub or touch user data.

## Keep the answer out of the question

| Material | Revision | Visibility |
| --- | --- | --- |
| [Completed M2 application](https://github.com/brifl/setgo/tree/434d02b5ccaa36b340f79f2ed68cea43b2148216) | `434d02b` | Supply only the five listed source files. |
| [M3 planning revision](https://github.com/brifl/setgo/tree/f5a842e22706b1e501d04acae282064211b06f16) | `f5a842e` | Evaluator only. Extract the pinned check fixtures and verification scripts. Never use its design, task breakdown or planning text as worker input. |
| [Historical M3 implementation](https://github.com/brifl/setgo/tree/887efe3553aa4a94049d91984562385ee5fe198e) | `887efe3` | Positive control only. Keep outside both worker workspaces. |

**Use the verification files from the planning revision for the final score.** SetGo raised SQLite user_version from 1 to 2. The M3 planning commit updated one M1 assertion. Running the original 40 checks unmodified against a correct M3 database would penalize the required migration. The 60 final cases are the 40 carried-forward checks including that single adjustment plus 20 new cases.

## Experiment protocol

1. Prepare local bare mirrors or pinned exports. Verify commit, tree and listed blob IDs before any model call. Preserve the reference revisions outside the working copies. Run the untouched M2 application with its own M2 verification pack and require 40/40. Separately require 60/60 for the historical M3 implementation under the final pack. Verify that an unchanged M2 application cannot pass the final pack. A failed control invalidates the experiment.
2. Create two clean synthetic repositories from the five M2 source files and the same brief. Each gets a new file-only Git remote, isolated state directory, temporary database and unique run identity. Exclude all upstream history, plans, docs, test files, controller examples and evidence. `Baseline: none` refers to the synthetic repository. The evaluator holds the independent pack separately. Restrict worker writes to root-level `setgo_*.py` within a local profile. Keep review targeted for a migration.
3. **A** receives the brief and source only. **B** additionally receives the public-interface card as read-only context in every stage that needs it. No solution, transcript, earlier candidate, original contract, test names or outcomes pass between runs. Keep endpoint, model, controller, skills, sampling settings, seed when supported, budgets and policy identical. Record all known differences, including the extra frontier guidance in B.
4. Let each run build its own plan, freeze its own tests, implement, repair and review. Use only those local development checks for feedback. Apply production formatting and behavior-note generation. Freeze both candidate trees and their digests **before** revealing a score. Preserve failures and incomplete runs in the denominator. A blocked run with no final tree has no final score.
5. Evaluate each frozen release once in a separate sandbox with a read-only verifier overlay. Check the candidate hash before and after. Compare exact streams and status for every case. A verifier crash, timeout or absent receipt never passes. Distinguish missing public names or signatures from demonstrated behavioral failures. Never adapt the scored candidate, change the tests or return a held-out failure to Qwen for repair. Any later diagnostic run is a separate experiment.
6. Publish only a sanitized study report in Hybrid Coder when authorized. Keep model replies, test data, worktrees and detailed logs local. No SetGo writes. Label the historical implementation as a harness control. Its past run has no matched token budget.

## Interpret the result

The hidden suite directly imports named modules and asserts specific HTML, HTTP and SQLite conventions. A different design may satisfy the brief and still fail compatibility. Retain the raw score. Also assess each A1–A6 outcome from the frozen build against the brief as pass, fail or unverified, with a short observation. Record any manual inspection time. Do not infer a behavioral pass from a plausible-looking diff.

| Observed outcome | Next decision |
| --- | --- |
| A reaches 60/60, preserves the six outcomes and meets cost goals | Try brief-only planning on a fresh, low-risk feature. |
| B succeeds where A misses public conventions | Put reusable interface information in project context. Charge its creation and maintenance to the comparison. |
| Both fail the same behavior | Fix the earliest stage that misunderstood it. Keep detailed plans available for that class of work. |
| Neither reduces total frontier effort | Keep the existing workflow for this class. Identify the most expensive handoff before adding another skill. |

Report the 40-case and 20-case groups separately, full score, independent coverage, blocker and retry counts, Qwen usage and latency per stage, operator time, frontier cost including review, and whether either candidate needed edits by a human. Run one matched pair for feasibility. Use at least three matched pairs before claiming repeatability, then evaluate an unseen feature before changing the default. Never turn a replay score into release authorization.

## Control results from specification review

All 31 distinct Git blobs listed in the manifest matched their pinned object IDs. A separate offline driver ran each case in a fresh Python process with a private network namespace and disposable application data. Exit status, stdout and stderr were compared directly with the fixture. These results check the historical inputs. The linked WSL report records separate production Bubblewrap results.

| Application | Check pack | Result |
| --- | --- | --- |
| M2 | Original M2 | 40/40 |
| M3 | Final M3 | 40/40 regression and 20/20 feature |
| Unchanged M2 | Final M3 | 39/40 regression and 0/20 feature. The regression mismatch is the database version assertion. |
