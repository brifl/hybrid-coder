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
