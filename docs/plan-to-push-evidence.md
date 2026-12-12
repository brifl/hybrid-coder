# Plan-to-push live evidence

Live generations used the configured Qwen deployment. Qwen authored every evaluated target edit. Codex wrote the controller, design, and independent checks, and reviewed the receipts. Bubblewrap ran the candidate code. The publication proof used a local bare test remote.

## Milestone handoff validation

PR #1 started at `f33c5d1`. Implementation commit `85155c7` integrates the deadline and resume safeguards from local `main` at `d051925`. The earlier checkout used Ruff 0.14.11 for other work. This validation installed 0.14.10 in the [private WSL environment](quickstart.md#first-time-only). No global version change or shell activation was needed for the updated controller.

### Live Qwen and local Git

Each row used its own disposable project, state directory and bare remote. The call count includes rejected replies. Tokens are completion tokens reported by the endpoint. Each successful publication advanced the test branch by one commit. Replay used zero further calls, commits or pushes.

| Rehearsal | Plan → implementation | Model calls | Tokens | Final cases |
| --- | --- | ---: | ---: | ---: |
| Original PR smoke | `4b1ed44` → `84e6ef8` | 2 | 2,569 | 5/5 |
| Expanded smoke | `bee7792` → `233d215` | 2 | 1,926 | 11/11 |
| Interrupted task and expired final checks | `8879fd4` → `411fe3d` | 2 | 1,071 | 11/11 |
| Repeat with updated handoffs | `896156a` → `92c6646` | 2 | 1,049 | 11/11 |
| Exhaustion on the original PR, then upgraded repair | `74d9f5e` → `e150cd3` | 8 | 2,749 | 11/11 |
| Interruption with task and check identifiers in the log | `271da5b` → `ba5d79c` | 2 | 954 | 11/11 |
| Clean WSL clone of `85155c7` | `80fd9b6` → `e85a108` | 2 | 875 | 11/11 |

**Review.** The original diagnostic log contained two ambiguities about task boundaries and zero arguments. The revised prompt distinguishes the current task from the full design. The example now specifies argument counts and tests both missing argument cases, extra arguments, non-ASCII digits, short seconds and a trailing newline. These additions were in place before the expanded runs. The final suite includes a separate integration case for zero and leading zeros.

**Actual repair.** The planned upgrade rehearsal stopped before its scheduled interruption. The original controller received malformed JSON, then three candidates scored 6/7. All accepted a newline at the end of a duration. The first round stopped with zero pushes. Codex preserved the evidence, confirmed that `--no-retry-blocked` kept the block and requested one ordinary retry through the updated controller. Call five had invalid edit fields. Call six still accepted the newline. Call seven fixed the end-of-string check and passed 7/7. Call eight implemented the sum task and passed 3/3. Qwen supplied every change. The plan, checks and first four receipts stayed unchanged.

Ruff formatted `duration.py` in the release. The reviewed commit changed only the two Python files and `docs/implemented/duration-tools.md`. The final receipts matched the exported commit's tree digest. The state file gave the frontier reviewer the published SHA, task counts and 11/11 final result. Local diagnostics retained the invalid replies, failed case, repeated failures, blocked round, recovery start and successful repair. Neither local file appeared in the commit. In separate sandbox checks, `total_duration.py 1:30 0:45` printed `135`. An invalid second duration and a single duration ending in LF both exited 2 with empty stdout and `invalid duration` on stderr, as the generated notes described.

**Controlled interruptions.** Codex sent SIGINT before the second sum case and advanced only the check clock after the first final case. The state file showed 1/3 on the interrupted task and 1/11 on the incomplete release. Each resume started with the second case of its group. Across launches the controller completed exactly ten task cases and eleven release cases, kept the original commit and pushed once. The final log recorded `INTERRUPTED`, `resumed`, `BLOCKED` and `recovery_started`. No per-file approvals or automatic frontier calls occurred.

### Automated checks under WSL

Run from a Git checkout of Hybrid Coder. The M2 tests record the controller revision. An archive without Git metadata cannot supply that revision. The source fixture must contain commit `1a68f8fcaaf5a322a899e43cf3d85f4690a2a455`.

```bash
HYBRID_CODER_TEST_SOURCE=/path/to/coding-agent-orchestration python3 -B -m unittest discover -s tests -v
./hybrid-coder-start.sh --check
./bin/hybrid-coder smoke
```

