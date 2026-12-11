# Release-readiness rehearsal

The completed plan-to-push checkout started at `058ca5674141e6c21918f34b48088e2547a2a5d2`. `git ls-remote origin refs/heads/main` returned that exact SHA. The starting revision was cloned from GitHub into a fresh WSL checkout. The fixes were exercised from a second fresh WSL clone at `772b59dfb8c9688fdcdfd024aea0626bbbf6e3d6`.

## Friction addressed

- A missing design document originally reported a path inside the disposable export. Validation now names the committed path to fix. Plans also flag checks whose entrypoint is unavailable at that stage.
- A launch with a missing model URL had no saved progress view. The controller now probes the sandbox before generation and records environment blockers that can be addressed before resuming.
- The old launcher had no task receipt in its progress output and no status command. `status` now reads the saved run offline, and the launcher prints each task verification after saving it. `report.md` summarizes checks, publication, and the next action.

## Live evidence

The [sample plan](../examples/python-milestone/.hybrid/plan.json) builds a converter followed by a sum CLI that imports it. The independent release check exercises the combined CLI with zero and leading zeros. Qwen authored the target edits. Each uninterrupted run used one launch and zero per-file prompts.

| Run | Observed outcome |
| --- | --- |
| Starting revision from GitHub | The converter returned exit 1 and a traceback for `3:60`; the check expected exit 2 and `invalid duration`. Qwen repaired it on the next submission. Both tasks and all 5 final cases passed, and the test remote advanced once to `14da13b7e8f8313f2d1d6f352f51cd2cdf104efe`. |
| Updated quickstart from a clean WSL clone | Both tasks passed on the first submission. All 5 final cases passed, and `main` advanced once to `25d57b69976ccc7465e47f31e54623a81103194a`. Status worked with the model endpoint unavailable. |
| Interrupt and resume on `resume-test` | SIGINT at the saved converter receipt returned exit 130. Offline status showed 1/2 tasks verified and the sum pending. Resume reused the exact converter receipt, ran the sum and all 5 final cases, and pushed `aa7eb668ba9266bb12500eae68c7d798f3c56a1b` once. A second resume with the endpoint unavailable left the journal identical. |
| Remote advanced on `moved-test` | After verification, a separate Git checkout advanced the remote to `a5d5e9e0fb002758c0502c8bdd2f86842ab0a65c`. Publication returned `REMOTE_MOVED` with zero push attempts. The verified candidate `9d574d6dd4e2f897afe9f80b7b9471b13103f95d`, its diff, and all final receipts were preserved. |

All three updated runs used plan commit `ae94ee9217b5053a7b23d69689e5224c6542facd`. Both successful pushes added a single commit directly on that base. The launcher left the target checkout at its original clean head. For the moved branch, the reported recovery is to review the preserved candidate, commit an updated plan with a new milestone ID on the current remote tip, and launch that ID so it verifies against the new base.

The private artifact root is `$HOME/hybrid-coder-evaluations/release-readiness-yvnqbzbt` in WSL. `release-evidence.json` indexes the updated runs and their `report.md` directories. The baseline logs and journal are stored alongside them. All 21 controller tests passed with the pinned Project 001 source. The M1 demo passed from the updated clean clone, including its interrupted-check resume. Ruff passed.
