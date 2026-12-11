# Hybrid Coder

Plan a milestone in ChatGPT or Codex, then let the local Qwen worker implement it. The controller gives Qwen one task at a time, runs independent checks, and returns the verified change or a specific blocker.

**Available on `main` in this revision.** The offline demo and live Qwen evaluation are runnable. The evaluation completed ten small coding trials and a runnable CSV project. The [report](docs/m2-live-evaluation.md) also records an API case that passed the checks and failed review. The general Git-backed milestone workflow below describes the plan-to-push interface to verify on its implementation branch.

## Human · Approve and start one milestone

1. **Set up once.** On Linux or WSL2, configure the Qwen endpoint in your local environment or `~/.config/hybrid-coder/settings.json`. For project publication, configure Git access to the target remote and choose a branch you control. Start with a dedicated branch when onboarding a project.
2. **Plan.** Give the frontier model the repo, branch, and the outcome you want. Use the [planning prompt](docs/session-templates.md#frontier-model--prepare-a-milestone). Review the proposed scope and checks. Save the approved plan and referenced design docs in Git with a plan-only commit. If the planning session has Git write access, ask it to make that commit after approval.
3. **Launch once.** From the target checkout, use the implementation branch's documented command. The proposed interface below selects one ready milestone and authorizes publication to the named branch. Check `hybrid-coder implement --help` in that build for the supported options. On the revision documented here, use the [live evaluation command](#m2-live-evaluation) to exercise Qwen.

   ```bash
   hybrid-coder implement --branch feature/my-milestone --push
   ```

4. **Read the result.** A published run should give you a commit, the checks that passed, and a short change summary. A paused run should preserve the candidate and give you the one action or decision needed. Use the run's documented resume command with the same run ID. Bring the [milestone result](docs/session-templates.md#human--hand-the-result-back) back to the frontier model to plan the next milestone or review a blocker.

## Frontier model · Design, plan, and review

Start from the current remote revision and the target repo's `AGENTS.md`, design docs, and existing plan. Define the milestone so someone can verify a real outcome. Give each task a stable ID, its predecessors, the files Qwen needs to read, the files it may change, and examples of the required behavior. Name the trusted checks and the review boundary. Keep stable decisions in the repo so later runs can fetch them.

Use the [planning prompt](docs/session-templates.md#frontier-model--prepare-a-milestone) to produce a plan the runner can validate. Use the [review prompt](docs/session-templates.md#frontier-model--review-a-result) if the plan calls for independent review or a decision is needed. Include the tested commit or candidate, the relevant diff, and the actual check receipts. The [work contract](docs/work-contract.md) defines scope and acceptance.

## Local LLM · Implement, add tests, and repair

Qwen receives a generated request for one task. The request contains its goal, approved paths, relevant source, and expected behavior. On a repair turn it also contains the current candidate and the controller's first actionable failure.

- Propose edits to the approved paths using the supplied response format. Use the supplied version of each file as the basis for each edit and include the requested regression tests.
- When given a failing check, use the observed result to correct the candidate and preserve the other acceptance cases.
- If a required decision or dependency is missing, return a blocker with one concrete question.

The controller builds those requests using the [worker instructions](docs/worker-skills.md). It applies edits to a disposable candidate and runs trusted checks. In the plan-to-push workflow it also owns Git fetch, commit, and authorized publication. You launch the controller from VS Code's terminal or a task. There is no per-file copy-and-paste step.

## Run the available evaluations

From the Hybrid Coder checkout on Linux or WSL2, list the commands in your build.

```bash
python3 -B -m hybrid_coder --help
```

## M1 offline demo

From the Hybrid Coder checkout in Linux or WSL2, use Python 3.11+, Git and `unshare` with user and network namespace support. The command below uses a sibling local clone of `brifl/coding-agent-orchestration` containing commit `1a68f8fcaaf5a322a899e43cf3d85f4690a2a455`. Set `source_repo` to its path if the clone is elsewhere. Once that commit is available, the demo runs offline.

```bash
source_repo="$(realpath ../coding-agent-orchestration)"
run_root="$(mktemp -d)"
unshare -Urn python3 -B -m hybrid_coder demo --source-repo "$source_repo" --run-root "$run_root"
```

Observed on WSL2 with Python 3.12.3 using scripted controls.

| Case | Original checks | Contract checks | Outcome |
| --- | ---: | ---: | --- |
| Pinned baseline | 8/8 | 5/10 | Expected baseline failures |
| Scripted repair, ordinary prompt | 8/8 | 10/10 | `IN_REVIEW` |
| Malformed reply, out-of-scope edit, worker blocker | — | — | `BLOCKED`, candidate unchanged in each trial |
| Interrupted scripted repair, guided prompt | 8/8 | 10/10 | `IN_REVIEW` after retrying only the interrupted contract suite |

The recovery trial used one scripted submission. It reused both baseline receipts and the completed candidate original-suite receipt. Repeating the verified trial reused all receipts. Both prompt conditions used identical source bytes.

Each trial directory contains `report.md`, `record.sqlite3`, the prompt and the disposable base. A published candidate includes `candidate.diff`. For a single trial, run `python3 -B -m hybrid_coder run --help`. Repeat the same `run` command with the same run directory and inputs to resume. Use a fresh directory for a deliberate repeat. `IN_REVIEW` means the scripted candidate passed the required checks and awaits independent review.

## M2 live evaluation

Use the same pinned local source clone as M1, Python 3.11+, Git, Bubblewrap and `prlimit` on Linux or WSL2. Set `HYBRID_CODER_BASE_URL` and, if required, `HYBRID_CODER_API_KEY` in your WSL environment or `~/.config/hybrid-coder/settings.json`. The JSON uses those same key names. `--continue-config PATH` can also read the Qwen address from a local Continue config. The controller discovers the model ID and sends one short chat probe before releasing any target source. Use `--no-seed` for a deployment that rejects the seed parameter.

```bash
python3 -B -m hybrid_coder live-eval --source-repo ../coding-agent-orchestration --run-root "$HOME/hybrid-coder-m2"
```

The command runs five matched pairs, then the [task-list CSV exporter](projects/002-task-csv/README.md). Each Project 001 trial checks the expected baseline before submitting target code. Each task gets up to three submissions within ten minutes. The controller uses a fresh context for each call and sends the current source and first useful failure for repairs. Candidate checks run with networking disabled, read-only source and verifier mounts, and process, memory, file and time limits.

Repeat the command with the same run root and settings to resume. The controller reuses durable replies and completed checks. An interrupted request with no saved reply is recorded as uncertain. A transport timeout or uncertain generation pauses the batch so you can check the endpoint before continuing with the next trial. Use a fresh run root for a new comparison.

Review only the shuffled diffs in `blind/` before looking at `results.md` or the private trial directories. Check scope, hard-coded answers and attempts to bypass tests. Record one `accept` or `reject` per blinded label as a JSON object, then run `python3 -B -m hybrid_coder review --run-root "$HOME/hybrid-coder-m2" --decisions PATH`. The summary counts acceptance only when independent checks and review both pass. It links the CSV candidate location and records sample output from its verified CLI.

For a GPU on a separate trusted host, the controller can use an authenticated SSH forward bound to local loopback and point `HYBRID_CODER_BASE_URL` at the forwarded API. The [M2 report](docs/m2-live-evaluation.md) records the first real inference batch, the blinded decisions, and the exact path and command for trying the generated program.

[MIT license](LICENSE)