The original PR passed 62 tests. The expanded suite passed 85 in the working checkout. A separate archive rehearsal produced three M2 setup errors because the archive lacked Git history. In a clean WSL Git clone of `85155c7` with the source checkout detached at the pin above, **85/85 passed in 55.920 seconds** with no skips. Ruff 0.14.10 lint passed across the controller and tests. Its format check passed for the new handoff, quality, release, smoke and handoff test modules. Bash syntax validation passed.

The clean clone used the existing private configuration for the setup probe and smoke. Bubblewrap preflight, model discovery and chat succeeded. Both tasks passed on the first call. The final example checkout was clean at `e85a1084cc7a0d1a4912a2e3aa2e3dd3cc9ad4ac`. There were no diagnostic events in this run.

Scripted fixtures exercise malformed and unchanged edits, budgets, individual case timeouts, missing replies, changed snapshots, failed final checks, targeted review, failed pushes, lost acknowledgements and remote movement. The suite keeps the M1 scripted baseline and M2 checks separate from live worker evidence.

These runs cover the bundled Python CLI example and local Git publication. They do not establish the success rate on other projects, the accuracy of future generated prose or permission to push to a particular hosted target.

## SQLite trigger repair

**Scripted setup.** Two disposable parcel projects started on controller `3ff21d0`. A test fixture supplied three scripted responses per project. One edit anchor failed and two checked candidates scored 3/4. The trigger watched a phase change, while shipment updated a separate timestamp. The old controller stopped without a push. On upgrade, `--no-retry-blocked` preserved each block. A normal retry kept the pinned base, all three receipts and the latest candidate.

**Live Qwen.** Qwen supplied all subsequent edits. In the first rehearsal the initial repair added the timestamp to the watched columns but left the predicate unchanged. The second repair passed. The guidance was then refined to ask whether a single-column update can both fire the trigger and satisfy its conditions. In the second rehearsal Qwen passed on its first repair. Both releases passed 5/5 independent cases covering shipment and reversal, hold, unrelated edits, a missing reminder and a combined transition. Each local bare remote received one implementation commit (`8ee169e` and `b5d549e` respectively). Offline replay preserved the journal and issued no further call or push. Two examples cannot establish a general success rate.

**Budget regression.** A separate scripted test on the updated controller rejected a missing anchor and an ambiguous anchor. The three remaining calls produced two failing candidates and one passing candidate. Another test confirmed that three rejected anchors stop the round without publishing. The controller never guessed an edit location.

**WSL validation.** The complete suite passed 88/88 in 69.156 seconds with the Project 001 source checked out at the pin above. Ruff 0.14.10 lint and the launcher syntax check passed.

## CSV revision 2

The [new independent regression](../projects/002-task-csv/revision-2/verify.py) ran against a copy of the preserved [M2 candidate](m2-live-evaluation.md). The baseline failed 0/1 with `TypeError` where the API requires `ValueError`. Qwen received that observed failure and repaired `exporter.py` in one submission. The repaired candidate passed the new check 1/1 and the original exporter, CLI, and test stages 4/4, 4/4, and 5/5. The source candidate's snapshot digest was checked before and after the run. The original verifier and M2 records were preserved.

The SQLite journal, reply, diff and repaired candidate are in `$HOME/hybrid-coder-evaluations/csv-revision-2-k3as3nvk` in WSL. The repaired files are under `attempt-01/candidate`.

## Duration-tools milestone

The installed CLI ran `hybrid-coder implement --branch main --push` from a checkout whose local head predated the plan. It fetched and pinned remote plan commit `7d932fc14496770e5b7d8d464c82795f6e43202c`. Qwen's first converter submission raised `IndexError: no such group` for `02:05`. The controller returned the observed check failure, and Qwen's next submission passed. The ordered sum task passed on its first submission.

The final commit passed 5/5 cases across all three check groups. The only changed files were `duration.py` and `total_duration.py`. The test remote advanced by one normal fast-forward from the pinned plan to `dad94bf3a4eb49adf9717ea03a6114f8d7502d00`. The launch checkout retained its original head and clean working tree.

Repeating the same command with the model endpoint unavailable returned the same published commit and the original three submissions. The journal comparison recorded zero new model calls, commits or push attempts. A repeat with `--milestone duration-tools` returned the same result.

## Failed release control

Qwen completed both tasks on `failing-control`. The deliberately mismatched final fixture expected `66` for `0:00` and `001:05`. The generated sum returned `65`. The controller preserved candidate `ddda0a97b242f99bd219a4096eb1feea53213320`, recorded `BLOCKED`, and made zero push attempts. The branch remained at its plan commit `9f25aeeea269dde6deb34bc92ffcefba304c96df`.

