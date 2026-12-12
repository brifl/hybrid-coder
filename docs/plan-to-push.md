# Run a committed plan

This guide covers a detailed version 1 plan. An active [.hybrid/brief.md](brief-mode.md) selects local planning and uses the plan only for its mandatory regression checks. Archive the brief and commit a fresh plan ID to switch back.


Install the launcher from the Hybrid Coder checkout on Linux or WSL2. You need Python 3.11+, Git, Bubblewrap, `prlimit` and [Ruff 0.14.10](quickstart.md#first-time-only).

The [human quickstart](quickstart.md) uses `hybrid-coder-start.sh REPO_URL` to install or update the tool, update the target checkout, and launch using `.env` defaults. Give the [frontier setup guide](frontier-setup.md) to the LLM preparing the project. The commands below are for direct control and do not load the launcher's `.env`.

```bash
mkdir -p "$HOME/.local/bin"
ln -s "$PWD/bin/hybrid-coder" "$HOME/.local/bin/hybrid-coder"
export PATH="$HOME/.local/bin:$PATH"
hybrid-coder implement --help
```

Configure `HYBRID_CODER_BASE_URL` and, if needed, `HYBRID_CODER_API_KEY` in your environment or the user-local settings described in the [README](../README.md#m2-live-evaluation). Set up Git authentication for the target repository's `origin`. The controller uses the operator's Git connection and the configured Qwen endpoint. Candidate checks run in Bubblewrap with no network and read-only target files. The sandbox hides `.hybrid` from candidate code.

## Give ChatGPT the plan template

Use [the `.hybrid/plan.json` template](../examples/python-milestone/.hybrid/plan.json) and its [design document](../examples/python-milestone/docs/durations.md) as the example. Ask ChatGPT to fill them in for one bounded Python milestone. Give every task an observable goal, the exact writable files, any source it needs to read, and IDs for the trusted checks that gate the task. Put tasks in dependency order. Write all acceptance criteria and the corresponding independent checks before the run.

| Field | What to fill in |
| --- | --- |
| `version`, `milestone` | Version `1` and a unique milestone ID. |
| `design_docs` | Tracked Markdown paths with the public behavior, interfaces, and design constraints for Qwen. |
| `acceptance` | Entries with a stable `id` and an observable `requirement`. |
| `tasks` | Ordered entries with `id`, `objective`, `context`, `write_paths`, and `checks`. A write path can name a new file. Context may refer to files created in earlier tasks. |
| `checks` | IDs, the built-in `python-cli` profile, tracked JSON `fixture` paths under `.hybrid/checks/`, and the criterion IDs each check `covers`. Every declared check runs against the final commit. |
| `review` | `targeted` for independent review, or `mechanical` when the developer authorizes automatic publication based on the pinned checks. |

A [CLI fixture](../examples/python-milestone/.hybrid/checks/convert.json) names a Python `entrypoint` and cases with `id`, `args`, `stdin`, `stdout`, `stderr`, and `exit`. The controller launches the entrypoint directly and compares the exit code and streams. Keep independent case values in the fixtures. Qwen receives the design, relevant criteria, scoped source, and verified repair feedback. The plan grants no shell or Git operations.

## Launch, publish, or resume

In the target repository, commit the plan, its design docs, and the check fixtures to the selected remote branch. Run from the target checkout.

```bash
hybrid-coder implement --branch main --push
```

The command fetches `origin`, pins the remote commit, and works on private snapshots outside your checkout. It runs each task's checks and sends the first failure back to Qwen. It builds a single commit directly on the pinned base, checks out its exact tree, and runs the full milestone checks on that tree. `--push` authorizes a normal fast-forward of the selected branch when the plan permits mechanical review. Omit `--push` to stop with a verified commit for inspection.

The command prints the run directory and the candidate commit. Inspect `candidate.diff` and `record.sqlite3` there, or run `git --git-dir /path/to/run/../objects.git show COMMIT`. Targeted review, failed checks, and a moved remote branch leave the candidate available locally. To resume, repeat the command. Use `--milestone ID` to select a specific saved run or the new milestone on the current remote revision. Use a fresh milestone ID for a changed plan. Completed replies, checks, commits, and confirmed pushes are reused. A generation interrupted before its reply was saved is recorded as uncertain.

## Documentation and release checks

The plan schema stays at version 1. Every new worker edit must include a nonempty `documentation` string of at most 1,200 characters. Qwen can flag a nonblocking ambiguity with `confusion` or stop with a specific question. The [worker guide](local-coder.md) supplies examples. A missing note costs a formatting retry. Only the passing response for each task contributes prose to the milestone document. No separate documentation call is needed.

1. The controller checks each proposed edit for Python problems. A failed lint check returns a concise repair hint against the unchanged source. During task checks the worker's original candidate stays intact, so a repair can match earlier edits exactly.
2. After all tasks pass, [the release step](../hybrid_coder/release.py) copies the verified task snapshot and processes only files changed within the approved scope. [The quality script](../hybrid_coder/quality.py) normalizes CRLF and CR to LF and adds a missing final newline to known nonempty text files. It leaves binary and unknown file types alone.
3. For Python and stub files it applies Ruff's safe fixes, formats at 100 columns for Python 3.11 and checks the result. Ruff gets source on standard input with isolated settings. The target cannot supply formatter commands or configuration. The controller writes `docs/implemented/<milestone>.md` with the base revision, files edited, passing notes and task check counts. Earlier verified tasks recovered from a pre-documentation run are labeled explicitly.
4. The controller builds one commit, exports that exact tree, updates `candidate.diff` and reruns every declared milestone check. A quality failure, failed release case, targeted review or changed remote stops automatic publication. A launch with `--push` and mechanical review confirms the remote SHA before reporting success.

The journal records separate hashes for the worker snapshot and the formatted release with notes. Each case receipt belongs to the tree it actually tested. During recovery the controller checks the saved snapshots, including the exported commit, before continuing. Only safe fixes applied to the release generate `lint_autofix` events. A lint preview of a rejected attempt does not count.

## Local handoff and diagnostics

The durable journal drives both the status command and an atomically replaced `.hybrid/state.md` in the target checkout. It identifies the next owner, current task, checks, blocker and candidate or published commit. The latest launch owns the file. For another branch or older run use `hybrid-coder status --branch BRANCH --milestone ID`. Workstation files are excluded from Git. Reserve both local paths, including on older projects.

Incomplete groups show how many cases ran and how many are required. `FINAL_CHECKS_PENDING` and `FORMATTING` still belong to the controller. Only a verified candidate can enter targeted review. A rerun on a changed remote with the same already-published milestone ID preserves the original journal and asks for a fresh ID.

The controller appends events to `.hybrid/diagnostics.jsonl` once there is a recognized target. A setup-only probe and errors before a checkout can be identified appear in the terminal. Events include rejected proposals, cutoffs, accepted fences, automatic lint fixes, failed cases, repeated failures, blockers, confusion, recoveries and publication errors. A later pass leaves earlier events intact. Attempt records carry the task, attempt number, prompt hash and size. Compare the guide hash to separate changes to the shared instructions. The log omits raw prompts, replies, case inputs and output streams. Review free text before sharing. See the [operator guide](quickstart.md#learn-from-retries) for a local summary.

## Repair budgets and recovery

Plan tasks allow 16,384 output tokens per call. Each ten-minute round allows three implementation attempts and up to two extra calls for formatting errors, at most five calls in total. Truncated completions, malformed responses, invalid anchors and edits that leave all file contents unchanged share the formatting allowance.

If a `before` string is empty, missing from the file or ambiguous, the controller rejects the entire proposal and identifies the file, anchor number within that file and match problem. Overlapping edits and other application failures still count as implementation attempts. An out-of-scope edit stops the run immediately. Earlier receipts retain their original classification. The frozen evaluation budgets are unchanged.

For Qwen repairs and all remaining calls after an output cutoff, the controller requests a JSON object with `chat_template_kwargs.enable_thinking` set to `false`. This leaves the output budget available for edits on servers that honor the request. If such a request returns HTTP 400 or 422, the controller records the failed call and uses standard settings for the rest of that run within the same retry budget. Other models and the M2 evaluation keep their normal requests. A truncated answer is never applied, even if part of it looks like a complete edit.

The controller accepts a single JSON object, either bare or inside one complete Markdown fence labeled `json` or left unlabeled. The 65,536-byte limit, scoped paths, unique anchors and all checks still apply. Any surrounding explanation or second block causes rejection. A formatting error leaves the current source and latest check failure available for repair.

Repeat the [one-URL launch](quickstart.md) or your original `hybrid-coder implement` command to retry an exhausted task. Both enable `--retry-blocked` by default. Each launch can reopen one saved budget block. If the new round exhausts its budget, the controller stops again. Use `--no-retry-blocked` to keep an exhausted task stopped or `status` to inspect progress without launching.

| Where time ran out | What the next launch does |
| --- | --- |
| Before a model call, including a saved `Time budget expired before generation` | Opens one fresh round for the current task. A deadline before dispatch adds no model call. |
| While the controller was stopped between launches | Renews the expired deadline and keeps the round's spent attempts. A saved reply is applied once. |
| Between check cases or during a case cut short by the round deadline | Renews the check deadline and starts at the first unfinished case. Completed cases remain tied to the candidate digest. Final verification reuses the original commit. |
| During a model request or after a check received its full ten seconds | Stops for investigation. The launcher cannot safely assume a model request was never sent or a slow case passed. |

The command verifies the remote pin, snapshots, saved replies and task receipts before starting a fresh round for the failed task. It keeps the earlier attempts. For a compatible run from `a3f2cb5`, it can reprocess the last rejected fenced reply without another model call. This counts as the first attempt of the new round. All milestone checks run on the final commit. Before publication the controller confirms complete passing receipts and compares the Git export with the verified snapshot, including on a later `--push`. Scope violations, uncertain requests, failed final checks and a changed remote require separate review.

An active task can resume across recognized controller upgrades with the same pinned inputs. The upgrade alone preserves the clock and call count. A pending reply from a pre-documentation controller keeps its original schema. New replies require notes. Unknown controller versions and pre-documentation commits awaiting publication require review with the original controller. Keep the saved run directory intact.

For long Python errors, repair feedback retains the exception message and the first differing element when available. On upgrade, if an older failure saved only the tail of a long error, the controller can rerun just that case against the same candidate. It saves the new diagnostic separately and keeps the original check record. The diagnostic cannot authorize publication. If the same case now passes on the unchanged candidate, the run stops for review.

When cases share a diagnostic or successive checked candidates hit the same first failure, the controller reports the counts and asks Qwen to trace the shared behavior. Rejected replies do not count as checked candidates. Repair prompts can include the score, remaining attempts and the innermost traceback location in the task's declared source. The controller looks up that line in the current snapshot.

On a shared or repeated failure or a Python `TypeError`, a sandboxed parser looks for unused parameters in writable Python files. It can flag a missing WSGI callback, for example. This optional inspection imports no candidate code, makes no model call and has no effect on acceptance. Hints yield space to the source and first failure if the prompt approaches 56,000 bytes.

After an assertion or repeated failure involving a SQLite trigger, repair guidance asks the worker to trace the columns named in `UPDATE OF`, the `WHEN` condition and the body together. For simple comparisons against `OLD` or `NEW`, it can flag an unlisted value and point to a similarly named field in the design and writable source. These are suggestions. The controller reads no additional files for this hint and the independent cases still decide acceptance.

The [live evidence](plan-to-push-evidence.md) records a Qwen repair, a verified test-remote push, a failed release check, and a repeat with the model endpoint unavailable.
