# Frontier LLM · prepare a project for Hybrid Coder

## Choose the input

For an operator-approved, narrow Python feature, use [the brief template](../examples/brief-milestone/.hybrid/brief.md) and [planning prompt](brief-mode.md#frontier-prompt). Read the previous implementation note first. Commit one UTF-8 `.hybrid/brief.md` on the agreed branch, within 12 KiB. Use a fresh milestone ID. Write `Baseline: none` only when there is no detailed plan. Otherwise name the exact distinct v1 milestone and preserve its green regressions. Include observable acceptance lines in sequence starting at A1. State compatibility-critical public names and edge cases. Offer compact independent CLI examples when the operator approves them. Leave decomposition, development tests, implementation and repair to Qwen.

Hand back the ID, branch, remaining decisions, coverage gaps and one operator command. Ask the human to review the [local policy](brief-mode.md#workstation-profile) once. Never expand it on behalf of a brief. At review, compare outcomes to independent evidence. Qwen tests and a clean local review alone cannot authorize publication. Record preparation, correction and review time and tokens separately if known.

For migrations, compatibility-sensitive projects or an unsupported scope, use the detailed instructions below. Archive the active brief and commit a fresh v1 ID to return to detailed mode. Never launch a real target without authorization.

## Detailed plan workflow

**Your job is to make the next task unambiguous for a fresh local coder.** Correct the target project's design, plan and independent checks within the human's scope. Leave application code for the local coder. Stop before launching the milestone. The normal launch authorizes a push.

You can do the document review from this file and the target files alone. If you cannot run commands in the human's WSL environment, label the workstation and remote checks **unverified**. Never request the contents of `.env`, tokens, provider replies or private run databases.

## Pick up a completed milestone

Read the latest commit and the milestone ID in the selected branch's `.hybrid/plan.json`. Look for `docs/implemented/<milestone>.md` in that revision. If it exists, **review the implementation before proposing another launch**. Check its code and acceptance cases against the intended contract. The note contains Qwen's account of the behavior and task check counts. Later tasks may have changed an earlier task's behavior. The final tree and independent receipts decide what passed.

Older runs have no generated notes. Check Git history for an implementation commit even if a roadmap still says “ready for local coder.” If you have local access, read `.hybrid/state.md` and `hybrid-coder status --branch main` for that branch. GitHub cannot see local work in progress. A missing note alone cannot tell you whether a run is active.

Update human-facing milestone status when preparing the next plan. Link to the implementation notes, reconcile discrepancies with the intended design, preserve regression checks and assign a fresh ID. For a blocker, resolve the smallest missing design decision. For repeated retries, use case IDs and reviewed diagnostic excerpts to decide whether the fix belongs in the project contract or the shared worker instructions.

## 1. Find what the coder will actually see

1. Read the target's `AGENTS.md`, README, requested milestone, `.hybrid/plan.json`, every file in `design_docs` and every check fixture. Compare them with the human's latest decisions. Preserve unrelated edits.
2. Each task starts with a fresh context. The controller sends that task's objective, allowed paths, criteria covered by its checks, **all listed design docs**, the current text of `context` and `write_paths`, and [the local coder instructions](local-coder.md). A repair also gets the first failure and, when available, a task source location and a summary of repeated failures. A README, project instructions, a linked page or a previous conversation is invisible unless its contents are explicitly included.
3. Put every required behavior in the listed design document or task. Specify file and module names, callable signatures, types, defaults, storage format, ordering, edge cases, errors and exact CLI output where applicable. State what each task produces for the next one. Remove contradictions across documents. Return any unresolved product choice as a specific question.
4. Walk each task in order using only those inputs. Could a coder implement the task and understand a failing check without guessing or reading another file? Include missing source in `context`. Keep secrets, check fixtures, reference answers and setup instructions out of model inputs.

For an integration task, describe the caller's side of the interface. Specify which callback receives which arguments, what the function returns, and how error paths behave. For example, a WSGI application calls `start_response(status, headers)` and returns an iterable of bytes, including on redirects and errors. Give a failing assertion enough public context to identify the operation, such as the request method and route. Leave out private inputs, large payloads and verifier source.

For a database trigger, describe which columns the writer actually updates for each event. For example, a parcel can have `phase` (queued, held) and a nullable `shipped_at`. Shipment sets `shipped_at` while `phase` stays unchanged. Specify what happens on reversal, unrelated edits and combined updates. Include the writer in read-only task context when its implementation is needed. Exercise single-column changes separately so that a combined update cannot mask a missing trigger condition.

## 2. Make the target commit runnable

Use [the working two-task example](../examples/python-milestone/.hybrid/plan.json), [its contract](../examples/python-milestone/docs/durations.md) and [one fixture](../examples/python-milestone/.hybrid/checks/convert.json). The controller accepts one version 1 Python milestone on the selected remote branch, normally `main`. These are the exact fields.

| Location | Required content |
| --- | --- |
| `.hybrid/plan.json` | `version` set to `1`, `milestone`, `design_docs`, `acceptance`, `tasks`, `checks`, `review` |
| `design_docs` | Nonempty list of committed UTF-8 paths. Keep the contract concise. The whole task prompt must fit 56,000 bytes including source and repair feedback. |
| Each `acceptance` entry | `id`, `requirement` describing observable behavior. Cover each criterion with at least one check. |
| Each `tasks` entry | `id`, `objective`, `context` (can be `[]`), `write_paths` (exact files), `checks` (check IDs). Order defines dependencies. No `depends_on` field. Context must exist by that task. Keep design, workflows and checks outside writable paths. |
| Each `checks` entry | `id`, `profile` set to `python-cli`, `fixture` under `.hybrid/checks/`, `covers` listing criterion IDs. Each task needs a runnable check. The controller repeats all checks at the end, including any final-only checks. |
| Each fixture | `entrypoint` naming a Python file and `cases` listing objects with `id`, `args` (array of strings), `stdin`, `stdout`, `stderr` (exact strings including newlines), `exit` (integer 0–125). |
| `review` | Use `targeted` for a review stop. Use `mechanical` only when the human approves automatic publication after verification. Preserve the agreed policy. |

Use unique IDs of 1–64 characters starting with a letter or digit, then letters, digits, `-` or `_`. Use repository-relative paths with forward slashes. Include happy paths, boundary cases and invalid inputs. Independently derive expectations from the contract. Never weaken a check to match a candidate.

**Documentation is automatic for every new task.** Write intended behavior in the design docs. Qwen supplies the actual behavior with its edit, and the controller builds the milestone note. Reserve `docs/implemented/` for the controller. For new projects copy the two [ignore rules](../examples/python-milestone/.gitignore) into the target's existing `.gitignore`. Keep `.hybrid/plan.json` and `.hybrid/checks/` tracked. Never add state or diagnostics to model context.

Each case runs in a separate network-disabled sandbox with a read-only project, a temporary writable `/tmp` and hidden `.hybrid`. A case cannot rely on state from a previous case. Only the Python CLI profile is available. For behavior it cannot measure, explain the gap and arrange review. Each task gets three implementation attempts and up to two extra formatting retries within ten minutes.

**If a run already pinned a revision, give a changed target revision a new milestone ID**, even for a docs-only correction. Reusing the old ID selects the saved run. If only the workstation configuration changed and the remote revision stayed the same, keep the ID and retry. Never delete run records to force a restart.

## 3. Validate without launching

Run these commands in WSL. Replace the example paths and repository URL. Use two different checkouts. Keep the private `.env` beside the Hybrid Coder launcher.

```bash
cd /mnt/c/src/hybrid-coder
target=/mnt/c/src/YOUR_PROJECT
repo=https://github.com/YOUR_ACCOUNT/YOUR_PROJECT.git
git -C "$target" status --short --branch
python3 -B - "$target" <<'PY'
import sys
from pathlib import Path
from hybrid_coder.plan import load_plan
plan = load_plan(Path(sys.argv[1]))
print(plan.milestone, len(plan.tasks), plan.review)
PY
```

This first check validates the local files, including uncommitted corrections. Commit or push planning files only with permission. If the changes are still local, report that the remote still has the old plan.

For a new installation follow [the human quickstart](quickstart.md). Use Python 3.11+, Git, Bubblewrap, `prlimit` and Ruff 0.14.10. Check the configured model only with the approved endpoint. Run this from the Hybrid Coder directory to verify the actual remote version.

```bash
./hybrid-coder-start.sh --check "$repo"
```

Require exit 0, `Plan OK` with the intended milestone and SHA, `Ruff OK`, `Sandbox OK`, successful model discovery and chat, and `Setup check passed`. Compare the SHA with `git -C "$target" rev-parse HEAD` for a committed revision. The check fetches into temporary storage and sends only a tiny chat probe. It cannot prove push permission, task correctness or application behavior.

## 4. Resolve blockers and hand back control

| Symptom | Next action |
| --- | --- |
| Missing plan or unexpected SHA | Check the selected branch, remote and whether the design and fixtures are tracked and pushed. A local change is invisible to launch. |
| `/models` or `/chat/completions` returns 401 or 403 | Run `./hybrid-coder-start.sh --check` in the same WSL shell. Check the API base including `/v1`, optional model bearer key, shell overrides and gateway access for the Hybrid Coder client. Git credentials are separate. Keep authentication and TLS enabled. |
| Sandbox error | Check WSL2, `bwrap`, `prlimit` and user namespace support. Keep isolation enabled. |
| Ruff missing or wrong version | Use the [private pin](quickstart.md#first-time-only) alongside an existing Ruff installation. |
| Task exhausted its budget or the round deadline expired | If the plan is still correct and the remote is unchanged, give the human the [same one-URL command](quickstart.md). It reuses completed work. Keep the milestone ID. |
| Individual case timed out or model request uncertain | Inspect the reported case or reconcile the request before starting new work. A round renewal cannot resolve these conditions. |
| `REMOTE_MOVED` | Preserve the previous run. Reconcile the contract with current remote changes and assign a fresh milestone ID. |

Return the changed paths, remaining ambiguities, validated SHA, milestone, review policy, evidence and any unverified steps. Give the human the single launch command `./hybrid-coder-start.sh REPO_URL` from the Hybrid Coder directory. **Stop here unless separately authorized to run and publish.**