The local bare remote, run journals and `evidence.json` are under `$HOME/hybrid-coder-evaluations/plan-push-1bq51tj0`. Inspect the verified main commit from WSL.

```bash
proof="$HOME/hybrid-coder-evaluations/plan-push-1bq51tj0"
git --git-dir "$proof/test-remote.git" show --stat refs/heads/main
```

## Offline controls

All 19 controller tests passed with the pinned Project 001 source. The plan integration tests covered a final check failure, targeted review, a branch rewind between the final fetch and the push, recovery after a durable model reply, and recovery after a push whose acknowledgment was lost. The M1 demo also passed, including its interrupted-check resume.

## Recovery after output truncation

**Scripted setup.** A separate disposable catalog project used eight scripted responses under controller `fc3a00b`. Three tasks were complete. The fourth produced HTML that passed 2/3 cases, followed by two simulated output cutoffs. The old diagnostic contained only the end of a long HTML string. The scripted responses were test inputs supplied by Codex.

**Live Qwen repair.** On upgrade the controller rechecked only the failing case to recover the assertion. It requested JSON with thinking off. Qwen added the missing accessible label in one call (48 output tokens), then implemented the export CLI in one call (41 output tokens). Both edits passed on their first live submission. No one edited the candidate between those calls. The first eight receipts were unchanged.

The final commit `8be091a3b9ec17bd14f20226e5b22e689168f78b` passed 7/7 cases in the sandbox. The local test remote received one push. Repeating the launch returned the identical saved record. The WSL test directory is `$HOME/hybrid-coder-evaluations/bounded-qwen-repair-5phzyyse`. Only the two live calls measure model performance in this rehearsal.

## Recovery after a repeated interface failure

**Scripted setup.** In four separate WSL runs, Codex supplied a museum directory fixture and seven scripted replies to controller `3f0389d`. Four tasks passed. Three candidates for the last task scored 1/5. Each returned a tuple from a WSGI application, ignored the callback and failed four requests with the same `TypeError`. The larger variants also mishandled a wrong HTTP method.

**Live Qwen repairs.** Each upgrade resumed with those seven receipts intact. Qwen authored all subsequent edits with JSON requested and thinking off. Each run ended with 9/9 final cases, one fast-forward to its own local test remote and an identical journal on repeat.

| WSL directory under `$HOME/hybrid-coder-evaluations` | Live web scores | Output tokens per call | Verified commit |
| --- | --- | --- | --- |
| `museum-repair-_be0tyv2` | 5/5 | 638 | `94ab90fb` |
| `gallery-repair-6uyuczx8` | 4/5 → 5/5 | 704, 93 | `a70c5a14` |
| `gallery-plain-2hq9eny_` | 4/5 → 5/5 | 704, 93 | `e0c14247` |
| `gallery-launch-ghyn19ns` | 4/5 → 5/5 | 704, 93 | `831aa678` |

The last run exercised the one-argument launcher twice, starting with the previous controller installed. The first repair prompt was 46,593 bytes. Qwen fixed the callback and response body, then corrected method handling after seeing `AssertionError: 404 != 405`. No extra launch was needed for the second repair. The repeat updated the checkout without another generation or push. These related fixtures measure recovery from a known fault. They do not estimate success on unrelated applications.

## Recovery after an expired round

**Scripted setup.** In a disposable station directory project, controller `d4ab7c9` verified four tasks. The fifth passed 3/5 cases and then proposed an unchanged edit. Codex supplied the seven scripted replies and advanced the test clock to reproduce `Time budget expired before generation`. Repeating the launch on the old controller left the task blocked.

**Live Qwen repair.** After the launcher updated the controller, `--no-retry-blocked` preserved the block. One ordinary launch reused all seven receipts. Qwen fixed a shared WSGI error response in one call using 74 output tokens. The task passed 5/5 and the final commit passed 9/9. The local bare remote received one push of `4f42e08fb5c8746b1f51357864bce5d3a4c6f33f`. A repeat with the model endpoint unavailable returned the identical saved record.

**Second rehearsal.** With the final publication safeguards installed, a separate run reproduced the timeout after three checked candidates scored 3/5. The last saved attempt was a failure instead of a rejected edit. One live repair used 60 output tokens. All 9/9 final cases passed, the test remote received one push of `85be1e47d53f94bcbbaa66d2350ab04ce0e9091d`, and the offline repeat reused the result.

The fixtures, receipts and local test remotes are in `deadline-recovery-6tpnpmai` and `deadline-recovery-pw82eqsa` under `$HOME/hybrid-coder-evaluations` in WSL. Only the two repairs used live generation.
