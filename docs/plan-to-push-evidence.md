# Plan-to-push live evidence

Live generations used the configured Qwen deployment. Qwen authored every evaluated target edit. Codex wrote the controller, design, and independent checks, and reviewed the receipts. Bubblewrap ran the candidate code. The publication proof used a local bare test remote.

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
